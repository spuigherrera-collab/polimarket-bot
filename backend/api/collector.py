"""
/api/collector — manual data collection triggers.
"""
from fastapi import APIRouter, BackgroundTasks, Query
from backend.services.data_collector import DataCollector

router = APIRouter(prefix="/api/collector", tags=["collector"])
_collector = DataCollector()


@router.post("/sync-markets")
async def sync_markets(
    background_tasks: BackgroundTasks,
    limit: int = Query(200, ge=10, le=500),
):
    """Trigger a market sync from Gamma API (background)."""
    background_tasks.add_task(_collector.sync_markets, limit)
    return {"status": "sync started", "limit": limit}


@router.post("/collect-prices")
async def collect_prices(background_tasks: BackgroundTasks):
    """Trigger a price snapshot collection (background)."""
    background_tasks.add_task(_collector.collect_price_snapshots)
    return {"status": "price collection started"}
