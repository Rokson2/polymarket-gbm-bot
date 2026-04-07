import os
from typing import List
from pydantic import Field, ConfigDict
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    model_config = ConfigDict(env_file=".env", populate_by_name=True)

    edge_threshold: float = 0.05
    edge_thresholds_to_test: List[float] = [0.03, 0.05, 0.08, 0.10]
    kelly_fraction: float = 0.25
    max_trade_size_usdc: float = 50.0
    max_daily_loss_usdc: float = 200.0
    max_trades_per_day: int = 100
    min_market_volume_usdc: float = 500.0
    entry_seconds_before_close: int = 120
    binance_symbol: str = "BTCUSDT"
    volatility_window_seconds: int = 300
    drift_window_seconds: int = 60
    polymarket_network: str = "polygon"
    initial_bankroll_usdc: float = 100.0
    paper_mode: bool = True
    kill_switch: bool = False

    polymarket_pk: str = Field(default="", alias="POLYMARKET_PK")
    polymarket_funder: str = Field(default="", alias="POLYMARKET_FUNDER")
    telegram_bot_token: str = Field(default="", alias="TELEGRAM_BOT_TOKEN")
    telegram_chat_id: str = Field(default="", alias="TELEGRAM_CHAT_ID")


def load_settings() -> Settings:
    return Settings()
