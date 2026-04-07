import pytest
from unittest.mock import MagicMock

from src.risk_manager import RiskManager, RiskState
from config.config_schema import Settings


@pytest.fixture
def mock_db():
    """Creates a mock database for risk manager tests."""
    db = MagicMock()
    db.get_daily_pnl.return_value = 0.0
    db.get_daily_trade_count.return_value = 0
    return db


@pytest.fixture
def settings():
    return Settings(
        max_daily_loss_usdc=200.0,
        max_trades_per_day=100,
        initial_bankroll_usdc=100.0,
    )


@pytest.fixture
def risk_manager(settings, mock_db):
    return RiskManager(config=settings, db=mock_db)


class TestCanTrade:
    def test_allowed_by_default(self, risk_manager):
        """Trading should be allowed by default."""
        can_trade, reason = risk_manager.can_trade()
        assert can_trade is True
        assert reason == ""

    def test_blocked_by_kill_switch(self, risk_manager):
        """Kill switch should block trading."""
        risk_manager.engage_kill_switch("Manual emergency stop")

        can_trade, reason = risk_manager.can_trade()
        assert can_trade is False
        assert "Kill switch engaged" in reason

    def test_blocked_by_daily_loss(self, risk_manager, mock_db):
        """Daily loss limit should block trading."""
        mock_db.get_daily_pnl.return_value = -201.0
        risk_manager.sync_state_from_db()

        can_trade, reason = risk_manager.can_trade()
        assert can_trade is False
        assert "Daily loss limit reached" in reason

    def test_blocked_by_max_trades(self, risk_manager, mock_db):
        """Max trades per day should block trading."""
        mock_db.get_daily_trade_count.return_value = 101
        risk_manager.sync_state_from_db()

        can_trade, reason = risk_manager.can_trade()
        assert can_trade is False
        assert "Max trades per day reached" in reason


class TestKillSwitch:
    def test_engage_kill_switch(self, risk_manager):
        """Engaging kill switch should set the flag and reason."""
        risk_manager.engage_kill_switch("Test reason")

        state = risk_manager.get_state()
        assert state.kill_switch_engaged is True
        assert state.kill_switch_reason == "Test reason"

    def test_disengage_kill_switch(self, risk_manager):
        """Disengaging kill switch should clear the flag and reason."""
        risk_manager.engage_kill_switch("Test reason")
        risk_manager.disengage_kill_switch()

        state = risk_manager.get_state()
        assert state.kill_switch_engaged is False
        assert state.kill_switch_reason == ""


class TestGetCurrentBankroll:
    def test_initial_bankroll_no_trades(self, risk_manager):
        """Returns initial bankroll when no trades."""
        bankroll = risk_manager.get_current_bankroll()
        assert bankroll == 100.0

    def test_bankroll_with_pnl(self, risk_manager, mock_db):
        """Returns initial + P&L when trades exist."""
        mock_db.get_daily_pnl.return_value = 25.0

        bankroll = risk_manager.get_current_bankroll()
        assert bankroll == 125.0


class TestSyncStateFromDb:
    def test_syncs_trade_count(self, risk_manager, mock_db):
        """sync_state_from_db should update trade count."""
        mock_db.get_daily_trade_count.return_value = 42
        risk_manager.sync_state_from_db()

        state = risk_manager.get_state()
        assert state.trades_today == 42


class TestRecordTrade:
    def test_increments_trade_count(self, risk_manager):
        """record_trade should increment trades_today."""
        risk_manager.record_trade(0.0)

        state = risk_manager.get_state()
        assert state.trades_today == 1

    def test_accumulates_daily_loss(self, risk_manager):
        """record_trade should accumulate daily loss for negative P&L."""
        risk_manager.record_trade(-50.0)
        risk_manager.record_trade(-25.0)

        state = risk_manager.get_state()
        assert state.daily_loss == 75.0


class TestResetDaily:
    def test_resets_counters(self, risk_manager):
        """reset_daily should reset trades_today and daily_loss."""
        risk_manager.record_trade(-50.0)
        risk_manager.record_trade(-25.0)
        risk_manager._state.trades_today = 10
        risk_manager.reset_daily()

        state = risk_manager.get_state()
        assert state.trades_today == 0
        assert state.daily_loss == 0.0


class TestRiskState:
    def test_risk_state_dataclass(self):
        """Test RiskState dataclass creation."""
        state = RiskState(
            kill_switch_engaged=True,
            kill_switch_reason="test",
            trades_today=5,
            daily_loss=50.0,
        )

        assert state.kill_switch_engaged is True
        assert state.kill_switch_reason == "test"
        assert state.trades_today == 5
        assert state.daily_loss == 50.0
