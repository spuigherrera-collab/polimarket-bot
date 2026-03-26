"""
/api/paper-trading — paper trading endpoints.
"""
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from backend.services.paper_trader import PaperTrader

router = APIRouter(prefix="/api/paper-trading", tags=["paper-trading"])
_trader = PaperTrader()


# ------------------------------------------------------------------ #
#  Request schemas
# ------------------------------------------------------------------ #

class TradeRequest(BaseModel):
    market_id: str
    side: str = Field(..., pattern="^(YES|NO)$")
    action: str = Field(..., pattern="^(BUY|SELL)$")
    shares: float = Field(..., gt=0)
    portfolio: str = "default"


class SettleRequest(BaseModel):
    settlement_price: float = Field(..., ge=0, le=1)


# ------------------------------------------------------------------ #
#  Routes
# ------------------------------------------------------------------ #

@router.get("/portfolio")
async def get_portfolio(name: str = "default"):
    return await _trader.get_or_create_portfolio(name)


@router.get("/portfolio/stats")
async def portfolio_stats(name: str = "default"):
    return await _trader.get_portfolio_stats(name)


@router.post("/portfolio/reset")
async def reset_portfolio(name: str = "default"):
    return await _trader.reset_portfolio(name)


@router.post("/trade")
async def place_trade(req: TradeRequest):
    try:
        return await _trader.place_trade(
            market_id=req.market_id,
            side=req.side,
            action=req.action,
            shares=req.shares,
            portfolio_name=req.portfolio,
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc))


@router.get("/positions")
async def get_open_positions(portfolio: str = "default"):
    return await _trader.get_open_positions(portfolio)


@router.get("/trades")
async def list_trades(portfolio: str = "default", limit: int = 100):
    return await _trader.get_trades(portfolio, limit)


@router.post("/trades/{trade_id}/settle")
async def settle_trade(trade_id: int, req: SettleRequest):
    try:
        return await _trader.settle_trade(trade_id, req.settlement_price)
    except ValueError as exc:
        raise HTTPException(400, str(exc))
