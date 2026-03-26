"""
/api/markets — market data endpoints.
"""
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from backend.db.database import get_db
from backend.models.models import Market, PriceSnapshot
from backend.clients.gamma_client import GammaClient
from backend.clients.clob_client import ClobClient

router = APIRouter(prefix="/api/markets", tags=["markets"])


@router.get("/")
async def list_markets(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    active: bool = Query(True),
    min_liquidity: float = Query(0),
    db: AsyncSession = Depends(get_db),
):
    """List markets stored in local DB."""
    q = select(Market).where(Market.active == active)
    if min_liquidity > 0:
        q = q.where(Market.liquidity >= min_liquidity)
    q = q.order_by(Market.volume.desc()).offset(offset).limit(limit)
    result = await db.execute(q)
    markets = result.scalars().all()

    total = await db.scalar(
        select(func.count()).select_from(Market).where(Market.active == active)
    )
    return {
        "total": total,
        "offset": offset,
        "limit": limit,
        "markets": [_market_to_dict(m) for m in markets],
    }


@router.get("/{market_id}")
async def get_market(market_id: str, db: AsyncSession = Depends(get_db)):
    """Get a single market from local DB."""
    market = await db.get(Market, market_id)
    if not market:
        raise HTTPException(404, f"Market {market_id} not found.")
    return _market_to_dict(market)


@router.get("/{market_id}/orderbook")
async def get_order_book(market_id: str, db: AsyncSession = Depends(get_db)):
    """Fetch live order book from CLOB API."""
    market = await db.get(Market, market_id)
    if not market or not market.token_yes:
        raise HTTPException(404, "Market not found or missing token ID.")
    async with ClobClient() as clob:
        return await clob.get_order_book(market.token_yes)


@router.get("/{market_id}/price-history")
async def get_price_history(
    market_id: str,
    interval: str = Query("1d", regex="^(1m|5m|1h|6h|1d|1w|1mo)$"),
    db: AsyncSession = Depends(get_db),
):
    """Fetch CLOB price history for a market."""
    market = await db.get(Market, market_id)
    if not market or not market.token_yes:
        raise HTTPException(404, "Market not found or missing token ID.")
    async with ClobClient() as clob:
        return await clob.get_price_history(market.token_yes, interval=interval)


@router.get("/{market_id}/snapshots")
async def get_snapshots(
    market_id: str,
    limit: int = Query(288, ge=1, le=2000),
    db: AsyncSession = Depends(get_db),
):
    """Return locally stored price snapshots for a market."""
    result = await db.execute(
        select(PriceSnapshot)
        .where(PriceSnapshot.market_id == market_id)
        .order_by(PriceSnapshot.timestamp.desc())
        .limit(limit)
    )
    snaps = result.scalars().all()
    return [
        {"timestamp": s.timestamp.isoformat(), "price": s.price, "token_id": s.token_id}
        for s in reversed(snaps)
    ]


@router.get("/live/search")
async def live_search(q: str = Query(..., min_length=2)):
    """Search Polymarket live via Gamma API."""
    async with GammaClient() as gamma:
        return await gamma.search(q)


# ------------------------------------------------------------------ #
#  Helpers
# ------------------------------------------------------------------ #

def _market_to_dict(m: Market) -> dict:
    return {
        "id": m.id,
        "question": m.question,
        "category": m.category,
        "end_date": m.end_date.isoformat() if m.end_date else None,
        "active": m.active,
        "closed": m.closed,
        "volume": m.volume,
        "liquidity": m.liquidity,
        "price_yes": m.price_yes,
        "price_no": m.price_no,
        "token_yes": m.token_yes,
        "token_no": m.token_no,
        "updated_at": m.updated_at.isoformat() if m.updated_at else None,
    }
