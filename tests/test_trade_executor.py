import pytest
from unittest.mock import MagicMock, AsyncMock

from src.trade_executor import TradeExecutor, TradeResult, KellyResult
from config.config_schema import Settings


@pytest.fixture
def settings():
    return Settings(
        edge_threshold=0.05,
        kelly_fraction=0.25,
        max_trade_size_usdc=50.0,
        paper_mode=True,
    )


@pytest.fixture
def executor(settings):
    return TradeExecutor(config=settings)


class TestCalculateKellySize:
    def test_kelly_at_p50_token_price(self, executor):
        """At 50% implied probability (token=$0.50), Kelly is maximized."""
        kelly = executor.calculate_kelly_size(
            p_model=0.55, token_price=0.50, bankroll=100.0
        )

        assert kelly.fraction > 0
        assert kelly.bet_size > 0
        assert kelly.b_odds == 1.0

    def test_kelly_at_high_probability(self, executor):
        """At high probability (token=$0.90), Kelly is very small."""
        kelly = executor.calculate_kelly_size(
            p_model=0.92, token_price=0.90, bankroll=100.0
        )

        assert kelly.fraction < 0.1

    def test_kelly_zero_on_no_edge(self, executor):
        """Kelly returns zero fraction when p_model <= token_price."""
        kelly = executor.calculate_kelly_size(
            p_model=0.48, token_price=0.50, bankroll=100.0
        )

        assert kelly.fraction == 0.0
        assert kelly.bet_size == 0.0

    def test_kelly_capped_by_max_trade_size(self, executor):
        """Kelly bet size should not exceed max_trade_size_usdc."""
        kelly = executor.calculate_kelly_size(
            p_model=0.60, token_price=0.50, bankroll=1000.0
        )

        assert kelly.bet_size <= executor._max_trade_size

    def test_kelly_invalid_token_price(self, executor):
        """Kelly returns zero for invalid token prices."""
        kelly_zero = executor.calculate_kelly_size(
            p_model=0.55, token_price=0.0, bankroll=100.0
        )
        kelly_one = executor.calculate_kelly_size(
            p_model=0.55, token_price=1.0, bankroll=100.0
        )

        assert kelly_zero.fraction == 0.0
        assert kelly_one.fraction == 0.0


class TestEvaluateEdge:
    def test_edge_exceeds_threshold(self, executor):
        """Edge exceeding threshold should trigger trade."""
        has_edge, edge, side = executor.evaluate_edge(p_model=0.60, p_market=0.50)

        assert has_edge is True
        assert abs(edge - 0.10) < 1e-9
        assert side == "up"

    def test_edge_below_threshold(self, executor):
        """Edge below threshold should not trigger trade."""
        has_edge, edge, side = executor.evaluate_edge(p_model=0.52, p_market=0.50)

        assert has_edge is False
        assert abs(edge - 0.02) < 1e-9
        assert side == ""

    def test_edge_with_down_side(self, executor):
        """When p_market > p_model, side should be down."""
        has_edge, edge, side = executor.evaluate_edge(p_model=0.45, p_market=0.55)

        assert has_edge is True
        assert abs(edge - 0.10) < 1e-9
        assert side == "down"

    def test_edge_exactly_at_threshold(self, executor):
        """Edge exactly at threshold should trigger trade."""
        has_edge, edge, side = executor.evaluate_edge(p_model=0.55, p_market=0.50)

        assert has_edge is True
        assert abs(edge - 0.05) < 1e-9

    def test_p_model_equal_p_market(self, executor):
        """When p_model == p_market, no edge."""
        has_edge, edge, side = executor.evaluate_edge(p_model=0.50, p_market=0.50)

        assert has_edge is False
        assert edge == 0.0


class TestEvaluateAndTrade:
    @pytest.mark.asyncio
    async def test_no_edge_returns_none(self, executor):
        """No edge should return None without trading."""
        result = await executor.evaluate_and_trade(
            p_model=0.52,
            p_market=0.50,
            up_token_id="up_123",
            down_token_id="down_456",
            bankroll=100.0,
        )

        assert result is None

    @pytest.mark.asyncio
    async def test_paper_mode_trade(self, executor):
        """In paper mode, trade should be logged but not executed."""
        result = await executor.evaluate_and_trade(
            p_model=0.60,
            p_market=0.50,
            up_token_id="up_123",
            down_token_id="down_456",
            bankroll=100.0,
        )

        assert result is not None
        assert result.paper_mode is True
        assert result.executed is False
        assert result.side == "up"
        assert abs(result.edge - 0.10) < 1e-9

    @pytest.mark.asyncio
    async def test_trade_with_mock_db(self, executor):
        """Trade should call db.insert_trade."""
        mock_db = MagicMock()
        mock_db.insert_trade = MagicMock()

        result = await executor.evaluate_and_trade(
            p_model=0.60,
            p_market=0.50,
            up_token_id="up_123",
            down_token_id="down_456",
            bankroll=100.0,
            db=mock_db,
        )

        assert result is not None
        mock_db.insert_trade.assert_called_once()

    @pytest.mark.asyncio
    async def test_trade_with_mock_notifier(self, executor):
        """Trade should call notifier.send_trade_alert."""
        mock_notifier = MagicMock()
        mock_notifier.send_trade_alert = MagicMock()

        result = await executor.evaluate_and_trade(
            p_model=0.60,
            p_market=0.50,
            up_token_id="up_123",
            down_token_id="down_456",
            bankroll=100.0,
            notifier=mock_notifier,
        )

        assert result is not None
        mock_notifier.send_trade_alert.assert_called_once()

    @pytest.mark.asyncio
    async def test_risk_manager_blocks_trade(self, executor):
        """Risk manager returning False should block trade."""
        mock_risk = MagicMock()
        mock_risk.can_trade.return_value = (False, "Daily loss limit reached")

        result = await executor.evaluate_and_trade(
            p_model=0.60,
            p_market=0.50,
            up_token_id="up_123",
            down_token_id="down_456",
            bankroll=100.0,
            risk_manager=mock_risk,
        )

        assert result is None


class TestKellyResult:
    def test_kelly_result_dataclass(self):
        """Test KellyResult dataclass creation."""
        kelly = KellyResult(fraction=0.1, bet_size=10.0, b_odds=1.0)

        assert kelly.fraction == 0.1
        assert kelly.bet_size == 10.0
        assert kelly.b_odds == 1.0


class TestTradeResult:
    def test_trade_result_dataclass(self):
        """Test TradeResult dataclass creation."""
        result = TradeResult(
            side="up",
            token_id="token_123",
            token_price=0.55,
            size_usdc=10.0,
            p_model=0.60,
            p_market=0.50,
            edge=0.10,
            kelly_fraction=0.25,
            paper_mode=True,
            executed=False,
        )

        assert result.side == "up"
        assert result.token_id == "token_123"
        assert result.edge == 0.10
        assert result.paper_mode is True
