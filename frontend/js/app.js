/* ============================================================
   PoliMarket Bot — Dashboard JS
   ============================================================ */

const API = "http://localhost:8000";  // backend FastAPI

// ------------------------------------------------------------------ //
//  Navigation
// ------------------------------------------------------------------ //
document.querySelectorAll(".nav-link").forEach(link => {
  link.addEventListener("click", e => {
    e.preventDefault();
    const target = link.dataset.section;
    document.querySelectorAll(".nav-link").forEach(l => l.classList.remove("active"));
    document.querySelectorAll(".section").forEach(s => s.classList.remove("active"));
    link.classList.add("active");
    document.getElementById(`section-${target}`).classList.add("active");
    if (target === "markets")       loadMarkets();
    if (target === "opportunities") loadOpportunities();
    if (target === "paper-trading") loadPaperTrading();
  });
});

// ------------------------------------------------------------------ //
//  Health check
// ------------------------------------------------------------------ //
async function checkHealth() {
  try {
    const r = await fetch(`${API}/health`);
    const ok = r.ok;
    document.getElementById("status-dot").className = `dot ${ok ? "dot-ok" : "dot-err"}`;
    document.getElementById("status-text").textContent = ok ? "Conectado" : "Error";
  } catch {
    document.getElementById("status-dot").className = "dot dot-err";
    document.getElementById("status-text").textContent = "Sin conexión";
  }
}
checkHealth();
setInterval(checkHealth, 30_000);

// ------------------------------------------------------------------ //
//  Formatters
// ------------------------------------------------------------------ //
const fmt = {
  usd:  v => v == null ? "—" : "$" + Number(v).toLocaleString("es-ES", { maximumFractionDigits: 0 }),
  pct:  v => v == null ? "—" : (v * 100).toFixed(1) + "%",
  prob: v => v == null ? "—" : (Number(v) * 100).toFixed(1) + "%",
  date: s => s ? new Date(s).toLocaleDateString("es-ES", { day:"2-digit", month:"short", year:"2-digit" }) : "—",
  ts:   s => s ? new Date(s).toLocaleString("es-ES", { day:"2-digit", month:"short", hour:"2-digit", minute:"2-digit" }) : "—",
  edge: v => v == null ? "—" : (v * 100).toFixed(2) + "%",
};

// ------------------------------------------------------------------ //
//  MARKETS
// ------------------------------------------------------------------ //
let marketsState = { page: 0, limit: 20, total: 0, search: "" };
let allMarkets = [];
let priceChart = null;
let activePanelMarket = null;

async function loadMarkets(page = 0) {
  marketsState.page = page;
  const offset = page * marketsState.limit;
  const res = await fetch(`${API}/api/markets/?limit=${marketsState.limit}&offset=${offset}&active=true`);
  const data = await res.json();
  allMarkets = data.markets || [];
  marketsState.total = data.total || 0;
  renderMarketsTable(allMarkets);
  renderMarketStats(allMarkets);
  renderPagination("markets-pagination", marketsState.total, marketsState.limit, page, loadMarkets);
}

function renderMarketsTable(markets) {
  const q = marketsState.search.toLowerCase();
  const filtered = q ? markets.filter(m => m.question.toLowerCase().includes(q)) : markets;
  const tbody = document.getElementById("markets-tbody");
  tbody.innerHTML = filtered.map(m => `
    <tr>
      <td><span class="text-truncate" title="${esc(m.question)}">${esc(m.question)}</span></td>
      <td class="text-muted">${m.category || "—"}</td>
      <td class="num"><span class="price-pill yes">${fmt.prob(m.price_yes)}</span></td>
      <td class="num"><span class="price-pill no">${fmt.prob(m.price_no)}</span></td>
      <td class="num">${fmt.usd(m.volume)}</td>
      <td class="num">${fmt.usd(m.liquidity)}</td>
      <td>${fmt.date(m.end_date)}</td>
      <td><button class="btn btn-secondary" onclick="openMarketPanel('${m.id}')">Ver</button></td>
    </tr>
  `).join("");
}

