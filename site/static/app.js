// Agent exchange monitor.
// For now it reads one fixed frame from fixtures/ and draws it.
// Later the frames will arrive over a websocket: only start() changes,
// the render functions stay the same.

// ---------- settings ----------
const ASSET_FORMAT = {
  SIM: { priceDecimals: 2, qtyDecimals: 0, tag: "simulated", market: "Simulated" },
  BTCUSDT: { priceDecimals: 1, qtyDecimals: 2, tag: "real feed", market: "Real" },
};
const AGENT_TAGS = { momentum: "MOM", mean_reversion: "MR", market_maker: "MM", noise_1: "N1" };
// candle size, like on TradingView: the selector changes the bars, not the time window
const INTERVALS = {
  "1m": { label: "1 min", ms: 60000 },
  "5m": { label: "5 min", ms: 300000 },
  "15m": { label: "15 min", ms: 900000 },
  "1h": { label: "1 hour", ms: 3600000 },
  "4h": { label: "4 hours", ms: 14400000 },
  "1d": { label: "1 day", ms: 86400000 },
};
const BARS_SHOWN = 120; // bars in view after a change of interval; scroll or zoom for more
const MARKERS_MAX_INTERVAL_MS = 900000; // arrows only on bars small enough to tell them apart
const VOLUME_UP = "rgba(56, 214, 138, 0.35)";
const VOLUME_DOWN = "rgba(255, 92, 77, 0.35)";
const BOOK_LEVELS = 5;
const TRADES_SHOWN = 12;
const AGENT_COLORS = ["#5b8cff", "#ffa133", "#b48cff", "#2ee6c5", "#ff6fa8", "#b6e34a"];
// a short coloured flash when a number changes, green for up and red for down, so live updates are easy to see
function tick(node, text, value) {
  const changed = node.textContent !== text;
  node.textContent = text;
  if (!changed || node._v === undefined || value === node._v) { node._v = value; return; }
  const color = value > node._v ? "56,214,138" : "255,92,77";
  node._v = value;
  if (node.animate) node.animate([{ backgroundColor: `rgba(${color},0.45)` }, { backgroundColor: `rgba(${color},0)` }], { duration: 700, easing: "ease-out" });
}

const COLORS = {
  text: "#8c8c86",
  grid: "#1c1c1a",
  rule: "#3a3a37",
  ink: "#f1f1ee",
  up: "#38d68a",
  down: "#ff5c4d",
};

// ---------- fonts ----------
function monoFont() {
  return getComputedStyle(document.documentElement).getPropertyValue("--font-mono").trim() || "monospace";
}

// charts draw their own text, so they need the font again once it has loaded
function applyChartFont() {
  for (const c of [...Object.values(panels).map((p) => p.chart), curve.chart]) if (c) c.applyOptions({ layout: { fontFamily: monoFont() } });
}

// ---------- small helpers ----------
const $ = (id) => document.getElementById(id);

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

const fmt = (n, d) => n.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
const signed = (n, d = 2) => (n > 0 ? "+" : n < 0 ? "-" : "") + fmt(Math.abs(n), d);
const tone = (n) => (n > 0 ? "up" : n < 0 ? "down" : "flat");
const agentTag = (name) => AGENT_TAGS[name] || name.slice(0, 3).toUpperCase();
const formatFor = (asset) => ASSET_FORMAT[asset] || { priceDecimals: 2, qtyDecimals: 2 };

// real market time, UTC: "2026-12-10 13:50:03 UTC"
const realClock = (epochMs) => new Date(epochMs).toISOString().slice(0, 19).replace("T", " ") + " UTC";

// ms since the simulation started
const DAY_MS = 86400000;
const two = (n) => String(n).padStart(2, "0");
function dhms(ms) {
  return {
    d: Math.floor(ms / DAY_MS),
    h: Math.floor((ms % DAY_MS) / 3600000),
    m: Math.floor((ms % 3600000) / 60000),
    s: Math.floor((ms % 60000) / 1000),
    r: Math.floor(ms % 1000),
  };
}
// "30d 06:10:03.400"
function clock(ms) {
  const t = dhms(ms);
  return `${t.d}d ${two(t.h)}:${two(t.m)}:${two(t.s)}.${String(t.r).padStart(3, "0")}`;
}
// "30d 06:10:03"
function stamp(ms) {
  const t = dhms(ms);
  return `${t.d}d ${two(t.h)}:${two(t.m)}:${two(t.s)}`;
}
// "30d 06:10"
function shortStamp(ms) {
  const t = dhms(ms);
  return `${t.d}d ${two(t.h)}:${two(t.m)}`;
}
// how long something has been running: "30d", "9d 2h", "5h 20m"
function duration(ms) {
  const t = dhms(ms);
  if (t.d >= 10) return `${t.d}d`;
  if (t.d >= 1) return t.h ? `${t.d}d ${t.h}h` : `${t.d}d`;
  if (t.h >= 1) return t.m ? `${t.h}h ${t.m}m` : `${t.h}h`;
  return `${t.m}m`;
}

// Only trades with at least one of our bots on them exist here. A side that is not ours is null and never shown.
// trade.side is the side of the aggressor (the order that executed); the bot of a trade is the one of ours on it.
const aggressor = (trade) => (trade.side === "buy" ? trade.buyer : trade.seller);
const botOf = (trade) => (trade.buyer && trade.seller ? aggressor(trade) : trade.buyer || trade.seller);
const botSide = (trade) => (botOf(trade) === trade.buyer ? "buy" : "sell");
const otherBot = (trade) => (botOf(trade) === trade.buyer ? trade.seller : trade.buyer);

// chart time axis is in whole simulated seconds
const chartSeconds = (ms) => Math.floor(ms / 1000);
const axisLabel = (sec) => { const t = dhms(sec * 1000); return `${two(t.h)}:${two(t.m)}`; }; // hh:mm
const axisDay = (sec) => `d${Math.floor(sec / 86400)}`;


// ---------- market panels ----------
const panels = {}; // asset -> { card, chart, series, lines, refs, tip, chartBox, markerGroups }

const EXPAND_ICON =
  '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
  '<path d="M6 2H2v4M10 2h4v4M6 14H2v-4M10 14h4v-4"/></svg>';

