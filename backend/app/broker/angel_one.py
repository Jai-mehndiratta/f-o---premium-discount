import asyncio
import json
import hashlib
import hmac
import base64
import time
import struct
import urllib.request
from typing import List, Optional, Dict

from app.broker.base import BaseBrokerClient, TickCallback
from app.utils.logger import setup_logger

logger = setup_logger("angel_one_broker")


def _generate_totp(secret: str) -> str:
    """Generate a standard 6-digit TOTP code (same as Shoonya implementation)."""
    if not secret:
        return "123456"
    secret = secret.strip().replace(" ", "")
    if secret.isdigit() and len(secret) == 6:
        return secret
    try:
        missing_padding = len(secret) % 8
        if missing_padding:
            secret += "=" * (8 - missing_padding)
        key = base64.b32decode(secret, casefold=True)
        counter = int(time.time() / 30)
        msg = struct.pack(">Q", counter)
        hs = hmac.new(key, msg, hashlib.sha1).digest()
        offset = hs[-1] & 0x0F
        code = (
            ((hs[offset] & 0x7F) << 24)
            | ((hs[offset + 1] & 0xFF) << 16)
            | ((hs[offset + 2] & 0xFF) << 8)
            | (hs[offset + 3] & 0xFF)
        )
        return f"{code % 1_000_000:06d}"
    except Exception:
        return "123456"


