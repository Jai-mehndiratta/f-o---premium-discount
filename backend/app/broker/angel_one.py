import asyncio
import json
import logging
import threading
import time
from datetime import datetime
from typing import List, Optional, Dict

import pyotp
from SmartApi import SmartConnect
from SmartApi.smartWebSocketV2 import SmartWebSocketV2

from app.broker.base import BaseBrokerClient, TickCallback
from app.utils.logger import setup_logger

logger = setup_logger("angel_one_broker")


class AngelOneBrokerClient(BaseBrokerClient):
    """
    Live broker integration for Angel One SmartAPI (zero-cost API access).

    Auth flow:   API Key + Client ID + MPIN + TOTP → JWT + feed token
    Data flow:   WebSocket tick stream → aggregated spot + 3 futures → callback
    Tokens:      Resolved from Angel One's public scrip master JSON at runtime.
    """

    SCRIP_MASTER_URL = (
        "https://margincalculator.angelbroking.com/OpenAPI_File/files/"
        "OpenAPIScripMaster.json"
    )

    # Refresh the scrip master every 6 hours. Futures contracts roll over every
    # month, so a permanently cached master would eventually lose the next/far
    # expiries (and, after enough time, every expiry).
    SCRIP_MASTER_TTL_SECONDS = 6 * 60 * 60

    # Angel One exchange type codes
    EXCH_NSE = 1   # Cash equities (NSE_CM)
    EXCH_NFO = 2   # F&O (NSE_FO)

    def __init__(
        self,
        api_key: str,
        client_id: str,
        mpin: str,
        totp_secret: str,
    ) -> None:
        self.api_key = api_key
        self.client_id = client_id
        self.mpin = mpin
        self.totp_secret = totp_secret

        self.jwt_token: Optional[str] = None
        self.feed_token: Optional[str] = None

        self.tick_callback: Optional[TickCallback] = None
        self.subscribed_symbols: List[str] = []
        self.is_connected: bool = False

        # token_str → {symbol, type, exchange_type}
        self._token_map: Dict[str, Dict[str, str]] = {}
        # symbol → {spot, current, next, far}
        self._price_buffer: Dict[str, Dict[str, float]] = {}

        self._ws: Optional[SmartWebSocketV2] = None
        self._ws_thread: Optional[threading.Thread] = None
        self._listener_task: Optional[asyncio.Task] = None
        self.loop: Optional[asyncio.AbstractEventLoop] = None

        # Lazy-loaded scrip master cache
        self._scrip_master: Optional[List[dict]] = None
        self._scrip_master_loaded_at: float = 0.0
        self.smart_connect: Optional[SmartConnect] = None

        # Lock to prevent concurrent scrip master downloads
        self._scrip_master_lock: Optional[asyncio.Lock] = None
        # Flag: True while subscribe() is in-flight; on_open skips re-sub during this window
        self._subscribe_in_progress: bool = False

    # ── BaseBrokerClient interface ──────────────────────────────────────

    def register_tick_callback(self, callback: TickCallback) -> None:
        self.tick_callback = callback

    async def connect(self) -> None:
        logger.info("Authenticating with Angel One SmartAPI...")
        self.loop = asyncio.get_running_loop()
        # Initialize the scrip master lock bound to the running event loop
        self._scrip_master_lock = asyncio.Lock()
        await self._authenticate()
        
        self.is_connected = True
        
        # Initialize SmartWebSocketV2
        self._ws = SmartWebSocketV2(
            auth_token=self.jwt_token,
            api_key=self.api_key,
            client_code=self.client_id,
            feed_token=self.feed_token
        )
        
        # Wire callbacks
        self._ws.on_data = self._on_ws_data
        self._ws.on_open = self._on_ws_open
        self._ws.on_close = self._on_ws_close
        self._ws.on_error = self._on_ws_error

        # Start the WebSocket client connection in a separate thread because it's blocking
        self._ws_thread = threading.Thread(target=self._ws.connect, daemon=True)
        self._ws_thread.start()
        
        logger.info("Angel One WebSocket connection established in background thread.")

    async def disconnect(self) -> None:
        self.is_connected = False
        if self._ws:
            try:
                self._ws.close_connection()
            except Exception as e:
                logger.warning(f"Error closing Angel One WS: {e}")
            self._ws = None
        if self._ws_thread:
            self._ws_thread = None
        logger.info("Angel One disconnected.")

    async def reconnect(self) -> None:
        """
        Full re-authentication cycle — used by the daily scheduler to refresh
        tokens that expire at midnight. Disconnects, re-logs in, reconnects,
        and re-subscribes to all previously subscribed symbols.
        """
        logger.info("Angel One daily token refresh: re-authenticating...")
        await self.disconnect()

        # Refresh the instrument master before re-resolving tokens. This picks
        # up monthly futures rollovers so the next/far contracts keep working.
        await self._load_scrip_master(force=True)

        # Clear stale state
        self._token_map.clear()
        self._price_buffer.clear()
        self.jwt_token = None
        self.feed_token = None

        # Reconnect with fresh tokens (re-subscribes existing symbols)
        await self.connect()

        if self.subscribed_symbols:
            await asyncio.sleep(2.0)  # brief wait for WS handshake
            await self._subscribe_all_current()

        logger.info("Angel One daily token refresh complete.")

    async def subscribe(self, symbols: List[str]) -> None:
        new_symbols = []
        for symbol in symbols:
            if symbol not in self.subscribed_symbols:
                self.subscribed_symbols.append(symbol)
                new_symbols.append(symbol)

        if not self.is_connected or not self._ws:
            return

        # Mark subscribe as in-progress so on_open won't fire a duplicate re-sub
        self._subscribe_in_progress = True
        try:
            tokens: List[dict] = []
            symbols_to_sub = new_symbols if new_symbols else symbols
            for symbol in symbols_to_sub:
                resolved = await self._resolve_angel_tokens(symbol)
                for token_str, meta in resolved.items():
                    self._token_map[token_str] = meta
                    tokens.append({
                        "exchangeType": meta["exchange_type"],
                        "token": token_str,
                        "type": meta["type"],
                    })

            if tokens:
                resolved_counts = {"spot": 0, "current": 0, "next": 0, "far": 0}
                for t in tokens:
                    resolved_counts[t["type"]] = resolved_counts.get(t["type"], 0) + 1
                logger.info(
                    f"[TOKEN RESOLVE] {len(symbols_to_sub)} symbols → "
                    f"spot={resolved_counts['spot']} current={resolved_counts['current']} "
                    f"next={resolved_counts['next']} far={resolved_counts['far']}"
                )
                if resolved_counts["next"] == 0 or resolved_counts["far"] == 0:
                    logger.warning(
                        "Next/far futures contracts are missing. The scrip master may be "
                        "stale — forcing a refresh on the next reconnect."
                    )

                # Separate spot and futures
                spot_tokens = [t for t in tokens if t["type"] == "spot"]
                fut_tokens = [t for t in tokens if t["type"] in ("current", "next", "far")]

                correlation_id = f"fo_dash_sub_{int(time.time())}"

                if spot_tokens:
                    merged_spot: Dict[int, List[str]] = {}
                    for t in spot_tokens:
                        merged_spot.setdefault(t["exchangeType"], []).append(t["token"])
                    spot_token_list = [
                        {"exchangeType": ex, "tokens": list(set(toks))}
                        for ex, toks in merged_spot.items()
                    ]
                    try:
                        self._ws.subscribe(correlation_id=correlation_id + "_spot", mode=1, token_list=spot_token_list)
                        logger.info(f"Angel One subscribed to {sum(len(m['tokens']) for m in spot_token_list)} spot tokens (mode 1)")
                    except Exception as e:
                        logger.error(f"Failed to subscribe spot tokens on Angel One WS: {e}")

                if fut_tokens:
                    merged_fut: Dict[int, List[str]] = {}
                    for t in fut_tokens:
                        merged_fut.setdefault(t["exchangeType"], []).append(t["token"])
                    fut_token_list = [
                        {"exchangeType": ex, "tokens": list(set(toks))}
                        for ex, toks in merged_fut.items()
                    ]
                    try:
                        self._ws.subscribe(correlation_id=correlation_id + "_fut", mode=3, token_list=fut_token_list)
                        logger.info(f"Angel One subscribed to {sum(len(m['tokens']) for m in fut_token_list)} futures tokens (mode 3)")
                    except Exception as e:
                        logger.error(f"Failed to subscribe futures tokens on Angel One WS: {e}")
        finally:
            self._subscribe_in_progress = False

    async def unsubscribe(self, symbols: List[str]) -> None:
        self.subscribed_symbols = [s for s in self.subscribed_symbols if s not in symbols]

        if not self.is_connected or not self._ws:
            return

        spot_tokens_to_remove: Dict[int, List[str]] = {}
        fut_tokens_to_remove: Dict[int, List[str]] = {}

        for tok, meta in list(self._token_map.items()):
            if meta["symbol"] in symbols:
                ex = meta["exchange_type"]
                if meta["type"] == "spot":
                    spot_tokens_to_remove.setdefault(ex, []).append(tok)
                else:
                    fut_tokens_to_remove.setdefault(ex, []).append(tok)
                del self._token_map[tok]

        correlation_id = f"fo_dash_unsub_{int(time.time())}"

        if spot_tokens_to_remove:
            token_list = [
                {"exchangeType": ex, "tokens": list(set(toks))}
                for ex, toks in spot_tokens_to_remove.items()
            ]
            try:
                self._ws.unsubscribe(correlation_id=correlation_id + "_spot", mode=1, token_list=token_list)
                logger.info(f"Angel One unsubscribed spot tokens (mode 1): {token_list}")
            except Exception as e:
                logger.error(f"Failed to unsubscribe spot tokens on Angel One WS: {e}")

        if fut_tokens_to_remove:
            token_list = [
                {"exchangeType": ex, "tokens": list(set(toks))}
                for ex, toks in fut_tokens_to_remove.items()
            ]
            try:
                self._ws.unsubscribe(correlation_id=correlation_id + "_fut", mode=3, token_list=token_list)
                logger.info(f"Angel One unsubscribed futures tokens (mode 3): {token_list}")
            except Exception as e:
                logger.error(f"Failed to unsubscribe futures tokens on Angel One WS: {e}")

    async def _subscribe_all_current(self) -> None:
        """Helper to re-subscribe to all symbols in the current list."""
        if not self.subscribed_symbols:
            return
        logger.info(f"Re-subscribing to {len(self.subscribed_symbols)} symbols...")
        tokens: List[dict] = []
        for symbol in self.subscribed_symbols:
            resolved = await self._resolve_angel_tokens(symbol)
            for token_str, meta in resolved.items():
                self._token_map[token_str] = meta
                tokens.append({
                    "exchangeType": meta["exchange_type"],
                    "token": token_str,
                    "type": meta["type"],
                })

        if tokens:
            spot_tokens = [t for t in tokens if t["type"] == "spot"]
            fut_tokens = [t for t in tokens if t["type"] in ("current", "next", "far")]

            correlation_id = f"fo_dash_resub_{int(time.time())}"

            if spot_tokens:
                merged_spot: Dict[int, List[str]] = {}
                for t in spot_tokens:
                    merged_spot.setdefault(t["exchangeType"], []).append(t["token"])
                spot_token_list = [
                    {"exchangeType": ex, "tokens": list(set(toks))}
                    for ex, toks in merged_spot.items()
                ]
                try:
                    self._ws.subscribe(correlation_id=correlation_id + "_spot", mode=1, token_list=spot_token_list)
                except Exception as e:
                    logger.error(f"Failed to resubscribe spot tokens on Angel One WS: {e}")

            if fut_tokens:
                merged_fut: Dict[int, List[str]] = {}
                for t in fut_tokens:
                    merged_fut.setdefault(t["exchangeType"], []).append(t["token"])
                fut_token_list = [
                    {"exchangeType": ex, "tokens": list(set(toks))}
                    for ex, toks in merged_fut.items()
                ]
                try:
                    self._ws.subscribe(correlation_id=correlation_id + "_fut", mode=3, token_list=fut_token_list)
                except Exception as e:
                    logger.error(f"Failed to resubscribe futures tokens on Angel One WS: {e}")

    # ── Authentication ──────────────────────────────────────────────────

    async def _authenticate(self) -> None:
        """Login via Angel One REST API using MPIN + TOTP."""
        totp = pyotp.TOTP(self.totp_secret.strip().replace(" ", "").upper()).now()
        
        self.smart_connect = SmartConnect(api_key=self.api_key)
        
        loop = asyncio.get_running_loop()
        try:
            session_data = await loop.run_in_executor(
                None,
                self.smart_connect.generateSession,
                self.client_id,
                self.mpin,
                totp
            )
            if not session_data.get("status"):
                raise ConnectionError(
                    f"Angel One login failed: {session_data.get('message', session_data)}"
                )
            self.jwt_token = session_data["data"]["jwtToken"]
            self.feed_token = session_data["data"].get("feedToken", self.jwt_token)
            logger.info("Angel One authentication successful.")
        except Exception as e:
            raise ConnectionError(f"Angel One auth error: {e}")

    # ── WebSocket callbacks ──────────────────────────────────────────────

    def _on_ws_open(self, wsapp):
        logger.info("Angel One WebSocket connection confirmed.")
        # Only re-subscribe on reconnect; skip if subscribe() is already in-flight
        # (avoids double-subscription race at initial startup)
        if self.subscribed_symbols and self.loop and not self._subscribe_in_progress:
            asyncio.run_coroutine_threadsafe(
                self._subscribe_all_current(),
                self.loop
            )

    def _on_ws_close(self, wsapp):
        logger.warning("Angel One WebSocket connection closed.")

    def _on_ws_error(self, wsapp, error):
        logger.error(f"Angel One WebSocket error: {error}")

    def _on_ws_data(self, wsapp, data):
        """Bridge tick callback from background thread to asyncio event loop."""
        if not self.is_connected or not self.loop:
            return
        asyncio.run_coroutine_threadsafe(
            self._handle_raw_tick(data),
            self.loop
        )

    # ── Tick handling ───────────────────────────────────────────────────

    async def _handle_raw_tick(self, data: dict) -> None:
        """
        Parse Angel One tick and aggregate spot + futures prices.
        Angel One sends prices in paise; we convert to rupees.

        Tick gate rule:
          - INDIAVIX: fires as soon as spot > 0.
          - All other symbols: fires as soon as spot > 0 AND current_bid > 0 AND current_ask > 0.
            next/far default to 0.0 if their contracts haven't ticked yet — the
            frontend already renders '—' for 0.0 values, so this is safe and
            prevents a stock from being permanently invisible due to an illiquid
            far-month contract.
        """
        token = data.get("token")
        if not token or token not in self._token_map:
            return

        mapping = self._token_map[token]
        symbol = mapping["symbol"]
        contract_type = mapping["type"]

        if symbol not in self._price_buffer:
            self._price_buffer[symbol] = {
                "spot": 0.0,
                "current_bid": 0.0,
                "current_ask": 0.0,
                "next_bid": 0.0,
                "next_ask": 0.0,
                "far_bid": 0.0,
                "far_ask": 0.0,
            }

        prev_was_zero = False
        if contract_type == "spot":
            ltp_raw = data.get("last_traded_price")
            if ltp_raw is not None and ltp_raw > 0:
                ltp = float(ltp_raw) / 100.0
                prev_was_zero = self._price_buffer[symbol]["spot"] == 0.0
                self._price_buffer[symbol]["spot"] = ltp
        else:
            # Futures contracts
            bid = 0.0
            ask = 0.0

            buy_data = data.get("best_5_buy_data", [])
            buy_prices = [float(x.get("price", 0.0)) / 100.0 for x in buy_data if x.get("price", 0.0) > 0]
            if buy_prices:
                bid = max(buy_prices)

            sell_data = data.get("best_5_sell_data", [])
            sell_prices = [float(x.get("price", 0.0)) / 100.0 for x in sell_data if x.get("price", 0.0) > 0]
            if sell_prices:
                ask = min(sell_prices)

            if bid > 0:
                prev_was_zero = prev_was_zero or (self._price_buffer[symbol][f"{contract_type}_bid"] == 0.0)
                self._price_buffer[symbol][f"{contract_type}_bid"] = bid
            if ask > 0:
                prev_was_zero = prev_was_zero or (self._price_buffer[symbol][f"{contract_type}_ask"] == 0.0)
                self._price_buffer[symbol][f"{contract_type}_ask"] = ask

        prices = self._price_buffer[symbol]
        is_vix = symbol == "INDIAVIX"

        if is_vix:
            if prices["spot"] > 0.0 and self.tick_callback:
                try:
                    await self.tick_callback(
                        symbol,
                        prices["spot"],
                        0.0, 0.0,
                        0.0, 0.0,
                        0.0, 0.0
                    )
                except Exception as e:
                    logger.error(f"Tick callback error for {symbol}: {e}")
        else:
            # STRICT GATE: spot and current month bid AND ask must be > 0.0
            spot_ok = prices["spot"] > 0.0
            current_ok = prices["current_bid"] > 0.0 and prices["current_ask"] > 0.0

            if spot_ok and current_ok and self.tick_callback:
                # Log the very first time a symbol fires (helps detect any stocks
                # that never receive a spot or current tick in production logs).
                if prev_was_zero and (contract_type == "spot" or contract_type == "current"):
                    logger.info(
                        f"[FIRST TICK] {symbol} | spot={prices['spot']:.2f} "
                        f"cur_bid={prices['current_bid']:.2f} cur_ask={prices['current_ask']:.2f} "
                        f"nxt_bid={prices['next_bid']:.2f} nxt_ask={prices['next_ask']:.2f} "
                        f"far_bid={prices['far_bid']:.2f} far_ask={prices['far_ask']:.2f}"
                    )
                try:
                    await self.tick_callback(
                        symbol,
                        prices["spot"],
                        prices["current_bid"],
                        prices["current_ask"],
                        prices["next_bid"],
                        prices["next_ask"],
                        prices["far_bid"],
                        prices["far_ask"],
                    )
                except Exception as e:
                    logger.error(f"Tick callback error for {symbol}: {e}")

    # ── Token resolution ────────────────────────────────────────────────

    async def _resolve_angel_tokens(self, symbol: str) -> Dict[str, dict]:
        """
        Map a symbol to its Angel One NSE spot + NFO futures tokens using
        the public scrip master JSON.

        Spot token lookup strategy (in order of priority):
          1. Hardcoded index map (NIFTY, BANKNIFTY, FINNIFTY, INDIAVIX)
          2. Exact match: `{symbol}-EQ` on NSE segment
          3. Fallback: case-insensitive match on `{symbol}-EQ`
          4. Fallback: match on `name` field == symbol on NSE EQ segment
          If none match, a WARNING is logged so the issue is immediately visible.

        Futures lookup: matches `name == symbol` on NFO FUTSTK/FUTIDX,
        sorted chronologically, capped at 3 expiries.

        Returns:  {token_str: {symbol, type, exchange_type}}
        """
        # The loader is TTL-aware: it re-downloads once the cached master is
        # older than SCRIP_MASTER_TTL_SECONDS so monthly rollovers are visible.
        await self._load_scrip_master()

        resolved: Dict[str, dict] = {}
        scrip = self._scrip_master or []

        # ── 1. Spot Token ────────────────────────────────────────────────
        INDEX_SPOT_MAPPING = {
            "NIFTY": "26000",
            "BANKNIFTY": "26009",
            "FINNIFTY": "26037",
            "INDIAVIX": "26017",
        }

        if symbol in INDEX_SPOT_MAPPING:
            spot_token = INDEX_SPOT_MAPPING[symbol]
            resolved[spot_token] = {
                "symbol": symbol,
                "type": "spot",
                "exchange_type": self.EXCH_NSE,
            }
        else:
            spot_token = None
            target_exact = f"{symbol}-EQ"
            target_lower = target_exact.lower()

            # Strategy 2: exact symbol match
            for item in scrip:
                if (
                    item.get("symbol") == target_exact
                    and item.get("exch_seg") == "NSE"
                    and item.get("instrumenttype") == ""
                ):
                    spot_token = item["token"]
                    resolved[spot_token] = {
                        "symbol": symbol,
                        "type": "spot",
                        "exchange_type": self.EXCH_NSE,
                    }
                    break

            # Strategy 3: case-insensitive symbol match (handles encoding edge cases)
            if not spot_token:
                for item in scrip:
                    if (
                        item.get("symbol", "").lower() == target_lower
                        and item.get("exch_seg") == "NSE"
                        and item.get("instrumenttype") == ""
                    ):
                        spot_token = item["token"]
                        resolved[spot_token] = {
                            "symbol": symbol,
                            "type": "spot",
                            "exchange_type": self.EXCH_NSE,
                        }
                        logger.info(
                            f"[TOKEN RESOLVE] {symbol}: found spot via case-insensitive match "
                            f"(scrip symbol='{item.get('symbol')}')."
                        )
                        break

            # Strategy 4: match on name field for equities with non-standard symbol suffixes
            if not spot_token:
                for item in scrip:
                    if (
                        item.get("name", "").upper() == symbol.upper()
                        and item.get("exch_seg") == "NSE"
                        and item.get("instrumenttype") == ""
                    ):
                        spot_token = item["token"]
                        resolved[spot_token] = {
                            "symbol": symbol,
                            "type": "spot",
                            "exchange_type": self.EXCH_NSE,
                        }
                        logger.info(
                            f"[TOKEN RESOLVE] {symbol}: found spot via name-field fallback "
                            f"(scrip symbol='{item.get('symbol')}', name='{item.get('name')}')."
                        )
                        break

            if not spot_token:
                logger.warning(
                    f"[TOKEN RESOLVE] {symbol}: NO spot token found in Angel One scrip master. "
                    f"This stock will show no data. Check if '{target_exact}' exists in the scrip master."
                )

        # INDIAVIX has no futures
        if symbol == "INDIAVIX":
            return resolved

        # ── 2. Futures Tokens (current / next / far) ─────────────────────
        futures = [
            item
            for item in scrip
            if (
                item.get("name") == symbol
                and item.get("exch_seg") == "NFO"
                and item.get("instrumenttype") in ("FUTSTK", "FUTIDX")
            )
        ]

        # Fallback: case-insensitive name match for futures
        if not futures:
            futures = [
                item
                for item in scrip
                if (
                    item.get("name", "").upper() == symbol.upper()
                    and item.get("exch_seg") == "NFO"
                    and item.get("instrumenttype") in ("FUTSTK", "FUTIDX")
                )
            ]
            if futures:
                logger.info(
                    f"[TOKEN RESOLVE] {symbol}: futures found via case-insensitive name match."
                )

        if not futures:
            logger.warning(
                f"[TOKEN RESOLVE] {symbol}: NO futures contracts found in Angel One scrip master. "
                f"Current-month premium will be 0."
            )

        def parse_expiry(exp_str: str) -> datetime:
            if not exp_str:
                return datetime.max
            for fmt in ("%d-%b-%Y", "%d%b%Y", "%Y-%m-%d"):
                try:
                    return datetime.strptime(exp_str, fmt)
                except ValueError:
                    continue
            return datetime.max

        futures.sort(key=lambda x: parse_expiry(x.get("expiry", "")))

        # Filter out contracts that expired before today
        today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        valid_futures = [f for f in futures if parse_expiry(f.get("expiry", "")) >= today_start]

        type_labels = ["current", "next", "far"]
        for i, fut in enumerate(valid_futures[:3]):
            resolved[fut["token"]] = {
                "symbol": symbol,
                "type": type_labels[i],
                "exchange_type": self.EXCH_NFO,
            }

        logger.debug(
            f"[TOKEN RESOLVE] {symbol}: resolved {len(resolved)} tokens "
            f"(spot={'yes' if any(v['type']=='spot' for v in resolved.values()) else 'MISSING'}, "
            f"futures={sum(1 for v in resolved.values() if v['type'] != 'spot')})"
        )
        return resolved

    async def _load_scrip_master(self, force: bool = False) -> None:
        """Download Angel One's public scrip master JSON, cached with a TTL.

        Futures contracts roll over monthly. Keeping the master cached forever
        means the next/far expiries eventually disappear (and after long enough,
        every expiry disappears). The TTL refresh and daily force-refresh in
        reconnect() keep the resolution aligned with the live contract chain.

        Uses a lock to prevent concurrent downloads when on_open and subscribe()
        both trigger _resolve_angel_tokens at the same time.
        """
        now = time.time()
        if (
            not force
            and self._scrip_master is not None
            and (now - self._scrip_master_loaded_at) < self.SCRIP_MASTER_TTL_SECONDS
        ):
            return

        # If lock not yet initialised (shouldn't happen), create it.
        if self._scrip_master_lock is None:
            self._scrip_master_lock = asyncio.Lock()

        async with self._scrip_master_lock:
            # Double-check after acquiring the lock (another coroutine may have
            # refreshed it while we were waiting).
            now = time.time()
            if (
                not force
                and self._scrip_master is not None
                and (now - self._scrip_master_loaded_at) < self.SCRIP_MASTER_TTL_SECONDS
            ):
                return

            loop = asyncio.get_running_loop()
            logger.info("Downloading Angel One scrip master...")

            def _download():
                import urllib.request
                req = urllib.request.Request(
                    self.SCRIP_MASTER_URL,
                    headers={"User-Agent": "Mozilla/5.0"},
                )
                with urllib.request.urlopen(req, timeout=30) as resp:
                    return json.loads(resp.read().decode())

            try:
                master = await loop.run_in_executor(None, _download)
                self._scrip_master = master
                self._scrip_master_loaded_at = time.time()
                logger.info(
                    f"Angel One scrip master loaded: {len(self._scrip_master)} instruments."
                )
            except Exception as e:
                logger.error(f"Failed to download Angel One scrip master: {e}")
                # Back off so a failed download isn't retried for every symbol.
                self._scrip_master_loaded_at = time.time()
                if self._scrip_master is None:
                    self._scrip_master = []


# ── Daily re-auth scheduler (module-level) ──────────────────────────

async def angel_one_daily_reauth(broker: AngelOneBrokerClient):
    """
    Background loop that re-authenticates with Angel One daily at 8:15 AM,
    since Angel One tokens expire at midnight.
    """
    import asyncio as aio
    from datetime import datetime, time, timedelta

    logger.info("Angel One daily re-auth scheduler started.")

    while True:
        try:
            now = datetime.now()
            target = datetime.combine(now.date(), time(8, 15, 0))
            if now >= target:
                target += timedelta(days=1)

            sleep_s = (target - now).total_seconds()
            logger.info(
                f"Next Angel One re-auth at {target} (in {sleep_s:.0f}s)"
            )
            await aio.sleep(sleep_s)

            logger.info("Triggering daily Angel One token refresh...")
            await broker.reconnect()

        except aio.CancelledError:
            logger.info("Angel One daily re-auth scheduler cancelled.")
            break
        except Exception as e:
            logger.error(f"Angel One re-auth scheduler error: {e}", exc_info=True)
            await aio.sleep(60.0)
