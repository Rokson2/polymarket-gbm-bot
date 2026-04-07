import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

import structlog

logger = structlog.get_logger(__name__)


@dataclass
class Trade:
    """Represents a single trade in the journal."""

    id: Optional[int]
    timestamp: str
    slug: str
    side: str
    token_price: float
    size_usdc: float
    p_model: float
    p_market: float
    edge: float
    result: str
    pnl: float


class Database:
    """SQLite wrapper for trade journal.

    Manages the trades.db database for logging all trading activity.
    """

    def __init__(self, db_path: str = "trades.db"):
        self.db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None
        self._initialize_db()

    def _initialize_db(self) -> None:
        """Creates the trades table if it doesn't exist."""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                slug TEXT NOT NULL,
                side TEXT NOT NULL,
                token_price REAL NOT NULL,
                size_usdc REAL NOT NULL,
                p_model REAL NOT NULL,
                p_market REAL NOT NULL,
                edge REAL NOT NULL,
                result TEXT NOT NULL,
                pnl REAL NOT NULL
            )
        """)
        conn.commit()
        logger.info("Database initialized", db_path=self.db_path)

    def get_connection(self) -> sqlite3.Connection:
        """Gets or creates the database connection."""
        if self._conn is None:
            self._conn = sqlite3.connect(self.db_path)
            self._conn.row_factory = sqlite3.Row
        return self._conn

    def close(self) -> None:
        """Closes the database connection."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def insert_trade(
        self,
        slug: str,
        side: str,
        token_price: float,
        size_usdc: float,
        p_model: float,
        p_market: float,
        edge: float,
        result: str,
        pnl: float,
    ) -> int:
        """Inserts a new trade into the journal.

        Args:
            slug: Market slug.
            side: 'up' or 'down'.
            token_price: Price paid for the token.
            size_usdc: Size of the trade in USDC.
            p_model: Model probability.
            p_market: Market probability.
            edge: Edge between model and market.
            result: 'pending', 'won', 'lost'.
            pnl: Profit/loss for this trade.

        Returns:
            The row ID of the inserted trade.
        """
        conn = self.get_connection()
        cursor = conn.cursor()
        timestamp = datetime.utcnow().isoformat()

        cursor.execute(
            """
            INSERT INTO trades (timestamp, slug, side, token_price, size_usdc,
                                p_model, p_market, edge, result, pnl)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                timestamp,
                slug,
                side,
                token_price,
                size_usdc,
                p_model,
                p_market,
                edge,
                result,
                pnl,
            ),
        )
        conn.commit()
        trade_id = cursor.lastrowid
        logger.info("Trade inserted", trade_id=trade_id, slug=slug, side=side)
        return trade_id

    def get_daily_pnl(self, date: Optional[str] = None) -> float:
        """Gets the total P&L for a given date.

        Args:
            date: Date string in YYYY-MM-DD format. Defaults to today.

        Returns:
            Total P&L for the day.
        """
        if date is None:
            date = datetime.utcnow().strftime("%Y-%m-%d")

        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT SUM(pnl) FROM trades WHERE timestamp LIKE ?",
            (f"{date}%",),
        )
        result = cursor.fetchone()
        return result[0] if result and result[0] is not None else 0.0

    def get_daily_trade_count(self, date: Optional[str] = None) -> int:
        """Gets the number of trades for a given date.

        Args:
            date: Date string in YYYY-MM-DD format. Defaults to today.

        Returns:
            Number of trades for the day.
        """
        if date is None:
            date = datetime.utcnow().strftime("%Y-%m-%d")

        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "SELECT COUNT(*) FROM trades WHERE timestamp LIKE ?",
            (f"{date}%",),
        )
        result = cursor.fetchone()
        return result[0] if result else 0

    def get_all_trades(self) -> List[Trade]:
        """Gets all trades from the journal.

        Returns:
            List of Trade objects.
        """
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM trades ORDER BY timestamp DESC")
        rows = cursor.fetchall()

        return [
            Trade(
                id=row["id"],
                timestamp=row["timestamp"],
                slug=row["slug"],
                side=row["side"],
                token_price=row["token_price"],
                size_usdc=row["size_usdc"],
                p_model=row["p_model"],
                p_market=row["p_market"],
                edge=row["edge"],
                result=row["result"],
                pnl=row["pnl"],
            )
            for row in rows
        ]

    def get_recent_trades(self, n: int = 100) -> List[Trade]:
        """Gets the most recent n trades.

        Args:
            n: Number of trades to return.

        Returns:
            List of Trade objects.
        """
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM trades ORDER BY timestamp DESC LIMIT ?", (n,))
        rows = cursor.fetchall()

        return [
            Trade(
                id=row["id"],
                timestamp=row["timestamp"],
                slug=row["slug"],
                side=row["side"],
                token_price=row["token_price"],
                size_usdc=row["size_usdc"],
                p_model=row["p_model"],
                p_market=row["p_market"],
                edge=row["edge"],
                result=row["result"],
                pnl=row["pnl"],
            )
            for row in rows
        ]

    def update_trade_result(self, trade_id: int, result: str, pnl: float) -> None:
        """Updates a trade's result and P&L after resolution.

        Args:
            trade_id: The ID of the trade to update.
            result: 'won' or 'lost'.
            pnl: The profit/loss amount.
        """
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute(
            "UPDATE trades SET result = ?, pnl = ? WHERE id = ?",
            (result, pnl, trade_id),
        )
        conn.commit()
        logger.info("Trade result updated", trade_id=trade_id, result=result, pnl=pnl)