function buildPanel(asset) {
  const f = formatFor(asset);
  const card = el("article", "card market");
  card.dataset.asset = asset;

  // header: name and last price on the left, quote tiles on the right
  const head = el("header", "mk-head");
  const id = el("div", "mk-id");
  const nameRow = el("div", "mk-name");
  nameRow.append(el("h2", null, asset));
  if (f.tag) nameRow.append(el("span", "kind", f.tag.toUpperCase()));
  const last = el("div", "mk-last", "--");
  id.append(nameRow, last);

  const refs = { last };
  const quote = el("dl", "quote");
  for (const [key, label, cls] of [
    ["bid", "Best bid", "up"],
    ["ask", "Best ask", "down"],
    ["spread", "Spread", ""],
    ["volTotal", "Volume total", ""],
    ["volWindow", "Volume window", ""],
  ]) {
    const cell = el("div", "q");
    refs[key] = el("dd", cls, "--");
    cell.append(el("dt", null, label), refs[key]);
    if (key === "spread") {
      refs.spreadBps = el("span", "q-sub", "");
      cell.append(refs.spreadBps);
    }
    quote.append(cell);
  }
  head.append(id, quote);

  refs.legend = el("div", "legend");

  const body = el("div", "mk-body");
  const chartBox = el("div", "chart");
  const tip = el("div", "tip");
  tip.hidden = true;
  chartBox.append(tip);
  refs.book = el("div", "book");
  body.append(chartBox, refs.book);

  const foot = el("div", "mk-foot");
  const expand = el("button", "expand");
  expand.type = "button";
  expand.setAttribute("aria-label", `Enlarge ${asset} chart`);
  expand.innerHTML = EXPAND_ICON; // static markup, no data inside
  expand.append(el("span", "expand-label", "Enlarge"));
  expand.addEventListener("click", () => toggleExpand(card));
  foot.append(expand);

  const close = el("button", "mk-close", "Close ✕");
  close.type = "button";
  close.addEventListener("click", collapse);

  const tools = el("div", "mk-tools");
  const rangeSeg = el("div", "seg");
  rangeSeg.setAttribute("role", "group");
  rangeSeg.setAttribute("aria-label", `${asset} candle size`);
  tools.append(refs.legend, rangeSeg);

  card.append(head, tools, body, foot, close);
  $("markets").append(card);

  const chart = LightweightCharts.createChart(chartBox, {
    autoSize: true,
    layout: {
      background: { type: "solid", color: "transparent" },
      textColor: COLORS.text,
      fontFamily: monoFont(),
      fontSize: 11,
    },
    grid: { vertLines: { color: COLORS.grid }, horzLines: { color: COLORS.grid } },
    crosshair: {
      vertLine: { color: "rgba(241, 241, 238, 0.35)", labelBackgroundColor: COLORS.rule },
      horzLine: { color: "rgba(241, 241, 238, 0.35)", labelBackgroundColor: COLORS.rule },
    },
    rightPriceScale: { borderColor: COLORS.rule, scaleMargins: { top: 0.08, bottom: 0.24 } },
    timeScale: {
      borderColor: COLORS.rule,
      rightOffset: 6,
      timeVisible: true,
      secondsVisible: false,
      // the chart reads these times as dates in 1970, so a "day" mark is a new simulation day
      tickMarkFormatter: (time, type) => (type >= LightweightCharts.TickMarkType.Time ? axisLabel(time) : axisDay(time)),
    },
    localization: { timeFormatter: (sec) => clock(sec * 1000), priceFormatter: (p) => fmt(p, f.priceDecimals) },
  });
  const series = chart.addCandlestickSeries({
    upColor: COLORS.up, downColor: COLORS.down,
    borderUpColor: COLORS.up, borderDownColor: COLORS.down,
    wickUpColor: COLORS.up, wickDownColor: COLORS.down,
    lastValueVisible: false,
    priceLineVisible: false,
    priceFormat: { type: "price", precision: f.priceDecimals, minMove: 1 / 10 ** f.priceDecimals },
  });
  const volume = chart.addHistogramSeries({
    priceScaleId: "vol",
    priceFormat: { type: "volume" },
    lastValueVisible: false,
    priceLineVisible: false,
  });
  chart.priceScale("vol").applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });

  // open, high, low, close of the bar under the cursor, top left like on TradingView
  const ohlc = el("div", "ohlc");
  chartBox.append(ohlc);

  const emptyNote = el("div", "empty-note", "No price data yet");
  emptyNote.hidden = true;
  chartBox.append(emptyNote);

  panels[asset] = { card, chart, series, volume, ohlc, lines: {}, refs, tip, chartBox, emptyNote, markerGroups: [], interval: "1m", needsView: true, needsFull: true, hover: false, markerKey: null, barCount: 0, last: null, lastBar: null };
  buildSeg(rangeSeg, Object.entries(INTERVALS).map(([k, r]) => [k, r.label]), "1m", (key) => {
    panels[asset].interval = key;
    panels[asset].needsView = true;
    panels[asset].needsFull = true;
    const l = panels[asset].last;
    if (l) renderChart(asset, l.a);
  });
  chart.subscribeCrosshairMove((param) => {
    showTip(asset, param);
    panels[asset].hover = param.time !== undefined && !!param.point;
    const bar = param.seriesData && param.seriesData.get(series);
    const vol = param.seriesData && param.seriesData.get(volume);
    showOhlc(asset, bar || panels[asset].lastBar, vol ? vol.value : panels[asset].lastVolume);
  });
}

function renderQuote(asset, a) {
  const f = formatFor(asset);
  const r = panels[asset].refs;
  const spread = a.best_ask - a.best_bid;
  const mid = (a.best_ask + a.best_bid) / 2;
  tick(r.last, fmt(a.last, f.priceDecimals), a.last);
  r.bid.textContent = fmt(a.best_bid, f.priceDecimals);
  r.ask.textContent = fmt(a.best_ask, f.priceDecimals);
  r.spread.textContent = fmt(spread, f.priceDecimals);
  const bps = (spread / mid) * 10000;
  r.spreadBps.textContent = `${fmt(bps, bps < 1 ? 2 : 1)} bps`;
  r.volTotal.textContent = fmt(a.volume_total, f.qtyDecimals);
  r.volWindow.textContent = fmt(a.volume_window, f.qtyDecimals);
}

// one legend per chart: which trades get arrows, and which colour is which agent
// tradeFilter: "none" (default), "all", or the name of one agent
let tradeFilter = "none";
let legendKey = "";
let legendAgents = [];
function setTradeFilter(value) {
  tradeFilter = value;
  legendKey = "";
  renderLegend(legendAgents);
  for (const p of Object.values(panels)) p.markerKey = null;
}
function renderLegend(agentNames) {
  legendAgents = agentNames;
  const key = `${agentNames.join()}|${tradeFilter}`;
  if (legendKey === key) return;
  legendKey = key;
  for (const p of Object.values(panels)) {
    const mode = (label, value) => {
      const b = el("button", "key mode", label);
      b.type = "button";
      b.dataset.filter = value;
      b.setAttribute("aria-pressed", String(tradeFilter === value));
      return b;
    };
    const items = [el("span", "how", "Arrows:"), mode("None", "none"), mode("All", "all")];
    for (const name of agentNames) {
      const b = el("button", "key agent", "");
      b.type = "button";
      b.dataset.filter = name;
      b.setAttribute("aria-pressed", String(tradeFilter === name));
      const dot = el("span", "dot");
      dot.style.background = colorFor(name);
      b.append(dot, document.createTextNode(name));
      items.push(b);
    }
    if (tradeFilter !== "none") items.push(el("span", "how", "▲ buy  ▼ sell"));
    p.refs.legend.replaceChildren(...items);
    if (!p.refs.legend.dataset.bound) {
      p.refs.legend.dataset.bound = "1";
      p.refs.legend.addEventListener("click", (e) => {
        const b = e.target.closest("button[data-filter]");
        if (!b) return;
        const v = b.dataset.filter;
        // clicking the agent that is already shown goes back to showing nothing
        setTradeFilter(v === tradeFilter && v !== "all" && v !== "none" ? "none" : v);
      });
    }
  }
}

// hovering near an arrow shows who traded, how much and against whom
function showOhlc(asset, bar, volume) {
  const p = panels[asset];
  if (!bar) { p.ohlc.replaceChildren(); return; }
  const f = formatFor(asset);
  const up = bar.close >= bar.open;
  const change = bar.open ? ((bar.close - bar.open) / bar.open) * 100 : 0;
  const part = (label, value) => {
    const s = el("span", "ohlc-item");
    s.append(el("i", null, label), document.createTextNode(fmt(value, f.priceDecimals)));
    return s;
  };
  const row = el("span", up ? "up" : "down");
  row.append(part("O", bar.open), part("H", bar.high), part("L", bar.low), part("C", bar.close), el("span", "ohlc-item", `${signed(change)}%`));
  if (volume !== undefined) row.append(el("span", "ohlc-item vol", `Vol ${fmt(volume, f.qtyDecimals)}`));
  p.ohlc.replaceChildren(row);
}

function showTip(asset, param) {
  const p = panels[asset];
  const group = param.time !== undefined && param.point ? p.markerGroups.find((g) => g.time === param.time) : null;
  if (!group) { p.tip.hidden = true; return; }

  const f = formatFor(asset);
  p.tip.replaceChildren(
    ...group.trades.map((t) => {
      const who = botOf(t);
      const other = otherBot(t);
      const row = el("div");
      const line = el("div", "tip-line");
      const dot = el("span", "dot");
      dot.style.background = colorFor(who);
      line.append(dot, document.createTextNode(`${who} ${botSide(t) === "buy" ? "bought" : "sold"} ${fmt(t.qty, f.qtyDecimals)} @ ${fmt(t.price, f.priceDecimals)}`));
      row.append(line, el("div", "tip-sub", other ? `${clock(t.t)} against ${other}` : clock(t.t)));
      return row;
    }),
  );
  p.tip.hidden = false;

  const box = p.chartBox;
  const w = p.tip.offsetWidth;
  const h = p.tip.offsetHeight;
  let x = param.point.x + 14;
  let y = param.point.y + 14;
  if (x + w > box.clientWidth - 70) x = param.point.x - w - 14; // stay off the price scale
  if (y + h > box.clientHeight - 30) y = box.clientHeight - h - 30;
  p.tip.style.transform = `translate(${Math.max(4, x)}px, ${Math.max(4, y)}px)`;
}

