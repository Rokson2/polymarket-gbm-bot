import time
import pytest
from unittest.mock import AsyncMock, patch, MagicMock

from src.market_manager import MarketManager, MarketWindow, WINDOW_DURATION_SECONDS
from config.config_schema import Settings


@pytest.fixture
def settings():
    return Settings()


@pytest.fixture
def market_manager(settings):
    return MarketManager(config=settings)


class TestGetCurrentWindow:
    def test_window_start_is_rounded_to_5_minutes(self, market_manager):
        """Window start should be divisible by 300 seconds."""
        window = market_manager.get_current_window()
        assert window.start_ts % WINDOW_DURATION_SECONDS == 0

    def test_window_end_is_start_plus_300(self, market_manager):
        """Window end should be exactly 300 seconds after start."""
        window = market_manager.get_current_window()
        assert window.end_ts == window.start_ts + WINDOW_DURATION_SECONDS

    def test_slug_follows_pattern(self, market_manager):
        """Slug should follow btc-updown-5m-{ts} pattern."""
        window = market_manager.get_current_window()
        assert window.slug.startswith("btc-updown-5m-")
        slug_ts = int(window.slug.split("-")[-1])
        assert slug_ts == window.start_ts

    def test_window_duration_is_300_seconds(self, market_manager):
        """Window duration should be exactly 300 seconds (5 minutes)."""
        window = market_manager.get_current_window()
        assert window.end_ts - window.start_ts == 300


class TestGetWindowForTimestamp:
    def test_timestamp_rounded_down_to_window(self):
        """Timestamp should be rounded down to nearest 5-minute boundary."""
        manager = MarketManager(config=Settings())

        ts = 1000 + 150
        window = manager.get_window_for_timestamp(ts)

        assert window.start_ts == 900
        assert window.end_ts == 1200

    def test_exact_boundary_returns_same_window(self):
        """Timestamp exactly on boundary should return that window."""
        manager = MarketManager(config=Settings())

        ts = 900
        window = manager.get_window_for_timestamp(ts)

        assert window.start_ts == 900

    def test_slug_matches_window_start(self):
        """Slug should always match the window start timestamp."""
        manager = MarketManager(config=Settings())

        ts = 1234567890
        window = manager.get_window_for_timestamp(ts)

        assert str(window.start_ts) in window.slug


class TestTimeRemainingInWindow:
    def test_returns_positive_for_current_window(self, market_manager):
        """Should return positive seconds when in middle of window."""
        remaining = market_manager.time_remaining_in_window()
        assert remaining > 0
        assert remaining <= WINDOW_DURATION_SECONDS

    def test_at_window_boundary_returns_full_duration(self, market_manager):
        """At exact boundary, should return full window duration."""
        with patch("src.market_manager.time.time", return_value=900.0):
            remaining = market_manager.time_remaining_in_window()
            assert remaining == 300.0


class TestGetTokenIds:
    @pytest.mark.asyncio
    async def test_fetches_token_ids_from_gamma_api(self):
        """Should fetch and parse token IDs from Gamma API."""
        manager = MarketManager(config=Settings())

        mock_response_data = [
            {"conditions": [{"tokens": ["up_token_123", "down_token_456"]}]}
        ]

        mock_client = AsyncMock()
        mock_response = MagicMock()
        mock_response.json.return_value = mock_response_data
        mock_response.raise_for_status = MagicMock()
        mock_client.get.return_value = mock_response
        mock_client.is_closed = False

        manager._http_client = mock_client

        up_token, down_token = await manager.get_token_ids("btc-updown-5m-123")

        assert up_token == "up_token_123"
        assert down_token == "down_token_456"

    @pytest.mark.asyncio
    async def test_raises_error_for_missing_market(self):
        """Should raise ValueError for non-existent market."""
        manager = MarketManager(config=Settings())

        mock_client = AsyncMock()
        mock_response = MagicMock()
        mock_response.json.return_value = []
        mock_response.raise_for_status = MagicMock()
        mock_client.get.return_value = mock_response
        mock_client.is_closed = False

        manager._http_client = mock_client

        with pytest.raises(ValueError, match="Market not found"):
            await manager.get_token_ids("non-existent-market")

    @pytest.mark.asyncio
    async def test_handles_api_error(self):
        """Should raise ValueError on API failure."""
        import httpx

        manager = MarketManager(config=Settings())

        mock_client = AsyncMock()
        mock_client.get.side_effect = httpx.HTTPError("API Error")
        mock_client.is_closed = False

        manager._http_client = mock_client

        with pytest.raises(ValueError, match="Failed to fetch market"):
            await manager.get_token_ids("btc-updown-5m-123")


class TestGetMarketVolume:
    @pytest.mark.asyncio
    async def test_fetches_volume_from_gamma_api(self):
        """Should fetch and parse volume from Gamma API."""
        manager = MarketManager(config=Settings())

        mock_response_data = [{"volume": "15000.50"}]

        mock_client = AsyncMock()
        mock_response = MagicMock()
        mock_response.json.return_value = mock_response_data
        mock_response.raise_for_status = MagicMock()
        mock_client.get.return_value = mock_response
        mock_client.is_closed = False

        manager._http_client = mock_client

        volume = await manager.get_market_volume("btc-updown-5m-123")

        assert volume == 15000.50

    @pytest.mark.asyncio
    async def test_returns_zero_for_missing_market(self):
        """Should return 0 for non-existent market."""
        manager = MarketManager(config=Settings())

        mock_client = AsyncMock()
        mock_response = MagicMock()
        mock_response.json.return_value = []
        mock_response.raise_for_status = MagicMock()
        mock_client.get.return_value = mock_response
        mock_client.is_closed = False

        manager._http_client = mock_client

        volume = await manager.get_market_volume("non-existent-market")

        assert volume == 0.0


class TestMarketWindow:
    def test_market_window_dataclass(self):
        """Test MarketWindow dataclass creation."""
        window = MarketWindow(start_ts=1000, end_ts=1300, slug="btc-updown-5m-1000")

        assert window.start_ts == 1000
        assert window.end_ts == 1300
        assert window.slug == "btc-updown-5m-1000"
