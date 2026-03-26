"""
/api/analysis — opportunity detection and news/sentiment endpoints.
"""
from fastapi import APIRouter, Query, BackgroundTasks

from backend.services.analyzer import Analyzer

router = APIRouter(prefix="/api/analysis", tags=["analysis"])
_analyzer = Analyzer()


# ------------------------------------------------------------------ #
#  Opportunities
# ------------------------------------------------------------------ #

@router.get("/opportunities")
async def list_opportunities(
    hours: int = Query(24, ge=1, le=168),
    limit: int = Query(50, ge=1, le=200),
):
    """Return detected opportunities from the last N hours."""
    return await _analyzer.get_recent_opportunities(hours=hours, limit=limit)


@router.post("/run")
async def trigger_analysis(background_tasks: BackgroundTasks):
    """
    Manually trigger a full analysis + sentiment enrichment run.
    Both steps execute as background tasks and return immediately.
    """
    async def _run():
        await _analyzer.run_analysis()
        await _analyzer.enrich_with_sentiment()

    background_tasks.add_task(_run)
    return {"status": "analysis started"}


# ------------------------------------------------------------------ #
#  News / sentiment
# ------------------------------------------------------------------ #

@router.get("/news/{market_id}")
async def get_market_news(market_id: str):
    """Return stored news articles (with sentiment scores) for a market."""
    return await _analyzer.get_market_news(market_id)


@router.post("/enrich-sentiment")
async def trigger_sentiment_enrichment(background_tasks: BackgroundTasks):
    """Manually trigger sentiment enrichment for unanalysed opportunities."""
    background_tasks.add_task(_analyzer.enrich_with_sentiment)
    return {"status": "sentiment enrichment started"}