// ---------- enlarged chart window ----------
// The card is lifted into a window above the page. A placeholder keeps its slot,
// so the page behind does not jump.
let expandedCard = null;
let placeholder = null;
let backdrop = null;

function setExpanded(card, on) {
  if (on) {
    placeholder = el("div", "placeholder");
    placeholder.style.height = `${card.offsetHeight}px`;
    card.before(placeholder);
    backdrop = el("div", "backdrop");
    backdrop.addEventListener("click", collapse);
    document.body.append(backdrop);
    expandedCard = card;
  } else {
    if (placeholder) placeholder.remove();
    if (backdrop) backdrop.remove();
    placeholder = backdrop = expandedCard = null;
  }
  card.classList.toggle("expanded", on);
  document.body.classList.toggle("locked", on);
  card.querySelector(".expand-label").textContent = on ? "Close" : "Enlarge";
  // the chart resizes by itself; refit so the data spans the new width
  const p = panels[card.dataset.asset];
  setTimeout(() => showLatestBars(p), 150);
}

function collapse() {
  if (expandedCard) setExpanded(expandedCard, false);
}

function toggleExpand(card) {
  if (card === expandedCard) return collapse();
  collapse();
  setExpanded(card, true);
}

document.addEventListener("keydown", (e) => { if (e.key === "Escape") collapse(); });

function renderBook(asset, a) {
  const f = formatFor(asset);
  const box = panels[asset].refs.book;
  const asks = a.book.asks.slice(0, BOOK_LEVELS);
  const bids = a.book.bids.slice(0, BOOK_LEVELS);
  const biggest = Math.max(...asks.map((l) => l[1]), ...bids.map((l) => l[1]));
  if (!asks.length && !bids.length) { box.replaceChildren(el("div", "empty-row", "Order book is empty")); return; }

  const row = ([price, qty], side) => {
    const r = el("div", `row ${side}`);
    r.style.setProperty("--w", `${(qty / biggest) * 100}%`);
    r.append(el("span", "px", fmt(price, f.priceDecimals)), el("span", null, fmt(qty, f.qtyDecimals)));
    return r;
  };

  const head = el("div", "row head");
  head.append(el("span", null, "Price"), el("span", null, "Size"));

  const spread = el("div", "spread");
  spread.append(el("span", null, "Spread"), el("span", null, fmt(a.best_ask - a.best_bid, f.priceDecimals)));

  box.replaceChildren(
    head,
    ...[...asks].reverse().map((l) => row(l, "ask")), // best ask sits next to the spread
    spread,
    ...bids.map((l) => row(l, "bid")),
  );
}

const toBar = ([t, o, h, l, c]) => ({ time: chartSeconds(t), open: o, high: h, low: l, close: c });
const toVolume = ([t, o, h, l, c, v]) => ({ time: chartSeconds(t), value: v, color: c >= o ? VOLUME_UP : VOLUME_DOWN });

function renderChart(asset, a) {
  const p = panels[asset];
  p.last = { a };
  const size = INTERVALS[p.interval].ms;
  const rows = (state.history.candles[asset] && state.history.candles[asset][p.interval]) || [];
  p.emptyNote.hidden = rows.length > 0;

  if (p.needsFull || rows.length < p.barCount) {
    p.series.setData(rows.map(toBar));
    p.volume.setData(rows.map(toVolume));
    p.needsFull = false;
    p.markerKey = null;
  } else {
    // only the open bar and any new ones changed
    for (let i = Math.max(0, p.barCount - 1); i < rows.length; i++) {
      p.series.update(toBar(rows[i]));
      p.volume.update(toVolume(rows[i]));
    }
  }
  // while there are fewer bars than BARS_SHOWN, keep all of them in view as new ones arrive
  if (rows.length > p.barCount && rows.length <= BARS_SHOWN) p.needsView = true;
  p.barCount = rows.length;
  p.lastBar = rows.length ? toBar(rows[rows.length - 1]) : null;
  p.lastVolume = rows.length ? rows[rows.length - 1][5] : undefined;
  if (!p.hover) showOhlc(asset, p.lastBar, p.lastVolume);

  // best bid and ask: one line each, moved when the quote moves
  for (const [key, price, color, title] of [
    ["bid", a.best_bid, COLORS.up, "bid"],
    ["ask", a.best_ask, COLORS.down, "ask"],
  ]) {
    if (p.lines[key]) p.lines[key].applyOptions({ price });
    else p.lines[key] = p.series.createPriceLine({ price, color, title, lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Solid, axisLabelVisible: true });
  }

  // an arrow per trade, on the bar it happened in, coloured by the agent that sent the order
  // (redrawn only when the trades or the bar size change)
  const markerKey = `${state.tradeVersion}|${p.interval}|${tradeFilter}`;
  if (p.markerKey !== markerKey) {
    p.markerKey = markerKey;
    const firstBar = rows.length ? chartSeconds(rows[0][0]) : Infinity;
    const groups = new Map();
    for (const t of size <= MARKERS_MAX_INTERVAL_MS && tradeFilter !== "none" ? state.trades.filter((x) => x.asset === asset && (tradeFilter === "all" || botOf(x) === tradeFilter)) : []) {
      const time = chartSeconds(Math.floor(t.t / size) * size);
      if (time < firstBar) continue; // older than the bars loaded
      if (!groups.has(time)) groups.set(time, []);
      groups.get(time).push(t);
    }
    p.markerGroups = [...groups].map(([time, list]) => ({ time, trades: list }));

    // one arrow per bot, side and bar; a count when the same bot traded the same way more than once in the bar
    const markers = [];
    for (const g of p.markerGroups) {
      const per = new Map();
      for (const t of g.trades) {
        const key = `${botOf(t)}|${botSide(t)}`;
        per.set(key, (per.get(key) || 0) + 1);
      }
      for (const [key, count] of per) {
        const [who, side] = key.split("|");
        markers.push({
          time: g.time,
          position: side === "buy" ? "belowBar" : "aboveBar",
          shape: side === "buy" ? "arrowUp" : "arrowDown",
          color: colorFor(who),
          text: agentTag(who) + (count > 1 ? `×${count}` : ""),
        });
      }
    }
    p.series.setMarkers(markers.sort((x, y) => x.time - y.time));
  }
  if (p.needsView && rows.length) {
    showLatestBars(p);
    p.needsView = false;
  }
}

// show the last BARS_SHOWN bars; the person can scroll back or zoom out from there
function showLatestBars(p) {
  const n = p.barCount;
  p.chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - BARS_SHOWN), to: n + 6 });
}

// ---------- leaderboard and agent detail ----------
const agentColors = {}; // fixed per agent, so a colour never moves when the ranking changes
// everything the screen is drawn from. A frame changes it through ingest(); render() only reads it.
let state = { history: { candles: {}, recent_trades: [] }, trades: [], tradeById: new Map(), tradeVersion: 0 };
let selectedAgent = null;
let lastFrame = null;
let agentInfo = {}; // description, strategy and closed trades (fetched on click once there is a backend)

function colorFor(name) {
  if (!agentColors[name]) agentColors[name] = AGENT_COLORS[Object.keys(agentColors).length % AGENT_COLORS.length];
  return agentColors[name];
}

function agentName(name) {
  const wrap = el("span", "agent-name");
  const dot = el("span", "dot");
  dot.style.background = colorFor(name);
  wrap.append(dot, document.createTextNode(name));
  return wrap;
}

// ---------- profit per market and window ----------
const WINDOWS = {
  all: { label: "All time" },
  "7d": { label: "7 days", ms: 7 * DAY_MS },
  "24h": { label: "24 hours", ms: DAY_MS },
  "1h": { label: "1 hour", ms: 3600000 },
};
let profitHistory = {}; // market -> { started, now, agents: { name: { started, points: [[t, profit]] } } }
let profitWindow = "all";
let sortAsset = null; // which market ranks the leaderboard
let curveAsset = null; // which market the profit chart shows

const marketName = (asset) => (asset === "TOTAL" ? "Total" : formatFor(asset).market || asset);
// what a market name stands for: Simulated is SIM, Real is BTCUSDT, Total is both
const symbolsOf = (key) => (key === "TOTAL" ? Object.keys(profitHistory).filter((k) => k !== "TOTAL").join(" + ") : key);
const marketLabel = (key) => (key === "TOTAL" ? `Total (${symbolsOf(key)})` : `${marketName(key)} (${key})`);

