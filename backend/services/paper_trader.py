"""
PaperTrader — simulates placing and settling bets without real money.
"""
import logging
from datetime import datetime
from typing import Dict, List

from sqlalchemy import select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.models import PaperPortfolio, PaperTrade, Market
from backend.db.database import AsyncSessionLocal
from backend.config import settings

logger = logging.getLogger(__name__)


class PaperTrader:

    # ------------------------------------------------------------------ #
    #  Portfolio management
    # ------------------------------------------------------------------ #

    async def get_or_create_portfolio(self, name: str = "default") -> dict:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(PaperPortfolio).where(PaperPortfolio.name == name)
            )
            portfolio = result.scalar_one_or_none()
            if not portfolio:
                portfolio = PaperPortfolio(
                    name=name,
                    balance=settings.PAPER_TRADING_INITIAL_BALANCE,
                    initial_balance=settings.PAPER_TRADING_INITIAL_BALANCE,
                )
                db.add(portfolio)
                await db.commit()
                await db.refresh(portfolio)
        return self._portfolio_to_dict(portfolio)

    async def reset_portfolio(self, name: str = "default") -> dict:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(PaperPortfolio).where(PaperPortfolio.name == name)
            )
            portfolio = result.scalar_one_or_none()
            if portfolio:
                await db.delete(portfolio)
                await db.commit()
        return await self.get_or_create_portfolio(name)

    # ------------------------------------------------------------------ #
    #  Trading
    # ------------------------------------------------------------------ #

    async def place_trade(
        self,
        market_id: str,
        side: str,           # "YES" | "NO"
        action: str,         # "BUY" | "SELL"
        shares: float,
        portfolio_name: str = "default",
    ) -> dict:
        """
        Simulate placing a trade at the current market price.
        Returns the trade record or raises ValueError on insufficient funds.
        """
        async with AsyncSessionLocal() as db:
            # Load market
            market = await db.get(Market, market_id)
            if not market:
                raise ValueError(f"Market {market_id} not found.")

            price = market.price_yes if side == "YES" else market.price_no
            if price is None:
                raise ValueError(f"No price available for market {market_id} side {side}.")

            cost = round(shares * price, 6)

            # Load portfolio
            result = await db.execute(
                select(PaperPortfolio).where(PaperPortfolio.name == portfolio_name)
            )
            portfolio = result.scalar_one_or_none()
            if not portfolio:
                portfolio = PaperPortfolio(
                    name=portfolio_name,
                    balance=settings.PAPER_TRADING_INITIAL_BALANCE,
                    initial_balance=settings.PAPER_TRADING_INITIAL_BALANCE,
                )
                db.add(portfolio)
                await db.flush()

            if action == "BUY" and portfolio.balance < cost:
                raise ValueError(
                    f"Insufficient balance: need ${cost:.2f}, have ${portfolio.balance:.2f}."
                )

            # Deduct or credit balance
            if action == "BUY":
                portfolio.balance = round(portfolio.balance - cost, 6)
            else:
                portfolio.balance = round(portfolio.balance + cost, 6)

            trade = PaperTrade(
                portfolio_id=portfolio.id,
                market_id=market_id,
                market_question=market.question,
                side=side,
                action=action,
                shares=shares,
                price=price,
                cost=cost,
            )
            db.add(trade)
            await db.commit()
            await db.refresh(trade)

        logger.info("Paper trade: %s %s %.2f shares @ %.4f on %s", action, side, shares, price, market_id)
        return self._trade_to_dict(trade)

    # ------------------------------------------------------------------ #
    #  Settlement
    # ------------------------------------------------------------------ #

    async def settle_trade(self, trade_id: int, settlement_price: float) -> dict:
        """
        Mark a trade as settled at a given resolution price (0 or 1).
        Computes PnL and returns updated trade.
        """
        async with AsyncSessionLocal() as db:
            trade = await db.get(PaperTrade, trade_id)
            if not trade:
                raise ValueError(f"Trade {trade_id} not found.")
            if trade.settled:
                raise ValueError(f"Trade {trade_id} already settled.")

            pnl = (settlement_price - trade.price) * trade.shares
            if trade.action == "SELL":
                pnl = -pnl

            trade.settled = True
            trade.settlement_price = settlement_price
            trade.pnl = round(pnl, 6)

            # Credit PnL to portfolio
            result = await db.execute(
                select(PaperPortfolio).where(PaperPortfolio.id == trade.portfolio_id)
            )
            portfolio = result.scalar_one_or_none()
            if portfolio and pnl > 0:
                portfolio.balance = round(portfolio.balance + pnl, 6)

            await db.commit()
            await db.refresh(trade)

        return self._trade_to_dict(trade)

    # ------------------------------------------------------------------ #
    #  Queries
    # ------------------------------------------------------------------ #

    async def get_open_positions(self, portfolio_name: str = "default") -> List[Dict]:
        """Return open BUY trades enriched with current market prices (LEFT JOIN so
        positions appear even if the market row is missing from the local DB)."""
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(PaperTrade, Market.price_yes, Market.price_no)
                .outerjoin(Market, PaperTrade.market_id == Market.id)
                .join(PaperPortfolio, PaperTrade.portfolio_id == PaperPortfolio.id)
                .where(
                    PaperPortfolio.name == portfolio_name,
                    PaperTrade.settled == False,
                    PaperTrade.action == "BUY",
                )
                .order_by(PaperTrade.executed_at.desc())
            )
            rows = result.all()

        positions = []
        for trade, price_yes, price_no in rows:
            current_price = price_yes if trade.side == "YES" else price_no
            if current_price is not None:
                current_value = round(trade.shares * current_price, 4)
                unrealized_pnl = round(current_value - trade.cost, 4)
            else:
                current_value = trade.cost
                unrealized_pnl = 0.0
            pos = self._trade_to_dict(trade)
            pos["current_price_market"] = current_price
            pos["current_value"] = current_value
            pos["unrealized_pnl"] = unrealized_pnl
            positions.append(pos)
        return positions

    async def get_trades(self, portfolio_name: str = "default", limit: int = 100) -> List[Dict]:
        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(PaperTrade)
                .join(PaperPortfolio, PaperTrade.portfolio_id == PaperPortfolio.id)
                .where(PaperPortfolio.name == portfolio_name)
                .order_by(PaperTrade.executed_at.desc())
                .limit(limit)
            )
            trades = result.scalars().all()
        return [self._trade_to_dict(t) for t in trades]

    async def get_portfolio_stats(self, portfolio_name: str = "default") -> dict:
        portfolio = await self.get_or_create_portfolio(portfolio_name)
        trades = await self.get_trades(portfolio_name, limit=1000)
        open_positions = await self.get_open_positions(portfolio_name)

        settled = [t for t in trades if t["settled"]]
        wins = [t for t in settled if (t["pnl"] or 0) > 0]
        realized_pnl = sum(t["pnl"] or 0 for t in settled)

        invested = sum(p["cost"] for p in open_positions)
        positions_value = sum(p["current_value"] for p in open_positions)
        unrealized_pnl = sum(p["unrealized_pnl"] for p in open_positions)
        total_return = realized_pnl + unrealized_pnl

        initial = portfolio["initial_balance"]
        return {
            "portfolio": portfolio,
            "total_trades": len(trades),
            "open_trades": len(open_positions),
            "settled_trades": len(settled),
            "wins": len(wins),
            "losses": len(settled) - len(wins),
            "win_rate": round(len(wins) / len(settled), 3) if settled else 0,
            # Capital breakdown
            "initial_balance": initial,
            "available": portfolio["balance"],
            "invested": round(invested, 4),
            "positions_value": round(positions_value, 4),
            # PnL
            "realized_pnl": round(realized_pnl, 4),
            "unrealized_pnl": round(unrealized_pnl, 4),
            "total_pnl": round(total_return, 4),
            "roi": round(total_return / initial * 100, 2) if initial else 0,
        }

    # ------------------------------------------------------------------ #
    #  Serialisers
    # ------------------------------------------------------------------ #

    def _portfolio_to_dict(self, p: PaperPortfolio) -> dict:
        return {
            "id": p.id,
            "name": p.name,
            "balance": p.balance,
            "initial_balance": p.initial_balance,
            "created_at": p.created_at.isoformat(),
        }

    def _trade_to_dict(self, t: PaperTrade) -> dict:
        return {
            "id": t.id,
            "market_id": t.market_id,
            "market_question": t.market_question,
            "side": t.side,
            "action": t.action,
            "shares": t.shares,
            "price": t.price,
            "cost": t.cost,
            "executed_at": t.executed_at.isoformat(),
            "settled": t.settled,
            "settlement_price": t.settlement_price,
            "pnl": t.pnl,
        }
