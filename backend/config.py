"""
Centralised configuration — reads from environment variables / .env file.
"""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # Server
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    DEBUG: bool = True

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./data/polimarket.db"

    # HTTP client
    REQUEST_TIMEOUT: float = 15.0          # seconds

    # Data collection
    COLLECTION_INTERVAL: int = 300         # seconds between full market scans
    PRICE_HISTORY_INTERVAL: str = "1d"     # default lookback for price history

    # Paper trading defaults
    PAPER_TRADING_INITIAL_BALANCE: float = 1000.0   # USD

    # Analysis thresholds
    MIN_LIQUIDITY_USD: float = 500.0        # ignore markets below this
    OPPORTUNITY_THRESHOLD: float = 0.05    # min edge to flag an opportunity (5%)

    # News & sentiment
    NEWSAPI_KEY: str = ""                    # https://newsapi.org — free plan: 100 req/day
    NEWS_CACHE_HOURS: int = 6               # don't re-fetch news for same market within this window
    NEWS_MAX_PER_MARKET: int = 10           # articles to fetch per market
    SENTIMENT_MAX_MARKETS_PER_RUN: int = 15 # cap enrichment per analysis run

    # Market quality filters
    MIN_VOLUME_USD: float = 0.0             # minimum total volume to consider a market (0 = no filter)

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