// one choice drives the ranking, the profit chart and the statistics, so they always describe the same market
function setMarket(key) {
  sortAsset = key;
  curveAsset = key;
  $("market-seg").querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.key === key)));
  renderLeaderboard(lastFrame);
  renderCurve(lastFrame);
  renderDetail(lastFrame);
}

// profit at time t, from a series of [time, profit] points
function valueAt(points, t) {
  if (t <= points[0][0]) return points[0][1];
  let lo = 0;
  let hi = points.length - 1;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (points[mid][0] <= t) lo = mid; else hi = mid - 1;
  }
  return points[lo][1];
}

// profit of one agent in one market over a window, and how much of the window it actually covers
function windowProfit(asset, name, key) {
  const m = profitHistory[asset];
  const a = m && m.agents[name];
  if (!a) return null;
  const end = a.points[a.points.length - 1][1];
  let startT = a.started;
  let startV = 0;
  if (key !== "all") {
    const from = m.now - WINDOWS[key].ms;
    if (from > a.started) { startT = from; startV = valueAt(a.points, from); }
  }
  return { profit: end - startV, coveredMs: m.now - startT, runningMs: m.now - a.started };
}

// hourly profit samples for one agent in one market over a window
function hourlyEquity(asset, name, key) {
  const m = profitHistory[asset];
  const a = m && m.agents[name];
  if (!a) return null;
  const from = key === "all" ? a.started : Math.max(a.started, m.now - WINDOWS[key].ms);
  const base = valueAt(a.points, from);
  const cap = lastFrame.agents[name].initial_capital;
  const eq = [];
  for (let t = from; t < m.now; t += 3600000) eq.push(cap + valueAt(a.points, t) - base);
  eq.push(cap + valueAt(a.points, m.now) - base);
  return eq;
}

// Sharpe, Sortino, annualised volatility and max drawdown from hourly returns (risk free rate 0, 24/7 markets)
function riskStats(asset, name, key) {
  const eq = hourlyEquity(asset, name, key);
  if (!eq || eq.length < 25) return null; // under a day of data says nothing
  const r = eq.slice(1).map((v, i) => (v - eq[i]) / eq[i]);
  const mean = r.reduce((x, y) => x + y, 0) / r.length;
  const sd = Math.sqrt(r.reduce((x, y) => x + (y - mean) ** 2, 0) / (r.length - 1));
  const down = Math.sqrt(r.reduce((x, y) => x + Math.min(y, 0) ** 2, 0) / r.length);
  const ann = Math.sqrt(24 * 365);
  let peak = eq[0];
  let ddAbs = 0;
  let ddPct = 0;
  for (const v of eq) {
    peak = Math.max(peak, v);
    ddAbs = Math.max(ddAbs, peak - v);
    ddPct = Math.max(ddPct, (peak - v) / peak);
  }
  return {
    sharpe: sd > 0 ? (mean / sd) * ann : null,
    sortino: down > 0 ? (mean / down) * ann : null,
    volatility: sd * ann * 100,
    drawdownAbs: ddAbs,
    drawdownPct: ddPct * 100,
    hours: r.length,
  };
}

const marketsWithProfit = (frame) => ["TOTAL", ...Object.keys(frame.assets)].filter((a) => profitHistory[a]);

// both markets added together: one curve per agent, summed on the union of timestamps
function addTotal(ph) {
  const marks = Object.keys(ph);
  const total = { started: Math.min(...marks.map((k) => ph[k].started)), now: ph[marks[0]].now, agents: {} };
  const names = new Set(marks.flatMap((k) => Object.keys(ph[k].agents)));
  for (const name of names) {
    const series = marks.map((k) => ph[k].agents[name]).filter(Boolean);
    const times = [...new Set(series.flatMap((a) => a.points.map((p) => p[0])))].sort((x, y) => x - y);
    total.agents[name] = {
      started: Math.min(...series.map((a) => a.started)),
      points: times.map((t) => [t, Math.round(series.reduce((sum, a) => sum + valueAt(a.points, t), 0) * 100) / 100]),
    };
  }
  ph.TOTAL = total;
}

// The rows are built once and then only their text changes, so a click never lands on a row that was just replaced.
const board = { key: "", refs: {}, subs: {} };

function buildBoard(assets, names) {
  const head = el("tr");
  head.append(el("th", "num", "#"), el("th", null, "Agent"));
  board.subs = {};
  for (const asset of assets) {
    const th = el("th", "num");
    if (asset === sortAsset) th.classList.add("active");
    const btn = el("button", "sort", marketName(asset) + (asset === sortAsset ? " ▼" : ""));
    btn.type = "button";
    btn.dataset.sort = asset;
    board.subs[asset] = el("div", "th-sub", "");
    th.append(btn, board.subs[asset]);
    head.append(th);
  }
  board.refs = {};
  const trs = names.map((name) => {
    const tr = el("tr");
    tr.dataset.agent = name;
    tr.tabIndex = 0;
    const rank = el("td", "num rank", "");
    const nameCell = el("td");
    nameCell.append(agentName(name));
    tr.append(rank, nameCell);
    const cells = {};
    for (const asset of assets) {
      const td = el("td", `num pcell${asset === sortAsset ? " active" : ""}`);
      cells[asset] = { p1: el("div", "p1", ""), p2: el("div", "p2", "") };
      td.append(cells[asset].p1, cells[asset].p2);
      tr.append(td);
    }
    board.refs[name] = { tr, rank, cells };
    return tr;
  });
  const thead = el("thead");
  thead.append(head);
  const tbody = el("tbody");
  tbody.append(...trs);
  $("agents-table").replaceChildren(thead, tbody);
}

function renderLeaderboard(frame) {
  const names = Object.keys(frame.agents);
  if (!names.length) {
    $("agents-table").replaceChildren(el("caption", "empty-row", "No agents connected yet"));
    board.key = "";
    return;
  }
  const assets = marketsWithProfit(frame);
  if (!sortAsset || !assets.includes(sortAsset)) sortAsset = assets[0];
  if (selectedAgent && !frame.agents[selectedAgent]) selectedAgent = null;

  const key = [assets.join(), sortAsset, names.join()].join("|");
  if (key !== board.key) { buildBoard(assets, names); board.key = key; }

  const rows = names.map((name) => ({
    name, ag: frame.agents[name], by: Object.fromEntries(assets.map((a) => [a, windowProfit(a, name, profitWindow)])),
  }));
  const score = (r) => (r.by[sortAsset] ? r.by[sortAsset].profit : -Infinity);
  rows.sort((x, y) => score(y) - score(x));

  for (const asset of assets) {
    const m = profitHistory[asset];
    board.subs[asset].textContent = `${symbolsOf(asset)} · ${duration(m.now - m.started)}`;
  }
  rows.forEach((row, i) => {
    const ref = board.refs[row.name];
    ref.tr.className = row.name === selectedAgent ? "selected" : "";
    ref.rank.textContent = String(i + 1);
    for (const asset of assets) {
      const r = row.by[asset];
      const c = ref.cells[asset];
      if (r) {
        c.p1.className = `p1 ${tone(r.profit)}`;
        tick(c.p1, signed(r.profit), r.profit);
        c.p2.textContent = `${signed((r.profit / row.ag.initial_capital) * 100)}% in ${duration(r.coveredMs)}`;
      } else {
        c.p1.className = "p1 flat";
        c.p1.textContent = "--";
        c.p2.textContent = "not running";
      }
    }
  });

  // reorder only when the ranking changed
  const tbody = $("agents-table").tBodies[0];
  const wanted = rows.map((r) => board.refs[r.name].tr);
  if (wanted.some((tr, i) => tr !== tbody.children[i])) tbody.append(...wanted);
}

// ---------- profit over time chart ----------
const curve = { chart: null, series: {} };