class AngelOneBrokerClient(BaseBrokerClient):
    """
    Live broker integration for Angel One SmartAPI (zero-cost API access).

    Auth flow:   API Key + Client ID + MPIN + TOTP → JWT + feed token
    Data flow:   WebSocket tick stream → aggregated spot + 3 futures → callback
    Tokens:      Resolved from Angel One's public scrip master JSON at runtime.
    """

    REST_BASE = "https://apiconnect.angelone.in"
    WS_URL = "wss://ws.angelone.in/smartstream"
    SCRIP_MASTER_URL = (
        "https://margincalculator.angelbroking.com/OpenAPI_File/files/"
        "OpenAPIScripMaster.json"
    )

    # Angel One exchange type codes
    EXCH_NSE = 1   # Cash equities
    EXCH_NFO = 3   # F&O (Futures & Options)

    # Subscription modes
    MODE_LTP = 1
    MODE_QUOTE = 2
    MODE_FULL = 3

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

        # token_str → {symbol, type, exchange}
        self._token_map: Dict[str, Dict[str, str]] = {}
        # symbol → {spot, current, next, far}
        self._price_buffer: Dict[str, Dict[str, float]] = {}

        self._ws = None
        self._listener_task: Optional[asyncio.Task] = None

        # Lazy-loaded scrip master cache
        self._scrip_master: Optional[List[dict]] = None

    # ── BaseBrokerClient interface ──────────────────────────────────────

    def register_tick_callback(self, callback: TickCallback) -> None:
        self.tick_callback = callback

    async def connect(self) -> None:
        logger.info("Authenticating with Angel One SmartAPI...")
        await self._authenticate()
        self.is_connected = True
        self._listener_task = asyncio.create_task(self._websocket_loop())
        logger.info("Angel One WebSocket connection established.")

    async def disconnect(self) -> None:
        self.is_connected = False
        if self._listener_task:
            self._listener_task.cancel()
            try:
                await self._listener_task
            except asyncio.CancelledError:
                pass
            self._listener_task = None
        logger.info("Angel One disconnected.")

    async def reconnect(self) -> None:
        """
        Full re-authentication cycle — used by the daily scheduler to refresh
        tokens that expire at midnight. Disconnects, re-logs in, reconnects,
        and re-subscribes to all previously subscribed symbols.
        """
        logger.info("Angel One daily token refresh: re-authenticating...")
        await self.disconnect()

        # Clear stale state
        self._token_map.clear()
        self._price_buffer.clear()
        self.jwt_token = None
        self.feed_token = None

        # Reconnect with fresh tokens (re-subscribes existing symbols)
        await self.connect()

        if self.subscribed_symbols:
            # connect() starts the WS loop; subscribe is async and needs the WS ready
            await asyncio.sleep(2.0)  # brief wait for WS handshake
            await self.subscribe(self.subscribed_symbols)

        logger.info("Angel One daily token refresh complete.")

    async def subscribe(self, symbols: List[str]) -> None:
        self.subscribed_symbols.extend(symbols)
        if not self.is_connected or not self._ws:
            return

        tokens: List[dict] = []
        for symbol in symbols:
            resolved = await self._resolve_angel_tokens(symbol)
            for token_str, meta in resolved.items():
                self._token_map[token_str] = meta
                tokens.append({
                    "exchangeType": meta["exchange_type"],
                    "tokens": [token_str],
                })

        if tokens:
            # Deduplicate by exchange type (Angel requires one entry per exchange)
            merged: Dict[int, List[str]] = {}
            for t in tokens:
                ex = t["exchangeType"]
                merged.setdefault(ex, []).extend(t["tokens"])
            merged_list = [
                {"exchangeType": ex, "tokens": list(set(toks))}
                for ex, toks in merged.items()
            ]

            payload = {
                "correlationID": f"fo_dash_{int(time.time())}",
                "action": 1,  # 1 = subscribe, 0 = unsubscribe
                "params": {
                    "mode": self.MODE_FULL,
                    "tokenList": merged_list,
                },
            }
            await self._ws.send(json.dumps(payload))
            logger.info(
                f"Angel One subscribed to {sum(len(m['tokens']) for m in merged_list)} "
                f"tokens across {len(merged_list)} exchanges"
            )

    async def unsubscribe(self, symbols: List[str]) -> None:
        if not self.is_connected or not self._ws:
            return
        # Build unsubscribe for all tokens belonging to these symbols
        tokens_to_remove: Dict[int, List[str]] = {}
        for tok, meta in list(self._token_map.items()):
            if meta["symbol"] in symbols:
                ex = meta["exchange_type"]
                tokens_to_remove.setdefault(ex, []).append(tok)
                del self._token_map[tok]

        if tokens_to_remove:
            merged_list = [
                {"exchangeType": ex, "tokens": list(set(toks))}
                for ex, toks in tokens_to_remove.items()
            ]
            payload = {
                "correlationID": f"fo_dash_unsub_{int(time.time())}",
                "action": 0,
                "params": {
                    "mode": self.MODE_FULL,
                    "tokenList": merged_list,
                },
            }
            await self._ws.send(json.dumps(payload))

    # ── Authentication ──────────────────────────────────────────────────

    async def _authenticate(self) -> None:
        """Login via Angel One REST API using MPIN + TOTP."""
        totp = _generate_totp(self.totp_secret)

        login_payload = json.dumps({
            "clientcode": self.client_id,
            "password": self.mpin,
            "totp": totp,
            "state": "fo_dashboard",
        })

        req = urllib.request.Request(
            f"{self.REST_BASE}/rest/auth/angelbroking/user/v1/loginByPassword",
            data=("jData=" + login_payload).encode("utf-8"),
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "X-UserType": "USER",
                "X-SourceID": "WEB",
                "X-ClientLocalIP": "127.0.0.1",
                "X-ClientPublicIP": "127.0.0.1",
                "X-MACAddress": "00:00:00:00:00:00",
                "Accept": "application/json",
                "X-PrivateKey": self.api_key,
            },
        )

        loop = asyncio.get_running_loop()
        try:
            resp = await loop.run_in_executor(None, urllib.request.urlopen, req)
            data = json.loads(resp.read().decode())
            if not data.get("status"):
                raise ConnectionError(
                    f"Angel One login failed: {data.get('message', data)}"
                )
            self.jwt_token = data["data"]["jwtToken"]
            self.feed_token = data["data"].get("feedToken", self.jwt_token)
            logger.info("Angel One authentication successful.")
        except urllib.error.HTTPError as e:
            body = e.read().decode() if hasattr(e, "read") else str(e)
            raise ConnectionError(f"Angel One auth HTTP error: {body}")

    # ── WebSocket ───────────────────────────────────────────────────────

    async def _websocket_loop(self) -> None:
        """Async loop managing the Angel One smart stream WebSocket."""
        import websockets

        while self.is_connected:
            try:
                async with websockets.connect(self.WS_URL, ping_interval=30) as ws:
                    self._ws = ws

                    # Send auth
                    auth = {
                        "correlationID": f"auth_{int(time.time())}",
                        "action": 1,
                        "params": {
                            "task": "cn",
                            "channel": "cn",
                            "token": self.feed_token,
                            "user": self.client_id,
                            "acctid": self.client_id,
                        },
                    }
                    await ws.send(json.dumps(auth))
                    logger.info("Angel One WebSocket authenticated.")

                    # Re-subscribe if reconnecting
                    if self.subscribed_symbols:
                        await self.subscribe(self.subscribed_symbols)

                    async for message in ws:
                        try:
                            data = json.loads(message)
                        except json.JSONDecodeError:
                            continue

                        # Handle different message types
                        msg_type = data.get("type", "")
                        if msg_type == "sf" or "last_traded_price" in data:
                            await self._handle_raw_tick(data)
                        elif msg_type == "cn":
                            logger.info("Angel One WebSocket connection confirmed.")
                        elif msg_type == "tk":
                            pass  # Touchline confirmation
                        elif msg_type == "ping":
                            await ws.send(json.dumps({"type": "pong"}))

            except (websockets.exceptions.ConnectionClosed, Exception) as e:
                logger.warning(f"Angel One WS disconnected ({e}). Reconnecting in 5s...")
                self._token_map.clear()
                self._price_buffer.clear()
                await asyncio.sleep(5.0)

    # ── Tick handling ───────────────────────────────────────────────────

    async def _handle_raw_tick(self, data: dict) -> None:
        """
        Parse Angel One tick and aggregate spot + 3 futures prices.
        Angel One sends prices in paise; we convert to rupees.
        """
        token = str(data.get("token", ""))
        ltp_raw = data.get("last_traded_price", 0)

        if not token or ltp_raw <= 0 or token not in self._token_map:
            return

        # Angel One sends prices in paise (÷100 for rupees)
        ltp = float(ltp_raw) / 100.0
        mapping = self._token_map[token]
        symbol = mapping["symbol"]
        contract_type = mapping["type"]

        if symbol not in self._price_buffer:
            self._price_buffer[symbol] = {
                "spot": 0.0, "current": 0.0, "next": 0.0, "far": 0.0,
            }

        self._price_buffer[symbol][contract_type] = ltp

        # Fire callback once all 4 prices are populated
        prices = self._price_buffer[symbol]
        if all(prices.values()) and self.tick_callback:
            try:
                await self.tick_callback(
                    symbol,
                    prices["spot"],
                    prices["current"],
                    prices["next"],
                    prices["far"],
                )
            except Exception as e:
                logger.error(f"Tick callback error for {symbol}: {e}")

    # ── Token resolution ────────────────────────────────────────────────

    async def _resolve_angel_tokens(self, symbol: str) -> Dict[str, dict]:
        """
        Map a symbol to its Angel One NSE spot + NFO futures tokens using
        the public scrip master JSON.
        Returns:  {token_str: {symbol, type, exchange_type}}
        """
        if self._scrip_master is None:
            await self._load_scrip_master()

        resolved: Dict[str, dict] = {}

        # 1. Find NSE spot token
        for item in self._scrip_master or []:
            if (
                item.get("symbol") == symbol
                and item.get("exch_seg") == "NSE"
                and item.get("instrumenttype") == ""
            ):
                resolved[item["token"]] = {
                    "symbol": symbol,
                    "type": "spot",
                    "exchange_type": self.EXCH_NSE,
                }
                break

        # 2. Find NFO futures tokens (current, next, far month)
        futures = [
            item
            for item in (self._scrip_master or [])
            if (
                item.get("symbol", "").startswith(symbol)
                and item.get("exch_seg") == "NFO"
                and item.get("instrumenttype") == "FUTSTK"
            )
        ]
        # Also check index futures
        if not futures:
            futures = [
                item
                for item in (self._scrip_master or [])
                if (
                    item.get("symbol", "").startswith(symbol)
                    and item.get("exch_seg") == "NFO"
                    and item.get("instrumenttype") == "FUTIDX"
                )
            ]

        # Sort by expiry and take the 3 nearest
        futures.sort(key=lambda x: x.get("expiry", "9999"))
        type_labels = ["current", "next", "far"]
        for i, fut in enumerate(futures[:3]):
            resolved[fut["token"]] = {
                "symbol": symbol,
                "type": type_labels[i],
                "exchange_type": self.EXCH_NFO,
            }

        return resolved

    async def _load_scrip_master(self) -> None:
        """Download Angel One's public scrip master JSON (cached in memory)."""
        loop = asyncio.get_running_loop()
        logger.info("Downloading Angel One scrip master...")

        def _download():
            req = urllib.request.Request(
                self.SCRIP_MASTER_URL,
                headers={"User-Agent": "Mozilla/5.0"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read().decode())

        try:
            self._scrip_master = await loop.run_in_executor(None, _download)
            logger.info(
                f"Angel One scrip master loaded: {len(self._scrip_master)} instruments."
            )
        except Exception as e:
            logger.error(f"Failed to download Angel One scrip master: {e}")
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
