"""
SQLAlchemy ORM models.
"""
from __future__ import annotations
from datetime import datetime
from sqlalchemy import (
    String, Float, Boolean, Integer, DateTime, Text, ForeignKey, JSON
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from backend.db.database import Base


class Market(Base):
    __tablename__ = "markets"

    id: Mapped[str] = mapped_column(String, primary_key=True)          # Gamma market ID
    condition_id: Mapped[str] = mapped_column(String, nullable=True, index=True)
    question: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text, nullable=True)
    category: Mapped[str] = mapped_column(String, nullable=True)
    end_date: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    closed: Mapped[bool] = mapped_column(Boolean, default=False)
    volume: Mapped[float] = mapped_column(Float, default=0.0)
    liquidity: Mapped[float] = mapped_column(Float, default=0.0)

    # YES/NO token IDs
    token_yes: Mapped[str] = mapped_column(String, nullable=True)
    token_no: Mapped[str] = mapped_column(String, nullable=True)

    # Latest prices
    price_yes: Mapped[float] = mapped_column(Float, nullable=True)
    price_no: Mapped[float] = mapped_column(Float, nullable=True)

    # Order book data (from CLOB — updated on each snapshot cycle)
    bid: Mapped[float] = mapped_column(Float, nullable=True)        # best bid for YES token
    ask: Mapped[float] = mapped_column(Float, nullable=True)        # best ask for YES token
    price_source: Mapped[str] = mapped_column(String, nullable=True, default="Gamma")  # "CLOB" | "Gamma"

    # Raw Gamma payload for anything extra
    raw_data: Mapped[dict] = mapped_column(JSON, nullable=True)

    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    price_snapshots: Mapped[list["PriceSnapshot"]] = relationship(back_populates="market", cascade="all, delete-orphan")
    opportunities: Mapped[list["Opportunity"]] = relationship(back_populates="market", cascade="all, delete-orphan")
    news_articles: Mapped[list["NewsArticle"]] = relationship(back_populates="market", cascade="all, delete-orphan")


class PriceSnapshot(Base):
    __tablename__ = "price_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_id: Mapped[str] = mapped_column(ForeignKey("markets.id"), index=True)
    token_id: Mapped[str] = mapped_column(String, index=True)
    price: Mapped[float] = mapped_column(Float)
    timestamp: Mapped[datetime] = mapped_column(DateTime, index=True)

    market: Mapped["Market"] = relationship(back_populates="price_snapshots")


class Opportunity(Base):
    __tablename__ = "opportunities"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_id: Mapped[str] = mapped_column(ForeignKey("markets.id"), index=True)
    detected_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    opportunity_type: Mapped[str] = mapped_column(String)   # e.g. "mispricing" | "momentum" | "mean_reversion"
    side: Mapped[str] = mapped_column(String)               # "YES" | "NO"
    current_price: Mapped[float] = mapped_column(Float)
    fair_price: Mapped[float] = mapped_column(Float)        # model estimate
    edge: Mapped[float] = mapped_column(Float)              # fair_price - current_price
    confidence: Mapped[float] = mapped_column(Float)        # 0–1
    notes: Mapped[str] = mapped_column(Text, nullable=True)
    acted_on: Mapped[bool] = mapped_column(Boolean, default=False)

    # News / sentiment enrichment (populated after analysis)
    news_count: Mapped[int] = mapped_column(Integer, nullable=True)
    sentiment_label: Mapped[str] = mapped_column(String, nullable=True)   # "Muy positivo" … "Muy negativo"
    sentiment_score: Mapped[float] = mapped_column(Float, nullable=True)  # -1 to 1 (pos = good for the opportunity)
    adjusted_confidence: Mapped[float] = mapped_column(Float, nullable=True)  # 60% price + 40% sentiment

    market: Mapped["Market"] = relationship(back_populates="opportunities")


class NewsArticle(Base):
    __tablename__ = "news_articles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    market_id: Mapped[str] = mapped_column(ForeignKey("markets.id"), index=True)
    title: Mapped[str] = mapped_column(Text)
    source: Mapped[str] = mapped_column(String, nullable=True)
    url: Mapped[str] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    # Claude sentiment analysis
    sentiment_direction: Mapped[str] = mapped_column(String, nullable=True)   # "YES" | "NO" | "NEUTRAL"
    sentiment_confidence: Mapped[int] = mapped_column(Integer, nullable=True)  # 0–100
    sentiment_summary: Mapped[str] = mapped_column(Text, nullable=True)
    analyzed_at: Mapped[datetime] = mapped_column(DateTime, nullable=True)

    market: Mapped["Market"] = relationship(back_populates="news_articles")


class PaperPortfolio(Base):
    __tablename__ = "paper_portfolio"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String, default="default")
    balance: Mapped[float] = mapped_column(Float)           # available cash
    initial_balance: Mapped[float] = mapped_column(Float)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    trades: Mapped[list["PaperTrade"]] = relationship(back_populates="portfolio", cascade="all, delete-orphan")


class PaperTrade(Base):
    __tablename__ = "paper_trades"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    portfolio_id: Mapped[int] = mapped_column(ForeignKey("paper_portfolio.id"), index=True)
    market_id: Mapped[str] = mapped_column(String, index=True)
    market_question: Mapped[str] = mapped_column(Text)
    side: Mapped[str] = mapped_column(String)                # "YES" | "NO"
    action: Mapped[str] = mapped_column(String)              # "BUY" | "SELL"
    shares: Mapped[float] = mapped_column(Float)
    price: Mapped[float] = mapped_column(Float)              # price at entry
    cost: Mapped[float] = mapped_column(Float)               # shares * price
    executed_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)

    # Settlement
    settled: Mapped[bool] = mapped_column(Boolean, default=False)
    settlement_price: Mapped[float] = mapped_column(Float, nullable=True)
    pnl: Mapped[float] = mapped_column(Float, nullable=True)

    portfolio: Mapped["PaperPortfolio"] = relationship(back_populates="trades")