function buildCurve() {
  curve.chart = LightweightCharts.createChart($("curve"), {
    autoSize: true,
    layout: {
      background: { type: "solid", color: "transparent" },
      textColor: COLORS.text,
      fontFamily: monoFont(),
      fontSize: 11,
    },
    grid: { vertLines: { color: COLORS.grid }, horzLines: { color: "#2a2a27" } },
    crosshair: {
      vertLine: { color: "rgba(241, 241, 238, 0.35)", labelBackgroundColor: COLORS.rule },
      horzLine: { color: "rgba(241, 241, 238, 0.35)", labelBackgroundColor: COLORS.rule },
    },
    rightPriceScale: { borderColor: COLORS.rule, scaleMargins: { top: 0.06, bottom: 0.06 } },
    timeScale: {
      borderColor: COLORS.rule,
      timeVisible: true,
      secondsVisible: false,
      tickMarkFormatter: (t, type) => {
        if (profitWindow === "24h" || profitWindow === "1h") return axisLabel(t);
        // ticks inside a day get the day and the hour, so that two ticks never read the same
        return type >= LightweightCharts.TickMarkType.Time ? `${axisDay(t)} ${axisLabel(t)}` : axisDay(t);
      },
    },
    localization: { timeFormatter: (t) => stamp(t * 1000), priceFormatter: (v) => signed(v, 2) },
    handleScroll: false,
    handleScale: false,
  });
}

function renderCurve(frame) {
  const m = profitHistory[curveAsset];
  if (!curve.chart || !m) return;
  $("curve-title").textContent = `Profit over time, ${marketLabel(curveAsset)}`;
  for (const [name, series] of Object.entries(curve.series)) if (!frame.agents[name]) series.setData([]); // agent gone: clear its line
  const from = profitWindow === "all" ? m.started : Math.max(m.started, m.now - WINDOWS[profitWindow].ms);

  for (const name of Object.keys(frame.agents)) {
    if (!curve.series[name]) {
      curve.series[name] = curve.chart.addLineSeries({
        lastValueVisible: true,
        priceLineVisible: false,
        priceFormat: { type: "custom", formatter: (v) => signed(v, 2), minMove: 0.01 },
      });
      if (Object.keys(curve.series).length === 1) {
        curve.series[name].createPriceLine({ price: 0, color: "rgba(241, 241, 238, 0.5)", lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dashed, axisLabelVisible: true, title: "" });
      }
    }
    const series = curve.series[name];
    const a = m.agents[name];
    if (!a) { series.setData([]); continue; }

    // every line starts from zero at the start of the window
    const base = from > a.started ? valueAt(a.points, from) : 0;
    const data = a.points.filter(([t]) => t >= from).map(([t, v]) => ({ time: chartSeconds(t), value: Math.round((v - base) * 100) / 100 }));
    if (from > a.started && (!data.length || data[0].time > chartSeconds(from))) data.unshift({ time: chartSeconds(from), value: 0 });
    // the chart takes whole seconds: when two points fall in the same second, the later one wins
    const unique = [];
    for (const d of data) {
      if (unique.length && unique[unique.length - 1].time === d.time) unique[unique.length - 1] = d; else unique.push(d);
    }
    series.setData(unique);

    const picked = name === selectedAgent;
    const dim = selectedAgent && !picked;
    series.applyOptions({ color: colorFor(name) + (dim ? "66" : ""), lineWidth: picked ? 3 : 2 });
  }
  curve.chart.timeScale().fitContent();
}

let curveLegendKey = "";
function renderCurveLegend(frame) {
  if (curveLegendKey === Object.keys(frame.agents).join()) return;
  curveLegendKey = Object.keys(frame.agents).join();
  const items = Object.keys(frame.agents).map((name) => {
    const b = el("button", "key");
    b.type = "button";
    b.dataset.agent = name;
    const dot = el("span", "dot");
    dot.style.background = colorFor(name);
    b.append(dot, document.createTextNode(name));
    return b;
  });
  $("curve-legend").replaceChildren(...items);
}

// ---------- window and market selectors ----------
function buildSeg(container, items, current, onPick) {
  container.replaceChildren(
    ...items.map(([key, label]) => {
      const b = el("button", null, label);
      b.type = "button";
      b.dataset.key = key;
      b.setAttribute("aria-pressed", String(key === current));
      return b;
    }),
  );
  container.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-key]");
    if (!b) return;
    container.querySelectorAll("button").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
    onPick(b.dataset.key);
  });
}

function buildControls(frame) {
  const assets = marketsWithProfit(frame);
  if (!assets.length) return;
  sortAsset = sortAsset || assets[0];
  curveAsset = curveAsset || assets[0];
  buildSeg($("market-seg"), assets.map((a) => [a, `${marketName(a)} · ${symbolsOf(a)}`]), curveAsset, (key) => setMarket(key));
  buildSeg($("window-seg"), Object.entries(WINDOWS).map(([k, w]) => [k, w.label]), profitWindow, (key) => {
    profitWindow = key;
    renderLeaderboard(lastFrame);
    renderCurve(lastFrame);
    renderDetail(lastFrame);
  });
}

function tradesTable(closed, ag, frame, mkt) {
  const head = el("tr");
  head.append(el("th", null, "Status"), el("th", null, "Time"), el("th", null, "Asset"), el("th", null, "Side"));
  for (const label of ["Size", "Entry", "Exit", "Result"]) head.append(el("th", "num", label));

  const status = (kind) => { const td = el("td"); td.append(el("span", `tr-status ${kind}`, kind.toUpperCase())); return td; };
  const num = (text, cls) => el("td", `num ${cls || ""}`.trim(), text);

  // open positions: still held, so there is no exit yet; the exit column shows the last price and the result is unrealised
  const openRows = Object.entries(ag.positions).filter(([asset, p]) => p.side !== "flat" && (mkt === "TOTAL" || asset === mkt)).map(([asset, p]) => {
    const f = formatFor(asset);
    const tr = el("tr", "is-open");
    const pill = el("td"); pill.append(el("span", `pill ${p.side}`, p.side.toUpperCase()));
    tr.append(
      status("open"), el("td", "tr-time", "now"), el("td", null, asset), pill,
      num(fmt(p.qty, f.qtyDecimals)), num(fmt(p.entry, f.priceDecimals)),
      num(fmt(frame.assets[asset].last, f.priceDecimals), "muted"),
      num(signed(p.unrealized_pnl), tone(p.unrealized_pnl)),
    );
    return tr;
  });

  const closedRows = [...closed].sort((x, y) => y.exit_t - x.exit_t).map((t) => {
    const f = formatFor(t.asset);
    const tr = el("tr");
    tr.append(
      status("closed"),
      el("td", "tr-time", shortStamp(t.exit_t)),
      el("td", null, t.asset),
      (() => { const td = el("td"); td.append(el("span", `pill ${t.side}`, t.side.toUpperCase())); return td; })(),
      num(fmt(t.qty, f.qtyDecimals)),
      num(fmt(t.entry_price, f.priceDecimals)),
      num(fmt(t.exit_price, f.priceDecimals)),
      num(signed(t.pnl), tone(t.pnl)),
    );
    return tr;
  });
  const rows = [...openRows, ...closedRows];
  if (!rows.length) return el("p", "detail-sub", "No trades yet.");

  const thead = el("thead");
  thead.append(head);
  const tbody = el("tbody");
  tbody.append(...rows);
  const table = el("table");
  table.append(thead, tbody);
  const wrap = el("div", "scroll tall");
  wrap.append(table);
  return wrap;
}

