import asyncio
import logging
import signal
import sys
from typing import Optional

import structlog

from config.config_schema import Settings, load_settings
from src.price_feed import PriceFeed
from src.gbm_engine import GBMEngine
from src.market_manager import MarketManager
from src.trade_executor import TradeExecutor
from src.risk_manager import RiskManager
from src.db import Database
from src.notifier import Notifier

logger = structlog.get_logger(__name__)


class TradingBot:
    """Main trading bot orchestrator.

    Coordinates all modules to run the GBM trading strategy:
    - Connects to Binance WebSocket for price data
    - Calculates GBM probabilities
    - Evaluates edge against Polymarket markets
    - Places trades with risk management
    """

    def __init__(self, config: Settings):
        self.config = config
        self._running = False

        self.db = Database()
        self.price_feed = PriceFeed(config=config)
        self.gbm_engine = GBMEngine(config=config)
        self.market_manager = MarketManager(config=config)
        self.trade_executor = TradeExecutor(config=config)
        self.risk_manager = RiskManager(config=config, db=self.db)
        self.notifier = Notifier(config=config)

        self._price_feed_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """Starts the trading bot."""
        logger.info(
            "Starting Polymarket GBM Trading Bot",
            paper_mode=self.config.paper_mode,
            entry_seconds_before_close=self.config.entry_seconds_before_close,
        )

        self._running = True
        self.risk_manager.sync_state_from_db()

        self._price_feed_task = asyncio.create_task(self.price_feed.start())

        try:
            await self._main_loop()
        except Exception as e:
            logger.error("Fatal error in main loop", error=str(e))
            raise
        finally:
            await self.shutdown()

    async def _main_loop(self) -> None:
        """Main trading loop.

        Runs every 5 minutes:
        1. Wait until 2 minutes before window close
        2. Fetch market data
        3. Calculate GBM probability
        4. Evaluate and place trade
        5. Wait for next window
        """
        logger.info("Entering main trading loop")

        while self._running:
            try:
                await self._run_trading_cycle()
            except Exception as e:
                logger.error("Error in trading cycle", error=str(e))

            await asyncio.sleep(1)

    async def _run_trading_cycle(self) -> None:
        """Executes a single trading cycle."""
        market = self.market_manager.get_current_window()
        time_remaining = self.market_manager.time_remaining_in_window()

        entry_time = float(self.config.entry_seconds_before_close)

        if time_remaining > entry_time:
            sleep_time = time_remaining - entry_time
            logger.info(
                "Waiting for entry window",
                seconds_until_entry=sleep_time,
                window_end=market.end_ts,
            )
            await asyncio.sleep(max(0, sleep_time))

        if not self._running:
            return

        window = self.market_manager.get_current_window()
        if window.slug != market.slug:
            logger.info("Window changed, recalculating", new_slug=window.slug)
            market = window

        try:
            up_token_id, down_token_id = await self.market_manager.get_token_ids(
                market.slug
            )
        except ValueError as e:
            logger.warning("Failed to get token IDs, skipping cycle", error=str(e))
            return

        volume = await self.market_manager.get_market_volume(market.slug)
        if volume < self.config.min_market_volume_usdc:
            logger.info(
                "Market volume too low, skipping",
                volume=volume,
                min_volume=self.config.min_market_volume_usdc,
            )
            return

        price_history = self.price_feed.get_price_history(
            self.config.volatility_window_seconds
        )

        if len(price_history) < 10:
            logger.warning("Insufficient price history, skipping cycle")
            return

        prices = [p for _, p in price_history]
        timestamps = [t for t, _ in price_history]

        import numpy as np

        prices_arr = np.array(prices, dtype=float)
        timestamps_arr = np.array(timestamps, dtype=np.int64)

        mu = self.gbm_engine.estimate_drift(prices_arr, timestamps_arr)
        sigma = self.gbm_engine.estimate_volatility(prices_arr, timestamps_arr)

        s0 = prices_arr[0]
        st = prices_arr[-1]
        dt_remaining = self.market_manager.time_remaining_in_window()

        p_model = self.gbm_engine.calculate_probability(s0, st, mu, sigma, dt_remaining)

        p_market = 0.5
        result = await self.trade_executor.evaluate_and_trade(
            p_model=p_model,
            p_market=p_market,
            up_token_id=up_token_id,
            down_token_id=down_token_id,
            bankroll=self.risk_manager.get_current_bankroll(),
            market_manager=self.market_manager,
            risk_manager=self.risk_manager,
            db=self.db,
            notifier=self.notifier,
        )

        if result is not None:
            logger.info(
                "Trade cycle complete",
                p_model=p_model,
                p_market=p_market,
                result=result.side,
            )
            self.risk_manager.record_trade(0.0)

        ms_until_next_window = (market.end_ts * 1000) - (
            int(asyncio.get_event_loop().time() * 1000)
        )
        if ms_until_next_window > 0:
            logger.info(
                "Waiting for window to close", ms_until_next_window=ms_until_next_window
            )
            await asyncio.sleep(ms_until_next_window / 1000)

    async def shutdown(self) -> None:
        """Gracefully shuts down the bot."""
        logger.info("Shutting down trading bot")
        self._running = False

        if self._price_feed_task is not None:
            self._price_feed_task.cancel()
            try:
                await self._price_feed_task
            except asyncio.CancelledError:
                pass

        await self.price_feed.stop()
        await self.market_manager.close()
        self.db.close()

        logger.info("Trading bot stopped")

    def stop(self) -> None:
        """Signals the bot to stop."""
        logger.info("Stop signal received")
        self._running = False


def setup_signal_handlers(bot: TradingBot) -> None:
    """Sets up signal handlers for graceful shutdown."""

    def signal_handler(signum, frame):
        logger.info("Received signal, initiating shutdown", signal=signum)
        bot.stop()

    signal.signal(signal.SIGTERM, signal_handler)
    signal.signal(signal.SIGINT, signal_handler)


async def main() -> None:
    """Main entry point."""
    structlog.configure(
        processing=True,
    )

    logging.basicConfig(
        format="%(message)s",
        level=logging.INFO,
    )

    config = load_settings()

    bot = TradingBot(config=config)
    setup_signal_handlers(bot)

    try:
        await bot.start()
    except KeyboardInterrupt:
        logger.info("Keyboard interrupt received")
    finally:
        await bot.shutdown()


if __name__ == "__main__":
    asyncio.run(main())
