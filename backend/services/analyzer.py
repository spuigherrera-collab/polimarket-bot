"""
Analyzer — detects trading opportunities from stored price data.

Strategies implemented:
  1. sum_mispricing      — YES + NO prices don't sum to 1.0 (immediate edge)
  2. extreme_probability — price >95% or <5% (potential mean-reversion edge)
  3. mispricing          — price deviates from 24h moving average (needs snapshots)
  4. momentum            — sustained price trend (needs snapshots)
  5. mean_reversion      — price > 2σ from historical mean (needs snapshots)
"""
import logging
from datetime import datetime, timedelta
from statistics import mean, stdev
from typing import Dict, List, Optional

from sqlalchemy import select, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.models import Market, PriceSnapshot, Opportunity, NewsArticle
from backend.db.database import AsyncSessionLocal
from backend.config import settings

logger = logging.getLogger(__name__)


def _parse_date(value: str) -> Optional[datetime]:
    """
    Parse a date string from either:
      - ISO 8601 (NewsAPI): "2026-03-26T12:00:00Z"
      - RFC 2822 (RSS):     "Thu, 26 Mar 2026 12:00:00 GMT"
    Returns a naive UTC datetime or None on failure.
    """
    if not value:
        return None
    # ISO 8601
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).replace(tzinfo=None)
    except ValueError:
        pass
    # RFC 2822 (email/RSS format)
    try:
        from email.utils import parsedate_to_datetime
        return parsedate_to_datetime(value).replace(tzinfo=None)
    except Exception:
        return None