function renderDetail(frame) {
  const name = selectedAgent;
  if (!name || !frame.agents[name]) {
    const box = el("div", "empty");
    box.append(el("h2", null, "Agent detail"), el("p", "detail-sub", "Click an agent in the leaderboard or the chart legend to see its description, statistics and trades."));
    $("agent-detail").replaceChildren(box);
    return;
  }
  const ag = frame.agents[name];
  const info = agentInfo[name] || { closed_trades: [] };
  const mkt = curveAsset; // "TOTAL", or one market
  const all = mkt === "TOTAL";
  const closed = info.closed_trades.filter((t) => all || t.asset === mkt);
  const total = closed.reduce((sum, t) => sum + t.pnl, 0);
  const wins = closed.filter((t) => t.pnl > 0).length;
  const pnls = closed.map((t) => t.pnl);

  const head = el("div", "detail-head");
  const title = el("h2");
  title.append(agentName(name));
  head.append(title);
  if (info.label) head.append(el("span", "detail-sub", info.label));
  if (info.kind) head.append(el("span", "kind", info.kind.toUpperCase()));

  // how long each market has been running, in the header
  const running = [];
  const profits = {}; // market -> profit in the window picked above the leaderboard
  for (const asset of marketsWithProfit(frame)) {
    const r = windowProfit(asset, name, profitWindow);
    if (!r) continue;
    profits[asset] = r;
    if (asset !== "TOTAL") running.push(`${marketName(asset)} running ${duration(r.runningMs)}`);
  }
  if (running.length) head.append(el("span", "detail-sub run", running.join("  ·  ")));

  // a section with a small title and an optional note on the right
  const block = (title, note, ...content) => {
    const box = el("section", "dsec");
    const top = el("div", "dsec-top");
    top.append(el("h3", null, title));
    if (note) top.append(el("span", "dsec-note", note));
    box.append(top, ...content);
    return box;
  };
  // a short list, one line per number: the name on the left, the value on the right
  const list = (title, rows, ...extra) => {
    const group = el("div", "stat-group");
    group.append(el("h4", null, title), ...extra);
    const dl = el("dl", "kv");
    for (const [label, value, cls] of rows) {
      const row = el("div", "kv-row");
      row.append(el("dt", null, label), el("dd", cls || "", value));
      dl.append(row);
    }
    group.append(dl);
    return group;
  };
  const num = (v, d = 2) => (v === null || v === undefined || Number.isNaN(v) ? "--" : fmt(v, d));

  // 1. profit: the number that matters, large, then where it came from
  const sel$ = profits[mkt];
  const hero = el("div", "hero-main");
  if (sel$) {
    hero.append(el("div", `hero-value ${tone(sel$.profit)}`, signed(sel$.profit)));
    hero.append(el("div", "hero-sub", `${signed(sel$.profit / (sel$.coveredMs / DAY_MS))} per day`));
  }
  const pos = all ? null : ag.positions[mkt];
  const profitRows = all
    ? Object.entries(profits).filter(([asset]) => asset !== "TOTAL").map(([asset, r]) => [`${marketName(asset)} (${asset})`, signed(r.profit), tone(r.profit)])
    : [["Realised", signed(pos.realized_pnl), tone(pos.realized_pnl)], ["Unrealised", signed(pos.unrealized_pnl), tone(pos.unrealized_pnl)]];
  const profitGroup = list("Profit", profitRows, hero);

  // 2. account: equity and cash belong to the whole agent, so for one market the position in it is shown instead
  const f = all ? null : formatFor(mkt);
  const accountGroup = all
    ? list("Account", [["Equity", fmt(ag.equity, 2)], ["Cash", fmt(ag.cash, 2)], ["Last trade", lastTradeText(name, frame.t)]])
    : list(`Position in ${mkt}`, [
        ["Now", pos.side === "flat" ? "Flat" : `${pos.side === "long" ? "Long" : "Short"} ${fmt(pos.qty, f.qtyDecimals)} @ ${fmt(pos.entry, f.priceDecimals)}`],
        ["Last trade", lastTradeText(name, frame.t, mkt)],
      ]);

  // 3. its closed trades, all time
  const losses = closed.length - wins;
  const has = closed.length > 0;
  const tradesGroup = list("Closed trades", [
    ["Closed", String(closed.length)],
    ["Win rate", has ? `${fmt((wins / closed.length) * 100, 0)}%` : "--"],
    ["Wins / losses", has ? `${wins} / ${losses}` : "--"],
    ["Average", has ? signed(total / closed.length) : "--", has ? tone(total) : ""],
    ["Best", has ? signed(Math.max(...pnls)) : "--", has ? "up" : ""],
    ["Worst", has ? signed(Math.min(...pnls)) : "--", has ? "down" : ""],
  ]);

  // 4. risk, for the market and the period chosen above
  const risk = riskStats(mkt, name, profitWindow);
  const riskGroup = list("Risk", [
    ["Sharpe", risk ? num(risk.sharpe) : "--", risk && risk.sharpe !== null ? tone(risk.sharpe) : ""],
    ["Sortino", risk ? num(risk.sortino) : "--", risk && risk.sortino !== null ? tone(risk.sortino) : ""],
    ["Volatility", risk ? `${fmt(risk.volatility, 2)}%` : "--"],
    ["Max drawdown", risk ? `-${fmt(risk.drawdownAbs, 2)}` : "--", risk && risk.drawdownAbs > 0 ? "down" : ""],
    ["Max drawdown %", risk ? `-${fmt(risk.drawdownPct, 2)}%` : "--", risk && risk.drawdownAbs > 0 ? "down" : ""],
  ]);
  const riskNote = el("p", "dsec-foot", risk
    ? `Risk uses ${risk.hours} hourly returns, annualised, risk free rate 0. Closed trades count all time.`
    : "Risk needs at least a day of history in this period. Closed trades count all time.");

  const groups = el("div", "stat-groups");
  groups.append(profitGroup, accountGroup, tradesGroup, riskGroup);
  const statsBlock = block("Statistics", `${marketLabel(mkt)}, ${WINDOWS[profitWindow].label.toLowerCase()}`, groups, riskNote);

  // trades: the ones still open (current positions) first, then the closed ones
  const openCount = Object.entries(ag.positions).filter(([asset, p]) => p.side !== "flat" && (all || asset === mkt)).length;
  const tradesBlock = block("Trades", `${marketLabel(mkt)}: ${openCount} open, ${closed.length} closed`, tradesTable(closed, ag, frame, mkt));

  // the strategy, on top: what it does, and what it looks for
  const strategy = el("div", "strategy");
  if (info.description) strategy.append(el("p", "strategy-main", info.description));
  if (info.looks_for) {
    const looks = el("div", "strategy-looks");
    looks.append(el("span", "k", "Looks for"), el("p", null, info.looks_for));
    strategy.append(looks);
  }

  const parts = [head, strategy, statsBlock, tradesBlock];
  const box = $("agent-detail");
  const scrolls = [...box.querySelectorAll(".scroll")].map((n) => n.scrollTop);
  box.replaceChildren(...parts);
  box.querySelectorAll(".scroll").forEach((n, i) => { n.scrollTop = scrolls[i] || 0; });
}

function selectAgent(name) {
  selectedAgent = name === selectedAgent ? null : name; // click again to clear
  renderLeaderboard(lastFrame);
  renderCurve(lastFrame);
  renderDetail(lastFrame);
}

function wireLeaderboard() {
  const table = $("agents-table");
  const pick = (e) => e.target.closest("tr[data-agent]");
  table.addEventListener("click", (e) => {
    const sort = e.target.closest("button.sort");
    if (sort) { setMarket(sort.dataset.sort); return; }
    const tr = pick(e);
    if (tr) selectAgent(tr.dataset.agent);
  });
  table.addEventListener("keydown", (e) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const tr = pick(e);
    if (!tr || e.target.closest("button")) return;
    e.preventDefault();
    selectAgent(tr.dataset.agent);
    table.querySelector(`tr[data-agent="${tr.dataset.agent}"]`)?.focus();
  });
  $("curve-legend").addEventListener("click", (e) => {
    const b = e.target.closest("button[data-agent]");
    if (b) selectAgent(b.dataset.agent);
  });
}

// how long ago this bot last traded; bots can stay quiet for a long time
function lastTradeText(name, now, asset) {
  let last = -Infinity;
  for (const t of state.trades) if (botOf(t) === name && (!asset || t.asset === asset) && t.t > last) last = t.t;
  if (last === -Infinity) return "none yet";
  const ms = Math.max(0, now - last);
  return ms < 60000 ? `${Math.floor(ms / 1000)}s ago` : `${duration(ms)} ago`;
}