function renderMarketStats(markets) {
  document.getElementById("stat-total").textContent = marketsState.total.toLocaleString();
  const vol = markets.reduce((s, m) => s + (m.volume || 0), 0);
  const avgLiq = markets.length ? markets.reduce((s, m) => s + (m.liquidity || 0), 0) / markets.length : 0;
  document.getElementById("stat-volume").textContent = fmt.usd(vol);
  document.getElementById("stat-liquidity").textContent = fmt.usd(avgLiq);
}

// Search
document.getElementById("market-search").addEventListener("input", e => {
  marketsState.search = e.target.value;
  renderMarketsTable(allMarkets);
});

// Sync button
document.getElementById("btn-sync").addEventListener("click", async () => {
  const btn = document.getElementById("btn-sync");
  btn.disabled = true; btn.textContent = "Sincronizando…";
  await fetch(`${API}/api/collector/sync-markets`, { method: "POST" });
  setTimeout(() => { loadMarkets(); btn.disabled = false; btn.textContent = "Sincronizar"; }, 2000);
});

// ---- Market panel ---- //
async function openMarketPanel(marketId) {
  const market = allMarkets.find(m => m.id === marketId);
  if (!market) return;
  activePanelMarket = market;

  document.getElementById("panel-question").textContent = market.question;
  document.getElementById("panel-price-yes").textContent = `YES ${fmt.prob(market.price_yes)}`;
  document.getElementById("panel-price-no").textContent  = `NO  ${fmt.prob(market.price_no)}`;

  document.getElementById("market-panel").classList.remove("hidden");

  // Load price history
  try {
    const res = await fetch(`${API}/api/markets/${marketId}/snapshots?limit=144`);
    const snaps = await res.json();
    renderPriceChart(snaps);
  } catch { /* no snapshots yet */ }
}

document.getElementById("panel-close").addEventListener("click", () => {
  document.getElementById("market-panel").classList.add("hidden");
});

function renderPriceChart(snapshots) {
  const ctx = document.getElementById("price-chart").getContext("2d");
  if (priceChart) priceChart.destroy();
  priceChart = new Chart(ctx, {
    type: "line",
    data: {
      labels: snapshots.map(s => fmt.ts(s.timestamp)),
      datasets: [{
        label: "YES Price",
        data: snapshots.map(s => (s.price * 100).toFixed(2)),
        borderColor: "#22c55e",
        backgroundColor: "rgba(34,197,94,.08)",
        fill: true,
        tension: 0.3,
        pointRadius: 0,
      }]
    },
    options: {
      responsive: true,
      plugins: { legend: { display: false } },
      scales: {
        x: { display: false },
        y: { min: 0, max: 100, ticks: { callback: v => v + "%" }, grid: { color: "#2e3350" }, ticks: { color: "#8892a4" } }
      }
    }
  });
}

// Panel trade buttons
document.querySelectorAll(".panel-actions .btn").forEach(btn => {
  btn.addEventListener("click", () => {
    if (!activePanelMarket) return;
    openTradeModal(activePanelMarket, btn.dataset.side);
  });
});

// ------------------------------------------------------------------ //
//  Trade Modal
// ------------------------------------------------------------------ //
let tradeModalContext = null;

function openTradeModal(market, side) {
  tradeModalContext = { market, side };
  document.getElementById("modal-title").textContent = `Apostar ${side} en mercado`;
  document.getElementById("modal-market-q").textContent = market.question;
  document.getElementById("modal-msg").textContent = "";
  document.getElementById("trade-modal").classList.remove("hidden");
}

document.getElementById("modal-cancel").addEventListener("click", () => {
  document.getElementById("trade-modal").classList.add("hidden");
});

