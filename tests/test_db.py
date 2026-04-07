import os
import tempfile
import pytest

from src.db import Database, Trade


@pytest.fixture
def temp_db():
    """Creates a temporary database for testing."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    db = Database(db_path=path)
    yield db
    db.close()
    os.unlink(path)


@pytest.fixture
def db(temp_db):
    return temp_db


class TestInsertTrade:
    def test_insert_trade_returns_id(self, db):
        """insert_trade should return the row ID."""
        trade_id = db.insert_trade(
            slug="btc-updown-5m-123",
            side="up",
            token_price=0.55,
            size_usdc=10.0,
            p_model=0.60,
            p_market=0.50,
            edge=0.10,
            result="pending",
            pnl=0.0,
        )
        assert trade_id == 1

    def test_insert_multiple_trades(self, db):
        """Multiple trades should get incrementing IDs."""
        id1 = db.insert_trade("slug1", "up", 0.5, 10.0, 0.6, 0.5, 0.1, "pending", 0.0)
        id2 = db.insert_trade("slug2", "down", 0.5, 10.0, 0.4, 0.5, 0.1, "pending", 0.0)
        id3 = db.insert_trade("slug3", "up", 0.5, 10.0, 0.6, 0.5, 0.1, "pending", 0.0)

        assert id1 == 1
        assert id2 == 2
        assert id3 == 3


class TestGetDailyTradeCount:
    def test_empty_day_returns_zero(self, db):
        """No trades returns 0."""
        count = db.get_daily_trade_count("2025-01-01")
        assert count == 0

    def test_counts_trades_for_date(self, db):
        """Counts trades for a specific date."""
        db.insert_trade("slug", "up", 0.5, 10.0, 0.6, 0.5, 0.1, "pending", 0.0)
        db.insert_trade("slug", "up", 0.5, 10.0, 0.6, 0.5, 0.1, "pending", 0.0)

        count = db.get_daily_trade_count()
        assert count == 2


class TestGetDailyPnL:
    def test_no_trades_returns_zero(self, db):
        """No trades returns 0.0."""
        pnl = db.get_daily_pnl("2025-01-01")
        assert pnl == 0.0

    def test_calculates_net_pnl(self, db):
        """Calculates net P&L from all trades."""
        db.insert_trade("slug", "up", 0.5, 10.0, 0.6, 0.5, 0.1, "won", 5.0)
        db.insert_trade("slug", "up", 0.5, 10.0, 0.6, 0.5, 0.1, "won", 3.0)
        db.insert_trade("slug", "up", 0.5, 10.0, 0.6, 0.5, 0.1, "lost", -4.0)

        pnl = db.get_daily_pnl()
        assert pnl == 4.0


class TestGetAllTrades:
    def test_returns_all_trades(self, db):
        """Returns all trades ordered by timestamp desc."""
        db.insert_trade("slug1", "up", 0.5, 10.0, 0.6, 0.5, 0.1, "pending", 0.0)
        db.insert_trade("slug2", "down", 0.5, 10.0, 0.4, 0.5, 0.1, "pending", 0.0)

        trades = db.get_all_trades()
        assert len(trades) == 2


class TestGetRecentTrades:
    def test_returns_limited_trades(self, db):
        """Returns only n most recent trades."""
        for i in range(10):
            db.insert_trade(f"slug{i}", "up", 0.5, 10.0, 0.6, 0.5, 0.1, "pending", 0.0)

        recent = db.get_recent_trades(5)
        assert len(recent) == 5


class TestUpdateTradeResult:
    def test_updates_result_and_pnl(self, db):
        """Updates a trade's result and P&L."""
        trade_id = db.insert_trade(
            "slug", "up", 0.5, 10.0, 0.6, 0.5, 0.1, "pending", 0.0
        )

        db.update_trade_result(trade_id, "won", 5.0)

        trades = db.get_all_trades()
        assert trades[0].result == "won"
        assert trades[0].pnl == 5.0


class TestTradeDataclass:
    def test_trade_dataclass(self):
        """Test Trade dataclass creation."""
        trade = Trade(
            id=1,
            timestamp="2025-01-01T00:00:00",
            slug="btc-updown-5m-123",
            side="up",
            token_price=0.55,
            size_usdc=10.0,
            p_model=0.60,
            p_market=0.50,
            edge=0.10,
            result="won",
            pnl=5.0,
        )

        assert trade.id == 1
        assert trade.side == "up"
        assert trade.result == "won"
