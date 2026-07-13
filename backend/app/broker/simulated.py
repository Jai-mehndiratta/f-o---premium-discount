import asyncio
import random
import math
from typing import List, Optional, Dict
from app.broker.base import BaseBrokerClient, TickCallback
from app.utils.logger import setup_logger

logger = setup_logger("simulated_broker")

# Realistic seed prices (INR) for Indian F&O underlyings — July 2026 approximations
SEED_PRICES: Dict[str, float] = {
    "RELIANCE": 2920.0,
    "TCS": 4150.0,
    "INFY": 1850.0,
    "HDFCBANK": 1920.0,
    "ICICIBANK": 1380.0,
    "SBIN": 785.0,
    "BHARTIENT": 1780.0,
    "ITC": 435.0,
    "LT": 3520.0,
    "HINDUNILVR": 2380.0,
    "AXISBANK": 1220.0,
    "KOTAKBANK": 1860.0,
    "BAJFINANCE": 8950.0,
    "ASIANPAINT": 2280.0,
    "HCLTECH": 1920.0,
    "MARUTI": 12800.0,
    "SUNPHARMA": 1850.0,
    "TATAMOTORS": 720.0,
    "NTPC": 345.0,
    "COALINDIA": 395.0,
    "ONGC": 245.0,
    "POWERGRID": 310.0,
    "TITAN": 3450.0,
    "ADANIENT": 2950.0,
    "JSWSTEEL": 960.0,
    "TATASTEEL": 148.0,
    "ULTRACEMCO": 11200.0,
    "NESTLEIND": 2280.0,
    "GRASIM": 2650.0,
    "TECHM": 1680.0,
    "INDUSINDBK": 1020.0,
    "BAJAJFINSV": 1950.0,
    "CIPLA": 1580.0,
    "DIVISLAB": 5850.0,
    "WIPRO": 465.0,
    "APOLLOHOSP": 6950.0,
    "M&M": 2880.0,
    "BPCL": 305.0,
    "ADANIPORTS": 1380.0,
    "HEROMOTOCO": 5450.0,
    "JSPL": 920.0,
    "SAIL": 112.0,
    "VEDL": 440.0,
    "GAIL": 195.0,
    "TATACOMM": 1680.0,
    "PIDILITIND": 2750.0,
    "EICHERMOT": 5200.0,
    "DRREDDY": 6450.0,
    "CONCOR": 780.0,
    "ESCORTS": 3350.0,
}