// ---------- trades list: one table per market, side by side, with pages ----------
// Each market keeps how many trades it skips from the newest. At the newest page new trades just appear on top; on an
// older page the offset moves with them, so the rows being read do not shift under the reader.
let tradesDrawn = -1;
const tradesView = {}; // asset -> { start, count }
function renderTrades(trades) {
  if (tradesDrawn === state.tradeVersion) return;
  tradesDrawn = state.tradeVersion;
  const grid = $("trades");

  const tables = Object.keys(panels).map((asset) => {
    const all = trades.filter((t) => t.asset === asset).sort((x, y) => y.t - x.t);
    const view = tradesView[asset] || (tradesView[asset] = { start: 0, count: all.length });
    if (view.start > 0) view.start += all.length - view.count;
    view.count = all.length;
    view.start = Math.max(0, Math.min(view.start, Math.max(0, all.length - 1)));
    const rows = all.slice(view.start, view.start + TRADES_SHOWN);
    const f = formatFor(asset);

    const box = el("div", "trades-market");
    const title = el("h3", null, asset);
    title.append(el("span", "trades-count", `${all.length} trades`));
    const list = el("ul", "trades");
    const head = el("li", "head");
    for (const label of ["Time", "Bot", "Side", "Fill", "Status"]) head.append(el("span", null, label));
    list.append(head);
    if (!rows.length) list.append(el("li", "empty-row", "No trades yet"));
    for (const t of rows) {
      const li = el("li");
      const who = el("span", "tr-bot");
      who.append(agentName(botOf(t)));
      li.append(
        el("span", "tr-time", clock(t.t)),
        who,
        el("span", `tr-side ${botSide(t) === "buy" ? "up" : "down"}`, botSide(t).toUpperCase()),
        el("span", "tr-fill", `${fmt(t.qty, f.qtyDecimals)} @ ${fmt(t.price, f.priceDecimals)}`),
        el("span", `tr-status ${t.status || "closed"}`, (t.status || "closed").toUpperCase()),
      );
      list.append(li);
    }

    const go = (start) => { view.start = Math.max(0, start); tradesDrawn = -1; renderTrades(state.trades); };
    const pages = Math.max(1, Math.ceil(all.length / TRADES_SHOWN));
    const current = Math.min(pages, Math.floor(view.start / TRADES_SHOWN) + 1);
    // first page, last page, the current one and its neighbours; "..." for the gaps
    const shown = [...new Set([1, current - 1, current, current + 1, pages].filter((n) => n >= 1 && n <= pages))].sort((x, y) => x - y);
    const pager = el("div", "trades-pager");
    const range = all.length ? `${view.start + 1} to ${Math.min(all.length, view.start + TRADES_SHOWN)} of ${all.length}` : "0 of 0";
    const nums = el("div", "pager-nums");
    shown.forEach((n, i) => {
      if (i && n - shown[i - 1] > 1) nums.append(el("span", "pager-gap", "..."));
      const btn = el("button", `pager-btn${n === current ? " current" : ""}`, String(n));
      btn.type = "button";
      if (n === current) btn.setAttribute("aria-current", "page");
      btn.setAttribute("aria-label", `Page ${n}`);
      btn.addEventListener("click", () => go((n - 1) * TRADES_SHOWN));
      nums.append(btn);
    });
    pager.append(el("span", "pager-range", range), nums);

    box.append(title, list, pager);
    return box;
  });
  grid.replaceChildren(...tables);
}

// ---------- connection state ----------
// "static": one fixed frame. "replay": frames from a recording. "live": frames arriving. "stale": a frame is late.
const CONNECTION = { static: "static frame", replay: "replay", live: "live", stale: "stale", reconnecting: "reconnecting", offline: "offline" };
let lastFrameAt = null; // set by onFrame; stays null while the page shows a static frame or a replay

function setConnection(state, detail) {
  const chip = $("chip-source");
  chip.dataset.state = state;
  chip.textContent = detail ? `${CONNECTION[state]} · ${detail}` : CONNECTION[state];
}

// the future websocket handler calls this for every frame
function onFrame(frame) {
  ingest(frame);
  render(frame);
  lastFrameAt = performance.now();
  const lag = frame.server_t ? Date.now() - frame.server_t : null;
  setConnection("live", lag !== null && lag >= 0 ? `${Math.round(lag)} ms` : "");
}

// no frame for a while: say so instead of quietly showing old numbers
setInterval(() => {
  if (lastFrameAt === null) return;
  const quiet = performance.now() - lastFrameAt;
  if (quiet > 10000) setConnection("offline", `last frame ${Math.round(quiet / 1000)} s ago`);
  else if (quiet > 2000) setConnection("stale", `${(quiet / 1000).toFixed(1)} s`);
}, 500);

// ---------- what a frame changes ----------
// Candles, trades, closed trades and profit points all grow from the frames. ingest() is cheap, so it runs for every frame
// even when the screen only redraws five times a second.
const PROFIT_POINT_MS = 5000;
let lastProfitPoint = -Infinity;

function ingest(frame) {
  const sent = new Set();
  for (const tr of frame.trades || []) {
    state.trades.push(tr);
    if (tr.id !== undefined) state.tradeById.set(tr.id, tr);
    sent.add(tr.asset);
  }
  for (const id of frame.closed_ids || []) {
    const tr = state.tradeById.get(id);
    if (tr) tr.status = "closed";
  }
  if ((frame.trades && frame.trades.length) || (frame.closed_ids && frame.closed_ids.length)) state.tradeVersion++;

  for (const ev of frame.closed_trades || []) {
    const info = agentInfo[ev.agent];
    if (!info) continue;
    const { agent, ...rest } = ev;
    info.closed_trades.push(rest);
  }

  // candles: the open bar follows the last price, a new bar starts when the time crosses its boundary
  for (const [asset, x] of Object.entries(frame.assets)) {
    const bars = state.history.candles[asset];
    if (!bars) continue;
    // volume of the market (not only ours): the change in volume_total since the previous frame
    state.volTotal = state.volTotal || {};
    const before = state.volTotal[asset];
    const volume = before === undefined ? 0 : Math.max(0, x.volume_total - before);
    state.volTotal[asset] = x.volume_total;
    for (const [key, iv] of Object.entries(INTERVALS)) {
      const rows = bars[key];
      const bucket = Math.floor(frame.t / iv.ms) * iv.ms;
      const last = rows[rows.length - 1];
      if (last && last[0] === bucket) {
        last[2] = Math.max(last[2], x.last);
        last[3] = Math.min(last[3], x.last);
        last[4] = x.last;
        last[5] = Math.round((last[5] + volume) * 100) / 100;
      } else if (!last || bucket > last[0]) {
        const open = last ? last[4] : x.last;
        rows.push([bucket, open, Math.max(open, x.last), Math.min(open, x.last), x.last, Math.round(volume * 100) / 100]);
      }
    }
  }

  // profit curves: a new point every few seconds, per market and in total. Between two points the last one follows the frame,
  // so the leaderboard and the curves always agree with the frame in view.
  if (profitHistory.TOTAL) {
    const commit = frame.t - lastProfitPoint >= PROFIT_POINT_MS;
    const put = (series, v) => {
      const pts = series.points;
      if (series.live) pts[pts.length - 1] = [frame.t, v]; else pts.push([frame.t, v]);
      series.live = !commit;
    };
    for (const name of Object.keys(frame.agents)) {
      let total = 0;
      for (const asset of Object.keys(frame.assets)) {
        const p = frame.agents[name].positions[asset];
        const v = Math.round((p.realized_pnl + p.unrealized_pnl) * 100) / 100;
        total += v;
        const series = profitHistory[asset] && profitHistory[asset].agents[name];
        if (series) put(series, v);
      }
      const t = profitHistory.TOTAL.agents[name];
      if (t) put(t, Math.round(total * 100) / 100);
    }
    for (const m of Object.values(profitHistory)) m.now = frame.t;
    if (commit) lastProfitPoint = frame.t;
  }
}

// ---------- put it together ----------
let lastCurveDraw = -Infinity;

function render(frame) {
  lastFrame = frame;
  Object.keys(frame.agents).forEach(colorFor); // same colour for an agent everywhere
  $("chip-time").textContent = `sim time ${clock(frame.t)}`;
  $("chip-real").textContent = frame.real_t ? `real time ${realClock(frame.real_t)}` : "real time --";

  for (const [asset, a] of Object.entries(frame.assets)) {
    if (!panels[asset]) buildPanel(asset);
    renderQuote(asset, a);
    renderBook(asset, a);
    renderChart(asset, a);
  }
  renderLegend(Object.keys(frame.agents));
  renderLeaderboard(frame);
  renderCurveLegend(frame);
  const now = performance.now();
  if (now - lastCurveDraw > 1000) { // the profit curves get a new point every few seconds
    lastCurveDraw = now;
    renderCurve(frame);
  }
  renderDetail(frame);
  renderTrades(state.trades);
}

