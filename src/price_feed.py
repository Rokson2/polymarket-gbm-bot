import asyncio
import json
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Optional, Deque, Any

import websockets
import structlog
from websockets.exceptions import ConnectionClosed

from config.config_schema import Settings

logger = structlog.get_logger(__name__)


@dataclass
class PriceTick:
    """Represents a single price tick from Binance."""

    price: float
    timestamp: int
    volume: float


@dataclass
class PriceFeed:
    """Binance WebSocket consumer for BTC/USDT price data.

    Maintains a WebSocket connection to Binance and publishes tick-level
    BTC/USDT prices to internal buffers for consumption by other modules.
    """

    config: Settings
    _websocket: Optional[Any] = field(default=None, init=False)
    _reconnect_delay: float = field(default=1.0, init=False)
    _max_reconnect_delay: float = 30.0
    _price_history: Deque[PriceTick] = field(
        default_factory=lambda: deque(maxlen=10000)
    )
    _latest_price: Optional[PriceTick] = field(default=None, init=False)
    _running: bool = field(default=False, init=False)

    @property
    def latest_price(self) -> Optional[float]:
        """Returns the most recent tick price."""
        if self._latest_price is None:
            return None
        return self._latest_price.price

    @property
    def latest_tick(self) -> Optional[PriceTick]:
        """Returns the most recent tick with full data."""
        return self._latest_price

    def get_price_history(self, n_seconds: int) -> list:
        """Returns price history for the last n seconds.

        Args:
            n_seconds: Number of seconds of history to return.

        Returns:
            List of (timestamp, price) tuples, oldest first.
        """
        cutoff = (time.time() - n_seconds) * 1000
        result = [
            (tick.timestamp, tick.price)
            for tick in self._price_history
            if tick.timestamp >= cutoff
        ]
        return result

    async def connect(self) -> None:
        """Establishes WebSocket connection to Binance."""
        uri = f"wss://stream.binance.com:9443/ws/{self.config.binance_symbol.lower()}@trade"
        logger.info("Connecting to Binance WebSocket", uri=uri)
        try:
            self._websocket = await websockets.connect(uri, ping_interval=30)
            self._reconnect_delay = 1.0
            logger.info("Connected to Binance WebSocket")
        except Exception as e:
            logger.error("Failed to connect to Binance WebSocket", error=str(e))
            raise

    async def _reconnect(self) -> None:
        """Implements exponential backoff reconnection."""
        logger.warning(
            "WebSocket disconnected, reconnecting in delay seconds",
            delay=self._reconnect_delay,
        )
        await asyncio.sleep(self._reconnect_delay)
        self._reconnect_delay = min(
            self._reconnect_delay * 2, self._max_reconnect_delay
        )
        try:
            await self.connect()
        except Exception as e:
            logger.error("Reconnection failed", error=str(e))
            await self._reconnect()

    async def _heartbeat(self) -> None:
        """Sends periodic pings to keep connection alive."""
        while self._running:
            await asyncio.sleep(30)
            if self._websocket is not None and self._websocket.open:
                try:
                    await self._websocket.ping()
                except Exception as e:
                    logger.warning("Ping failed", error=str(e))

    async def _process_message(self, data: str) -> None:
        """Parses a Binance trade message and updates price buffers.

        Args:
            data: Raw JSON message from Binance WebSocket.
        """
        try:
            msg = json.loads(data)
        except json.JSONDecodeError:
            logger.warning("Malformed JSON message received", raw=data)
            return

        if msg.get("e") != "trade":
            return

        try:
            tick = PriceTick(
                price=float(msg["p"]), timestamp=int(msg["T"]), volume=float(msg["q"])
            )
        except (KeyError, ValueError) as e:
            logger.warning("Failed to parse trade message", error=str(e), msg=msg)
            return

        self._latest_price = tick
        self._price_history.append(tick)

    async def start(self) -> None:
        """Starts the price feed consumer."""
        self._running = True
        await self.connect()

        heartbeat_task = asyncio.create_task(self._heartbeat())

        try:
            while self._running:
                if self._websocket is None:
                    await self._reconnect()
                    continue

                try:
                    async for message in self._websocket:
                        await self._process_message(message)
                except ConnectionClosed:
                    logger.warning("WebSocket connection closed")
                    await self._reconnect()
                except Exception as e:
                    logger.error("Error processing message", error=str(e))
                    await self._reconnect()
        finally:
            self._running = False
            heartbeat_task.cancel()
            if self._websocket is not None:
                await self._websocket.close()

    async def stop(self) -> None:
        """Stops the price feed consumer."""
        logger.info("Stopping price feed")
        self._running = False
        if self._websocket is not None:
            await self._websocket.close()
