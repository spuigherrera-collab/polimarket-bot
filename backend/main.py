"""
PoliMarket Bot — FastAPI application entry point.
"""
import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from backend.db.database import init_db
from backend.api import markets, analysis, paper_trading, collector
from backend.services.data_collector import DataCollector
from backend.config import settings

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(name)s  %(message)s",
)
logger = logging.getLogger(__name__)

_collector = DataCollector()
_bg_task: Optional[asyncio.Task] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ---- startup ----
    logger.info("Initialising database…")
    await init_db()

    logger.info("Running initial market sync…")
    try:
        await _collector.sync_markets(limit=200)
    except Exception as exc:
        logger.warning("Initial sync failed (will retry in background): %s", exc)

    logger.info("Starting background data collection loop…")
    global _bg_task
    _bg_task = asyncio.create_task(_collector.run_forever())

    yield  # application runs here

    # ---- shutdown ----
    logger.info("Shutting down…")
    if _bg_task:
        _bg_task.cancel()
    await _collector.close()


app = FastAPI(
    title="PoliMarket Bot",
    description="Polymarket data collection, analysis, and paper trading.",
    version="0.1.0",
    lifespan=lifespan,
)

# Allow the frontend (served separately during dev) to call the API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register API routers
app.include_router(markets.router)
app.include_router(analysis.router)
app.include_router(paper_trading.router)
app.include_router(collector.router)

# Serve the frontend dashboard from /frontend
app.mount("/static", StaticFiles(directory="frontend"), name="static")


@app.get("/", include_in_schema=False)
async def serve_dashboard():
    return FileResponse("frontend/index.html")


@app.get("/health")
async def health():
    return {"status": "ok", "version": "0.1.0"}