document.getElementById("modal-confirm").addEventListener("click", async () => {
  if (!tradeModalContext) return;
  const shares = parseFloat(document.getElementById("modal-shares").value);
  const { market, side } = tradeModalContext;
  const msg = document.getElementById("modal-msg");
  try {
    const res = await fetch(`${API}/api/paper-trading/trade`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ market_id: market.id, side, action: "BUY", shares }),
    });
    if (!res.ok) { const e = await res.json(); throw new Error(e.detail); }
    msg.textContent = "Trade ejecutado!"; msg.className = "form-msg ok";
    setTimeout(() => document.getElementById("trade-modal").classList.add("hidden"), 1200);
  } catch (e) {
    msg.textContent = e.message; msg.className = "form-msg err";
  }
});

// ------------------------------------------------------------------ //
//  OPPORTUNITIES
// ------------------------------------------------------------------ //
async function loadOpportunities() {
  const hours = document.getElementById("opp-hours").value;
  const res = await fetch(`${API}/api/analysis/opportunities?hours=${hours}&limit=100`);
  let opps = await res.json();

  // Apply "solo sentimiento positivo" filter
  if (document.getElementById("opp-filter-positive")?.checked) {
    opps = opps.filter(o =>
      o.sentiment_label === "Positivo" || o.sentiment_label === "Muy positivo"
    );
  }

  renderOpportunitiesTable(opps);
}

// Sentiment label → CSS class
const SENTIMENT_CLASS = {
  "Muy positivo": "sent-very-pos",
  "Positivo":     "sent-pos",
  "Neutro":       "sent-neutral",
  "Negativo":     "sent-neg",
  "Muy negativo": "sent-very-neg",
};

function sentimentBadge(o) {
  if (!o.sentiment_label) return "";
  const cls = SENTIMENT_CLASS[o.sentiment_label] || "sent-neutral";
  const newsBtn = o.news_count > 0
    ? `<button class="btn-news-link" onclick='openNewsModal("${o.market_id}","${esc(o.question)}")'>
         📰 ${o.news_count} noticia${o.news_count !== 1 ? "s" : ""}
       </button>`
    : "";
  return `<span class="sentiment-badge ${cls}">${o.sentiment_label}</span>${newsBtn}`;
}

// --- Reliability score bar ---
function reliabilityBar(o) {
  if (o.reliability_score == null) return "";
  const s = o.reliability_score;
  const color = s >= 75 ? "var(--yes)" : s >= 50 ? "#f59e0b" : "var(--no)";
  return `<div class="reliability-bar">
    <span class="reliability-label">Fiabilidad ${s}%</span>
    <div class="reliability-track"><div class="reliability-fill" style="width:${s}%;background:${color}"></div></div>
  </div>`;
}

// --- Price source badge ---
function sourceBadge(o) {
  if (!o.price_source) return "";
  const isClob = o.price_source === "CLOB";
  const spreadTip = o.spread != null
    ? ` | Spread ${(o.spread * 100).toFixed(2)}¢`
    : "";
  return `<span class="source-badge ${isClob ? "source-clob" : "source-gamma"}"
    title="Fuente del precio: ${o.price_source}${spreadTip}">
    ${isClob ? "✓ CLOB" : "⚠ Gamma"}
  </span>`;
}

