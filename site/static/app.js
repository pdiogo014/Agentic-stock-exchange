// Agent exchange monitor.
// For now it reads one fixed frame from fixtures/ and draws it.
// Later the frames will arrive over a websocket: only start() changes,
// the render functions stay the same.

// ---------- settings ----------
const ASSET_FORMAT = {
  SIM: { priceDecimals: 4, qtyDecimals: 0, tag: "simulated", market: "Simulated", groups: [0.0001, 0.0005, 0.001, 0.01] },
  BTCUSDT: { priceDecimals: 2, qtyDecimals: 5, tag: "real feed", market: "Real", groups: [0.01, 0.1, 1, 10] },
};
// groups: the price steps the order book can be grouped into, the first is the tick of the market
// Markets drawn from the real feed (tools/live_server.py), outside ingest(). Their quote, book
// and candles come only from the live frames, with real UTC times; everything else on the page stays as it was.
const LIVE_ASSETS = ["BTCUSDT"];
const isLive = (asset) => LIVE_ASSETS.includes(asset);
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
const BOOK_LEVELS = 10; // rows per side of the order book, after grouping
const TAPE_SHOWN = 30; // rows in the trade list beside the book
const TRADES_SHOWN = 12;
const TRADES_KEPT = 2000; // trades of our agents kept in the page
const CLOSED_KEPT = 200; // closed trades kept per agent
// lines drawn over the candles, switched on and off under the chart
const INDICATORS = {
  vwap: { label: "VWAP", color: "#ffd84a", width: 2 },
  ma20: { label: "MA 20", color: "#e879f9", width: 1 },
  ma50: { label: "MA 50", color: "#7dd3fc", width: 1 },
};
const indicatorsOn = { vwap: false, ma20: false, ma50: false, volume: true };
const AGENT_COLORS = ["#5b8cff", "#ffa133", "#b48cff", "#2ee6c5", "#ff6fa8", "#b6e34a"];
// a short coloured flash when a number changes, green for up and red for down, so live updates are easy to see.
// One flash per number at a time, and none in a tab nobody sees: there the browser never ends them, so they pile up for
// hours and freeze the page when the tab is opened again.
function tick(node, text, value) {
  const changed = node.textContent !== text;
  node.textContent = text;
  if (!changed || node._v === undefined || value === node._v) { node._v = value; return; }
  const color = value > node._v ? "56,214,138" : "255,92,77";
  node._v = value;
  if (!node.animate || document.hidden) return;
  if (node._flash) node._flash.cancel();
  node._flash = node.animate([{ backgroundColor: `rgba(${color},0.45)` }, { backgroundColor: `rgba(${color},0)` }], { duration: 700, easing: "ease-out" });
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
// Both markets run on real time (UTC). "12-21 13:05:03.400"
const clock = (ms) => new Date(ms).toISOString().slice(5, 23).replace("T", " ");
// "12-21 13:05:03"
const stamp = (ms) => clock(ms).slice(0, 14);
// "12-21 13:05"
const shortStamp = (ms) => clock(ms).slice(0, 11);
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
const realDay = (sec) => new Date(sec * 1000).toISOString().slice(5, 10); // "12-21"


// ---------- market panels ----------
const panels = {}; // asset -> { card, chart, series, lines, refs, tip, chartBox, markerGroups }

const EXPAND_ICON =
  '<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
  '<path d="M6 2H2v4M10 2h4v4M6 14H2v-4M10 14h4v-4"/></svg>';

function buildPanel(asset) {
  const f = formatFor(asset);
  const card = el("article", "card market");
  card.dataset.asset = asset;
  card.hidden = true; // showMarket() shows one market at a time

  // ticker bar, like on an exchange: name, last price and its change over 24 hours, then the day's numbers
  const head = el("header", "mk-head");
  const id = el("div", "mk-id");
  const nameRow = el("div", "mk-name");
  nameRow.append(el("h2", null, asset));
  const kind = f.tag ? el("span", "kind", f.tag.toUpperCase()) : null;
  if (kind) nameRow.append(kind);
  const priceRow = el("div", "mk-price");
  const last = el("div", "mk-last", "--");
  const change = el("div", "mk-change flat", "");
  priceRow.append(last, change);
  id.append(nameRow, priceRow);

  const refs = { last, change, kind };
  const quote = el("dl", "quote");
  for (const [key, label] of [
    ["dayHigh", "24h high"],
    ["dayLow", "24h low"],
    ["dayVolume", "24h volume"],
    ["spread", "Spread"],
  ]) {
    const cell = el("div", "q");
    refs[key] = el("dd", null, "--");
    cell.append(el("dt", null, label), refs[key]);
    if (key === "spread") {
      refs.spreadBps = el("span", "q-sub", "");
      cell.append(refs.spreadBps);
    }
    quote.append(cell);
  }
  head.append(id, quote);

  // one button per market above the screen, with its price and change, like the market list of an exchange
  const pick = el("button", "pick");
  pick.type = "button";
  pick.dataset.asset = asset;
  const tabTop = el("span", "tab-top");
  tabTop.append(el("span", "tab-name", asset), el("span", "tab-kind", (f.tag || "").toUpperCase()));
  refs.tabPrice = el("span", "tab-price", "--");
  refs.tabChange = el("span", "tab-change flat", "");
  const tabBottom = el("span", "tab-bottom");
  tabBottom.append(refs.tabPrice, refs.tabChange);
  pick.append(tabTop, tabBottom);
  pick.addEventListener("click", () => showMarket(asset, true));
  $("market-pick").append(pick);

  refs.legend = el("div", "legend");

  // chart on the left; order book and trade list on the right
  const body = el("div", "mk-body");
  const chartBox = el("div", "chart");
  const tip = el("div", "tip");
  tip.hidden = true;
  chartBox.append(tip);

  const side = el("div", "mk-side");
  const bookHead = el("div", "side-head");
  const groupPick = el("select", "group-pick");
  groupPick.setAttribute("aria-label", `${asset} order book price step`);
  for (const step of f.groups || [10 ** -f.priceDecimals]) {
    const o = el("option", null, String(step));
    o.value = String(step);
    groupPick.append(o);
  }
  groupPick.addEventListener("change", () => {
    panels[asset].group = Number(groupPick.value);
    if (panels[asset].last) renderBook(asset, panels[asset].last.a);
  });
  const groupLabel = el("label", "group-label", "Step");
  groupLabel.append(groupPick);
  bookHead.append(el("h3", null, "Order book"), groupLabel);
  refs.book = el("div", "book");
  const tapeHead = el("div", "side-head");
  tapeHead.append(el("h3", null, "Market trades"));
  refs.tape = el("div", "tape");
  side.append(bookHead, refs.book, tapeHead, refs.tape);
  body.append(chartBox, side);

  const expand = el("button", "expand");
  expand.type = "button";
  expand.setAttribute("aria-label", `Enlarge ${asset} chart`);
  expand.innerHTML = EXPAND_ICON; // static markup, no data inside
  expand.append(el("span", "expand-label", "Enlarge"));
  expand.addEventListener("click", () => toggleExpand(card));

  const close = el("button", "mk-close", "Close ✕");
  close.type = "button";
  close.addEventListener("click", collapse);

  // toolbar above the chart: candle size and indicators on the left, trade arrows and enlarge on the right
  const tools = el("div", "mk-tools");
  const rangeSeg = el("div", "seg");
  rangeSeg.setAttribute("role", "group");
  rangeSeg.setAttribute("aria-label", `${asset} candle size`);
  const indSeg = el("div", "seg toggles");
  indSeg.setAttribute("role", "group");
  indSeg.setAttribute("aria-label", `${asset} indicators`);
  for (const [key, label, color] of [...Object.entries(INDICATORS).map(([k, d]) => [k, d.label, d.color]), ["volume", "Vol", null]]) {
    const b = el("button", null, "");
    b.type = "button";
    b.dataset.ind = key;
    b.setAttribute("aria-pressed", String(indicatorsOn[key]));
    if (color) {
      const swatch = el("span", "swatch");
      swatch.style.background = color;
      b.append(swatch);
    }
    b.append(document.createTextNode(label));
    indSeg.append(b);
  }
  indSeg.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-ind]");
    if (b) toggleIndicator(b.dataset.ind);
  });
  const toolsLeft = el("div", "tools-group");
  toolsLeft.append(rangeSeg, indSeg);
  const toolsRight = el("div", "tools-group");
  toolsRight.append(refs.legend, expand);
  tools.append(toolsLeft, toolsRight);

  card.append(head, tools, body, close);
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
      // simulated markets: the chart reads these times as dates in 1970, so a "day" mark is a new simulation day.
      // live markets: real times, so a "day" mark is a real date (UTC)
      tickMarkFormatter: (time, type) => (type >= LightweightCharts.TickMarkType.Time ? axisLabel(time) : realDay(time)),
    },
    localization: { timeFormatter: (sec) => realClock(sec * 1000), priceFormatter: (p) => fmt(p, f.priceDecimals) },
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
  volume.applyOptions({ visible: indicatorsOn.volume });
  const ind = {};
  for (const [key, d] of Object.entries(INDICATORS)) {
    ind[key] = chart.addLineSeries({
      color: d.color, lineWidth: d.width, visible: indicatorsOn[key],
      priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
    });
  }

  // open, high, low, close of the bar under the cursor, top left like on TradingView
  const ohlc = el("div", "ohlc");
  chartBox.append(ohlc);

  const emptyNote = el("div", "empty-note", "No price data yet");
  emptyNote.hidden = true;
  chartBox.append(emptyNote);

  panels[asset] = { card, pick, chart, series, volume, ind, ohlc, refs, tip, chartBox, emptyNote, markerGroups: [], interval: "1m", needsView: true, needsFull: true, hover: false, markerKey: null, barCount: 0, last: null, lastBar: null, lastLine: null, group: Number(groupPick.value), tapeKey: null };
  // A hidden chart has no width, and bars placed then get squeezed on the right, with an empty space on the left. So the
  // view waits for the width. With few bars, a new width (window, phone turned) also puts all of them back in view.
  chart.timeScale().subscribeSizeChange((width) => {
    const p = panels[asset];
    if (!width || !p.barCount || !(p.needsView || p.barCount <= BARS_SHOWN)) return;
    showLatestBars(p);
    p.needsView = false;
  });
  // the market seen last time comes back; otherwise the first one
  if (asset === saved("market") || !Object.values(panels).some((x) => !x.card.hidden)) showMarket(asset, false);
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

