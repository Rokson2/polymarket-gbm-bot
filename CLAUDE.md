# Project: Polymarket GBM Trading Bot

### What This Is
A Python bot that trades Polymarket 5-minute BTC Up/Down binary markets
using a Geometric Brownian Motion probability model.

### Tech Stack
- Python 3.12, asyncio-based single-process architecture
- py-clob-client for Polymarket CLOB API
- Binance WebSocket for real-time BTC/USDT prices
- numpy + scipy for GBM math
- SQLite for trade journal
- Pydantic for config validation
- pytest for testing

### Code Style
- Type hints on all function signatures
- Docstrings on all public functions (Google style)
- async/await everywhere; no blocking calls
- Structured logging via structlog (JSON format)
- No global mutable state; pass dependencies via constructors

### Architecture Rules
- All modules communicate via asyncio.Queue
- Config is loaded once at startup and passed as a frozen Pydantic model
- Never hardcode secrets; read from env vars via .env
- The GBM formula is: P(Up) = norm.cdf((ln(S_t/S_0) + mu*dt) / (sigma*sqrt(dt)))
- Window slugs are deterministic: btc-updown-5m-{ts} where ts = now - (now % 300)
- entry_seconds_before_close: 120 seconds (2 minutes) default, tunable

### Testing
- Run tests with: pytest tests/ -v
- Every module must have >80% coverage
- Use pytest-asyncio for async tests

### Do Not
- Install unnecessary packages
- Create microservices or Docker containers
- Use threads; use asyncio exclusively
- Place orders without checking risk limits first
