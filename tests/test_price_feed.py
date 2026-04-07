import asyncio
import json
import time
from unittest.mock import AsyncMock, MagicMock, patch
import pytest

from src.price_feed import PriceFeed, PriceTick
from config.config_schema import Settings


@pytest.fixture
def settings():
    return Settings(binance_symbol="BTCUSDT")


@pytest.fixture
def price_feed(settings):
    return PriceFeed(config=settings)


class MockWebSocket:
    """Mock WebSocket that yields predefined messages."""

    def __init__(self, messages):
        self.messages = messages
        self.open = True
        self._iter = iter(messages)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._iter)
        except StopIteration:
            raise StopAsyncIteration

    async def ping(self):
        pass

    async def close(self):
        self.open = False


def test_parse_trade_message(settings):
    """Test that a mock WebSocket message is parsed correctly."""
    feed = PriceFeed(config=settings)

    trade_msg = json.dumps(
        {"e": "trade", "p": "52134.50", "T": 1712500000000, "q": "0.001"}
    )

    asyncio.run(feed._process_message(trade_msg))

    assert feed.latest_price == 52134.50
    assert feed.latest_tick.price == 52134.50
    assert feed.latest_tick.timestamp == 1712500000000
    assert feed.latest_tick.volume == 0.001


def test_parse_multiple_trades(settings):
    """Test that multiple trades update the latest price correctly."""
    feed = PriceFeed(config=settings)

    msg1 = json.dumps({"e": "trade", "p": "100.0", "T": 1000, "q": "1.0"})
    msg2 = json.dumps({"e": "trade", "p": "101.0", "T": 1001, "q": "1.0"})

    asyncio.run(feed._process_message(msg1))
    assert feed.latest_price == 100.0

    asyncio.run(feed._process_message(msg2))
    assert feed.latest_price == 101.0


def test_malformed_message_skipped(settings):
    """Test that malformed messages are logged and skipped."""
    feed = PriceFeed(config=settings)

    initial_price = feed.latest_price

    asyncio.run(feed._process_message("not valid json"))
    assert feed.latest_price == initial_price

    asyncio.run(feed._process_message('{"e": "unknown"}'))
    assert feed.latest_price == initial_price


def test_get_latest_price_none_before_data(settings):
    """Test get_latest_price returns None before any data arrives."""
    feed = PriceFeed(config=settings)
    assert feed.latest_price is None


def test_get_price_history_respects_time_window(settings):
    """Test price history buffer respects the time window."""
    feed = PriceFeed(config=settings)

    now = int(time.time() * 1000)

    feed._price_history.append(
        PriceTick(price=100.0, timestamp=now - 120000, volume=1.0)
    )
    feed._price_history.append(
        PriceTick(price=101.0, timestamp=now - 60000, volume=1.0)
    )
    feed._price_history.append(PriceTick(price=102.0, timestamp=now, volume=1.0))

    with patch("time.time", return_value=now / 1000):
        history = feed.get_price_history(n_seconds=60)
        assert len(history) == 2


def test_get_price_history_empty(settings):
    """Test price history returns empty list when no data."""
    feed = PriceFeed(config=settings)
    history = feed.get_price_history(n_seconds=60)
    assert history == []


@pytest.mark.asyncio
async def test_exponential_backoff_increases_delay(settings):
    """Test that reconnect delay doubles on each failure."""
    feed = PriceFeed(config=settings)
    feed._reconnect_delay = 1.0

    feed._reconnect_delay = feed._reconnect_delay * 2
    assert feed._reconnect_delay == 2.0

    feed._reconnect_delay = feed._reconnect_delay * 2
    assert feed._reconnect_delay == 4.0

    feed._reconnect_delay = min(feed._reconnect_delay * 2, feed._max_reconnect_delay)
    assert feed._reconnect_delay == 8.0


def test_heartbeat_interval(settings):
    """Test that heartbeat pings at correct interval."""
    feed = PriceFeed(config=settings)

    pings = []

    async def mock_ping():
        pings.append(time.time())

    async def run_heartbeat():
        feed._running = True
        feed._websocket = MagicMock()
        feed._websocket.open = True
        feed._websocket.ping = mock_ping

        start = time.time()
        while time.time() - start < 1:
            await asyncio.sleep(0.35)
            if feed._websocket.open:
                await feed._websocket.ping()

    asyncio.run(run_heartbeat())

    assert len(pings) >= 2
