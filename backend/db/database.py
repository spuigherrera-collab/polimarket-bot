"""
SQLAlchemy async engine + session factory.
"""
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from backend.config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    connect_args={"check_same_thread": False},
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine, class_=AsyncSession, expire_on_commit=False
)


class Base(DeclarativeBase):
    pass


async def init_db():
    """Create all tables on startup, then apply any pending column migrations."""
    from backend.models import models  # noqa: F401 — registers models
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    await _run_migrations()


# Columns added after initial schema creation.
# ALTER TABLE ... ADD COLUMN is idempotent: we catch errors if the column already exists.
_PENDING_COLUMNS = [
    # Sentiment enrichment (added post-launch)
    ("opportunities", "news_count",         "INTEGER"),
    ("opportunities", "sentiment_label",    "VARCHAR"),
    ("opportunities", "sentiment_score",    "FLOAT"),
    ("opportunities", "adjusted_confidence","FLOAT"),
    # Real-time order book data on Market (added post-launch)
    ("markets", "bid",          "REAL"),
    ("markets", "ask",          "REAL"),
    ("markets", "price_source", "VARCHAR DEFAULT 'Gamma'"),
]


async def _run_migrations():
    async with engine.begin() as conn:
        for table, column, col_type in _PENDING_COLUMNS:
            try:
                await conn.execute(
                    text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}")
                )
            except Exception:
                pass  # Column already exists — safe to ignore


async def get_db():
    """FastAPI dependency — yields an async session."""
    async with AsyncSessionLocal() as session:
        yield session