class SimulatedBrokerClient(BaseBrokerClient):
    """
    Simulated broker client generating realistic random-walk market data.

    Features:
    - Gaussian random walk on spot prices (configurable volatility)
    - Cost-of-carry based futures premium structure with noise
    - Occasional discount flips to simulate bearish sentiment
    - Staggered per-symbol tick emission for realistic feed behaviour
    - Simulated feed dropout (~2% per cycle per symbol)
    """

    # ── Tunable knobs ────────────────────────────────────────────────
    TICK_INTERVAL_S: float = 0.20        # Base delay between per-symbol ticks
    CYCLE_PAUSE_S: float = 0.50          # Pause between full sweep cycles
    SPOT_VOLATILITY: float = 0.0004      # Std-dev of per-tick % move (~0.04%)
    DROPOUT_PROBABILITY: float = 0.02    # Chance a tick is skipped
    DISCOUNT_FLIP_PROB: float = 0.05     # Chance a future trades at discount

    # Cost-of-carry premium bands (% of spot)
    PREMIUM_BANDS = {
        "current": (0.001, 0.006),   # 0.1% – 0.6%
        "next":    (0.003, 0.012),   # 0.3% – 1.2%
        "far":     (0.005, 0.020),   # 0.5% – 2.0%
    }

    def __init__(self) -> None:
        self.tick_callback: Optional[TickCallback] = None
        self.subscribed_symbols: List[str] = []
        self.is_connected: bool = False

        # Live spot prices keyed by symbol
        self._spot_prices: Dict[str, float] = {}

        # Per-symbol premium factors (sampled once per symbol for stability)
        self._premium_factors: Dict[str, Dict[str, float]] = {}

        self._tick_task: Optional[asyncio.Task] = None

    # ── BaseBrokerClient interface ───────────────────────────────────

    def register_tick_callback(self, callback: TickCallback) -> None:
        self.tick_callback = callback

    async def connect(self) -> None:
        logger.info("SimulatedBrokerClient connecting (mock)...")
        self.is_connected = True
        logger.info("SimulatedBrokerClient connected successfully.")

    async def disconnect(self) -> None:
        logger.info("SimulatedBrokerClient disconnecting...")
        self.is_connected = False
        if self._tick_task and not self._tick_task.done():
            self._tick_task.cancel()
            try:
                await self._tick_task
            except asyncio.CancelledError:
                pass
            self._tick_task = None
        logger.info("SimulatedBrokerClient disconnected.")

    async def subscribe(self, symbols: List[str]) -> None:
        new_symbols = [s for s in symbols if s not in self.subscribed_symbols]
        self.subscribed_symbols.extend(new_symbols)

        # Seed spot prices and premium factors for newly subscribed symbols
        for symbol in new_symbols:
            base = SEED_PRICES.get(symbol, 1000.0 + random.uniform(-200, 800))
            self._spot_prices[symbol] = base
            self._premium_factors[symbol] = {
                leg: random.uniform(*band)
                for leg, band in self.PREMIUM_BANDS.items()
            }

        logger.info(
            f"SimulatedBrokerClient subscribed to {len(new_symbols)} new symbols "
            f"(total: {len(self.subscribed_symbols)})."
        )

        # Start the tick loop if not already running
        if self._tick_task is None or self._tick_task.done():
            self._tick_task = asyncio.create_task(self._tick_loop())
            logger.info("Simulated tick generation loop started.")

    async def unsubscribe(self, symbols: List[str]) -> None:
        for s in symbols:
            if s in self.subscribed_symbols:
                self.subscribed_symbols.remove(s)
                self._spot_prices.pop(s, None)
                self._premium_factors.pop(s, None)
        logger.info(f"SimulatedBrokerClient unsubscribed from {symbols}")

    # ── Tick generation engine ───────────────────────────────────────

    async def _tick_loop(self) -> None:
        """
        Continuously walks spot prices and emits ticks for every
        subscribed symbol, staggered with realistic micro-delays.
        """
        logger.info(
            f"Tick loop active for {len(self.subscribed_symbols)} symbols. "
            f"Cycle pause={self.CYCLE_PAUSE_S}s, per-tick delay={self.TICK_INTERVAL_S}s"
        )

        while self.is_connected and self.subscribed_symbols:
            try:
                # Shuffle order each cycle to avoid deterministic patterns
                symbols = list(self.subscribed_symbols)
                random.shuffle(symbols)

                for symbol in symbols:
                    if not self.is_connected:
                        return

                    # Simulated feed dropout
                    if random.random() < self.DROPOUT_PROBABILITY:
                        continue

                    # ── Random-walk the spot price ────────────────
                    current_spot = self._spot_prices.get(symbol)
                    if current_spot is None:
                        continue

                    # Gaussian percentage move
                    pct_move = random.gauss(0, self.SPOT_VOLATILITY)
                    new_spot = current_spot * (1 + pct_move)
                    # Clamp to prevent negative or absurd values
                    seed = SEED_PRICES.get(symbol, 1000.0)
                    new_spot = max(seed * 0.70, min(seed * 1.40, new_spot))
                    self._spot_prices[symbol] = new_spot

                    # ── Derive futures prices ─────────────────────
                    factors = self._premium_factors.get(symbol, {})
                    current_future = self._derive_future(new_spot, factors.get("current", 0.003))
                    next_future = self._derive_future(new_spot, factors.get("next", 0.007))
                    far_future = self._derive_future(new_spot, factors.get("far", 0.012))

                    # ── Fire the unified callback ─────────────────
                    if self.tick_callback:
                        try:
                            await self.tick_callback(
                                symbol,
                                round(new_spot, 2),
                                round(current_future, 2),
                                round(next_future, 2),
                                round(far_future, 2),
                            )
                        except Exception as e:
                            logger.error(f"Tick callback error for {symbol}: {e}")

                    # Stagger ticks across symbols
                    await asyncio.sleep(self.TICK_INTERVAL_S / max(len(symbols), 1) * 3)

                # Pause between full sweep cycles
                await asyncio.sleep(self.CYCLE_PAUSE_S)

            except asyncio.CancelledError:
                logger.info("Tick loop cancelled.")
                return
            except Exception as e:
                logger.error(f"Unexpected error in tick loop: {e}", exc_info=True)
                await asyncio.sleep(1.0)

        logger.info("Tick loop exited (disconnected or no subscriptions).")

    def _derive_future(self, spot: float, base_premium_pct: float) -> float:
        """
        Derives a futures price from spot using a cost-of-carry premium
        with Gaussian noise and occasional discount flips.
        """
        # Add noise to the premium factor
        noise = random.gauss(0, base_premium_pct * 0.3)
        premium_pct = base_premium_pct + noise

        # Occasional discount flip (bearish sentiment simulation)
        if random.random() < self.DISCOUNT_FLIP_PROB:
            premium_pct = -abs(premium_pct) * random.uniform(0.3, 1.0)

        return spot * (1 + premium_pct)