class Analyzer:

    def __init__(self) -> None:
        self._news_client = None
        self._sentiment_svc = None

    def _news(self):
        if self._news_client is None:
            from backend.clients.news_client import NewsClient
            self._news_client = NewsClient()
        return self._news_client

    def _sentiment(self):
        if self._sentiment_svc is None:
            from backend.services.sentiment_analyzer import SentimentAnalyzer
            self._sentiment_svc = SentimentAnalyzer()
        return self._sentiment_svc

    # ------------------------------------------------------------------ #
    #  Public entry point
    # ------------------------------------------------------------------ #

    async def run_analysis(self) -> int:
        """
        Analyse all active markets. Persist new Opportunity rows.
        Returns the number of opportunities found.
        """
        async with AsyncSessionLocal() as db:
            markets = await self._get_active_markets(db)
            total = 0
            for market in markets:
                opportunities = await self._analyse_market(db, market)
                db.add_all(opportunities)
                total += len(opportunities)
            await db.commit()
        logger.info("Analysis complete — %d opportunities detected.", total)
        return total

    # ------------------------------------------------------------------ #
    #  Market-level analysis
    # ------------------------------------------------------------------ #

    async def _analyse_market(self, db: AsyncSession, market: Market) -> List[Opportunity]:
        if not self._is_valid_market(market):
            return []

        found: List[Opportunity] = []

        # --- Snapshot-independent strategies (work immediately from stored prices) ---
        opp = self._check_sum_mispricing(market)
        if opp:
            found.append(opp)

        opp = self._check_extreme_probability(market)
        if opp:
            found.append(opp)

        # --- Snapshot-based strategies (require historical data) ---
        snapshots = await self._get_snapshots(db, market.id, hours=48)
        if len(snapshots) >= 10:
            prices = [s.price for s in snapshots]
            latest = prices[-1]

            opp = self._check_mispricing(market, prices, latest)
            if opp:
                found.append(opp)

            opp = self._check_momentum(market, prices, latest)
            if opp:
                found.append(opp)

            opp = self._check_mean_reversion(market, prices, latest)
            if opp:
                found.append(opp)

        return found

    # ------------------------------------------------------------------ #
    #  Strategies
    # ------------------------------------------------------------------ #

    def _is_valid_market(self, market: Market) -> bool:
        """Reject markets with bad data: zero prices, bad sum, or expired."""
        yes, no = market.price_yes, market.price_no
        if yes is None or no is None:
            return False
        # Ignore near-zero / already-resolved prices
        if yes < 0.005 or no < 0.005:
            return False
        # YES + NO must be between 90% and 110%
        total = yes + no
        if not (0.90 <= total <= 1.10):
            return False
        return True

    def _compute_quality(self, edge: float, confidence: float, liquidity: float) -> str:
        if edge >= 0.03 and confidence >= 0.5 and liquidity >= 5000:
            return "Alta"
        if edge >= 0.02 and confidence >= 0.3:
            return "Media"
        return "Baja"

    def _compute_reliability_score(
        self,
        price_source: Optional[str],
        volume: float,
        news_count: int,
        days_left: Optional[int],
    ) -> int:
        """
        0–100 score indicating how trustworthy the opportunity data is.
        Weights: price source 40%, volume 30%, news coverage 15%, time to expiry 15%.
        """
        src = (price_source or "Gamma").upper()
        src_score = 100 if src == "CLOB" else 70

        if volume >= 100_000:
            vol_score = 100
        elif volume >= 10_000:
            vol_score = 70
        elif volume >= 1_000:
            vol_score = 40
        else:
            vol_score = 20

        if news_count >= 10:
            news_score = 100
        elif news_count >= 5:
            news_score = 70
        else:
            news_score = 40

        if days_left is None or days_left >= 30:
            day_score = 100
        elif days_left >= 7:
            day_score = 70
        else:
            day_score = 40

        return round(0.40 * src_score + 0.30 * vol_score + 0.15 * news_score + 0.15 * day_score)

    def _check_sum_mispricing(self, market: Market) -> Optional[Opportunity]:
        """Flag when YES + NO don't sum to 1.0 — the spread is free edge."""
        yes = market.price_yes
        no = market.price_no
        if yes is None or no is None or yes <= 0 or no <= 0:
            return None

        total = yes + no
        spread = total - 1.0
        # Use a tighter threshold here — even 2% spread is meaningful
        if abs(spread) < 0.02:
            return None

        # Normalise to find fair prices
        fair_yes = round(yes / total, 4)
        fair_no  = round(no  / total, 4)
        edge_yes = fair_yes - yes   # positive → YES underpriced
        edge_no  = fair_no  - no    # positive → NO underpriced

        if abs(edge_yes) >= abs(edge_no):
            side, current, fair, edge = ("YES" if edge_yes > 0 else "NO"), yes, fair_yes, abs(edge_yes)
        else:
            side, current, fair, edge = ("NO" if edge_no > 0 else "YES"), no, fair_no, abs(edge_no)

        confidence = round(min(abs(spread) / 0.20, 1.0), 3)
        return Opportunity(
            market_id=market.id,
            opportunity_type="sum_mispricing",
            side=side,
            current_price=current,
            fair_price=fair,
            edge=round(edge, 4),
            confidence=confidence,
            notes=f"YES({yes:.3f})+NO({no:.3f})={total:.3f} ≠ 1.0 (spread {spread:+.3f})",
        )

    def _check_extreme_probability(self, market: Market) -> Optional[Opportunity]:
        """Flag markets priced >95% or <5% as potential contrarian opportunities.

        Edge is measured as the implied return vs the boundary — not vs threshold —
        so we skip the global OPPORTUNITY_THRESHOLD check and use 0.01 as minimum.
        """
        yes = market.price_yes
        if yes is None:
            return None

        EXTREME_HIGH = 0.95
        EXTREME_LOW  = 0.05
        MIN_EDGE     = 0.01   # 1% minimum edge for this strategy

        if yes > EXTREME_HIGH:
            # Contrarian: bet NO against an overconfident market
            # Edge = how far above the extreme boundary the price sits
            edge = round(yes - EXTREME_HIGH, 4)
            if edge < MIN_EDGE:
                return None
            # Confidence scales with how extreme: 0 at 95%, 1 at 100%
            confidence = round(min(edge / 0.05, 1.0), 3)
            return Opportunity(
                market_id=market.id,
                opportunity_type="extreme_probability",
                side="NO",
                current_price=yes,
                fair_price=EXTREME_HIGH,
                edge=edge,
                confidence=confidence,
                notes=f"YES at {yes:.1%} — extreme high, contrarian NO opportunity",
            )

        if yes < EXTREME_LOW:
            # Contrarian: bet YES against an overly pessimistic market
            # Edge = how far below the extreme boundary the price sits
            edge = round(EXTREME_LOW - yes, 4)
            if edge < MIN_EDGE:
                return None
            confidence = round(min(edge / 0.05, 1.0), 3)
            return Opportunity(
                market_id=market.id,
                opportunity_type="extreme_probability",
                side="YES",
                current_price=yes,
                fair_price=EXTREME_LOW,
                edge=edge,
                confidence=confidence,
                notes=f"YES at {yes:.1%} — extreme low, contrarian YES opportunity",
            )

        return None

    def _check_mispricing(self, market: Market, prices: List[float], latest: float) -> Optional[Opportunity]:
        """Flag if price deviates > threshold from 24h moving average."""
        avg_24h = mean(prices[-288:]) if len(prices) >= 288 else mean(prices)  # ~5min snapshots
        edge = latest - avg_24h

        if abs(edge) < settings.OPPORTUNITY_THRESHOLD:
            return None

        side = "NO" if edge > 0 else "YES"   # price too high → bet NO; too low → bet YES
        confidence = min(abs(edge) / 0.20, 1.0)   # saturates at 20% deviation

        return Opportunity(
            market_id=market.id,
            opportunity_type="mispricing",
            side=side,
            current_price=latest,
            fair_price=avg_24h,
            edge=abs(edge),
            confidence=round(confidence, 3),
            notes=f"Price {latest:.3f} vs 24h MA {avg_24h:.3f} (edge {edge:+.3f})",
        )

    def _check_momentum(self, market: Market, prices: List[float], latest: float) -> Optional[Opportunity]:
        """Flag sustained upward/downward trend over last N snapshots."""
        window = prices[-12:] if len(prices) >= 12 else prices  # ~1h of 5min snapshots
        if len(window) < 4:
            return None

        deltas = [window[i + 1] - window[i] for i in range(len(window) - 1)]
        positive = sum(1 for d in deltas if d > 0)
        negative = sum(1 for d in deltas if d < 0)
        total = len(deltas)

        momentum_ratio = max(positive, negative) / total
        if momentum_ratio < 0.75:
            return None

        direction = "up" if positive > negative else "down"
        edge = abs(latest - window[0])
        if edge < settings.OPPORTUNITY_THRESHOLD:
            return None

        side = "YES" if direction == "up" else "NO"
        confidence = round((momentum_ratio - 0.75) / 0.25, 3)   # 0–1 over [75%,100%]

        return Opportunity(
            market_id=market.id,
            opportunity_type="momentum",
            side=side,
            current_price=latest,
            fair_price=latest + (edge if direction == "up" else -edge),
            edge=edge,
            confidence=confidence,
            notes=f"Momentum {direction} ({positive}/{total} up, {negative}/{total} down)",
        )

    def _check_mean_reversion(self, market: Market, prices: List[float], latest: float) -> Optional[Opportunity]:
        """Flag if price is > 2 std devs from long-run mean."""
        if len(prices) < 20:
            return None
        mu = mean(prices)
        sigma = stdev(prices)
        if sigma < 0.001:
            return None

        z = (latest - mu) / sigma
        if abs(z) < 2.0:
            return None

        side = "YES" if z < 0 else "NO"   # below mean → buy YES; above → buy NO
        edge = abs(latest - mu)
        confidence = round(min((abs(z) - 2.0) / 2.0, 1.0), 3)

        return Opportunity(
            market_id=market.id,
            opportunity_type="mean_reversion",
            side=side,
            current_price=latest,
            fair_price=round(mu, 4),
            edge=round(edge, 4),
            confidence=confidence,
            notes=f"Z-score {z:.2f} (mean {mu:.3f}, σ {sigma:.3f})",
        )

    # ------------------------------------------------------------------ #
    #  Sentiment enrichment
    # ------------------------------------------------------------------ #

    async def enrich_with_sentiment(self) -> int:
        """
        For each recent opportunity that hasn't been sentiment-analysed yet,
        fetch news via NewsAPI and run Claude on each article.
        Caps at settings.SENTIMENT_MAX_MARKETS_PER_RUN to protect API quota.
        Returns the number of opportunities enriched.
        """
        since = datetime.utcnow() - timedelta(hours=24)

        # Load unanalysed opportunities (no sentiment_label yet)
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(
                    Opportunity.id,
                    Opportunity.market_id,
                    Opportunity.confidence,
                    Opportunity.side,
                    Market.question,
                    Market.end_date,
                    Market.category,
                )
                .join(Market, Opportunity.market_id == Market.id)
                .where(
                    Opportunity.detected_at >= since,
                    Opportunity.sentiment_label == None,  # noqa: E711
                )
                .limit(settings.SENTIMENT_MAX_MARKETS_PER_RUN)
            )
            rows = result.all()

        logger.info("Enriquecimiento de sentimiento: %d oportunidad(es) pendiente(s).", len(rows))
        enriched = 0
        for opp_id, market_id, price_conf, side, question, end_date, category in rows:
            try:
                logger.info("Sentimiento — procesando opp #%d: '%s'", opp_id, question[:70])
                sentiment = await self._fetch_and_analyze(
                    market_id, question, side, end_date=end_date, category=category
                )

                adj_conf = self._sentiment().compute_adjusted_confidence(
                    price_conf, sentiment["score"]
                )

                async with AsyncSessionLocal() as db:
                    opp = await db.get(Opportunity, opp_id)
                    if opp:
                        opp.news_count = sentiment["news_count"]
                        opp.sentiment_label = sentiment["label"]
                        opp.sentiment_score = sentiment["score"]
                        opp.adjusted_confidence = adj_conf
                        await db.commit()

                enriched += 1
            except Exception as exc:
                logger.error("Sentiment enrichment failed for opp %d: %s", opp_id, exc)

        logger.info("Sentiment enrichment complete — %d opportunities updated.", enriched)
        return enriched

    async def _fetch_and_analyze(
        self,
        market_id: str,
        question: str,
        side: str,
        end_date: Optional[datetime] = None,
        category: Optional[str] = None,
    ) -> Dict:
        """
        Fetch news for *market_id* (or reuse cached articles within the cache
        window), run Claude on each, and return aggregated sentiment dict.
        """
        cache_cutoff = datetime.utcnow() - timedelta(hours=settings.NEWS_CACHE_HOURS)

        # Check for cached articles
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(NewsArticle)
                .where(
                    NewsArticle.market_id == market_id,
                    NewsArticle.fetched_at >= cache_cutoff,
                )
                .order_by(NewsArticle.published_at.desc())
            )
            cached = result.scalars().all()

        if cached:
            articles_for_agg = [
                {
                    "sentiment_direction": a.sentiment_direction,
                    "sentiment_confidence": a.sentiment_confidence,
                }
                for a in cached
            ]
            return self._sentiment().aggregate_sentiment(articles_for_agg, side)

        # Nothing cached — fetch from NewsAPI / RSS
        raw_articles = await self._news().search_news(
            question,
            days_back=7,
            max_results=settings.NEWS_MAX_PER_MARKET,
            category=category or "",
        )

        if not raw_articles:
            logger.info("Sentimiento — sin noticias para '%s', saltando análisis.", question[:60])
            return self._sentiment().aggregate_sentiment([], side)

        logger.info(
            "Sentimiento — analizando %d noticia(s) con Claude para '%s'",
            len(raw_articles), question[:60],
        )

        articles_for_agg: List[Dict] = []
        for item in raw_articles:
            analysis = await self._sentiment().analyze_article(question, item["title"], end_date=end_date)
            logger.info(
                "  → '%s' | %s (conf %d%%) — %s",
                item["title"][:60],
                analysis["direction"],
                analysis["confidence"],
                analysis["summary"][:80],
            )

            pub_at: Optional[datetime] = None
            if item.get("published_at"):
                pub_at = _parse_date(item["published_at"])

            async with AsyncSessionLocal() as db:
                db.add(NewsArticle(
                    market_id=market_id,
                    title=item["title"],
                    source=item.get("source", ""),
                    url=item.get("url", ""),
                    published_at=pub_at,
                    sentiment_direction=analysis["direction"],
                    sentiment_confidence=analysis["confidence"],
                    sentiment_summary=analysis["summary"],
                    analyzed_at=datetime.utcnow(),
                ))
                await db.commit()

            articles_for_agg.append({
                "sentiment_direction": analysis["direction"],
                "sentiment_confidence": analysis["confidence"],
            })

        agg = self._sentiment().aggregate_sentiment(articles_for_agg, side)
        logger.info(
            "Sentimiento agregado para '%s': %s (score %.2f, %d noticias)",
            question[:60], agg["label"], agg["score"], agg["news_count"],
        )
        return agg

    async def get_market_news(self, market_id: str) -> List[Dict]:
        """Return stored news articles for a market, newest first."""
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(NewsArticle)
                .where(NewsArticle.market_id == market_id)
                .order_by(NewsArticle.published_at.desc())
                .limit(10)
            )
            articles = result.scalars().all()

        return [
            {
                "id": a.id,
                "title": a.title,
                "source": a.source,
                "url": a.url,
                "published_at": a.published_at.isoformat() if a.published_at else None,
                "sentiment_direction": a.sentiment_direction,
                "sentiment_confidence": a.sentiment_confidence,
                "sentiment_summary": a.sentiment_summary,
            }
            for a in articles
        ]

    # ------------------------------------------------------------------ #
    #  DB helpers
    # ------------------------------------------------------------------ #

    async def _get_active_markets(self, db: AsyncSession) -> List[Market]:
        now = datetime.utcnow()
        result = await db.execute(
            select(Market).where(
                Market.active == True,
                Market.closed == False,
                Market.liquidity >= 1000.0,
                Market.volume > 0,   # exclude truly dead/untraded markets
                or_(Market.end_date == None, Market.end_date > now),
            )
        )
        return result.scalars().all()

    async def _get_snapshots(self, db: AsyncSession, market_id: str, hours: int = 48) -> List[PriceSnapshot]:
        since = datetime.utcnow() - timedelta(hours=hours)
        result = await db.execute(
            select(PriceSnapshot)
            .where(and_(
                PriceSnapshot.market_id == market_id,
                PriceSnapshot.timestamp >= since,
            ))
            .order_by(PriceSnapshot.timestamp)
        )
        return result.scalars().all()

    # ------------------------------------------------------------------ #
    #  Summary query
    # ------------------------------------------------------------------ #

    # Esports / daily noise keywords — markets too volatile or already resolved
    _NOISE_KEYWORDS = (
        "total kills", "odd/even", "odd-even", "first blood",
        "rounds played", "pistol round", "kills?", "map 1:", "map 2:", "map 3:",
    )

    async def get_recent_opportunities(self, hours: int = 24, limit: int = 50) -> List[Dict]:
        since = datetime.utcnow() - timedelta(hours=hours)
        now = datetime.utcnow()
        min_expiry = now + timedelta(days=3)   # must have at least 3 days of runway

        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(
                    Opportunity,
                    Market.question, Market.liquidity, Market.end_date,
                    Market.price_yes, Market.price_no,
                    Market.volume, Market.bid, Market.ask, Market.price_source,
                    Market.category,
                )
                .join(Market, Opportunity.market_id == Market.id)
                .where(
                    Opportunity.detected_at >= since,
                    # Markets with no end_date are long-running (keep them).
                    # Markets with end_date must expire at least 3 days from now.
                    or_(Market.end_date == None, Market.end_date > min_expiry),
                    # Exclude near-zero / already-resolved prices
                    Market.price_yes >= 0.005,
                    Market.price_no  >= 0.005,
                    Market.price_yes <= 0.995,
                    Market.price_no  <= 0.995,
                    # Require meaningful liquidity
                    Market.liquidity >= 1000,
                )
                .order_by(Opportunity.edge.desc())
                .limit(limit * 4)   # fetch extra to survive noise filter
            )
            rows = result.all()

        items = []
        for opp, question, liquidity, end_date, price_yes, price_no, \
                volume, bid, ask, price_source, category in rows:
            # Exclude esports / daily noise markets
            q_lower = (question or "").lower()
            if any(kw in q_lower for kw in self._NOISE_KEYWORDS):
                continue

            quality = self._compute_quality(opp.edge, opp.confidence, liquidity or 0)
            # Only surface actionable opportunities
            if quality == "Baja":
                continue

            # Compute days until expiry for the warning badge
            days_left: Optional[int] = None
            if end_date is not None:
                delta = end_date - now
                days_left = max(0, delta.days)

            # Determine effective price source
            # Snapshot-based strategies use CLOB prices; others use Gamma metadata
            _snapshot_types = ("mispricing", "momentum", "mean_reversion")
            effective_source = (
                price_source
                or ("CLOB" if opp.opportunity_type in _snapshot_types else "Gamma")
            )

            # Edge > 25% is almost always a data error — flag it but keep it
            suspicious = opp.edge > 0.25

            # Bid/ask spread (only available when CLOB book data was fetched)
            spread = round(ask - bid, 4) if bid is not None and ask is not None else None

            news_cnt = opp.news_count or 0
            reliability = self._compute_reliability_score(
                effective_source, volume or 0, news_cnt, days_left
            )

            items.append({
                "id": opp.id,
                "market_id": opp.market_id,
                "question": question,
                "type": opp.opportunity_type,
                "side": opp.side,
                "current_price": opp.current_price,
                "fair_price": opp.fair_price,
                "edge": opp.edge,
                "confidence": opp.confidence,
                "quality": quality,
                "days_until_expiry": days_left,
                "notes": opp.notes,
                "detected_at": opp.detected_at.isoformat(),
                "acted_on": opp.acted_on,
                # Price data provenance
                "price_source": effective_source,
                "bid": bid,
                "ask": ask,
                "spread": spread,
                "volume": volume or 0,
                "suspicious_edge": suspicious,
                "reliability_score": reliability,
                # Sentiment fields (null until enrich_with_sentiment runs)
                "news_count": news_cnt,
                "sentiment_label": opp.sentiment_label,
                "sentiment_score": opp.sentiment_score,
                "adjusted_confidence": opp.adjusted_confidence,
            })
            if len(items) >= limit:
                break

        # Deduplicate: one entry per market, keeping the highest-edge opportunity
        best: Dict[str, dict] = {}
        for item in items:
            mid = item["market_id"]
            if mid not in best or item["edge"] > best[mid]["edge"]:
                best[mid] = item

        quality_order = {"Alta": 0, "Media": 1, "Baja": 2}
        deduped = sorted(best.values(), key=lambda x: (quality_order[x["quality"]], -x["edge"]))
        return deduped
