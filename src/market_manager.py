import time
from dataclasses import dataclass
from typing import Optional, Tuple

import httpx
import structlog

from config.config_schema import Settings

logger = structlog.get_logger(__name__)

WINDOW_DURATION_SECONDS = 300
POLYMARKET_GAMMA_API = "https://gamma-api.polymarket.com"


@dataclass
class MarketWindow:
    """Represents a single 5-minute trading window."""

    start_ts: int
    end_ts: int
    slug: str


class MarketManager:
    """Handles all Polymarket API interactions.

    Manages window timing, token ID lookups, order book fetching,
    and market data retrieval from Polymarket's Gamma and CLOB APIs.
    """

    def __init__(self, config: Settings):
        self.config = config
        self._http_client: Optional[httpx.AsyncClient] = None

    async def _get_http_client(self) -> httpx.AsyncClient:
        """Lazy initialization of HTTP client."""
        if self._http_client is None or self._http_client.is_closed:
            self._http_client = httpx.AsyncClient(timeout=10.0)
        return self._http_client

    async def close(self) -> None:
        """Closes the HTTP client."""
        if self._http_client is not None and not self._http_client.is_closed:
            await self._http_client.aclose()

    def get_current_window(self) -> MarketWindow:
        """Calculates the current 5-minute window.

        Returns:
            MarketWindow with start_ts, end_ts, and slug.
        """
        now = int(time.time())
        window_start = now - (now % WINDOW_DURATION_SECONDS)
        window_end = window_start + WINDOW_DURATION_SECONDS
        slug = f"btc-updown-5m-{window_start}"

        return MarketWindow(
            start_ts=window_start,
            end_ts=window_end,
            slug=slug,
        )

    def get_window_for_timestamp(self, ts: int) -> MarketWindow:
        """Calculates the 5-minute window for a specific timestamp.

        Args:
            ts: Unix timestamp in seconds.

        Returns:
            MarketWindow with start_ts, end_ts, and slug.
        """
        window_start = ts - (ts % WINDOW_DURATION_SECONDS)
        window_end = window_start + WINDOW_DURATION_SECONDS
        slug = f"btc-updown-5m-{window_start}"

        return MarketWindow(
            start_ts=window_start,
            end_ts=window_end,
            slug=slug,
        )

    def time_remaining_in_window(self) -> float:
        """Returns seconds remaining in the current window.

        Returns:
            Seconds until window closes (0 if in next window boundary).
        """
        now = int(time.time())
        window = self.get_current_window()
        remaining = window.end_ts - now
        return max(0.0, float(remaining))

    async def get_token_ids(self, slug: str) -> Tuple[str, str]:
        """Fetches token IDs for a market slug from Gamma API.

        Args:
            slug: Market slug (e.g., btc-updown-5m-1234567890).

        Returns:
            Tuple of (up_token_id, down_token_id).

        Raises:
            ValueError: If market not found or response invalid.
        """
        client = await self._get_http_client()
        url = f"{POLYMARKET_GAMMA_API}/markets"
        params = {"slug": slug}

        logger.info("Fetching token IDs from Gamma API", slug=slug)

        try:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPError as e:
            logger.error("Gamma API request failed", slug=slug, error=str(e))
            raise ValueError(f"Failed to fetch market {slug}: {e}")

        if not data or len(data) == 0:
            raise ValueError(f"Market not found: {slug}")

        market = data[0]

        try:
            up_token_id = market["conditions"][0]["tokens"][0]
            down_token_id = market["conditions"][0]["tokens"][1]
        except (KeyError, IndexError) as e:
            logger.error(
                "Failed to parse token IDs from response", market=market, error=str(e)
            )
            raise ValueError(f"Invalid market response for {slug}: {e}")

        logger.info(
            "Successfully fetched token IDs",
            slug=slug,
            up_token=up_token_id,
            down_token=down_token_id,
        )

        return up_token_id, down_token_id

    async def get_implied_probability(self, token_id: str) -> float:
        """Fetches the implied probability from the CLOB order book.

        Calculates midpoint from best bid/ask of the Up token.

        Args:
            token_id: The Up token ID.

        Returns:
            Implied probability as a float between 0 and 1.

        Note:
            This is a placeholder. Full implementation requires
            py-clob-client for authenticated CLOB API access.
        """
        logger.warning(
            "get_implied_probability called - using placeholder", token_id=token_id
        )
        return 0.5

    async def get_market_volume(self, slug: str) -> float:
        """Fetches trading volume for a market from Gamma API.

        Args:
            slug: Market slug.

        Returns:
            Total volume in USDC.
        """
        client = await self._get_http_client()
        url = f"{POLYMARKET_GAMMA_API}/markets"
        params = {"slug": slug}

        logger.info("Fetching market volume from Gamma API", slug=slug)

        try:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPError as e:
            logger.error("Gamma API request failed", slug=slug, error=str(e))
            return 0.0

        if not data or len(data) == 0:
            return 0.0

        market = data[0]

        try:
            volume = float(market.get("volume", "0"))
        except (ValueError, TypeError):
            volume = 0.0

        logger.info("Successfully fetched market volume", slug=slug, volume=volume)

        return volume
