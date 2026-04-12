# PoliMarket Bot

A Polymarket trading intelligence platform that collects real-time prediction market data, detects mispricing opportunities using multiple quantitative strategies, enriches them with news sentiment analysis via Claude AI, and provides a paper trading simulator — all in a clean web dashboard.

![Dashboard](https://img.shields.io/badge/status-active-brightgreen) ![Python](https://img.shields.io/badge/python-3.9%2B-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688) ![License](https://img.shields.io/badge/license-MIT-blue)

---

## Features

### Market Data Collection
- Syncs active Polymarket markets from the **Gamma API** (metadata, liquidity, volume)
- Fetches real-time prices from the **CLOB API** — midpoints every 5 minutes
- Retrieves **real order book bid/ask prices** in bulk via `/books` endpoint
- Stores bid, ask, spread and `price_source` ("CLOB" / "Gamma") on each market
- Falls back to Gamma prices when CLOB is unavailable

### Opportunity Detection (5 Strategies)
| Strategy | Description |
|---|---|
| `sum_mispricing` | YES + NO prices don't sum to 1.0 — the spread is free edge |
| `extreme_probability` | Price >95% or <5% — contrarian mean-reversion opportunity |
| `mispricing` | Price deviates >5% from 24h moving average |
| `momentum` | Sustained trend over last 12 snapshots (≥75% directional) |
| `mean_reversion` | Price is >2σ from historical mean |

**Quality classification:** Alta / Media / Baja based on edge, confidence, and liquidity.  
**Edge warning:** opportunities with edge > 25% are flagged as `⚠ Revisar` — unusually high edges are almost always data artefacts.  
**Volume filter:** markets with zero trading volume are excluded automatically.

### Reliability Score (0–100)
Each opportunity carries a visual reliability score computed from four components:

| Component | Weight | Thresholds |
|---|---|---|
| Price source | 40% | CLOB = 100 · Gamma = 70 |
| Market volume | 30% | >$100k = 100 · >$10k = 70 · >$1k = 40 |
| News coverage | 15% | ≥10 articles = 100 · ≥5 = 70 · <5 = 40 |
| Days to expiry | 15% | ≥30d = 100 · ≥7d = 70 · <7d = 40 |

The score is shown as a color bar (green ≥ 75 · amber ≥ 50 · red < 50) below each market name.

### Price Source Indicator
Every opportunity shows where its price came from:
- **`✓ CLOB`** (green) — real order book data, includes bid/ask spread in tooltip
- **`⚠ Gamma`** (amber) — estimated from Gamma API metadata

### News & Sentiment Intelligence
- Fetches related news from **NewsAPI** (free API key) with multi-tier fallback
- **Category-specific RSS feeds** (no key needed):
  - Crypto → CoinTelegraph, CoinDesk
  - Politics → BBC Politics, Reuters
  - Sports → ESPN, BBC Sport
  - Finance/Tech → Reuters Business/Technology
  - General → Google News RSS
- Analyzes each article with **Claude Sonnet** to determine if it favors YES or NO resolution
- Prompt includes market expiry date for time-aware analysis
- Caches news per market for 6 hours to stay within free API limits
- Up to 10 articles analyzed per market

### Combined Confidence Score
```
Adjusted confidence = 60% price-based + 40% sentiment-based
```
Shown with a ✦ marker. Sentiment badges: Muy positivo · Positivo · Neutro · Negativo · Muy negativo.

### Expiry Warnings
- Markets expiring within 7 days show `⚠️ Vence en Xd`
- Markets with less than 3 days remaining are excluded from the feed

### Filter: Solo sentimiento positivo
Checkbox in the opportunities header — hides any opportunity whose sentiment label is Neutro, Negativo, or Muy negativo, so you only see trades backed by positive news signal.

### Paper Trading Simulator
- Virtual portfolio starting at $1,000 (configurable)
- Market dropdown pre-loads YES/NO prices automatically
- Amount → shares calculator with potential gain preview
- Open positions with live unrealized P&L
- Full stats: ROI, win rate, realized/unrealized P&L, capital breakdown
- Settlement at any resolution price

### Dashboard
- Markets table with search, pagination, and price chart per market
- Opportunities table with reliability bar, sentiment badges, expiry warnings, price source badges
- One-click **"Tradear"** button from any opportunity directly into Paper Trading

---

## Architecture

```
POLIMARKET/
├── backend/
│   ├── api/
│   │   ├── analysis.py       # GET /opportunities, POST /run, GET /news/{market_id}
│   │   ├── collector.py      # POST /sync, POST /snapshots
│   │   ├── markets.py        # GET /markets
│   │   └── paper_trading.py  # Portfolio, trades, positions, settlement
│   ├── clients/
│   │   ├── gamma_client.py   # Polymarket Gamma API (markets metadata)
│   │   ├── clob_client.py    # Polymarket CLOB API (midpoints + order books)
│   │   └── news_client.py    # NewsAPI + category RSS feeds + Google News fallback
│   ├── services/
│   │   ├── analyzer.py       # Opportunity detection + reliability scoring + sentiment
│   │   ├── data_collector.py # Market sync + price snapshots + bid/ask collection
│   │   ├── paper_trader.py   # Portfolio management & settlement logic
│   │   └── sentiment_analyzer.py  # Claude Sonnet integration
│   ├── models/models.py      # SQLAlchemy ORM (Market, Opportunity, NewsArticle, ...)
│   ├── db/database.py        # Async SQLite + auto-migration for new columns
│   ├── config.py             # Centralized settings (reads from .env)
│   └── main.py               # FastAPI app, CORS, lifespan, background loop
├── frontend/
│   ├── index.html
│   ├── css/styles.css
│   └── js/app.js
├── data/                     # SQLite database (gitignored)
├── serve_frontend.js         # Node.js static server for frontend (port 3000)
├── requirements.txt
└── .env.example
```

---

## Quick Start

### Prerequisites
- Python 3.9+
- Node.js (for the frontend dev server)

### 1. Clone & install

```bash
git clone https://github.com/spuigherrera-collab/polimarket-bot.git
cd polimarket-bot

python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env`:

```env
# Required
DATABASE_URL=sqlite+aiosqlite:///./data/polimarket.db

# Optional — news sentiment (RSS fallback works without these)
NEWSAPI_KEY=your_key_here        # https://newsapi.org — free plan (100 req/day)
ANTHROPIC_API_KEY=your_key_here  # https://console.anthropic.com
```

> **Note:** Both keys are optional.
> - Without `NEWSAPI_KEY` → automatically uses Google News RSS and category-specific feeds.
> - Without `ANTHROPIC_API_KEY` → sentiment analysis is skipped; opportunities still show using price-based confidence only.

### 3. Create the data directory

```bash
mkdir -p data
```

### 4. Start the backend

```bash
uvicorn backend.main:app --reload --port 8000
```

On startup the backend will:
- Create (or migrate) the SQLite database automatically
- Run an initial market sync (~200 markets)
- Start a background loop: market sync + price snapshots + bid/ask book fetching every 5 minutes

### 5. Start the frontend (separate terminal)

```bash
node serve_frontend.js
```

Open **http://localhost:3000**

---

## Usage

### Markets tab
Browse all synced markets. Search bar filters by question. Click any row to see YES/NO prices and a price history chart.

### Oportunidades tab
Click **"Analizar ahora"** to trigger a full analysis run:
1. Scans all active markets for price-based signals (volume > 0, liquidity > $1k)
2. Fetches news via NewsAPI → category RSS → Google News RSS fallback
3. Runs Claude Sonnet on each article (includes market expiry date in prompt)
4. Combines price confidence (60%) + sentiment score (40%) → adjusted confidence ✦

Each row shows:

| Element | Meaning |
|---|---|
| Reliability bar | 0–100 composite trust score (green / amber / red) |
| `✓ CLOB` / `⚠ Gamma` | Where the price came from; hover for bid/ask spread |
| `⚠ Revisar` on edge | Edge > 25% — likely a data artefact, not a real opportunity |
| `⚠️ Vence en Xd` | Market resolves within 7 days |
| Sentiment badge | Aggregated news sentiment (Muy positivo → Muy negativo) |
| `📰 N noticias` | Click to read the analysed articles with Claude's reasoning |

Use **"Solo sentimiento positivo"** to filter to opportunities where news supports the trade direction.

### Paper Trading tab
1. Select a market → YES/NO prices load automatically
2. Enter amount in $ → shares and potential gain calculated live
3. Click **"Ejecutar Trade"**
4. Use "Liquidar" to settle when markets resolve

---

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/markets` | List markets with pagination |
| `POST` | `/api/collector/sync` | Trigger market sync |
| `POST` | `/api/collector/snapshots` | Trigger price snapshot + bid/ask collection |
| `GET` | `/api/analysis/opportunities` | Recent opportunities (`?hours=24&limit=50`) |
| `POST` | `/api/analysis/run` | Run analysis + sentiment enrichment |
| `GET` | `/api/analysis/news/{market_id}` | Stored news articles for a market |
| `GET` | `/api/paper-trading/portfolio/stats` | Full portfolio stats |
| `POST` | `/api/paper-trading/trade` | Place a paper trade |
| `GET` | `/api/paper-trading/positions` | Open positions with live P&L |
| `POST` | `/api/paper-trading/trades/{id}/settle` | Settle a trade |
| `GET` | `/health` | Health check |

Interactive docs: **http://localhost:8000/docs**

---

## Configuration

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/polimarket.db` | Database connection string |
| `COLLECTION_INTERVAL` | `300` | Seconds between market sync cycles |
| `MIN_LIQUIDITY_USD` | `500` | Minimum liquidity to track a market |
| `OPPORTUNITY_THRESHOLD` | `0.05` | Minimum edge to flag an opportunity (5%) |
| `PAPER_TRADING_INITIAL_BALANCE` | `1000` | Starting virtual balance (USD) |
| `NEWSAPI_KEY` | *(empty)* | NewsAPI key — falls back to RSS if not set |
| `ANTHROPIC_API_KEY` | *(empty)* | Anthropic key for Claude Sonnet sentiment analysis |
| `NEWS_CACHE_HOURS` | `6` | Hours to cache news per market |
| `NEWS_MAX_PER_MARKET` | `10` | Max articles fetched per market per run |
| `SENTIMENT_MAX_MARKETS_PER_RUN` | `15` | Max markets enriched per analysis run |

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | FastAPI, Python 3.9+ |
| Database | SQLite + SQLAlchemy (async) + aiosqlite |
| HTTP client | httpx (async) |
| AI / Sentiment | Anthropic Claude Sonnet (`claude-sonnet-4-6`) |
| News | NewsAPI.org + category RSS feeds + Google News RSS |
| Frontend | Vanilla JS, Chart.js |
| Validation | Pydantic v2 |

---

## License

MIT
