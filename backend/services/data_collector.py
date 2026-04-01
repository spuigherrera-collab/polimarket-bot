"""
DataCollector — pulls markets from Gamma API and price snapshots from CLOB API,
then persists them to the local database.
"""
import asyncio
import json
import logging
from datetime import datetime
from typing import Dict, List, Optional

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend.clients.gamma_client import GammaClient
from backend.clients.clob_client import ClobClient
from backend.models.models import Market, PriceSnapshot
from backend.db.database import AsyncSessionLocal
from backend.config import settings

logger = logging.getLogger(__name__)


def _parse_json_list(value) -> list:
    """Return value as a list, parsing it from a JSON string if necessary."""
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, list) else []
        except (json.JSONDecodeError, ValueError):
            return []
    return []


class DataCollector:
    def __init__(self):
        self.gamma = GammaClient()
        self.clob = ClobClient()

    async def close(self):
        await self.gamma.close()
        await self.clob.close()

    # ------------------------------------------------------------------ #
    #  Full market sync
    # ------------------------------------------------------------------ #

    async def sync_markets(self, limit: int = 200) -> int:
        """Fetch active markets from Gamma and upsert into DB. Returns count."""
        logger.info("Starting market sync (limit=%d)…", limit)
        raw_markets = await self.gamma.get_markets(
            limit=limit, active=True, closed=False, order="volume"
        )
        async with AsyncSessionLocal() as db:
            saved = await self._upsert_markets(db, raw_markets)
        logger.info("Market sync done — %d markets saved.", saved)
        return saved

    async def _upsert_markets(self, db: AsyncSession, raw_markets: List[Dict]) -> int:
        count = 0
        for raw in raw_markets:
            market_id = str(raw.get("id", ""))
            if not market_id:
                continue

            existing = await db.get(Market, market_id)
            tokens = _parse_json_list(raw.get("clobTokenIds"))
            token_yes = tokens[0] if len(tokens) > 0 else None
            token_no  = tokens[1] if len(tokens) > 1 else None

            outcome_prices = _parse_json_list(raw.get("outcomePrices"))
            price_yes = float(outcome_prices[0]) if len(outcome_prices) > 0 else None
            price_no  = float(outcome_prices[1]) if len(outcome_prices) > 1 else None

            end_date = None
            if raw.get("endDate"):
                try:
                    end_date = datetime.fromisoformat(raw["endDate"].replace("Z", "+00:00"))
                except ValueError:
                    pass

            if existing:
                existing.question = raw.get("question", existing.question)
                existing.volume = float(raw.get("volume", 0) or 0)
                existing.liquidity = float(raw.get("liquidity", 0) or 0)
                existing.active = raw.get("active", True)
                existing.closed = raw.get("closed", False)
                existing.price_yes = price_yes
                existing.price_no = price_no
                existing.token_yes = token_yes
                existing.token_no = token_no
                existing.end_date = end_date
                existing.raw_data = raw
                existing.updated_at = datetime.utcnow()
            else:
                market = Market(
                    id=market_id,
                    condition_id=raw.get("conditionId"),
                    question=raw.get("question", ""),
                    description=raw.get("description"),
                    category=raw.get("category"),
                    end_date=end_date,
                    active=raw.get("active", True),
                    closed=raw.get("closed", False),
                    volume=float(raw.get("volume", 0) or 0),
                    liquidity=float(raw.get("liquidity", 0) or 0),
                    token_yes=token_yes,
                    token_no=token_no,
                    price_yes=price_yes,
                    price_no=price_no,
                    raw_data=raw,
                )
                db.add(market)
            count += 1

        await db.commit()
        return count

    # ------------------------------------------------------------------ #
    #  Price snapshots
    # ------------------------------------------------------------------ #

    async def collect_price_snapshots(self, market_ids: Optional[List[str]] = None) -> int:
        """
        For each market with token IDs, fetch the current midpoint price
        and store a PriceSnapshot. Returns total snapshots saved.
        """
        async with AsyncSessionLocal() as db:
            if market_ids:
                result = await db.execute(
                    select(Market).where(Market.id.in_(market_ids), Market.token_yes.isnot(None))
                )
            else:
                result = await db.execute(
                    select(Market).where(
                        Market.active == True,
                        Market.token_yes.isnot(None),
                        Market.liquidity >= settings.MIN_LIQUIDITY_USD,
                    )
                )
            markets = result.scalars().all()

        token_ids = [m.token_yes for m in markets if m.token_yes]
        if not token_ids:
            return 0

        # Build token → market_id lookup for quick joins
        token_to_market: Dict[str, str] = {
            m.token_yes: m.id for m in markets if m.token_yes
        }

        # Batch in chunks of 50 to stay well within rate limits
        snapshots = []
        now = datetime.utcnow()
        clob_tokens: set = set()          # tokens that got a valid CLOB midpoint
        all_books: Dict[str, Dict] = {}   # token_id → {bid, ask, spread}

        for i in range(0, len(token_ids), 50):
            chunk = token_ids[i : i + 50]
            try:
                result = await self.clob.get_midpoints(chunk)
                mid_map = result if isinstance(result, dict) else {}
                for token_id, price_data in mid_map.items():
                    # API returns either a plain string/float or {"mid": "0.45"}
                    try:
                        if isinstance(price_data, dict):
                            price = float(price_data.get("mid", 0) or 0)
                        else:
                            price = float(price_data or 0)
                    except (TypeError, ValueError):
                        price = 0.0
                    if price > 0:
                        clob_tokens.add(token_id)
                        snapshots.append(PriceSnapshot(
                            token_id=token_id,
                            market_id=token_to_market.get(token_id, ""),
                            price=price,
                            timestamp=now,
                        ))
            except Exception as exc:
                logger.warning("Midpoint batch %d failed: %s", i, exc)

            # Fetch order books for the first 150 tokens (3 chunks) to get bid/ask
            # Cap here to avoid rate-limit issues on large market sets
            if i < 150:
                try:
                    books = await self.clob.get_best_prices(chunk)
                    all_books.update(books)
                except Exception as exc:
                    logger.debug("Book batch %d failed: %s", i, exc)

        if snapshots:
            async with AsyncSessionLocal() as db:
                db.add_all(snapshots)
                await db.commit()

        # Update Market.price_source / bid / ask for all markets with fresh CLOB data
        if clob_tokens:
            clob_market_ids = [
                token_to_market[t] for t in clob_tokens if t in token_to_market
            ]
            async with AsyncSessionLocal() as db:
                # Bulk mark as CLOB-priced
                await db.execute(
                    update(Market)
                    .where(Market.id.in_(clob_market_ids))
                    .values(price_source="CLOB")
                )
                # Update bid/ask for markets where we got book data
                for token_id, book_data in all_books.items():
                    market_id = token_to_market.get(token_id)
                    if market_id:
                        await db.execute(
                            update(Market)
                            .where(Market.id == market_id)
                            .values(bid=book_data.get("bid"), ask=book_data.get("ask"))
                        )
                await db.commit()
            logger.info(
                "CLOB update: %d markets marked as CLOB-priced, %d with bid/ask",
                len(clob_market_ids), len(all_books),
            )

        logger.info("Collected %d price snapshots.", len(snapshots))
        return len(snapshots)

    # ------------------------------------------------------------------ #
    #  Price history (CLOB)
    # ------------------------------------------------------------------ #

    async def fetch_price_history(self, market_id: str, interval: str = "1d") -> dict:
        """Fetch raw CLOB price history for a market token."""
        async with AsyncSessionLocal() as db:
            market = await db.get(Market, market_id)
        if not market or not market.token_yes:
            return {}
        return await self.clob.get_price_history(
            market_id=market.token_yes, interval=interval
        )

    # ------------------------------------------------------------------ #
    #  Background loop
    # ------------------------------------------------------------------ #

    async def run_forever(self):
        """Continuous collection loop — call this as a background task."""
        logger.info("DataCollector background loop started (interval=%ds).", settings.COLLECTION_INTERVAL)
        while True:
            try:
                await self.sync_markets()
                await self.collect_price_snapshots()
            except Exception as exc:
                logger.error("Collection cycle error: %s", exc, exc_info=True)
            await asyncio.sleep(settings.COLLECTION_INTERVAL)
