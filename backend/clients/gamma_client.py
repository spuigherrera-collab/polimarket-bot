"""
Gamma API Client — https://gamma-api.polymarket.com
Provides market metadata, events, categories. No authentication required.
"""
import httpx
from typing import Dict, List, Optional
from backend.config import settings


class GammaClient:
    BASE_URL = "https://gamma-api.polymarket.com"

    def __init__(self):
        self._client = httpx.AsyncClient(
            base_url=self.BASE_URL,
            timeout=settings.REQUEST_TIMEOUT,
            headers={"User-Agent": "PoliMarket-Bot/1.0"},
        )

    async def close(self):
        await self._client.aclose()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        await self.close()

    # ------------------------------------------------------------------ #
    #  Markets
    # ------------------------------------------------------------------ #

    async def get_markets(
        self,
        limit: int = 100,
        offset: int = 0,
        active: Optional[bool] = None,
        closed: Optional[bool] = None,
        tag_slug: Optional[str] = None,
        order: str = "volume",  # volume | startDate | endDate | liquidity
    ) -> List[Dict]:
        params: Dict = {"limit": limit, "offset": offset, "order": order}
        if active is not None:
            params["active"] = str(active).lower()
        if closed is not None:
            params["closed"] = str(closed).lower()
        if tag_slug:
            params["tag_slug"] = tag_slug
        resp = await self._client.get("/markets", params=params)
        resp.raise_for_status()
        return resp.json()

    async def get_market(self, market_id: str) -> dict:
        resp = await self._client.get(f"/markets/{market_id}")
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------ #
    #  Events
    # ------------------------------------------------------------------ #

    async def get_events(
        self,
        limit: int = 50,
        offset: int = 0,
        active: Optional[bool] = None,
        closed: Optional[bool] = None,
    ) -> List[Dict]:
        params: Dict = {"limit": limit, "offset": offset}
        if active is not None:
            params["active"] = str(active).lower()
        if closed is not None:
            params["closed"] = str(closed).lower()
        resp = await self._client.get("/events", params=params)
        resp.raise_for_status()
        return resp.json()

    async def get_event(self, event_id: str) -> dict:
        resp = await self._client.get(f"/events/{event_id}")
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------ #
    #  Tags / categories
    # ------------------------------------------------------------------ #

    async def get_tags(self) -> List[Dict]:
        resp = await self._client.get("/tags")
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------ #
    #  Search
    # ------------------------------------------------------------------ #

    async def search(self, query: str, limit: int = 20) -> dict:
        resp = await self._client.get(
            "/public-search", params={"query": query, "limit": limit}
        )
        resp.raise_for_status()
        return resp.json()