// what the person picked last time: "market" is one of the markets, "page" one of the two tabs
const saved = (key) => { try { return localStorage.getItem(key); } catch { return null; } };
const remember = (key, value) => { try { localStorage.setItem(key, value); } catch { /* private mode: not remembered */ } };

// one market on screen at a time; save: remember it for the next visit (only when the person picked it)
function showMarket(asset, save) {
  if (save) remember("market", asset);
  collapse();
  for (const [name, p] of Object.entries(panels)) {
    const on = name === asset;
    p.card.hidden = !on;
    p.pick.setAttribute("aria-pressed", String(on));
    if (on) { p.needsView = true; if (p.last) renderChart(name, p.last.a); }
  }
}

// the two tabs. research.js draws Strategies and shows its tab when the data is there
const MARKETS = "MARKETS", STRATEGIES = "STRATEGIES";
function showPage(page, save) {
  if (save) remember("page", page);
  collapse();
  document.body.classList.toggle("on-page", page === STRATEGIES);
  for (const [name, tab] of [[MARKETS, "tab-markets"], [STRATEGIES, "tab-strategies"]]) $(tab).setAttribute("aria-selected", String(name === page));
  document.dispatchEvent(new CustomEvent("page", { detail: page }));
  const shown = Object.keys(panels).find((name) => !panels[name].card.hidden);
  if (page === MARKETS && shown) showMarket(shown, false); // its chart had no width while the page was hidden
}
$("tab-markets").addEventListener("click", () => showPage(MARKETS, true));
$("tab-strategies").addEventListener("click", () => showPage(STRATEGIES, true));