function renderOpportunitiesTable(opps) {
  const tbody = document.getElementById("opp-tbody");
  tbody.innerHTML = opps.map(o => {
    // Use adjusted_confidence when available
    const confLabel = o.adjusted_confidence != null
      ? `${fmt.pct(o.adjusted_confidence)} <span class="conf-adj" title="Incluye sentimiento noticias">✦</span>`
      : fmt.pct(o.confidence);

    // Edge cell — flag suspiciously high edges
    const edgeLabel = o.suspicious_edge
      ? `<span class="edge-warn" title="Edge inusualmente alto — verificar dato">⚠ Revisar</span>${fmt.edge(o.edge)}`
      : fmt.edge(o.edge);

    return `
    <tr>
      <td>
        <span class="text-truncate" title="${esc(o.question)}">${esc(o.question)}</span>
        ${o.days_until_expiry != null && o.days_until_expiry < 7
          ? `<span class="expiry-warn">⚠️ Vence en ${o.days_until_expiry}d</span>`
          : ""}
        <div class="opp-meta-badges">
          ${sentimentBadge(o)}
          ${sourceBadge(o)}
        </div>
        ${reliabilityBar(o)}
      </td>
      <td><span class="badge badge-${o.type}">${o.type}</span></td>
      <td><span class="price-pill ${o.side.toLowerCase()}">${o.side}</span></td>
      <td class="num">${fmt.prob(o.current_price)}</td>
      <td class="num">${fmt.prob(o.fair_price)}</td>
      <td class="num">
        <div class="edge-bar-wrap">
          <span>${edgeLabel}</span>
          <div class="edge-bar-bg"><div class="edge-bar-fill" style="width:${Math.min(o.edge*5*100,100)}%"></div></div>
        </div>
      </td>
      <td class="num">${confLabel}</td>
      <td><span class="quality-badge quality-${(o.quality||'Baja').toLowerCase()}">${o.quality || 'Baja'}</span></td>
      <td>${fmt.ts(o.detected_at)}</td>
      <td>
        <button class="btn btn-primary btn-sm"
          onclick='tradeFromOpportunity(${JSON.stringify(o)})'>
          Tradear
        </button>
      </td>
    </tr>
  `;}).join("");

  document.getElementById("opp-count").textContent = opps.length;
  const avgEdge = opps.length ? opps.reduce((s, o) => s + o.edge, 0) / opps.length : 0;
  const avgConf = opps.length ? opps.reduce((s, o) => s + o.confidence, 0) / opps.length : 0;
  document.getElementById("opp-avg-edge").textContent = fmt.edge(avgEdge);
  document.getElementById("opp-avg-conf").textContent = fmt.pct(avgConf);
}

// ------------------------------------------------------------------ //
//  NEWS MODAL
// ------------------------------------------------------------------ //
async function openNewsModal(marketId, question) {
  const modal = document.getElementById("news-modal");
  const body  = document.getElementById("news-modal-body");
  document.getElementById("news-modal-market").textContent = question;
  body.innerHTML = "<p class='news-loading'>Cargando noticias…</p>";
  modal.classList.remove("hidden");

  try {
    const res = await fetch(`${API}/api/analysis/news/${marketId}`);
    const articles = await res.json();

    if (!articles.length) {
      body.innerHTML = "<p class='news-empty'>No hay noticias almacenadas para este mercado.</p>";
      return;
    }

    const dirIcon = { YES: "🟢", NO: "🔴", NEUTRAL: "⚪" };
    body.innerHTML = articles.map(a => `
      <div class="news-item">
        <div class="news-item-header">
          <span class="news-dir">${dirIcon[a.sentiment_direction] || "⚪"} ${a.sentiment_direction || "—"}</span>
          <span class="news-conf">${a.sentiment_confidence != null ? a.sentiment_confidence + "%" : ""}</span>
          <span class="news-source">${esc(a.source || "")}</span>
        </div>
        <a class="news-title" href="${esc(a.url || "#")}" target="_blank" rel="noopener">
          ${esc(a.title)}
        </a>
        ${a.sentiment_summary
          ? `<p class="news-summary">${esc(a.sentiment_summary)}</p>`
          : ""}
      </div>
    `).join("");
  } catch (e) {
    body.innerHTML = `<p class='news-empty'>Error cargando noticias: ${e.message}</p>`;
  }
}

document.getElementById("news-modal-close").addEventListener("click", () => {
  document.getElementById("news-modal").classList.add("hidden");
});
document.getElementById("news-modal").addEventListener("click", e => {
  if (e.target === e.currentTarget) e.currentTarget.classList.add("hidden");
});

// Sentiment filter re-renders on change
document.getElementById("opp-filter-positive").addEventListener("change", loadOpportunities);

