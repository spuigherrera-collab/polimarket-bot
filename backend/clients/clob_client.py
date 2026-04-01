"""
CLOB API Client — https://clob.polymarket.com
Provides real-time prices, order books, and trade history. No auth needed for read-only endpoints.
"""
import httpx
import logging
from typing import Dict, List, Optional
from backend.config import settings

logger = logging.getLogger(__name__)


class ClobClient:
    BASE_URL = "https://clob.polymarket.com"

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
    #  Prices
    # ------------------------------------------------------------------ #

    async def get_price(self, token_id: str, side: str = "buy") -> dict:
        """Get best bid or ask for a single token. side: 'buy' | 'sell'"""
        resp = await self._client.get(
            "/price", params={"token_id": token_id, "side": side}
        )
        resp.raise_for_status()
        return resp.json()

    async def get_prices(self, params_list: List[Dict]) -> List[Dict]:
        """Bulk price fetch. params_list: [{"token_id": ..., "side": ...}, ...]"""
        resp = await self._client.post("/prices", json=params_list)
        resp.raise_for_status()
        return resp.json()

    async def get_midpoint(self, token_id: str) -> dict:
        """Midpoint price (average of best bid and ask)."""
        resp = await self._client.get("/midpoint", params={"token_id": token_id})
        resp.raise_for_status()
        return resp.json()

    async def get_midpoints(self, token_ids: List[str]) -> Dict:
        """Bulk midpoints. Body must be a flat list per the CLOB API spec."""
        payload = [{"token_id": t} for t in token_ids]
        logger.debug("POST /midpoints payload: %s", payload)
        resp = await self._client.post("/midpoints", json=payload)
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------ #
    #  Order book
    # ------------------------------------------------------------------ #

    async def get_order_book(self, token_id: str) -> dict:
        """Full order book (bids + asks) for a token."""
        resp = await self._client.get("/book", params={"token_id": token_id})
        resp.raise_for_status()
        return resp.json()

    async def get_order_books(self, token_ids: List[str]) -> List[Dict]:
        """Bulk order books. Body must be a flat list per the CLOB API spec."""
        payload = [{"token_id": t} for t in token_ids]
        logger.debug("POST /books payload: %s", payload)
        resp = await self._client.post("/books", json=payload)
        resp.raise_for_status()
        return resp.json()

    async def get_best_prices(self, token_ids: List[str]) -> Dict:
        """
        Fetch order books in bulk and extract best bid/ask per token.
        Returns {token_id: {"bid": float, "ask": float, "spread": float}}
        Returns empty dict on any failure (callers treat bid/ask as optional).
        """
        payload = [{"token_id": t} for t in token_ids]
        try:
            resp = await self._client.post("/books", json=payload)
            resp.raise_for_status()
            books = resp.json()
        except Exception as exc:
            logger.debug("CLOB /books failed: %s", exc)
            return {}

        result: Dict = {}
        for book in (books if isinstance(books, list) else []):
            token_id = book.get("asset_id") or book.get("token_id", "")
            if not token_id:
                continue
            bids = book.get("bids") or []
            asks = book.get("asks") or []
            try:
                best_bid = max((float(b["price"]) for b in bids if b.get("price")), default=None)
                best_ask = min((float(a["price"]) for a in asks if a.get("price")), default=None)
                if best_bid is not None and best_ask is not None:
                    result[token_id] = {
                        "bid": round(best_bid, 4),
                        "ask": round(best_ask, 4),
                        "spread": round(best_ask - best_bid, 4),
                    }
            except (TypeError, ValueError, KeyError):
                continue
        logger.debug("CLOB best prices: %d tokens resolved", len(result))
        return result

    # ------------------------------------------------------------------ #
    #  Price history
    # ------------------------------------------------------------------ #

    async def get_price_history(
        self,
        market_id: str,
        interval: Optional[str] = None,  # 1m | 5m | 1h | 6h | 1d | 1w | 1mo
        start_ts: Optional[int] = None,
        end_ts: Optional[int] = None,
        fidelity: int = 60,            # seconds between data points
    ) -> dict:
        """Historical price data for a market token."""
        params: Dict = {"market": market_id, "fidelity": fidelity}
        if interval:
            params["interval"] = interval
        if start_ts:
            params["startTs"] = start_ts
        if end_ts:
            params["endTs"] = end_ts
        resp = await self._client.get("/prices-history", params=params)
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------ #
    #  Trades
    # ------------------------------------------------------------------ #

    async def get_trades(
        self,
        market_id: Optional[str] = None,
        token_id: Optional[str] = None,
        limit: int = 100,
        before: Optional[int] = None,   # cursor timestamp
    ) -> List[Dict]:
        """Recent trades for a market or token."""
        params: Dict = {"limit": limit}
        if market_id:
            params["market"] = market_id
        if token_id:
            params["token_id"] = token_id
        if before:
            params["before"] = before
        resp = await self._client.get("/trades", params=params)
        resp.raise_for_status()
        return resp.json()

    # ------------------------------------------------------------------ #
    #  Markets list (CLOB)
    # ------------------------------------------------------------------ #

    async def get_markets(self, next_cursor: Optional[str] = None) -> dict:
        """Paginated list of markets from the CLOB."""
        params = {}
        if next_cursor:
            params["next_cursor"] = next_cursor
        resp = await self._client.get("/markets", params=params)
        resp.raise_for_status()
        return resp.json()
