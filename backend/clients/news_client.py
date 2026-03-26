"""
NewsClient — fetches news with two sources:

1. NewsAPI (https://newsapi.org) — requires NEWSAPI_KEY in .env (100 req/day free)
2. Google News RSS — free, no key required, used as automatic fallback

Strategy:
  - If NEWSAPI_KEY is configured → try NewsAPI first
  - If NewsAPI returns 0 results, errors, or key is missing → fallback to Google News RSS
  - All steps log clearly at INFO level so failures are visible in the backend console
"""
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from urllib.parse import quote_plus

import httpx

from backend.config import settings

logger = logging.getLogger(__name__)

_NEWSAPI_BASE = "https://newsapi.org/v2"
_GOOGLE_NEWS_RSS = "https://news.google.com/rss/search"

_STOP = frozenset({
    "will", "the", "a", "an", "be", "is", "are", "was", "were", "have",
    "has", "had", "do", "does", "did", "can", "could", "would", "should",
    "may", "might", "shall", "to", "of", "in", "on", "at", "by", "for",
    "with", "about", "above", "after", "before", "during", "over", "under",
    "between", "through", "this", "that", "these", "those", "it", "its",
    "their", "what", "when", "where", "who", "which", "how", "why",
    "end", "finish", "reach", "hit", "go", "get", "make", "take",
    "more", "than", "from", "into", "or", "and", "not", "no", "yes",
})


class NewsClient:

    def __init__(self) -> None:
        self._http: Optional[httpx.AsyncClient] = None

    @property
    def _client(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            self._http = httpx.AsyncClient(
                timeout=settings.REQUEST_TIMEOUT,
                follow_redirects=True,
            )
        return self._http

    async def close(self) -> None:
        if self._http and not self._http.is_closed:
            await self._http.aclose()

    # ------------------------------------------------------------------ #
    #  Public API
    # ------------------------------------------------------------------ #

    async def search_news(
        self,
        query: str,
        days_back: int = 7,
        max_results: int = 5,
    ) -> List[Dict]:
        """
        Search for news relevant to *query*.  Returns [] on complete failure.

        Each dict: {title, source, url, published_at}
        """
        keywords = self._extract_keywords(query)
        if not keywords:
            logger.info("Noticias: sin palabras clave para '%s'", query[:60])
            return []

        logger.info("Noticias — buscando: '%s'  (keywords: '%s')", query[:70], keywords)

        # ── 1. NewsAPI (if key configured) ──────────────────────────────
        if settings.NEWSAPI_KEY:
            articles = await self._search_newsapi(keywords, days_back, max_results, query)
            if articles:
                return articles
            logger.info("NewsAPI: sin resultados — intentando Google News RSS")
        else:
            logger.info("NewsAPI: NEWSAPI_KEY no configurada — usando Google News RSS")

        # ── 2. Google News RSS (always available, no key) ───────────────
        return await self._search_google_rss(keywords, max_results, query)

    # ------------------------------------------------------------------ #
    #  NewsAPI
    # ------------------------------------------------------------------ #

    async def _search_newsapi(
        self, keywords: str, days_back: int, max_results: int, original_query: str
    ) -> List[Dict]:
        from_date = (datetime.utcnow() - timedelta(days=days_back)).strftime("%Y-%m-%d")
        params = {
            "q": keywords,
            "from": from_date,
            "sortBy": "relevancy",
            "pageSize": max_results,
            "language": "en",
            "apiKey": settings.NEWSAPI_KEY,
        }
        try:
            resp = await self._client.get(f"{_NEWSAPI_BASE}/everything", params=params)
            data = resp.json()

            if resp.status_code != 200:
                error_code = data.get("code", "")
                error_msg  = data.get("message", resp.text[:150])
                logger.warning(
                    "NewsAPI error %d [%s]: %s",
                    resp.status_code, error_code, error_msg,
                )
                return []

            raw = data.get("articles", [])
            articles = [
                {
                    "title": a.get("title", ""),
                    "source": (a.get("source") or {}).get("name", ""),
                    "url": a.get("url", ""),
                    "published_at": a.get("publishedAt", ""),
                }
                for a in raw
                if a.get("title") and "[Removed]" not in (a.get("title") or "")
            ]

            logger.info(
                "NewsAPI: %d artículo(s) encontrado(s) para '%s'",
                len(articles), keywords,
            )
            return articles

        except Exception as exc:
            logger.warning("NewsAPI: fallo de conexión — %s", exc)
            return []

    # ------------------------------------------------------------------ #
    #  Google News RSS fallback
    # ------------------------------------------------------------------ #

    async def _search_google_rss(
        self, keywords: str, max_results: int, original_query: str
    ) -> List[Dict]:
        url = f"{_GOOGLE_NEWS_RSS}?q={quote_plus(keywords)}&hl=en-US&gl=US&ceid=US:en"
        try:
            resp = await self._client.get(url)
            if resp.status_code != 200:
                logger.warning(
                    "Google News RSS: error %d para '%s'",
                    resp.status_code, keywords,
                )
                return []

            articles = self._parse_rss(resp.text, max_results)
            logger.info(
                "Google News RSS: %d artículo(s) encontrado(s) para '%s'",
                len(articles), keywords,
            )
            return articles

        except Exception as exc:
            logger.warning("Google News RSS: fallo de conexión — %s", exc)
            return []

    def _parse_rss(self, xml_text: str, max_results: int) -> List[Dict]:
        """Parse an RSS feed and return up to max_results article dicts."""
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError as exc:
            logger.warning("RSS: error de parseo XML — %s", exc)
            return []

        articles = []
        for item in root.findall(".//item"):
            if len(articles) >= max_results:
                break

            title = item.findtext("title") or ""
            link  = item.findtext("link")  or ""
            pub   = item.findtext("pubDate") or ""

            source_el = item.find("source")
            source = (source_el.text or "") if source_el is not None else ""

            # Google News appends " - Source Name" to every title — strip it
            clean_title = re.sub(r"\s*[-–]\s*[^-–]+$", "", title).strip() or title

            if not clean_title or "[Removed]" in clean_title:
                continue

            articles.append({
                "title": clean_title,
                "source": source,
                "url": link,
                "published_at": pub,   # RFC 2822 format, handled downstream
            })

        return articles

    # ------------------------------------------------------------------ #
    #  Helpers
    # ------------------------------------------------------------------ #

    def _extract_keywords(self, question: str) -> str:
        """Return the 5 most informative words from a market question."""
        cleaned = re.sub(r"[^\w\s]", " ", question.lower())
        words = [w for w in cleaned.split() if w not in _STOP and len(w) > 3]
        return " ".join(words[:5])