async function tradeFromOpportunity(opp) {
  // Switch to paper trading section
  document.querySelectorAll(".nav-link").forEach(l => l.classList.remove("active"));
  document.querySelectorAll(".section").forEach(s => s.classList.remove("active"));
  document.querySelector('[data-section="paper-trading"]').classList.add("active");
  document.getElementById("section-paper-trading").classList.add("active");

  await loadPaperTrading();

  // Pre-select market
  const sel = document.getElementById("tf-market-id");
  const opt = Array.from(sel.options).find(o => o.value === String(opp.market_id));
  if (opt) {
    sel.value = opp.market_id;
    sel.dispatchEvent(new Event("change"));
  }

  // Pre-select side
  document.getElementById("tf-side").value = opp.side;

  // Default amount and trigger calc
  if (!document.getElementById("tf-amount").value) {
    document.getElementById("tf-amount").value = "50";
  }
  updateTradeCalc();

  // Show opportunity context
  const msg = document.getElementById("trade-msg");
  const qualityColor = { Alta: "ok", Media: "ok", Baja: "" }[opp.quality] || "";
  msg.textContent = `Oportunidad: ${opp.type} | Edge: ${fmt.edge(opp.edge)} | Calidad: ${opp.quality || "Baja"} | ${esc(opp.notes || "")}`;
  msg.className = `form-msg ${qualityColor}`;

  document.getElementById("trade-form-card").scrollIntoView({ behavior: "smooth" });
}

document.getElementById("opp-hours").addEventListener("change", loadOpportunities);
document.getElementById("btn-run-analysis").addEventListener("click", async () => {
  const btn = document.getElementById("btn-run-analysis");
  btn.disabled = true; btn.textContent = "Analizando…";
  await fetch(`${API}/api/analysis/run`, { method: "POST" });
  setTimeout(() => { loadOpportunities(); btn.disabled = false; btn.textContent = "Analizar ahora"; }, 3000);
});

// ------------------------------------------------------------------ //
//  PAPER TRADING
// ------------------------------------------------------------------ //
async function populateMarketDropdown() {
  try {
    const res = await fetch(`${API}/api/markets/?limit=500&active=true`);
    const data = await res.json();
    const sel = document.getElementById("tf-market-id");
    sel.innerHTML = '<option value="">— Selecciona un mercado —</option>' +
      (data.markets || []).map(m =>
        `<option value="${esc(m.id)}"` +
        ` data-yes="${m.price_yes ?? ''}" data-no="${m.price_no ?? ''}"` +
        `>${esc(m.question.length > 90 ? m.question.slice(0, 87) + "…" : m.question)}</option>`
      ).join("");
  } catch (e) {
    document.getElementById("tf-market-id").innerHTML = '<option value="">Error cargando mercados</option>';
  }
}

function getSelectedMarketPrice() {
  const sel = document.getElementById("tf-market-id");
  const side = document.getElementById("tf-side")?.value;
  const opt = sel.options[sel.selectedIndex];
  if (!opt?.value) return null;
  const price = side === "YES" ? parseFloat(opt.dataset.yes) : parseFloat(opt.dataset.no);
  return isNaN(price) ? null : price;
}

function updateTradeCalc() {
  const amount = parseFloat(document.getElementById("tf-amount").value);
  const price  = getSelectedMarketPrice();
  const side   = document.getElementById("tf-side")?.value;
  const info   = document.getElementById("tf-calc-info");
  const sharesInput = document.getElementById("tf-shares");

  if (!amount || !price || price <= 0) { info.style.display = "none"; return; }

  const shares       = amount / price;
  const potentialGain = shares * (1 - price);   // profit if resolves in your favour

  document.getElementById("tf-calc-shares").textContent =
    `= ${shares.toFixed(2)} shares a ${(price * 100).toFixed(2)}¢ c/u`;
  document.getElementById("tf-calc-gain").textContent =
    `Ganancia potencial si ${side} gana: +$${potentialGain.toFixed(2)} (×${(1/price).toFixed(2)})`;

  // Keep shares field in sync
  sharesInput.value = shares.toFixed(4);
  info.style.display = "";
}

