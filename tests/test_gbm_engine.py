import numpy as np
import pytest
from unittest.mock import patch

from src.gbm_engine import GBMEngine, SECONDS_PER_YEAR
from config.config_schema import Settings


@pytest.fixture
def settings():
    return Settings(
        drift_window_seconds=60,
        volatility_window_seconds=300,
    )


@pytest.fixture
def engine(settings):
    return GBMEngine(config=settings)


class TestCalculateProbability:
    def test_st_equals_s0_mu_zero(self, engine):
        """st == s0, mu == 0: P(Up) should be 0.50."""
        p = engine.calculate_probability(
            s0=100.0, st=100.0, mu=0.0, sigma=0.01, dt_remaining=120.0
        )
        assert abs(p - 0.50) < 0.01

    def test_st_significantly_above_s0(self, engine):
        """st > s0 significantly, 5 seconds remaining: P(Up) should be > 0.90."""
        p = engine.calculate_probability(
            s0=100.0, st=101.0, mu=0.0, sigma=0.50, dt_remaining=5.0
        )
        assert p > 0.90

    def test_st_significantly_below_s0(self, engine):
        """st < s0 significantly, 5 seconds remaining: P(Up) should be < 0.10."""
        p = engine.calculate_probability(
            s0=100.0, st=99.0, mu=0.0, sigma=0.50, dt_remaining=5.0
        )
        assert p < 0.10

    def test_dt_zero_st_above_s0(self, engine):
        """dt == 0, st >= s0: P(Up) should be exactly 1.0."""
        p = engine.calculate_probability(
            s0=100.0, st=100.0, mu=0.0, sigma=0.01, dt_remaining=0.0
        )
        assert p == 1.0

    def test_dt_zero_st_below_s0(self, engine):
        """dt == 0, st < s0: P(Up) should be exactly 0.0."""
        p = engine.calculate_probability(
            s0=100.0, st=99.99, mu=0.0, sigma=0.01, dt_remaining=0.0
        )
        assert p == 0.0

    def test_sigma_zero_positive_drift(self, engine):
        """sigma == 0, mu > 0: P(Up) should be 1.0."""
        p = engine.calculate_probability(
            s0=100.0, st=100.0, mu=0.1, sigma=0.0, dt_remaining=120.0
        )
        assert p == 1.0

    def test_sigma_zero_negative_drift(self, engine):
        """sigma == 0, mu < 0: P(Up) should be 0.0."""
        p = engine.calculate_probability(
            s0=100.0, st=100.0, mu=-0.1, sigma=0.0, dt_remaining=120.0
        )
        assert p == 0.0

    def test_sigma_zero_no_drift(self, engine):
        """sigma == 0, mu == 0: P(Up) should be 1.0 if st >= s0."""
        p = engine.calculate_probability(
            s0=100.0, st=100.0, mu=0.0, sigma=0.0, dt_remaining=120.0
        )
        assert p == 1.0

    def test_probability_bounded_between_zero_and_one(self, engine):
        """Output is always between 0.0 and 1.0 for random inputs."""
        np.random.seed(42)
        for _ in range(1000):
            s0 = np.random.uniform(50000, 60000)
            st = np.random.uniform(50000, 60000)
            mu = np.random.uniform(-1.0, 1.0)
            sigma = np.random.uniform(0.01, 2.0)
            dt = np.random.uniform(1, 300)

            p = engine.calculate_probability(
                s0=s0, st=st, mu=mu, sigma=sigma, dt_remaining=dt
            )
            assert 0.0 <= p <= 1.0


class TestEstimateDrift:
    def test_insufficient_data(self, engine):
        """Returns 0.0 when not enough price data."""
        prices = np.array([100.0])
        timestamps = np.array([1000000000000])
        assert engine.estimate_drift(prices, timestamps) == 0.0

    def test_zero_time_diff(self, engine):
        """Returns 0.0 when time differences sum to zero."""
        prices = np.array([100.0, 101.0, 102.0])
        timestamps = np.array([1000000000000, 1000000000000, 1000000000000])
        assert engine.estimate_drift(prices, timestamps) == 0.0


class TestEstimateVolatility:
    def test_insufficient_data(self, engine):
        """Returns 0.0 when not enough price data."""
        prices = np.array([100.0])
        timestamps = np.array([1000000000000])
        assert engine.estimate_volatility(prices, timestamps) == 0.0

    def test_zero_time_diff(self, engine):
        """Returns 0.0 when time differences sum to zero."""
        prices = np.array([100.0, 101.0, 102.0])
        timestamps = np.array([1000000000000, 1000000000000, 1000000000000])
        assert engine.estimate_volatility(prices, timestamps) == 0.0

    def test_volatility_reasonable_range(self, engine):
        """Volatility should be in reasonable range for BTC."""
        prices = np.array(
            [50000 + i * 100 + np.random.randn() * 100 for i in range(60)]
        )
        base_ts = 1000000000000
        timestamps = np.array([base_ts + i * 1000 for i in range(60)])

        sigma = engine.estimate_volatility(prices, timestamps)

        assert sigma > 0.0
        assert sigma < 100.0


class TestIntegration:
    def test_full_probability_calculation(self, engine):
        """Integration test: drift, vol, then probability."""
        prices = np.array([50000 + i * 50 + np.random.randn() * 50 for i in range(60)])
        base_ts = 1000000000000
        timestamps = np.array([base_ts + i * 1000 for i in range(60)])

        mu = engine.estimate_drift(prices, timestamps)
        sigma = engine.estimate_volatility(prices, timestamps)

        s0 = prices[0]
        st = prices[-1]

        p = engine.calculate_probability(
            s0=s0, st=st, mu=mu, sigma=sigma, dt_remaining=120.0
        )

        assert 0.0 <= p <= 1.0
