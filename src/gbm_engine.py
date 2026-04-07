import numpy as np
from scipy.stats import norm
import structlog

from config.config_schema import Settings

logger = structlog.get_logger(__name__)

SECONDS_PER_YEAR = 31_536_000


class GBMEngine:
    """Geometric Brownian Motion probability engine.

    Calculates the probability that BTC finishes above a reference price
    within a given time window using GBM-based drift and volatility estimates.
    """

    def __init__(self, config: Settings):
        self.config = config
        self._drift_window = config.drift_window_seconds
        self._volatility_window = config.volatility_window_seconds

    def estimate_drift(self, prices: np.ndarray, timestamps: np.ndarray) -> float:
        """Estimates annualized drift from log returns.

        Args:
            prices: Array of BTC prices.
            timestamps: Array of Unix timestamps in milliseconds.

        Returns:
            Annualized drift (mu) as a float.
        """
        if len(prices) < 2:
            return 0.0

        log_returns = np.log(prices[1:] / prices[:-1])
        timestamps_sec = timestamps[1:] / 1000

        time_diffs = np.diff(timestamps_sec)
        if np.sum(time_diffs) == 0:
            return 0.0

        mean_return = np.mean(log_returns)
        ticks_per_second = len(log_returns) / np.sum(time_diffs)
        mu = mean_return * ticks_per_second * SECONDS_PER_YEAR

        return mu

    def estimate_volatility(self, prices: np.ndarray, timestamps: np.ndarray) -> float:
        """Estimates annualized volatility from log returns.

        Args:
            prices: Array of BTC prices.
            timestamps: Array of Unix timestamps in milliseconds.

        Returns:
            Annualized volatility (sigma) as a float.
        """
        if len(prices) < 2:
            return 0.0

        log_returns = np.log(prices[1:] / prices[:-1])
        timestamps_sec = timestamps[1:] / 1000

        time_diffs = np.diff(timestamps_sec)
        if np.sum(time_diffs) == 0:
            return 0.0

        std_return = np.std(log_returns, ddof=1) if len(log_returns) > 1 else 0.0
        ticks_per_second = len(log_returns) / np.sum(time_diffs)
        sigma = std_return * np.sqrt(ticks_per_second * SECONDS_PER_YEAR)

        return sigma

    def calculate_probability(
        self,
        s0: float,
        st: float,
        mu: float,
        sigma: float,
        dt_remaining: float,
    ) -> float:
        """Calculates P(Up) using GBM.

        Args:
            s0: Opening price of the window.
            st: Current price.
            mu: Annualized drift estimate.
            sigma: Annualized volatility estimate.
            dt_remaining: Seconds remaining in the window.

        Returns:
            Probability that BTC finishes above s0 (between 0.0 and 1.0).
        """
        if dt_remaining <= 0:
            return 1.0 if st >= s0 else 0.0

        if sigma <= 0:
            if mu > 0:
                return 1.0
            elif mu < 0:
                return 0.0
            else:
                return 1.0 if st >= s0 else 0.0

        ln_ratio = np.log(st / s0)
        drift_term = mu * dt_remaining
        volatility_term = sigma * np.sqrt(dt_remaining / SECONDS_PER_YEAR)

        z_score = (ln_ratio + drift_term) / volatility_term
        probability = norm.cdf(z_score)

        probability = max(0.0, min(1.0, probability))

        return probability
