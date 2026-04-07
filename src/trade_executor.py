from dataclasses import dataclass
from typing import Optional, Tuple

import structlog

from config.config_schema import Settings

logger = structlog.get_logger(__name__)


@dataclass
class TradeResult:
    """Result of a trade evaluation."""

    side: str
    token_id: str
    token_price: float
    size_usdc: float
    p_model: float
    p_market: float
    edge: float
    kelly_fraction: float
    paper_mode: bool
    executed: bool
    order_id: Optional[str] = None


@dataclass
class KellyResult:
    """Kelly criterion calculation result."""

    fraction: float
    bet_size: float
    b_odds: float


class TradeExecutor:
    """Handles trade evaluation and order placement.

    Evaluates edge between model probability and market probability,
    calculates Kelly position sizing, and submits orders.
    """

    def __init__(self, config: Settings):
        self.config = config
        self._edge_threshold = config.edge_threshold
        self._kelly_fraction = config.kelly_fraction
        self._max_trade_size = config.max_trade_size_usdc
        self._paper_mode = config.paper_mode

    def calculate_kelly_size(
        self, p_model: float, token_price: float, bankroll: float
    ) -> KellyResult:
        """Calculates Kelly Criterion position size.

        Args:
            p_model: Model probability (0 to 1).
            token_price: Current token price in USDC.
            bankroll: Current bankroll in USDC.

        Returns:
            KellyResult with fraction, bet_size, and b_odds.
        """
        if token_price <= 0 or token_price >= 1:
            return KellyResult(fraction=0.0, bet_size=0.0, b_odds=0.0)

        b_odds = (1.0 / token_price) - 1.0
        q = 1.0 - p_model

        numerator = (p_model * b_odds) - q
        denominator = b_odds

        if denominator <= 0:
            return KellyResult(fraction=0.0, bet_size=0.0, b_odds=b_odds)

        kelly_f = numerator / denominator

        kelly_f = max(0.0, kelly_f)

        bet_size = kelly_f * bankroll * self._kelly_fraction

        bet_size = min(bet_size, self._max_trade_size)
        bet_size = max(bet_size, 0.0)

        return KellyResult(
            fraction=kelly_f * self._kelly_fraction,
            bet_size=bet_size,
            b_odds=b_odds,
        )

    def evaluate_edge(self, p_model: float, p_market: float) -> Tuple[bool, float, str]:
        """Evaluates if there is sufficient edge to trade.

        Args:
            p_model: Model probability from GBM engine.
            p_market: Market implied probability.

        Returns:
            Tuple of (has_edge, edge, side).
            has_edge: True if edge exceeds threshold.
            edge: Absolute difference between probabilities.
            side: 'up' or 'down'.
        """
        edge = abs(p_model - p_market)

        if edge < self._edge_threshold:
            return False, edge, ""

        if p_model > p_market:
            side = "up"
        else:
            side = "down"

        return True, edge, side

    async def evaluate_and_trade(
        self,
        p_model: float,
        p_market: float,
        up_token_id: str,
        down_token_id: str,
        bankroll: float,
        market_manager: Optional[any] = None,
        risk_manager: Optional[any] = None,
        db: Optional[any] = None,
        notifier: Optional[any] = None,
    ) -> Optional[TradeResult]:
        """Evaluates edge and places a trade if conditions are met.

        Args:
            p_model: GBM model probability.
            p_market: Market implied probability.
            up_token_id: Token ID for Up position.
            down_token_id: Token ID for Down position.
            bankroll: Current bankroll for Kelly sizing.
            market_manager: MarketManager instance for order placement.
            risk_manager: RiskManager instance for can_trade check.
            db: Database instance for trade logging.
            notifier: Notifier instance for Telegram alerts.

        Returns:
            TradeResult if trade placed, None if no edge or blocked by risk.
        """
        has_edge, edge, side = self.evaluate_edge(p_model, p_market)

        if not has_edge:
            logger.info(
                "No edge - skipping trade",
                p_model=p_model,
                p_market=p_market,
                edge=edge,
            )
            return None

        if risk_manager is not None:
            can_trade, reason = risk_manager.can_trade()
            if not can_trade:
                logger.info("Risk manager blocked trade", reason=reason)
                return None

        if side == "up":
            token_id = up_token_id
        else:
            token_id = down_token_id

        token_price = p_market if side == "up" else (1.0 - p_market)

        kelly = self.calculate_kelly_size(p_model, token_price, bankroll)

        if kelly.bet_size <= 0:
            logger.info(
                "Kelly sizing resulted in zero bet", kelly_fraction=kelly.fraction
            )
            return None

        logger.info(
            "Trade opportunity detected",
            side=side,
            p_model=p_model,
            p_market=p_market,
            edge=edge,
            kelly_fraction=kelly.fraction,
            bet_size=kelly.bet_size,
            paper_mode=self._paper_mode,
        )

        if not self._paper_mode and market_manager is not None:
            logger.warning(
                "Live trading not yet implemented - falling back to paper mode"
            )
            return TradeResult(
                side=side,
                token_id=token_id,
                token_price=token_price,
                size_usdc=kelly.bet_size,
                p_model=p_model,
                p_market=p_market,
                edge=edge,
                kelly_fraction=kelly.fraction,
                paper_mode=True,
                executed=False,
            )

        result = TradeResult(
            side=side,
            token_id=token_id,
            token_price=token_price,
            size_usdc=kelly.bet_size,
            p_model=p_model,
            p_market=p_market,
            edge=edge,
            kelly_fraction=kelly.fraction,
            paper_mode=self._paper_mode,
            executed=False,
        )

        if db is not None:
            try:
                db.insert_trade(
                    slug="",
                    side=side,
                    token_price=token_price,
                    size_usdc=kelly.bet_size,
                    p_model=p_model,
                    p_market=p_market,
                    edge=edge,
                    result="pending",
                    pnl=0.0,
                )
            except Exception as e:
                logger.error("Failed to log trade to database", error=str(e))

        if notifier is not None:
            try:
                notifier.send_trade_alert(result)
            except Exception as e:
                logger.error("Failed to send trade notification", error=str(e))

        return result