// the last 24 hours from the one hour candles: the open 24 hours ago, the high, low and volume since, and the change to
// the last price (on the simulated market, 24 simulated hours)
function dayStats(asset, last) {
  const rows = state.history.candles[asset] && state.history.candles[asset]["1h"];
  if (!rows || !rows.length) return null;
  const from = rows[rows.length - 1][0] - 23 * 3600000;
  let i = rows.length - 1;
  while (i > 0 && rows[i - 1][0] >= from) i--;
  const day = rows.slice(i);
  return {
    open: day[0][1],
    high: Math.max(last, ...day.map((r) => r[2])),
    low: Math.min(last, ...day.map((r) => r[3])),
    volume: day.reduce((sum, r) => sum + r[5], 0),
    change: last - day[0][1],
  };
}

function renderQuote(asset, a) {
  const f = formatFor(asset);
  const r = panels[asset].refs;
  const spread = a.best_ask - a.best_bid;
  const mid = (a.best_ask + a.best_bid) / 2;
  tick(r.last, fmt(a.last, f.priceDecimals), a.last);
  r.tabPrice.textContent = fmt(a.last, f.priceDecimals);
  r.spread.textContent = fmt(spread, f.priceDecimals);
  const bps = (spread / mid) * 10000;
  r.spreadBps.textContent = `${fmt(bps, bps < 1 ? 2 : 1)} bps`;
  const day = dayStats(asset, a.last);
  if (!day) return;
  const pct = (day.change / day.open) * 100;
  r.change.className = `mk-change ${tone(day.change)}`;
  r.change.textContent = `${signed(day.change, f.priceDecimals)}  ${signed(pct)}%`;
  r.tabChange.className = `tab-change ${tone(day.change)}`;
  r.tabChange.textContent = `${signed(pct)}%`;
  r.dayHigh.textContent = fmt(day.high, f.priceDecimals);
  r.dayLow.textContent = fmt(day.low, f.priceDecimals);
  r.dayVolume.textContent = fmt(day.volume, f.qtyDecimals ? 2 : 0);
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

// one side of the book in steps of `step`: asks round up and bids round down, like on an exchange, so a grouped
// level never shows a better price than the orders in it. The levels arrive best first, and stay in that order.
function groupLevels(levels, step, roundUp) {
  const out = new Map();
  for (const [price, qty] of levels) {
    const k = roundUp ? Math.ceil(price / step - 1e-9) : Math.floor(price / step + 1e-9);
    out.set(k, (out.get(k) || 0) + qty);
  }
  return [...out].map(([k, qty]) => [k * step, qty]);
}
const decimalsOf = (step) => (step >= 1 ? 0 : String(step).split(".")[1].length);

const narrow = matchMedia("(max-width: 900px)"); // the book goes under the chart there, with all its rows
function renderBook(asset, a) {
  const f = formatFor(asset);
  const p = panels[asset];
  const box = p.refs.book;
  if (!a.book.asks.length && !a.book.bids.length) { box.replaceChildren(el("div", "empty-row", "Order book is empty")); return; }
  const dec = Math.min(f.priceDecimals, decimalsOf(p.group));
  // on a short screen fewer rows per side, so the trade list below keeps about 160 px (two rows of 20 px a level,
  // about 290 px for the titles, the middle line and the list)
  const side = box.parentElement;
  const levels = narrow.matches || !side.clientHeight ? BOOK_LEVELS : Math.max(3, Math.min(BOOK_LEVELS, Math.floor((side.clientHeight - 290) / 40)));

  // the running total from the best price outwards; the bar behind a row shows it, so the depth reads at a glance
  const withTotal = (levels) => { let sum = 0; return levels.map(([px, qty]) => [px, qty, (sum += qty)]); };
  const asks = withTotal(groupLevels(a.book.asks, p.group, true).slice(0, levels));
  const bids = withTotal(groupLevels(a.book.bids, p.group, false).slice(0, levels));
  const deepest = Math.max(asks.length ? asks[asks.length - 1][2] : 0, bids.length ? bids[bids.length - 1][2] : 0);

  const row = ([price, qty, total], side) => {
    const r = el("div", `row ${side}`);
    r.style.setProperty("--w", `${(total / deepest) * 100}%`);
    r.append(el("span", "px", fmt(price, dec)), el("span", null, fmt(qty, f.qtyDecimals)), el("span", "cum", fmt(total, f.qtyDecimals)));
    return r;
  };
  // both sides get the same number of rows, so the middle line stays put when one side has fewer levels
  const depth = Math.max(asks.length, bids.length);
  const pad = (n) => Array.from({ length: depth - n }, () => el("div", "row blank"));

  const head = el("div", "row head");
  head.append(el("span", null, "Price"), el("span", null, "Size"), el("span", null, "Total"));

  // the last price in the middle, green or red by the way it last moved, and the spread beside it
  if (p.prevLast !== undefined && a.last !== p.prevLast) p.lastDir = a.last > p.prevLast ? "up" : "down";
  p.prevLast = a.last;
  const mid = el("div", `mid ${p.lastDir || "flat"}`);
  const arrow = p.lastDir === "up" ? " ↑" : p.lastDir === "down" ? " ↓" : "";
  mid.append(el("span", "mid-px", fmt(a.last, f.priceDecimals) + arrow), el("span", "mid-spread", `spread ${fmt(a.best_ask - a.best_bid, f.priceDecimals)}`));

  box.replaceChildren(
    head,
    ...pad(asks.length),
    ...[...asks].reverse().map((l) => row(l, "ask")), // best ask sits next to the middle
    mid,
    ...bids.map((l) => row(l, "bid")),
    ...pad(bids.length),
  );
}

// the trade list beside the book, newest first. Live markets: every trade of the market, from the feed.
// Simulated market: the trades of our agents, the only ones recorded there. Green is a buy, red a sell (the order that crossed).
function renderTape(asset, a) {
  const p = panels[asset];
  const f = formatFor(asset);
  let rows;
  if (a.tape) {
    rows = a.tape.slice(0, TAPE_SHOWN).map(([t, price, qty, side]) => ({ t, price, qty, side }));
  } else {
    if (p.tapeKey === state.tradeVersion) return;
    p.tapeKey = state.tradeVersion;
    rows = state.trades.filter((x) => x.asset === asset).sort((x, y) => y.t - x.t).slice(0, TAPE_SHOWN);
  }
  const time = (t) => new Date(t).toISOString().slice(11, 19);
  const head = el("div", "row head");
  head.append(el("span", null, "Price"), el("span", null, "Size"), el("span", null, "Time"));
  const list = rows.map((r) => {
    const d = el("div", "row");
    d.append(el("span", `px ${r.side === "buy" ? "up" : "down"}`, fmt(r.price, f.priceDecimals)), el("span", null, fmt(r.qty, f.qtyDecimals)), el("span", "tm", time(r.t)));
    return d;
  });
  p.refs.tape.replaceChildren(head, ...(list.length ? list : [el("div", "empty-row", "No trades yet")]));
}

const toBar = ([t, o, h, l, c]) => ({ time: chartSeconds(t), open: o, high: h, low: l, close: c });
const toVolume = ([t, o, h, l, c, v]) => ({ time: chartSeconds(t), value: v, color: c >= o ? VOLUME_UP : VOLUME_DOWN });

// session VWAP, as on TradingView: from 00:00 UTC (a new simulated day on the simulated market), the sum of
// typical price × volume over the sum of volume. Typical price is (high + low + close) / 3.
function vwapPoints(rows) {
  const out = [];
  let day = null;
  let pv = 0;
  let vol = 0;
  for (const [t, , h, l, c, v] of rows) {
    const d = Math.floor(t / DAY_MS);
    const fresh = d !== day;
    if (fresh) { day = d; pv = 0; vol = 0; }
    pv += ((h + l + c) / 3) * v;
    vol += v;
    // no line from the end of one day to the start of the next (a segment takes the colour of the point it starts from)
    if (fresh && out.length) out[out.length - 1].color = "transparent";
    out.push({ time: chartSeconds(t), value: vol > 0 ? pv / vol : c });
  }
  return out;
}

// simple moving average of the close over n bars, from the n-th bar on
function maPoints(rows, n) {
  const out = [];
  let sum = 0;
  for (let i = 0; i < rows.length; i++) {
    sum += rows[i][4];
    if (i >= n) sum -= rows[i - n][4];
    if (i >= n - 1) out.push({ time: chartSeconds(rows[i][0]), value: sum / n });
  }
  return out;
}

const INDICATOR_POINTS = { vwap: vwapPoints, ma20: (rows) => maPoints(rows, 20), ma50: (rows) => maPoints(rows, 50) };

// full: all the points again; otherwise only the points from the bar at fromTime on (the open bar and any new ones)
function drawIndicators(p, rows, full, fromTime) {
  for (const [key, make] of Object.entries(INDICATOR_POINTS)) {
    if (!indicatorsOn[key]) { if (full) p.ind[key].setData([]); continue; }
    const pts = make(rows);
    if (full) p.ind[key].setData(pts);
    else for (const pt of pts) if (pt.time >= fromTime) p.ind[key].update(pt);
  }
}

function toggleIndicator(key) {
  indicatorsOn[key] = !indicatorsOn[key];
  document.querySelectorAll(`button[data-ind="${key}"]`).forEach((b) => b.setAttribute("aria-pressed", String(indicatorsOn[key])));
  for (const [asset, p] of Object.entries(panels)) {
    if (key === "volume") p.volume.applyOptions({ visible: indicatorsOn.volume });
    else p.ind[key].applyOptions({ visible: indicatorsOn[key] });
    p.needsFull = true;
    if (p.last) renderChart(asset, p.last.a);
  }
}

// time left in the open bar: "04:12", or "13:04:12" for bars of an hour or more
function countdown(ms) {
  const s = Math.max(0, Math.ceil(ms / 1000));
  const h = Math.floor(s / 3600);
  const rest = `${two(Math.floor((s % 3600) / 60))}:${two(s % 60)}`;
  return h ? `${two(h)}:${rest}` : rest;
}

// the last price on the price axis, in the colour of the open bar, with the time left until the bar closes, as on TradingView
function updateLastLine(asset) {
  const p = panels[asset];
  if (!p.lastBar) return;
  const color = p.lastBar.close >= p.lastBar.open ? COLORS.up : COLORS.down;
  const now = Date.now();
  const title = countdown(p.lastBar.time * 1000 + INTERVALS[p.interval].ms - now);
  const opts = { price: p.lastBar.close, color, axisLabelColor: color, axisLabelTextColor: "#000000", title };
  if (p.lastLine) p.lastLine.applyOptions(opts);
  else p.lastLine = p.series.createPriceLine({ ...opts, lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dotted, axisLabelVisible: true });
}
// the countdown runs on the clock, between frames too
setInterval(() => { for (const asset of Object.keys(panels)) updateLastLine(asset); }, 1000);

function renderChart(asset, a) {
  const p = panels[asset];
  p.last = { a };
  const size = INTERVALS[p.interval].ms;
  const rows = (state.history.candles[asset] && state.history.candles[asset][p.interval]) || [];
  p.emptyNote.hidden = rows.length > 0;

  const full = p.needsFull || rows.length < p.barCount;
  const fromTime = rows.length ? chartSeconds(rows[Math.min(rows.length - 1, Math.max(0, p.barCount - 1))][0]) : 0;
  if (full) {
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

  drawIndicators(p, rows, full, fromTime);
  updateLastLine(asset);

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
  if (p.needsView && rows.length && p.chart.timeScale().width()) { // no width yet: subscribeSizeChange() in buildPanel does it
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
  head.append(el("th", "num", "#"), el("th", null, "Agent"), el("th", "spark", "Trend"));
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
    const spark = el("td", "spark");
    tr.append(rank, nameCell, spark);
    const cells = {};
    for (const asset of assets) {
      const td = el("td", `num pcell${asset === sortAsset ? " active" : ""}`);
      cells[asset] = { p1: el("div", "p1", ""), p2: el("div", "p2", "") };
      td.append(cells[asset].p1, cells[asset].p2);
      tr.append(td);
    }
    board.refs[name] = { tr, rank, cells, spark };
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

  // the small profit lines: once a second, or at once when the market or the period changes
  const sparkKey = `${sortAsset}|${profitWindow}|${board.key}`;
  const now = performance.now();
  if (sparkKey !== board.sparkKey || now - (board.sparkAt || 0) > 1000) {
    board.sparkKey = sparkKey;
    board.sparkAt = now;
    for (const row of rows) board.refs[row.name].spark.replaceChildren(...[sparkline(sortAsset, row.name)].filter(Boolean));
  }

  // reorder only when the ranking changed
  const tbody = $("agents-table").tBodies[0];
  const wanted = rows.map((r) => board.refs[r.name].tr);
  if (wanted.some((tr, i) => tr !== tbody.children[i])) tbody.append(...wanted);
}

// a small profit line of one agent over the chosen period, in the chosen market; green if it ends above where it started
const SVG_NS = "http://www.w3.org/2000/svg";
function sparkline(asset, name) {
  const m = profitHistory[asset];
  const a = m && m.agents[name];
  if (!a || !a.points.length) return null;
  const from = profitWindow === "all" ? a.started : Math.max(a.started, m.now - WINDOWS[profitWindow].ms);
  const n = 48;
  const vals = Array.from({ length: n + 1 }, (_, i) => valueAt(a.points, from + ((m.now - from) * i) / n));
  const lo = Math.min(...vals);
  const span = Math.max(...vals) - lo || 1;
  const w = 96;
  const h = 26;
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", `0 0 ${w} ${h}`);
  svg.setAttribute("width", String(w));
  svg.setAttribute("height", String(h));
  svg.setAttribute("aria-hidden", "true");
  const line = document.createElementNS(SVG_NS, "polyline");
  line.setAttribute("points", vals.map((v, i) => `${((i / n) * w).toFixed(1)},${(h - 2 - ((v - lo) / span) * (h - 4)).toFixed(1)}`).join(" "));
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", vals[n] >= vals[0] ? COLORS.up : COLORS.down);
  line.setAttribute("stroke-width", "1.5");
  svg.append(line);
  return svg;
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
      minBarSpacing: 0.01, // days of points, one a minute: with the usual limit of 0.5 pixels only the last ones fit
      tickMarkFormatter: (t, type) => {
        if (profitWindow === "24h" || profitWindow === "1h") return axisLabel(t);
        // ticks inside a day get the day and the hour, so that two ticks never read the same
        return type >= LightweightCharts.TickMarkType.Time ? `${realDay(t)} ${axisLabel(t)}` : realDay(t);
      },
    },
    localization: { timeFormatter: (t) => stamp(t * 1000), priceFormatter: (v) => signed(v, 2) },
    handleScroll: false,
    handleScale: false,
  });
  // a new width (window, phone turned, back from a page where it was hidden) shows the whole period again
  curve.chart.timeScale().subscribeSizeChange((width) => { if (width) curve.chart.timeScale().fitContent(); });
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
  const markets = Object.keys(panels);
  const traded = markets.filter((asset) => trades.some((t) => t.asset === asset));
  const none = markets.filter((asset) => !traded.includes(asset));
  grid.style.setProperty("--cols", String(Math.max(1, traded.length)));

  const tables = traded.map((asset) => {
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
  if (none.length) tables.push(el("p", "trades-none", `${none.join(", ")}: no agent trades yet.`));
  grid.replaceChildren(...tables);
}

// ---------- connection state ----------
// "live": frames arriving. "stale": a frame is late. "offline": no frame for a while. "reconnecting": no connection yet.
const CONNECTION = { live: "live", stale: "stale", reconnecting: "reconnecting", offline: "offline" };
let lastFrameAt = null; // set by onFrame

function setConnection(state, detail) {
  const chip = $("chip-source");
  chip.dataset.state = state;
  chip.textContent = detail ? `${CONNECTION[state]} · ${detail}` : CONNECTION[state];
}

// the future websocket handler calls this for every frame
function onFrame(frame) {
  ingest(frame);
  lastFrame = frame;
  if (!document.hidden) render(frame); // a hidden tab keeps the data up to date and draws it when it is opened again
  lastFrameAt = performance.now();
  const lag = frame.server_t ? Date.now() - frame.server_t : null;
  setConnection("live", lag !== null && lag >= 0 ? `${Math.round(lag)} ms` : "");
}

document.addEventListener("visibilitychange", () => {
  if (!document.hidden && sim.ready && lastFrame) render(lastFrame);
});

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
const PROFIT_POINT_MS = 60000; // as the server does, so a page left open for days does not get slower
let lastProfitPoint = -Infinity;

function ingest(frame) {
  const sent = new Set();
  for (const tr of frame.trades || []) {
    state.trades.push(tr);
    if (tr.id !== undefined) state.tradeById.set(tr.id, tr);
    sent.add(tr.asset);
  }
  // a page left open for days keeps only the last TRADES_KEPT trades
  if (state.trades.length > TRADES_KEPT) {
    for (const old of state.trades.splice(0, state.trades.length - TRADES_KEPT)) state.tradeById.delete(old.id);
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
    if (info.closed_trades.length > CLOSED_KEPT) info.closed_trades.shift();
  }

  // candles of the simulated markets (the live ones grow in onLiveFrame)
  state.volTotal = state.volTotal || {};
  for (const [asset, x] of Object.entries(frame.assets)) {
    if (isLive(asset) || !state.history.candles[asset]) continue;
    addToCandles(state.history.candles[asset], state.volTotal, asset, frame.t, x);
  }

  // profit curves: a new point every minute, per market and in total. Between two points the last one follows the frame,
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
        if (!p) continue; // no agents on the live markets yet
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

// The open bar follows the last price, a new bar starts when the time crosses its boundary. The volume of a bar is the
// volume of the market (not only ours): the change in volume_total since the previous frame, kept in volTotal.
function addToCandles(bars, volTotal, asset, t, x) {
  const before = volTotal[asset];
  const volume = before === undefined ? 0 : Math.max(0, x.volume_total - before);
  volTotal[asset] = x.volume_total;
  for (const [key, iv] of Object.entries(INTERVALS)) {
    const rows = bars[key];
    const bucket = Math.floor(t / iv.ms) * iv.ms;
    const last = rows[rows.length - 1];
    if (last && last[0] === bucket) {
      last[2] = Math.max(last[2], x.last);
      last[3] = Math.min(last[3], x.last);
      last[4] = x.last;
      last[5] = Math.round((last[5] + volume) * 100000) / 100000;
    } else if (!last || bucket > last[0]) {
      const open = last ? last[4] : x.last;
      rows.push([bucket, open, Math.max(open, x.last), Math.min(open, x.last), x.last, Math.round(volume * 100000) / 100000]);
    }
  }
}

// ---------- live feed ----------
// Both markets come over a websocket from tools/live_server.py. BTCUSDT (the live market) takes the path below. SIM (the
// simulated market, with our agents) goes through ingest() and render() like the rest of the page: on connecting, the
// server sends everything it has of it (onSimInit), then every frame carries both markets.
// The websocket comes from tools/live_server.py: ws://<this host>:8765 by default, wss://<this host>/ws
// when the page is on https, or the address in ?feed=. When the connection drops, it tries again after 1, 2, 4 ... up to
// 30 s. Each connection starts with the past candles (onLiveHistory). Until the first live frame, the quote and the
// book of a live market stay empty.
const live = { assets: {}, candles: {}, volTotal: {}, attempt: 0, timer: null };
const emptyCandles = () => Object.fromEntries(Object.keys(INTERVALS).map((k) => [k, []]));

function liveUrl() {
  const asked = new URLSearchParams(location.search).get("feed");
  if (asked) return asked;
  if (location.protocol === "https:") return `wss://${location.host}/ws`;
  return `ws://${location.hostname || "localhost"}:8765`;
}

// the candles of the live markets live here, so a new init of the simulated market does not wipe them
function attachLiveCandles() {
  for (const asset of LIVE_ASSETS) {
    live.candles[asset] = live.candles[asset] || emptyCandles();
    state.history.candles[asset] = live.candles[asset];
  }
}

function setLiveState(text) {
  for (const asset of Object.keys(panels)) {
    const kind = panels[asset] && panels[asset].refs.kind;
    if (kind) kind.textContent = `${formatFor(asset).tag.toUpperCase()} · ${text}`;
    if (panels[asset]) panels[asset].pick.classList.toggle("is-live", text === "live");
  }
}

// the past candles from Binance, sent once when the page connects: they replace what the page had, and the live frames
// carry on from the last of them
function onLiveHistory(message) {
  const asset = message.asset;
  if (!isLive(asset)) return;
  attachLiveCandles();
  for (const key of Object.keys(INTERVALS)) live.candles[asset][key] = message.candles[key] || [];
  delete live.volTotal[asset];
  const p = panels[asset];
  if (p) { p.needsFull = true; p.needsView = true; if (p.last) renderChart(asset, p.last.a); }
}

// the live markets keep their own quote and candles; render() draws them with the rest
function onLiveFrame(frame) {
  attachLiveCandles(); // the first frame can come before the past candles
  for (const [asset, x] of Object.entries(frame.assets)) {
    if (!isLive(asset)) continue;
    live.assets[asset] = x;
    addToCandles(live.candles[asset], live.volTotal, asset, frame.t, x);
  }
  live.lastAt = performance.now();
  setLiveState("live");
}

function connectLive() {
  const ws = new WebSocket(liveUrl());
  ws.onopen = () => { live.attempt = 0; };
  ws.onmessage = (event) => {
    const message = JSON.parse(event.data);
    if (message.type === "history") onLiveHistory(message);
    else if (message.type === "init") onSimInit(message);
    else {
      onLiveFrame(message);
      if (sim.ready) onFrame(message);
      else if (sim.init && message.assets.SIM) setUp(message);
      else renderLiveOnly(message);
    }
  };
  ws.onclose = () => {
    const wait = Math.min(30000, 1000 * 2 ** live.attempt);
    live.attempt += 1;
    setLiveState(`offline, again in ${wait / 1000} s`);
    setTimeout(connectLive, wait);
  };
}

// ---------- put it together ----------
let lastCurveDraw = -Infinity;

function render(frame) {
  lastFrame = frame;
  Object.keys(frame.agents).forEach(colorFor); // same colour for an agent everywhere
  $("chip-time").textContent = realClock(frame.t);

  for (const [asset, frameAsset] of Object.entries(frame.assets)) {
    if (!panels[asset]) buildPanel(asset);
    const a = isLive(asset) ? live.assets[asset] : frameAsset;
    if (!a) continue; // a live market before its first frame
    renderQuote(asset, a);
    renderBook(asset, a);
    renderTape(asset, a);
    renderChart(asset, a);
  }
  renderLegend(Object.keys(frame.agents));
  renderLeaderboard(frame);
  renderCurveLegend(frame);
  const now = performance.now();
  if (now - lastCurveDraw > 1000) { // the last point of the profit curves follows the frame
    lastCurveDraw = now;
    renderCurve(frame);
  }
  renderDetail(frame);
  renderTrades(state.trades);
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

// the introductions sit behind the About button, so the page opens on the markets
$("about-btn").addEventListener("click", () => {
  const box = $("about");
  box.hidden = !box.hidden;
  $("about-btn").setAttribute("aria-expanded", String(!box.hidden));
});

// everything the server has of the simulated market, sent when the page connects (again after a reconnect)
const sim = { init: null, ready: false };
function onSimInit(message) {
  sim.init = message;
  agentInfo = message.info;
  profitHistory = message.profit;
  addTotal(profitHistory);
  const history = { candles: { [message.asset]: message.candles }, recent_trades: message.recent_trades };
  state = { history, trades: [...message.recent_trades], tradeById: new Map(message.recent_trades.map((t) => [t.id, t])), tradeVersion: state.tradeVersion + 1 };
  attachLiveCandles();
  lastProfitPoint = -Infinity;
  tradesDrawn = -1;
  for (const p of Object.values(panels)) { p.needsFull = true; p.needsView = true; p.markerKey = null; p.tapeKey = null; }
}

// until the simulated market is ready (a new one first runs its past on the server), only the real market is drawn
function renderLiveOnly(frame) {
  for (const asset of Object.keys(frame.assets)) {
    if (!isLive(asset)) continue;
    if (!panels[asset]) buildPanel(asset);
    const a = live.assets[asset];
    renderQuote(asset, a);
    renderBook(asset, a);
    renderTape(asset, a);
    renderChart(asset, a);
  }
  $("chip-time").textContent = realClock(frame.t);
  setConnection("live", "simulated market still starting");
}

// the first frame after the first init builds the parts of the page that need to know the agents
function setUp(frame) {
  if (!sim.init) return;
  lastFrame = frame;
  buildIntros(frame);
  buildControls(frame);
  buildCurve();
  wireLeaderboard();
  sim.ready = true;
  onFrame(frame);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(applyChartFont);
}

async function start() {
  try {
    experiment = await getJSON("fixtures/experiment_example.json");
  } catch (err) {
    experiment = null; // titles from the page, intros from the data
  }
  setConnection("reconnecting", "connecting to the markets");
  connectLive();
}

start();
