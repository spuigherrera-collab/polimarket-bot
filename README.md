# PoliMarket Bot

A Polymarket trading intelligence platform that collects real-time prediction market data, detects mispricing opportunities using multiple quantitative strategies, enriches them with news sentiment analysis via Claude AI, and provides a paper trading simulator — all in a clean web dashboard.

![Dashboard](https://img.shields.io/badge/status-active-brightgreen) ![Python](https://img.shields.io/badge/python-3.9%2B-blue) ![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688) ![License](https://img.shields.io/badge/license-MIT-blue)

---

## Features

### Market Data Collection
- Syncs active Polymarket markets from the **Gamma API** (metadata, liquidity, volume)
- Fetches real-time prices from the **CLOB API** (midpoints every 5 minutes)
- Stores price snapshots in SQLite for historical analysis

### Opportunity Detection (5 Strategies)
| Strategy | Description |
|---|---|
| `sum_mispricing` | YES + NO prices don't sum to 1.0 — the spread is free edge |
| `extreme_probability` | Price >95% or <5% — contrarian mean-reversion opportunity |
| `mispricing` | Price deviates >5% from 24h moving average |
| `momentum` | Sustained trend over last 12 snapshots (≥75% directional) |
| `mean_reversion` | Price is >2σ from historical mean |

Opportunities are classified as **Alta / Media / Baja** quality based on edge, confidence, and liquidity. Low-quality and expired markets are filtered out automatically.

### News & Sentiment Intelligence
- Fetches related news from **NewsAPI** (requires free API key) with automatic fallback to **Google News RSS** (no key needed)
- Analyzes each article with **Claude Haiku** to determine if it favors YES or NO resolution
- Combines price-based confidence (60%) with sentiment score (40%) → **adjusted confidence**
- Caches news per market for 6 hours to stay within API limits (100 req/day on free NewsAPI plan)

### Paper Trading Simulator
- Virtual portfolio starting at $1,000 (configurable)
- BUY / SELL at current market prices
- Open positions with live unrealized P&L
- Settlement at any resolution price (0 = NO wins, 1 = YES wins)
- Full stats: ROI, win rate, realized/unrealized P&L, invested capital

### Dashboard
- Markets table with search, pagination, price chart per market
- Opportunities table with sentiment badges, expiry warnings, and one-click trade flow
- Filter: "Solo sentimiento positivo"
- Paper Trading section with portfolio summary, open positions, trade history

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
│   │   ├── clob_client.py    # Polymarket CLOB API (real-time prices)
│   │   └── news_client.py    # NewsAPI + Google News RSS fallback
│   ├── services/
│   │   ├── analyzer.py       # Opportunity detection + sentiment enrichment
│   │   ├── data_collector.py # Market sync + price snapshot loop
│   │   ├── paper_trader.py   # Portfolio management & settlement logic
│   │   └── sentiment_analyzer.py  # Claude API integration
│   ├── models/models.py      # SQLAlchemy ORM (Market, Opportunity, NewsArticle, ...)
│   ├── db/database.py        # Async SQLite engine + schema migrations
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
git clone https://github.com/YOUR_USERNAME/polimarket.git
cd polimarket

python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure environment

```bash
cp .env.example .env
```

Edit `.env` with your values:

```env
# Required
DATABASE_URL=sqlite+aiosqlite:///./data/polimarket.db

# Optional — news sentiment features
NEWSAPI_KEY=your_key_here        # https://newsapi.org — free plan (100 req/day)
ANTHROPIC_API_KEY=your_key_here  # https://console.anthropic.com
```

> **Note:** Both keys are optional. Without `NEWSAPI_KEY`, the system automatically falls back to Google News RSS (no key needed). Without `ANTHROPIC_API_KEY`, sentiment analysis is skipped and opportunities are still shown using price-based confidence only.

### 3. Create the data directory

```bash
mkdir -p data
```

### 4. Start the backend

```bash
uvicorn backend.main:app --reload --port 8000
```

The backend will:
- Create the SQLite database and all tables automatically
- Run an initial market sync on startup (~200 markets)
- Start a background loop that syncs markets and snapshots every 5 minutes

### 5. Start the frontend (separate terminal)

```bash
node serve_frontend.js
```

Open **http://localhost:3000** in your browser.

---

## Usage

### Markets tab
Browse all synced markets. Use the search bar to filter. Click any row to open a panel with YES/NO prices and a price history chart.

### Oportunidades tab
Shows detected opportunities sorted by edge. Click **"Analizar ahora"** to trigger a full analysis run:
1. Scans all active markets for price-based signals
2. Fetches news for each opportunity (NewsAPI → Google News RSS fallback)
3. Runs Claude sentiment analysis on each article
4. Adjusts confidence scores (60% price + 40% sentiment)

Each opportunity shows:
- Sentiment badge (Muy positivo → Muy negativo)
- Adjusted confidence with ✦ marker
- Expiry warning ⚠️ if the market resolves within 7 days
- "📰 N noticias" button to view related articles with Claude's analysis

Use the **"Solo sentimiento positivo"** filter to show only opportunities where news supports the trade direction.

### Paper Trading tab
1. Select a market from the dropdown (current YES/NO prices shown automatically)
2. Enter an amount in $ — shares and potential gain are calculated automatically
3. Click **"Ejecutar Trade"**
4. Settle trades when markets resolve using the "Liquidar" button

---

## API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/markets` | List markets with pagination |
| `POST` | `/api/collector/sync` | Trigger market sync |
| `GET` | `/api/analysis/opportunities` | Get recent opportunities (`?hours=24&limit=50`) |
| `POST` | `/api/analysis/run` | Run analysis + sentiment enrichment |
| `GET` | `/api/analysis/news/{market_id}` | Get stored news for a market |
| `GET` | `/api/paper-trading/portfolio/stats` | Full portfolio stats |
| `POST` | `/api/paper-trading/trade` | Place a paper trade |
| `GET` | `/api/paper-trading/positions` | Open positions with live P&L |
| `POST` | `/api/paper-trading/trades/{id}/settle` | Settle a trade |
| `GET` | `/health` | Health check |

Interactive docs available at **http://localhost:8000/docs**

---

## Configuration

All settings are read from `.env` (see `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite+aiosqlite:///./data/polimarket.db` | Database connection string |
| `COLLECTION_INTERVAL` | `300` | Seconds between market sync cycles |
| `MIN_LIQUIDITY_USD` | `500` | Minimum liquidity to track a market |
| `OPPORTUNITY_THRESHOLD` | `0.05` | Minimum edge to flag an opportunity (5%) |
| `PAPER_TRADING_INITIAL_BALANCE` | `1000` | Starting virtual balance in USD |
| `NEWSAPI_KEY` | *(empty)* | NewsAPI key — falls back to Google News RSS if not set |
| `ANTHROPIC_API_KEY` | *(empty)* | Anthropic API key for Claude sentiment analysis |
| `NEWS_CACHE_HOURS` | `6` | Hours to cache news per market |
| `NEWS_MAX_PER_MARKET` | `5` | Max articles to fetch per market per run |
| `SENTIMENT_MAX_MARKETS_PER_RUN` | `10` | Max markets to enrich per analysis run |

---

## Tech Stack

| Layer | Technology |
|---|---|
| Backend | FastAPI, Python 3.9+ |
| Database | SQLite + SQLAlchemy (async) + aiosqlite |
| HTTP client | httpx (async) |
| AI / Sentiment | Anthropic Claude (claude-haiku-4-5) |
| News | NewsAPI.org + Google News RSS |
| Frontend | Vanilla JS, Chart.js |
| Validation | Pydantic v2 |

---

## License

MIT
