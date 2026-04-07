from dataclasses import dataclass, field
from typing import Tuple, Optional

import structlog

from config.config_schema import Settings
from src.db import Database

logger = structlog.get_logger(__name__)


@dataclass
class RiskState:
    """Current state of risk management."""

    kill_switch_engaged: bool = False
    kill_switch_reason: str = ""
    trades_today: int = 0
    daily_loss: float = 0.0


class RiskManager:
    """Enforces risk controls on trading activity.

    Monitors daily loss limits, trade counts, and provides
    a kill switch to halt all trading immediately.
    """

    def __init__(self, config: Settings, db: Database):
        self.config = config
        self.db = db
        self._state = RiskState()
        self._initial_bankroll = config.initial_bankroll_usdc

    def can_trade(self) -> Tuple[bool, str]:
        """Checks if trading is allowed based on risk limits.

        Returns:
            Tuple of (allowed, reason_if_blocked).
            allowed: True if trading can proceed.
            reason_if_blocked: Reason why trading is blocked (empty if allowed).
        """
        if self._state.kill_switch_engaged:
            return False, f"Kill switch engaged: {self._state.kill_switch_reason}"

        if self._state.daily_loss >= self.config.max_daily_loss_usdc:
            return False, f"Daily loss limit reached: ${self._state.daily_loss:.2f}"

        if self._state.trades_today >= self.config.max_trades_per_day:
            return False, f"Max trades per day reached: {self._state.trades_today}"

        return True, ""

    def engage_kill_switch(self, reason: str) -> None:
        """Engages the kill switch to halt all trading.

        Args:
            reason: Reason for engaging the kill switch.
        """
        self._state.kill_switch_engaged = True
        self._state.kill_switch_reason = reason
        logger.critical("KILL SWITCH ENGAGED", reason=reason)

    def disengage_kill_switch(self) -> None:
        """Disengages the kill switch to allow trading again."""
        self._state.kill_switch_engaged = False
        self._state.kill_switch_reason = ""
        logger.info("Kill switch disengaged")

    def get_current_bankroll(self) -> float:
        """Calculates current bankroll from initial + P&L.

        Returns:
            Current bankroll in USDC.
        """
        daily_pnl = self.db.get_daily_pnl()
        return self._initial_bankroll + daily_pnl

    def sync_state_from_db(self) -> None:
        """Synchronizes the in-memory state with the database.

        Should be called on startup and periodically during operation.
        """
        today = None
        self._state.trades_today = self.db.get_daily_trade_count(today)
        self._state.daily_loss = abs(self.db.get_daily_pnl(today))
        logger.info(
            "Risk state synced from DB",
            trades_today=self._state.trades_today,
            daily_loss=self._state.daily_loss,
        )

    def record_trade(self, pnl: float) -> None:
        """Records a trade and updates internal state.

        Args:
            pnl: Profit/loss from the trade.
        """
        self._state.trades_today += 1
        if pnl < 0:
            self._state.daily_loss += abs(pnl)

    def get_state(self) -> RiskState:
        """Returns the current risk state.

        Returns:
            RiskState object with current state.
        """
        return self._state

    def reset_daily(self) -> None:
        """Resets daily counters. Called at midnight UTC."""
        self._state.trades_today = 0
        self._state.daily_loss = 0.0
        logger.info("Daily risk counters reset")