// ---------- replay ----------
// Plays a recording of frames at its own speed. The frames have the format the server will send,
// so ingest() and render() do not know where they come from.
const SPEEDS = { 1: "1×", 10: "10×", 60: "60×" };
const replay = { data: null, baseline: null, idx: 0, pos: 0, playing: false, speed: 1, lastTs: 0, lastRender: 0, ui: {} };

function resetToStart() {
  const b = structuredClone(replay.baseline);
  state = { history: b.history, trades: b.trades, tradeById: new Map(b.trades.filter((t) => t.id !== undefined).map((t) => [t.id, t])), tradeVersion: 1,
    volTotal: Object.fromEntries(Object.entries(replay.data.frames[0].assets).map(([a, x]) => [a, x.volume_total])) };
  profitHistory = b.profit;
  agentInfo = b.info;
  lastProfitPoint = -Infinity;
  tradesDrawn = -1;
  for (const p of Object.values(panels)) { p.needsFull = true; p.needsView = true; p.markerKey = null; }
  replay.idx = 0;
  replay.pos = 0;
}

function seek(index) {
  if (index < replay.idx) resetToStart();
  for (let i = replay.idx + 1; i <= index; i++) ingest(replay.data.frames[i]);
  replay.idx = index;
  replay.pos = index;
  lastCurveDraw = -Infinity;
  render(replay.data.frames[index]);
  updateReplayUi();
}

function replayTick(ts) {
  if (!replay.playing) return;
  const frames = replay.data.frames;
  const elapsed = ts - replay.lastTs;
  replay.lastTs = ts;
  replay.pos = Math.min(frames.length - 1, replay.pos + (elapsed / 1000) * replay.data.fps * replay.speed);
  const target = Math.floor(replay.pos);
  if (target > replay.idx) {
    for (let i = replay.idx + 1; i <= target; i++) ingest(frames[i]);
    replay.idx = target;
    // five redraws a second at most, whatever the speed
    if (ts - replay.lastRender >= 190 || target === frames.length - 1) {
      replay.lastRender = ts;
      render(frames[target]);
      updateReplayUi();
    }
  }
  if (replay.idx >= frames.length - 1) { setPlaying(false); return; }
  requestAnimationFrame(replayTick);
}

function setPlaying(on) {
  replay.playing = on;
  if (on && replay.idx >= replay.data.frames.length - 1) resetToStart();
  if (on) { replay.lastTs = performance.now(); replay.lastRender = 0; requestAnimationFrame(replayTick); }
  updateReplayUi();
}

function fmtReplayTime(frameIndex) {
  const s = Math.floor(frameIndex / replay.data.fps);
  return `${Math.floor(s / 60)}:${two(s % 60)}`;
}

function updateReplayUi() {
  const u = replay.ui;
  if (!u.play) return;
  const end = replay.idx >= replay.data.frames.length - 1;
  u.play.textContent = replay.playing ? "Pause" : end ? "Replay" : "Play";
  u.slider.value = String(replay.idx);
  u.time.textContent = `${fmtReplayTime(replay.idx)} / ${fmtReplayTime(replay.data.frames.length - 1)}`;
  u.speed.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.key) === replay.speed)));
  setConnection("replay", replay.playing ? `playing ${SPEEDS[replay.speed]}` : end ? "ended" : "paused");
}

function buildReplayBar() {
  const bar = $("replay");
  const play = el("button", "play", "Play");
  play.type = "button";
  play.addEventListener("click", () => setPlaying(!replay.playing));

  const speed = el("div", "seg");
  speed.setAttribute("role", "group");
  speed.setAttribute("aria-label", "Replay speed");
  buildSeg(speed, Object.entries(SPEEDS).map(([k, label]) => [k, label]), String(replay.speed), (key) => {
    replay.speed = Number(key);
    updateReplayUi();
  });

  const slider = el("input");
  slider.type = "range";
  slider.min = "0";
  slider.max = String(replay.data.frames.length - 1);
  slider.value = "0";
  slider.setAttribute("aria-label", "Replay position");
  slider.addEventListener("input", () => seek(Number(slider.value)));

  const time = el("span", "replay-time", "");
  bar.append(el("span", "replay-label", "Replay"), play, speed, slider, time);
  bar.hidden = false;
  replay.ui = { play, speed, slider, time };
}

async function getJSON(path) {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json();
}

// ---------- short introductions placed before the markets and before the agents ----------
// Everything here comes from data (the experiment file, the agent info and the frame), so changing a market or an agent
// changes these parts too.
let experiment = null;
function buildIntros(frame) {
  const exp = experiment || {};
  if (exp.title) { $("title").textContent = exp.title; document.title = exp.title; }
  if (exp.subtitle) $("subtitle").textContent = exp.subtitle;

  // markets: from the experiment file, or from the frame when there is no file
  const markets = exp.markets && exp.markets.length ? exp.markets : Object.keys(frame.assets).map((asset) => ({ asset, kind: formatFor(asset).tag, name: asset }));
  const mBox = $("intro-markets");
  if (exp.markets_intro) mBox.append(el("p", "intro-text", exp.markets_intro));
  const mList = el("div", "about-markets");
  for (const m of markets) {
    const card = el("div", "about-card");
    const top = el("div", "about-card-top");
    top.append(el("span", "about-asset", m.asset), el("span", "about-tag", (m.kind || "").toUpperCase()));
    card.append(top, el("div", "about-name", m.name || m.asset));
    if (m.description) card.append(el("p", null, m.description));
    mList.append(card);
  }
  mBox.append(mList);
  mBox.hidden = false;

  // agents: from the agent info, in the order of the frame
  const capital = Object.values(frame.agents)[0]?.initial_capital;
  const aBox = $("intro-agents");
  if (exp.agents_intro) aBox.append(el("p", "intro-text", exp.agents_intro.replace("{capital}", capital !== undefined ? fmt(capital, 0) : "the same capital")));
  const aList = el("div", "about-agents");
  for (const name of Object.keys(frame.agents)) {
    const info = agentInfo[name] || {};
    const card = el("button", "about-card agent");
    card.type = "button";
    card.dataset.agent = name;
    const top = el("div", "about-card-top");
    top.append(agentName(name));
    if (info.kind) top.append(el("span", "about-tag", info.kind.toUpperCase()));
    card.append(top);
    if (info.label) card.append(el("div", "about-name", info.label));
    if (info.description) card.append(el("p", null, info.description));
    aList.append(card);
  }
  aList.addEventListener("click", (e) => {
    const card = e.target.closest("button[data-agent]");
    if (!card) return;
    if (selectedAgent !== card.dataset.agent) selectAgent(card.dataset.agent);
    $("agent-detail").scrollIntoView({ behavior: "smooth", block: "start" });
  });
  aBox.append(aList);
  aBox.hidden = false;
}

async function start() {
  try {
    getJSON("fixtures/experiment_example.json").then((x) => { experiment = x; }, () => {});
    const [frame, history, info, profit] = await Promise.all([
      getJSON("fixtures/frame_example.json"),
      getJSON("fixtures/history_example.json"),
      getJSON("fixtures/agents_example.json"),
      getJSON("fixtures/profit_history_example.json"),
    ]);
    agentInfo = info;
    profitHistory = profit;
    addTotal(profitHistory);
    lastFrame = frame;
    state = { history, trades: [...history.recent_trades, ...frame.trades], tradeById: new Map(), tradeVersion: 1 };
    await Promise.resolve(); // the experiment file is usually here by now
    buildIntros(frame);
    buildControls(frame);
    buildCurve();
    wireLeaderboard();
    render(frame);
    setConnection("static");
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(applyChartFont);

    // a recording next to the static frame: play it. Without one the page stays on the static frame.
    try {
      replay.data = await getJSON("fixtures/replay_example.json");
    } catch (err) {
      return;
    }
    replay.baseline = { history: structuredClone(history), trades: structuredClone(replay.data.init.recent_trades), profit: structuredClone(profitHistory), info: structuredClone(agentInfo) };
    buildReplayBar();
    resetToStart();
    seek(0);
    if (!new URLSearchParams(location.search).has("paused")) setPlaying(true);
  } catch (err) {
    const box = $("error");
    box.hidden = false;
    box.textContent =
      `Could not load the example data (${err.message}). ` +
      `Open this page through a local server, for example: python3 -m http.server`;
  }
}

start();
