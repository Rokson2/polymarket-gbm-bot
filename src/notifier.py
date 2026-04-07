from typing import Optional

import structlog

from config.config_schema import Settings

logger = structlog.get_logger(__name__)


class Notifier:
    """Telegram notification service.

    Sends alerts and updates to a Telegram channel for real-time
    monitoring of trading activity.
    """

    def __init__(self, config: Settings):
        self.config = config
        self._bot_token = config.telegram_bot_token
        self._chat_id = config.telegram_chat_id
        self._enabled = bool(self._bot_token and self._chat_id)

    def send_trade_alert(self, trade_result) -> bool:
        """Sends a trade alert to Telegram.

        Args:
            trade_result: TradeResult object with trade details.

        Returns:
            True if sent successfully, False otherwise.
        """
        if not self._enabled:
            logger.debug("Telegram notifier disabled - skipping alert")
            return False

        message = self._format_trade_message(trade_result)
        return self._send_message(message)

    def send_daily_summary(
        self, trades_count: int, win_rate: float, daily_pnl: float, bankroll: float
    ) -> bool:
        """Sends a daily summary to Telegram.

        Args:
            trades_count: Number of trades today.
            win_rate: Win rate as a percentage.
            daily_pnl: Profit/loss for the day.
            bankroll: Current bankroll.

        Returns:
            True if sent successfully, False otherwise.
        """
        if not self._enabled:
            logger.debug("Telegram notifier disabled - skipping summary")
            return False

        message = (
            f"📊 *Daily Trading Summary*\n\n"
            f"Trades: {trades_count}\n"
            f"Win Rate: {win_rate:.1f}%\n"
            f"P&L: ${daily_pnl:.2f}\n"
            f"Bankroll: ${bankroll:.2f}"
        )
        return self._send_message(message)

    def send_risk_alert(self, reason: str, current_values: dict) -> bool:
        """Sends a risk alert to Telegram.

        Args:
            reason: Why the risk alert was triggered.
            current_values: Current risk state values.

        Returns:
            True if sent successfully, False otherwise.
        """
        if not self._enabled:
            logger.debug("Telegram notifier disabled - skipping alert")
            return False

        message = (
            f"🚨 *Risk Alert*\n\n"
            f"Reason: {reason}\n\n"
            f"Current Values:\n"
            + "\n".join(f"  {k}: {v}" for k, v in current_values.items())
        )
        return self._send_message(message)

    def send_error_alert(self, error: str, context: str = "") -> bool:
        """Sends an error alert to Telegram.

        Args:
            error: Error message.
            context: Additional context about the error.

        Returns:
            True if sent successfully, False otherwise.
        """
        if not self._enabled:
            logger.debug("Telegram notifier disabled - skipping alert")
            return False

        message = f"❌ *Error Alert*\n\nError: {error}\n" + (
            f"Context: {context}\n" if context else ""
        )
        return self._send_message(message)

    def _format_trade_message(self, trade_result) -> str:
        """Formats a trade result as a Telegram message."""
        mode = "📝 PAPER" if trade_result.paper_mode else "💰 LIVE"
        side_emoji = "⬆️" if trade_result.side == "up" else "⬇️"

        message = (
            f"{mode} {side_emoji} *Trade {'Filled' if trade_result.executed else 'Logged'}*\n\n"
            f"Side: {trade_result.side.upper()}\n"
            f"Token Price: ${trade_result.token_price:.4f}\n"
            f"Size: ${trade_result.size_usdc:.2f}\n"
            f"P(Model): {trade_result.p_model:.2%}\n"
            f"P(Market): {trade_result.p_market:.2%}\n"
            f"Edge: {trade_result.edge:.2%}\n"
            f"Kelly: {trade_result.kelly_fraction:.2%}"
        )
        return message

    def _send_message(self, message: str) -> bool:
        """Sends a message to Telegram.

        Args:
            message: Message text to send.

        Returns:
            True if sent successfully, False otherwise.
        """
        if not self._enabled:
            return False

        try:
            import httpx
            import json

            url = f"https://api.telegram.org/bot{self._bot_token}/sendMessage"
            data = {
                "chat_id": self._chat_id,
                "text": message,
                "parse_mode": "Markdown",
            }

            response = httpx.post(url, data=data, timeout=10.0)
            response.raise_for_status()

            logger.info("Telegram message sent successfully")
            return True

        except Exception as e:
            logger.error("Failed to send Telegram message", error=str(e))
            return False