document.getElementById("tf-market-id").addEventListener("change", function () {
  const opt = this.options[this.selectedIndex];
  const yes = parseFloat(opt.dataset.yes);
  const no  = parseFloat(opt.dataset.no);
  const row = document.getElementById("tf-price-row");
  const display = document.getElementById("tf-price-display");
  if (this.value && (opt.dataset.yes || opt.dataset.no)) {
    const yesStr = isNaN(yes) ? "—" : (yes * 100).toFixed(1) + "%";
    const noStr  = isNaN(no)  ? "—" : (no  * 100).toFixed(1) + "%";
    display.innerHTML =
      `<span class="price-pill yes">YES ${yesStr}</span>` +
      `<span class="price-pill no">NO ${noStr}</span>`;
    row.style.display = "";
  } else {
    row.style.display = "none";
  }
  updateTradeCalc();
});

document.getElementById("tf-side").addEventListener("change", updateTradeCalc);
document.getElementById("tf-amount").addEventListener("input", updateTradeCalc);

async function loadPaperTrading() {
  await populateMarketDropdown();
  const [statsRes, tradesRes, positionsRes] = await Promise.all([
    fetch(`${API}/api/paper-trading/portfolio/stats`),
    fetch(`${API}/api/paper-trading/trades?limit=100`),
    fetch(`${API}/api/paper-trading/positions`),
  ]);
  const stats     = await statsRes.json();
  const trades    = await tradesRes.json();
  const positions = await positionsRes.json();
  renderPortfolioStats(stats);
  renderOpenPositions(positions);
  renderTradesTable(trades);
}

function renderPortfolioStats(s) {
  const pnlClass = v => `stat-val ${v >= 0 ? "pnl-pos" : "pnl-neg"}`;
  const fmtPnl   = v => (v >= 0 ? "+" : "") + fmt.usd(v);

  document.getElementById("pt-initial").textContent      = fmt.usd(s.initial_balance ?? s.portfolio?.initial_balance);
  document.getElementById("pt-balance").textContent      = fmt.usd(s.available ?? s.portfolio?.balance);
  document.getElementById("pt-invested").textContent     = fmt.usd(s.invested ?? 0);
  document.getElementById("pt-positions-val").textContent = fmt.usd(s.positions_value ?? 0);

  const realizedEl = document.getElementById("pt-pnl-realized");
  realizedEl.textContent = fmtPnl(s.realized_pnl ?? 0);
  realizedEl.className   = pnlClass(s.realized_pnl ?? 0);

  const unrealizedEl = document.getElementById("pt-pnl-unrealized");
  unrealizedEl.textContent = fmtPnl(s.unrealized_pnl ?? 0);
  unrealizedEl.className   = pnlClass(s.unrealized_pnl ?? 0);

  const roi = s.roi ?? 0;
  const roiEl = document.getElementById("pt-roi");
  roiEl.textContent = (roi >= 0 ? "+" : "") + roi + "%";
  roiEl.className   = pnlClass(roi);

  document.getElementById("pt-winrate").textContent = fmt.pct(s.win_rate);
  document.getElementById("pt-trades").textContent  = s.total_trades;
}

function renderOpenPositions(positions) {
  const tbody = document.getElementById("positions-tbody");
  if (!positions.length) {
    tbody.innerHTML = `<tr><td colspan="9" class="text-muted" style="text-align:center;padding:1.5rem">Sin posiciones abiertas</td></tr>`;
    return;
  }
  tbody.innerHTML = positions.map(p => {
    const pnl = p.unrealized_pnl ?? 0;
    return `
    <tr>
      <td><span class="text-truncate" title="${esc(p.market_question)}">${esc(p.market_question)}</span></td>
      <td><span class="price-pill ${p.side.toLowerCase()}">${p.side}</span></td>
      <td class="num">${p.shares}</td>
      <td class="num">${fmt.prob(p.price)}</td>
      <td class="num">${p.current_price_market != null ? fmt.prob(p.current_price_market) : "—"}</td>
      <td class="num">${fmt.usd(p.cost)}</td>
      <td class="num">${fmt.usd(p.current_value)}</td>
      <td class="num ${pnl >= 0 ? "pnl-pos" : "pnl-neg"}">${(pnl >= 0 ? "+" : "") + fmt.usd(pnl)}</td>
      <td><button class="btn btn-secondary btn-sm" onclick="openSettleModal(${p.id})">Liquidar</button></td>
    </tr>`;
  }).join("");
}

function renderTradesTable(trades) {
  const tbody = document.getElementById("trades-tbody");
  tbody.innerHTML = trades.map(t => `
    <tr>
      <td class="text-muted">#${t.id}</td>
      <td><span class="text-truncate" title="${esc(t.market_question)}">${esc(t.market_question)}</span></td>
      <td><span class="price-pill ${t.side.toLowerCase()}">${t.side}</span></td>
      <td>${t.action}</td>
      <td class="num">${t.shares}</td>
      <td class="num">${fmt.prob(t.price)}</td>
      <td class="num">${fmt.usd(t.cost)}</td>
      <td>${fmt.ts(t.executed_at)}</td>
      <td class="num ${t.pnl == null ? "" : t.pnl >= 0 ? "pnl-pos" : "pnl-neg"}">
        ${t.pnl == null ? (t.settled ? "—" : "<span class='text-muted'>Abierto</span>") : (t.pnl >= 0 ? "+" : "") + fmt.usd(t.pnl)}
      </td>
      <td>
        ${!t.settled ? `<button class="btn btn-secondary" onclick="openSettleModal(${t.id})">Liquidar</button>` : '<span class="text-muted">Cerrado</span>'}
      </td>
    </tr>
  `).join("");
}

// Manual trade form (paper trading section)
document.getElementById("trade-form").addEventListener("submit", async e => {
  e.preventDefault();
  const msg = document.getElementById("trade-msg");
  const body = {
    market_id: document.getElementById("tf-market-id").value.trim(),
    side:   document.getElementById("tf-side").value,
    action: document.getElementById("tf-action").value,
    shares: parseFloat(document.getElementById("tf-shares").value),
  };
  try {
    const res = await fetch(`${API}/api/paper-trading/trade`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
    });
    if (!res.ok) { const err = await res.json(); throw new Error(err.detail); }
    msg.textContent = "Trade ejecutado!"; msg.className = "form-msg ok";
    setTimeout(() => loadPaperTrading(), 500);
  } catch (err) {
    msg.textContent = err.message; msg.className = "form-msg err";
  }
});

document.getElementById("btn-reset-portfolio").addEventListener("click", async () => {
  if (!confirm("¿Resetear el portfolio? Se borrarán todos los trades.")) return;
  await fetch(`${API}/api/paper-trading/portfolio/reset`, { method: "POST" });
  loadPaperTrading();
});

// ---- Settle Modal ---- //
let settleTradeId = null;

function openSettleModal(tradeId) {
  settleTradeId = tradeId;
  document.getElementById("settle-modal").classList.remove("hidden");
}
document.getElementById("settle-cancel").addEventListener("click", () => {
  document.getElementById("settle-modal").classList.add("hidden");
});
document.getElementById("settle-confirm").addEventListener("click", async () => {
  const price = parseFloat(document.getElementById("settle-price").value);
  await fetch(`${API}/api/paper-trading/trades/${settleTradeId}/settle`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ settlement_price: price }),
  });
  document.getElementById("settle-modal").classList.add("hidden");
  loadPaperTrading();
});

// ------------------------------------------------------------------ //
//  Pagination helper
// ------------------------------------------------------------------ //
function renderPagination(containerId, total, limit, current, onPage) {
  const totalPages = Math.ceil(total / limit);
  const el = document.getElementById(containerId);
  if (totalPages <= 1) { el.innerHTML = ""; return; }
  let html = "";
  for (let i = 0; i < Math.min(totalPages, 10); i++) {
    html += `<button class="page-btn ${i === current ? "active" : ""}" onclick="${onPage.name}(${i})">${i + 1}</button>`;
  }
  el.innerHTML = html;
}

// ------------------------------------------------------------------ //
//  XSS-safe escape
// ------------------------------------------------------------------ //
function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// ------------------------------------------------------------------ //
//  Initial load
// ------------------------------------------------------------------ //
loadMarkets();
