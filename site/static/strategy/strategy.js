// The Strategy tab: the frozen rules (trend on 30 coins, a Bitcoin flag, idle money in Treasury bills).
// The top is always the whole portfolio; a click on one strategy opens its own curve and statistics under the cards.
// Everything on it is computed here from strategy/live.json, which a program on the server writes after every 4 hour
// candle, and strategy/prices.json, the prices now of the coins held. Without them the page shows strategy.json, the
// result of the last monthly run. Nothing trades: there is no account and no order. Helpers (el, fmt, signed, tone, buildSeg, COLORS, showMarket) come from app.js.
(() => {
  const FILES = { live: "strategy/live.json", month: "strategy/strategy.json", prices: "strategy/prices.json" };
  const EVERY = 5000; // time between two looks at the prices
  const OLD = 60000; // prices older than this are not called live
  const DAY = 86400000;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const LONG_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const PAST = "#c9c9c4"; // the backtest
  const NEW = "#ffd84a"; // days the rules had never seen
  const ROWS = 12; // trades per page
  const SIDES = { 1: "long", "-1": "short" };
  const STRATEGIES = ["Trend", "Flag"];
  // the whole portfolio, and the parts it is made of. gains: its series in data.days; strategy: its
  // number in the trades; limit: the drop at which it is switched off
  const VIEWS = {
    all: { title: "Trend + flag", gains: "total", limit: "total", source: "" },
    trend: {
      title: "Trend", tag: "30 COINS", gains: "trend", strategy: 0, source: " from the trend alone",
      text: "Follows moves that have already started. It buys coins that are rising and sells short coins that are falling. Each month it takes the 30 most traded coins, with a small part of the account in each. Many small losses, a few large wins.",
    },
    flag: {
      title: "Flag", tag: "BITCOIN", gains: "flag", strategy: 1, limit: "flag", source: " from the flag alone",
      text: "Waits for a strong Bitcoin rise followed by a short, calm pause. It buys when the price breaks out of the pause. It uses at most 25% of the account and trades rarely.",
    },
    bills: {
      title: "Treasury bills", tag: "BIL", gains: "bills", source: " from the bills alone",
      text: "Money that no strategy is using sits in BIL, a fund of short US government bills. The strategies always come first: when they need money, it leaves BIL.",
    },
  };

  let data = null;
  let period = "all";
  let opened = null; // the strategy open under the cards
  let show = { state: "all", strategy: "all", page: 0 };
  let quote = null; // the last prices.json
  let slowAt = 0; // when the parts that change little were last drawn
  const plots = {}; // the curve of the portfolio (all) and of the open strategy (one)
  const refs = {};

  const iso = (i) => new Date(data.t0 + i * DAY).toISOString().slice(0, 10);
  const indexOf = (day) => Math.round((Date.parse(day) - data.t0) / DAY);
  const longDay = (day) => `${Number(day.slice(8, 10))} ${LONG_MONTHS[Number(day.slice(5, 7)) - 1]} ${day.slice(0, 4)}`;
  const shortDay = (day) => `${day.slice(8, 10)} ${MONTHS[Number(day.slice(5, 7)) - 1]} ${day.slice(2, 4)}`;
  const round = (x, d = 1) => (Math.abs(x) < 0.5 / 10 ** d ? 0 : x); // so that no "-0.0" is shown
  const pct = (x, d = 1) => `${signed(round(x, d), d)}%`;
  const euro = (x, d = 0) => `€${fmt(x, d)}`;
  const signedEuro = (x, d = 0) => (x > 0 ? "+" : x < 0 ? "-" : "") + euro(Math.abs(x), d);
  const time = (text) => Date.parse(`${text.replace(" ", "T")}Z`); // "2026-12-05 12:00", UTC
  const mean = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : NaN);

  const fetchNow = async (file) => { // never from the browser's cache
    const res = await fetch(file, { cache: "no-store" });
    if (!res.ok) throw new Error(`${file}: ${res.status}`);
    return res.json();
  };

  // ---------- live ----------
  function take(next) {
    data = next;
    data.t0 = Date.parse(data.start);
    data.last = data.days.total.length - 1;
    data.live = Boolean(data.candle);
    // the last day and the open trades as the file has them, up to the open of the current candle
    data.base = Object.fromEntries(["total", "trend", "flag", "no_bills"].map((k) => [k, data.days[k][data.last]]));
    data.openTrades = data.holding.map((h) => data.trades.find((t) => !t[3] && t[0] === h[0] && t[5] === h[4]));
    data.so = data.holding.map((h) => h[3]);
    addPrices();
  }

  // what the coins held did since the open of the candle, at the prices now
  function addPrices() {
    const moved = [0, 0];
    if (data.live && quote && quote.candle === data.candle) {
      data.holding.forEach((h, i) => {
        const price = quote.prices[h[0]];
        if (!price) return;
        const x = h[1] * (price / h[5] - 1); // % of the account
        moved[h[4]] += x;
        h[3] = data.so[i] + x;
        if (data.openTrades[i]) data.openTrades[i][4] = h[3];
      });
    }
    const { days, base, last } = data;
    days.trend[last] = base.trend + moved[0] / 100;
    days.flag[last] = base.flag + moved[1] / 100;
    days.total[last] = base.total + (moved[0] + moved[1]) / 100;
    days.no_bills[last] = base.no_bills + (moved[0] + moved[1]) / 100;
    days.bills = days.total.map((x, i) => x - days.no_bills[i]);
  }

  // [is it live, what the line under the title says]
  function status() {
    if (!data.live) return [false, `Updated once a month. Last day: ${longDay(data.end)}`];
    const clockOf = (ms) => `${new Date(ms).toISOString().slice(11, 19)} UTC`;
    const upTo = `${longDay(data.candle)}, ${data.candle.slice(11)} UTC`;
    if (quote && quote.problem) return [false, `Stopped at ${upTo}: ${quote.problem}`];
    if (Date.now() > time(data.next) + 20 * 60000) return [false, `Stopped at ${upTo}: the last update did not arrive`];
    if (!quote || Date.now() - quote.t > OLD) return [false, quote ? `Prices stopped at ${clockOf(quote.t)}` : `Prices up to ${upTo}`];
    return [true, `Live · ${clockOf(quote.t)} · next decision ${data.next.slice(11)} UTC`];
  }

  async function look() {
    if (!document.hidden) {
      try {
        quote = await fetchNow(FILES.prices);
        if (quote.candle && quote.candle !== data.candle) {
          take(await fetchNow(FILES.live));
          renew();
        }
      } catch (err) {
        console.warn("strategy prices:", err); // the line under the title says how old the numbers are
      }
      addPrices();
      drawLive();
    }
    setTimeout(look, EVERY);
  }

  // a new candle: the page is built again, with the same period and strategy open and at the same place
  function renew() {
    if (!plots.all) return;
    for (const k of ["all", "one"]) { if (plots[k]) plots[k].remove(); plots[k] = null; }
    const again = opened;
    opened = null;
    if ($("strategy").hidden) return; // built when it is opened
    const y = scrollY;
    build();
    draw();
    drawTrades();
    if (again) toggleOne(again, false);
    scrollTo({ top: y, behavior: "instant" });
  }

  // what follows the prices. The parts with buttons are drawn once a minute, and not under the pointer
  function drawLive() {
    drawTab();
    if (!plots.all || $("strategy").hidden) return;
    const n = numbers("all");
    headline(refs.headline, "all", n);
    drawStatus();
    plots.all.live(n);
    drawHeld();
    const limits = limitsBox();
    refs.limits.replaceWith(limits);
    refs.limits = limits;
    refs.stats.replaceChildren(...statGroups("all", n));
    if (opened) {
      const one = numbers(opened);
      headline(refs.oneHeadline, opened, one);
      plots.one.live(one);
      refs.oneStats.replaceChildren(...statGroups(opened, one));
    }
    if (Date.now() - slowAt < 60000) return;
    slowAt = Date.now();
    const busy = (node) => node.matches(":hover, :focus-within");
    if (!busy(refs.how)) drawCards();
    if (!busy(refs.tradesCard)) drawTrades();
    const months = monthsCard("all");
    refs.months.replaceWith(months);
    refs.months = months;
  }

  function drawStatus() {
    const [live, text] = status();
    refs.status.className = `st-status ${live ? "on" : "off"}`;
    if (refs.status.textContent !== text) refs.status.textContent = text;
  }

  // ---------- numbers ----------
  // growth of an account that starts at 1 the day before `from`, and how far it is below its highest point
  function path(gains, from, to) {
    const value = [], drop = [];
    let v = 1, top = 1;
    for (let i = from; i <= to; i++) {
      v *= 1 + gains[i];
      top = Math.max(top, v);
      value.push(v);
      drop.push(v / top - 1);
    }
    return { value, drop, last: value.at(-1), worst: Math.min(0, ...drop) };
  }

  function byMonth(gains, from, to) {
    const out = new Map();
    for (let i = from; i <= to; i++) {
      const key = iso(i).slice(0, 7);
      out.set(key, (out.get(key) ?? 1) * (1 + gains[i]));
    }
    return new Map([...out].map(([k, v]) => [k, 100 * (v - 1)]));
  }

  // the trades that closed inside the period
  const closedIn = (from, to, strategy) => data.trades.filter((t) => t[3] && t[3].slice(0, 10) >= iso(from) && t[3].slice(0, 10) <= iso(to) && (strategy === undefined || t[5] === strategy));

  function periods() {
    const last = data.last;
    const monthStart = `${iso(last).slice(0, 7)}-01`;
    const list = [
      ["all", "Since 2021", 0],
      ["check", "Since 2025", indexOf("2025-01-01")],
      ["month", `${LONG_MONTHS[Number(monthStart.slice(5, 7)) - 1]} ${monthStart.slice(0, 4)}`, indexOf(monthStart)],
    ];
    if (iso(last) >= data.live_from) list.push(["live", "New test", indexOf(data.live_from)]);
    return list;
  }

  const deviation = (a) => { const m = mean(a); return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / (a.length - 1)); };

  function numbers(name) {
    const v = VIEWS[name];
    const gains = data.days[v.gains];
    const from = periods().find(([k]) => k === period)[2];
    const to = data.last;
    const n = to - from + 1;
    const p = path(gains, from, to);
    const g = gains.slice(from, to + 1);
    const months = [...byMonth(gains, from, to)];
    const trades = name === "bills" ? [] : closedIn(from, to, v.strategy);
    const wins = trades.filter((t) => t[4] > 0).map((t) => t[4]);
    const losses = trades.filter((t) => t[4] <= 0).map((t) => t[4]);
    let run = 0, longest = 0;
    for (const d of p.drop) { run = d < 0 ? run + 1 : 0; longest = Math.max(longest, run); }
    let losing = 0, streak = 0;
    for (const t of [...trades].reverse()) { losing = t[4] <= 0 ? losing + 1 : 0; streak = Math.max(streak, losing); }
    let worstYear = null; // the worst 365 days in a row
    for (let i = 365; i <= n; i++) worstYear = Math.min(worstYear ?? Infinity, 100 * (p.value[i - 1] / (i > 365 ? p.value[i - 366] : 1) - 1));
    const part = (key) => { // costs, funding or money used, per day, of the strategies in this view
      const lists = v.strategy === undefined ? [data[key].trend, data[key].flag] : [data[key][name]];
      return lists[0].slice(from, to + 1).map((_, i) => lists.reduce((sum, l) => sum + l[from + i], 0));
    };
    const used = name === "bills" ? [] : part("used");
    const years = n / 365;
    const yearly = n >= 360 ? 100 * (p.last ** (365 / n) - 1) : null;
    const share = (key) => part(key).reduce((sum, x) => sum + x, 0) / (yearly === null ? 1 : years);
    return {
      from, to, n, ...p, g, months, trades, wins, losses, longest, streak, worstYear, years, yearly, used,
      good: months.filter(([, x]) => x > 0), bad: months.filter(([, x]) => x < 0),
      swing: 100 * deviation(g) * Math.sqrt(365),
      sharpe: (mean(g) / deviation(g)) * Math.sqrt(365),
      sortino: (mean(g) / Math.sqrt(mean(g.map((x) => Math.min(x, 0) ** 2)))) * Math.sqrt(365),
      below: (100 * p.drop.filter((d) => d < 0).length) / n,
      idle: data.idle.slice(from, to + 1).map((x) => 100 * x),
      costs: name === "bills" ? 0 : share("costs"),
      funding: name === "bills" ? 0 : share("funding"),
    };
  }

  // ---------- page ----------
  function section(title, note) {
    const card = el("section", "card st-card");
    const h = el("h2", null, title);
    if (note) h.append(el("span", "st-note", note));
    card.append(h);
    return card;
  }

  function kv(rows) {
    const list = el("dl", "kv");
    for (const [label, text, className] of rows) {
      const row = el("div", "kv-row");
      row.append(el("dt", null, label), el("dd", className || null, text));
      list.append(row);
    }
    return list;
  }

  function build() {
    const root = $("strategy");
    root.replaceChildren();

    // what it is, where the test stands, and the period that everything below follows
    const main = el("article", "card market st-main");
    const head = el("header", "st-head");
    const id = el("div", "st-id");
    const name = el("div", "mk-name");
    name.append(el("h2", null, VIEWS.all.title), el("span", "kind", "TEST · NO REAL MONEY"));
    refs.headline = el("p", "st-headline");
    refs.status = el("p", "st-status");
    id.append(name, refs.headline, refs.status);
    drawStatus();
    const live = iso(data.last) >= data.live_from;
    const steps = el("ol", "st-steps");
    for (const [title, text, state] of [
      ["Backtest", "2021 to November 2026", "done"],
      ["New prices, no money", live ? `since ${longDay(data.live_from)}` : `rehearsal now, counts from ${longDay(data.live_from)}`, "now"],
      ["Paper trading", "not decided", "next"],
    ]) {
      const li = el("li", state);
      if (state === "now") li.setAttribute("aria-current", "step");
      li.append(el("strong", null, title), el("span", null, text));
      steps.append(li);
    }
    head.append(id, steps);

    const tools = el("div", "mk-tools");
    const key = el("div", "legend");
    for (const [color, label] of [[PAST, "Backtest"], [NEW, live ? "New prices" : "Rehearsal"]]) {
      const k = el("span", "key");
      const s = el("span", "swatch");
      s.style.background = color;
      k.append(s, document.createTextNode(label));
      key.append(k);
    }
    tools.append(periodButtons(), key);

    const body = el("div", "st-body");
    plots.all = buildPlot("all");
    refs.side = el("aside", "mk-side st-side");
    refs.limits = limitsBox();
    refs.side.append(refs.limits, holdingBox());
    body.append(plots.all.node, refs.side);
    main.append(head, tools, body);

    const results = section("Statistics");
    refs.resultsNote = el("span", "st-note");
    results.querySelector("h2").append(refs.resultsNote);
    refs.stats = el("div", "stat-groups");
    results.append(refs.stats);

    const pair = el("div", "st-pair");
    refs.months = monthsCard("all");
    pair.append(refs.months, expectedCard());

    const how = section("The strategies", "click one to see its own curve and statistics");
    refs.how = el("div", "st-how");
    refs.one = el("div", "st-one");
    refs.one.id = "st-one";
    how.append(refs.how, refs.one);

    refs.tradesCard = tradesCard();
    root.append(main, results, pair, how, refs.tradesCard);
  }

  // the period buttons are at the top and inside an open strategy; both always show the same choice
  function periodButtons() {
    const seg = el("div", "seg st-period");
    seg.setAttribute("role", "group");
    seg.setAttribute("aria-label", "Period");
    buildSeg(seg, periods().map(([k, label]) => [k, label]), period, (k) => { period = k; draw(); });
    return seg;
  }

  // how close the running test is to the two give-up limits
  function limitsBox() {
    const live = iso(data.last) >= data.live_from;
    const from = indexOf(live ? data.live_from : data.rehearsal_from);
    const box = el("div", "st-limits");
    const top = el("div", "side-head");
    top.append(el("h3", null, "Stop limits"), el("span", "mid-spread", live ? "worst drop so far" : "rehearsal"));
    box.append(top);
    const both = [["Whole account", data.days.total, data.limits.total, "stop everything"], ["Flag alone", data.days.flag, data.limits.flag, "remove the flag"]];
    for (const [label, gains, limit, then] of both) {
      const worst = -100 * path(gains, from, data.last).worst;
      const row = el("div", "st-limit");
      const line = el("div", "st-limit-line");
      line.append(el("span", null, label), el("span", "st-num", `${worst > 0 ? "-" : ""}${fmt(Math.abs(worst), 1)}% of -${limit}%`));
      const bar = el("div", "st-bar");
      const fill = el("i");
      fill.style.width = `${Math.min(100, (100 * worst) / limit)}%`;
      if (worst >= limit) fill.className = "hit";
      bar.append(fill);
      row.append(line, bar, el("div", "st-sub", `At -${limit}%: ${then}`));
      box.append(row);
    }
    return box;
  }

  function holdingBox() {
    const box = el("div", "st-holding");
    const top = el("div", "side-head");
    top.append(el("h3", null, "Holding"), el("span", "mid-spread", data.live ? "now" : `end of ${shortDay(data.end)}`));
    const used = data.holding.reduce((s, h) => s + Math.abs(h[1]), 0);
    const longs = data.holding.filter((h) => h[1] > 0).length;
    const sum = el("div", "st-split");
    const bar = el("div", "st-bar two");
    const i = el("i");
    i.style.width = `${used}%`;
    bar.append(i);
    sum.append(el("div", "st-limit-line"), bar, el("div", "st-sub", data.holding.length ? `${longs} long, ${data.holding.length - longs} short` : "no open position"));
    sum.firstChild.append(el("span", null, `In coins ${fmt(used, 0)}%`), el("span", null, `In bills ${fmt(100 - used, 0)}%`));
    box.append(top, sum);
    refs.held = [];
    if (!data.holding.length) return box;
    const list = el("div", "tape st-list");
    const headRow = el("div", "row head");
    headRow.append(el("span", null, "Coin"), el("span", null, "Of account"), el("span", null, "So far"));
    list.append(headRow);
    const widest = Math.max(...data.holding.map((h) => Math.abs(h[1])));
    for (const [coin, weight, since, , strategy] of data.holding) {
      const row = el("div", `row ${weight > 0 ? "bid" : "ask"}`);
      row.style.setProperty("--w", `${(100 * Math.abs(weight)) / widest}%`);
      row.title = `${STRATEGIES[strategy]}, ${weight > 0 ? "long" : "short"} since ${longDay(since)}`;
      const name = el("span", "st-coin");
      name.append(el("b", weight > 0 ? "up" : "down", weight > 0 ? "▲" : "▼"), document.createTextNode(` ${coin}`));
      const result = el("span");
      refs.held.push(result);
      row.append(name, el("span", null, `${fmt(Math.abs(weight), 1)}%`), result);
      list.append(row);
    }
    box.append(list);
    drawHeld();
    return box;
  }

  // the result so far of every coin held
  function drawHeld() {
    refs.held.forEach((node, i) => {
      const gain = data.holding[i][3];
      node.className = tone(gain);
      node.textContent = signedEuro((gain / 100) * data.capital);
    });
  }

  const limitOf = (name) => data.limits[VIEWS[name].limit];

  // the account and, under it, its drop from the highest point; draw(n) fills both
  function buildPlot(name) {
    const node = el("div", "st-plots");
    const read = el("div", "ohlc");
    const accountBox = el("div", "st-account");
    const dropBox = el("div", "st-drop");
    accountBox.append(read);
    node.append(accountBox, el("div", "st-plot-title", "Drop from the highest point"), dropBox);
    let n = numbers(name);
    let removed = false;
    let pointed = false; // the pointer is on a day, which stays in the line at the top left
    const limit = limitOf(name);
    const base = (time) => ({
      autoSize: true,
      layout: { background: { type: "solid", color: "transparent" }, textColor: COLORS.text, fontFamily: monoFont(), fontSize: 11 },
      grid: { vertLines: { color: COLORS.grid }, horzLines: { color: COLORS.grid } },
      crosshair: {
        vertLine: { color: "rgba(241, 241, 238, 0.35)", labelBackgroundColor: COLORS.rule, labelVisible: time },
        horzLine: { color: "rgba(241, 241, 238, 0.35)", labelBackgroundColor: COLORS.rule },
      },
      rightPriceScale: { borderColor: COLORS.rule, minimumWidth: 76, scaleMargins: { top: 0.12, bottom: 0.06 } },
      timeScale: { borderColor: COLORS.rule, visible: time, fixLeftEdge: true, fixRightEdge: true, minBarSpacing: 0.05 },
      handleScroll: false,
      handleScale: false,
    });
    const quiet = { priceLineVisible: false, lastValueVisible: false, lineWidth: 2 };
    const account = LightweightCharts.createChart(accountBox, { ...base(false), localization: { priceFormatter: (v) => euro(v) } });
    const past = account.addLineSeries({ ...quiet, color: PAST });
    const fresh = account.addLineSeries({ ...quiet, color: NEW });
    past.createPriceLine({ price: data.capital, color: "rgba(241, 241, 238, 0.4)", lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dashed, axisLabelVisible: false, title: "" });
    const dropChart = LightweightCharts.createChart(dropBox, { ...base(true), layout: { ...base(true).layout, attributionLogo: false }, rightPriceScale: { borderColor: COLORS.rule, minimumWidth: 76, scaleMargins: { top: 0.02, bottom: 0.08 } }, localization: { priceFormatter: (v) => `${fmt(v, n.worst > -0.03 ? 1 : 0)}%` } });
    const dropArea = dropChart.addBaselineSeries({
      ...quiet, lineWidth: 1, baseValue: { type: "price", price: 0 }, bottomLineColor: COLORS.down, bottomFillColor1: "rgba(255, 92, 77, 0.3)", bottomFillColor2: "rgba(255, 92, 77, 0.3)", topLineColor: COLORS.down,
      autoscaleInfoProvider: () => ({ priceRange: { minValue: Math.min(1.15 * 100 * n.worst, -(limit ?? 0) * 1.04, -0.5), maxValue: 0 } }),
    });

    if (limit) dropArea.createPriceLine({ price: -limit, color: COLORS.down, lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dashed, axisLabelVisible: true, title: "stop limit" });

    // a new size (window, phone turned) shows the whole period again
    // (the frame after: by then both charts have their new width)
    const sizes = new ResizeObserver(() => requestAnimationFrame(() => requestAnimationFrame(fit)));
    sizes.observe(node);

    // one cursor for both charts, and its day at the top left
    const link = (from, to, series) => from.subscribeCrosshairMove((param) => {
      const i = param.time === undefined ? null : indexOf(param.time) - n.from;
      if (!param.sourceEvent && i !== null) return;
      pointed = i !== null && i in n.value;
      if (i === null || !(i in n.value)) { to.clearCrosshairPosition(); readout(n.value.length - 1); return; }
      to.setCrosshairPosition(series === dropArea ? 100 * n.drop[i] : data.capital * n.value[i], param.time, series);
      readout(i);
    });
    link(account, dropChart, dropArea);
    link(dropChart, account, past);

    function readout(i) {
      const gain = 100 * n.g[i];
      const line = el("span");
      for (const [label, text, className] of [
        ["", longDay(iso(n.from + i)), ""],
        ["Account", euro(data.capital * n.value[i]), ""],
        ["Day", pct(gain, 2), tone(gain)],
        ["From the top", `${fmt(100 * n.drop[i], 1)}%`, n.drop[i] < 0 ? "down" : ""],
      ]) {
        const item = el("span", "ohlc-item");
        if (label) item.append(el("i", null, label));
        item.append(el("span", className, text));
        line.append(item);
      }
      read.replaceChildren(line);
    }

    function fit() {
      if (removed) return;
      account.timeScale().fitContent();
      dropChart.timeScale().fitContent();
    }

    function drawPlot(numbersNow) {
      n = numbersNow;
      const points = n.value.map((v, i) => ({ time: iso(n.from + i), value: data.capital * v }));
      if (n.from > 0) points.unshift({ time: iso(n.from - 1), value: data.capital });
      const split = data.rehearsal_from;
      const before = points.filter((p) => p.time < split);
      past.setData(before.length > 1 ? before : []);
      fresh.setData([...before.slice(-1), ...points.filter((p) => p.time >= split)]);
      // the drop starts on the same day as the account, so the two charts stay lined up
      dropArea.setData([...(n.from > 0 ? [{ time: iso(n.from - 1), value: 0 }] : []), ...n.drop.map((d, i) => ({ time: iso(n.from + i), value: 100 * d }))]);
      fit();
      readout(n.value.length - 1);
    }

    // only the last day moves
    function live(numbersNow) {
      n = numbersNow;
      const i = n.value.length - 1;
      const day = iso(n.to);
      (day >= data.rehearsal_from ? fresh : past).update({ time: day, value: data.capital * n.value[i] });
      dropArea.update({ time: day, value: 100 * n.drop[i] });
      if (!pointed) readout(i);
    }

    return {
      node,
      draw: drawPlot,
      live,
      font: () => { for (const c of [account, dropChart]) c.applyOptions({ layout: { fontFamily: monoFont() } }); },
      remove: () => { removed = true; sizes.disconnect(); account.remove(); dropChart.remove(); },
    };
  }

  // ---------- parts that follow the period ----------
  function headline(node, name, n) {
    node.replaceChildren(
      document.createTextNode(`${euro(data.capital)} on ${longDay(iso(n.from))} would be `),
      el("strong", null, euro(data.capital * n.last)),
      document.createTextNode(` ${data.live ? "now" : `on ${longDay(iso(n.to))}`}${VIEWS[name].source}`),
    );
  }

  function draw() {
    const n = numbers("all");
    headline(refs.headline, "all", n);
    plots.all.draw(n);
    refs.resultsNote.textContent = `whole portfolio, ${periods().find(([k]) => k === period)[1].replace("Since", "since")}, costs included`;
    refs.stats.replaceChildren(...statGroups("all", n));
    document.querySelectorAll(".st-period button").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.key === period)));
    drawCards();
    if (opened) drawOne();
  }

  // open a strategy under the cards, or close it with a second click
  function toggleOne(name, scroll = true) {
    if (plots.one) plots.one.remove();
    plots.one = null;
    opened = opened === name ? null : name;
    refs.one.replaceChildren();
    drawCards();
    if (!opened) return;

    const v = VIEWS[opened];
    const head = el("div", "st-one-head");
    const id = el("div", "st-id");
    refs.oneHeadline = el("p", "st-headline");
    id.append(el("h3", null, v.title), refs.oneHeadline, el("p", "st-about", nowText(opened)));
    const buttons = el("div", "tools-group");
    const close = el("button", "pager-btn", "Close ✕");
    close.type = "button";
    close.addEventListener("click", () => { const card = refs.how.querySelector(`[data-name="${opened}"]`); toggleOne(opened); refs.how.querySelector(`[data-name="${card.dataset.name}"]`).focus(); });
    buttons.append(periodButtons());
    if (v.strategy !== undefined) {
      const list = el("button", "pager-btn", "Its trades ↓");
      list.type = "button";
      list.addEventListener("click", () => { refs.strategySeg.querySelector(`[data-key="${v.strategy}"]`).click(); goTo(refs.tradesCard); });
      buttons.append(list);
    }
    buttons.append(close);
    head.append(id, buttons);
    plots.one = buildPlot(opened);
    const box = el("div", "st-one-plot");
    box.append(plots.one.node);
    refs.oneStats = el("div", "stat-groups");
    refs.onePair = el("div", "st-pair");
    refs.one.append(head, box, refs.oneStats, refs.onePair);
    drawOne();
    if (scroll) goTo(refs.how.closest(".st-card"));
  }

  const goTo = (node) => node.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });

  function nowText(name) {
    if (name === "bills") return `Now: ${fmt(100 * data.idle.at(-1), 0)}% of the account is in bills.`;
    const mine = data.holding.filter((h) => h[4] === VIEWS[name].strategy);
    if (!mine.length) return "Now: no open position.";
    const longs = mine.filter((h) => h[1] > 0).length;
    return `Now: ${longs} long and ${mine.length - longs} short, ${fmt(mine.reduce((s, h) => s + Math.abs(h[1]), 0), 0)}% of the account.`;
  }

  function drawOne() {
    const n = numbers(opened);
    headline(refs.oneHeadline, opened, n);
    plots.one.draw(n);
    refs.oneStats.replaceChildren(...statGroups(opened, n));
    refs.onePair.replaceChildren(monthsCard(opened), ...(opened === "bills" ? [] : [endingsCard(opened, n)]));
    refs.onePair.classList.toggle("one", opened === "bills");
  }

  // the statistics of the portfolio or of one strategy, in groups
  function statGroups(name, n) {
    const best = [...n.months].sort((a, b) => b[1] - a[1]);
    const monthName = (k) => `${MONTHS[Number(k.slice(5)) - 1]} ${k.slice(0, 4)}`;
    const group = (title, big, bigClass, sub, rows) => {
      const g = el("div", "stat-group");
      const hero = el("div", "hero-main");
      hero.append(el("div", `hero-value ${bigClass}`, big), el("div", "hero-sub", sub));
      g.append(el("h4", null, title), hero, kv(rows.filter(Boolean)));
      return g;
    };
    const total = 100 * (n.last - 1);
    const money = (x) => signedEuro((x / 100) * data.capital, 2);
    const several = n.months.length > 1;
    const some = n.trades.length > 0;
    const rate = n.yearly === null ? "in the period" : "a year";
    const flat = n.swing === 0; // no position in the whole period
    const ratio = (x) => (flat || !Number.isFinite(x) ? "none" : fmt(x, 2));
    const average = (list) => (list.length ? mean(list.map((m) => m[1])) : 0);
    const sum = (list) => list.reduce((s, x) => s + x, 0);
    const gain = group("Gain", pct(n.yearly ?? total), tone(n.yearly ?? total), n.yearly === null ? "in the period" : "per year on average", [
      ["Whole period", pct(total), tone(total)],
      ["Account at the end", euro(data.capital * n.last)],
      ["Months up / down", `${n.good.length} / ${n.bad.length}`],
      ["Average good month", pct(average(n.good)), tone(average(n.good))],
      ["Average bad month", pct(average(n.bad)), tone(average(n.bad))],
      several && ["Best month", `${pct(best[0][1])}  ${monthName(best[0][0])}`],
      several && ["Worst month", `${pct(best.at(-1)[1])}  ${monthName(best.at(-1)[0])}`],
      ["Best / worst day", `${pct(100 * Math.max(...n.g))} / ${pct(100 * Math.min(...n.g))}`],
    ]);
    if (name === "bills") {
      return [gain, group("Money in bills", `${fmt(mean(n.idle), 0)}%`, "", "of the account, on average", [
        ["Now", `${fmt(n.idle.at(-1), 0)}%`],
        ["Least in a day", `${fmt(Math.min(...n.idle), 0)}%`],
        ["Most in a day", `${fmt(Math.max(...n.idle), 0)}%`],
      ])];
    }
    const days = n.trades.map((t) => (time(t[3]) - time(t[2])) / DAY);
    const longs = n.trades.filter((t) => t[1] > 0).length;
    const all = n.trades.map((t) => t[4]).sort((a, b) => b - a);
    return [
      gain,
      group("Risk", `${fmt(100 * n.worst, 1)}%`, n.worst < 0 ? "down" : "", "worst drop from a high", [
        ["Drop today", `${fmt(100 * n.drop.at(-1), 1)}%`],
        ["Sharpe", ratio(n.sharpe)],
        ["Sortino", ratio(n.sortino)],
        n.yearly !== null && ["Yearly gain / worst drop", ratio(n.yearly / (-100 * n.worst))],
        ["Swing in a year", `${fmt(n.swing, 1)}%`],
        n.worstYear !== null && ["Worst 12 months", pct(n.worstYear), tone(n.worstYear)],
        ["Days below the high", `${fmt(n.below, 0)}%`],
        ["Longest time below", `${n.longest} days`],
      ]),
      group("Trades", fmt(n.years >= 1 ? n.trades.length / n.years : n.trades.length, 0), "", n.years >= 1 ? "closed per year" : "closed in the period", some ? [
        ["Winners", `${fmt((100 * n.wins.length) / n.trades.length, 0)}%`],
        ["Average win", n.wins.length ? money(mean(n.wins)) : "none", "up"],
        ["Average loss", n.losses.length ? money(mean(n.losses)) : "none", "down"],
        ["Win size / loss size", n.wins.length && n.losses.length ? fmt(mean(n.wins) / -mean(n.losses), 1) : "none"],
        ["Won / lost in total", n.losses.length ? fmt(sum(n.wins) / -sum(n.losses), 2) : "none"],
        ["Average trade", money(mean([...n.wins, ...n.losses])), tone(mean([...n.wins, ...n.losses]))],
        n.wins.length && ["Biggest win", money(Math.max(...n.wins)), "up"],
        n.losses.length && ["Biggest loss", money(Math.min(...n.losses)), "down"],
      ] : [["Winners", "none"]]),
      group("Money and costs", `${fmt(mean(n.used), 0)}%`, "", "of the account used, on average", [
        name === "all" && ["In bills, on average", `${fmt(mean(n.idle), 0)}%`],
        ["Trading costs", `${pct(n.costs)} ${rate}`],
        ["Funding", `${pct(n.funding)} ${rate}`],
        some && ["Average time in a trade", `${fmt(mean(days), 1)} days`],
        some && ["Long / short trades", `${fmt(longs, 0)} / ${fmt(n.trades.length - longs, 0)}`],
        some && ["Losses in a row", String(n.streak)],
        ["Closed in total", fmt(n.trades.length, 0)],
        some && ["Sum of all trades", signedEuro((sum(all) / 100) * data.capital), tone(sum(all))],
        n.trades.length > 10 && ["Without the best 5", signedEuro((sum(all.slice(5)) / 100) * data.capital), tone(sum(all.slice(5)))],
      ]),
    ];
  }

  // one card per strategy: what it does, its main numbers, and a click for the rest
  function drawCards() {
    refs.how.replaceChildren(...Object.entries(VIEWS).filter(([k]) => k !== "all").map(([key, v]) => {
      const n = numbers(key);
      const gain = n.yearly ?? 100 * (n.last - 1);
      const c = el("button", "about-card agent");
      c.type = "button";
      c.dataset.name = key;
      c.setAttribute("aria-expanded", String(key === opened));
      c.setAttribute("aria-controls", "st-one");
      const top = el("div", "about-card-top");
      top.append(el("span", "about-asset", v.title), el("span", "about-tag", v.tag));
      c.append(top, el("p", null, v.text), kv([
        [n.yearly === null ? "In the period" : "Per year", pct(gain), tone(gain)],
        ...(key === "bills" ? [["Idle on average", `${fmt(mean(n.idle), 0)}%`]] : [
          ["Worst drop", `${fmt(100 * n.worst, 1)}%`],
          ["Trades", n.years >= 1 ? `${fmt(n.trades.length / n.years, 0)} per year` : fmt(n.trades.length, 0)],
        ]),
      ]), el("div", "st-more", key === opened ? "Close ↑" : "See curve and statistics ↓"));
      c.addEventListener("click", () => toggleOne(key));
      return c;
    }));
  }

  // ---------- how the trades of one strategy ended ----------
  function endingsCard(name, n) {
    const card = section("How the trades ended", "result on the €10,000 account");
    if (!n.trades.length) { card.append(el("p", "st-foot", "No trades closed in this period.")); return card; }
    const euros = n.trades.map((t) => (t[4] / 100) * data.capital);
    const edges = name === "flag" ? [-200, -100, -50, 0, 50, 100, 200, 400] : [-40, -20, -10, 0, 10, 20, 50, 100];
    const bins = Array.from({ length: edges.length + 1 }, (_, i) => euros.filter((x) => (i === 0 || x > edges[i - 1]) && (i === edges.length || x <= edges[i])).length);
    const label = (i) => (i === 0 ? `< -${-edges[0]}` : i === edges.length ? `> ${edges.at(-1)}` : `${edges[i - 1]} to ${edges[i]}`);
    const list = el("div", "st-bins");
    const most = Math.max(...bins);
    bins.forEach((count, i) => {
      const row = el("div", "st-bin");
      const bar = el("div", `st-bin-bar ${i <= edges.indexOf(0) ? "lost" : "won"}`);
      const fill = el("i");
      fill.style.width = `${(100 * count) / most}%`;
      bar.append(fill);
      row.append(el("span", "st-num", `€ ${label(i)}`), bar, el("span", "st-num", fmt(count, 0)));
      list.append(row);
    });
    card.append(list);
    if (name === "trend") {
      const coins = new Map();
      for (const t of n.trades) coins.set(t[0], (coins.get(t[0]) || 0) + (t[4] / 100) * data.capital);
      const order = [...coins].sort((a, b) => b[1] - a[1]);
      const k = Math.min(4, Math.floor(order.length / 2));
      const two = el("div", "st-coins");
      for (const [title, part] of [["Coins that gave most", order.slice(0, k)], ["Coins that cost most", order.slice(order.length - k).reverse()]]) {
        const box = el("div");
        box.append(el("h4", null, title), kv(part.map(([coin, x]) => [coin, signedEuro(x), tone(x)])));
        two.append(box);
      }
      card.append(two);
    }
    return card;
  }

  // ---------- months ----------
  function monthsCard(name) {
    const card = section("Every month", "gain in %");
    const months = byMonth(data.days[VIEWS[name].gains], 0, data.last);
    const deepest = Math.max(4, Math.min(10, ...[Math.max(...[...months.values()].map(Math.abs))])); // the strongest colour
    const table = el("table", "st-months");
    const head = el("tr");
    head.append(el("th", null, ""), ...MONTHS.map((m) => el("th", "num", m)), el("th", "num", "Year"));
    const thead = el("thead");
    thead.append(head);
    const tbody = el("tbody");
    const lastMonth = iso(data.last).slice(0, 7);
    const partial = data.live || iso(data.last + 1).slice(0, 7) === lastMonth;
    for (let y = 2021; y <= Number(lastMonth.slice(0, 4)); y++) {
      const tr = el("tr");
      tr.append(el("th", null, String(y)));
      let year = 1;
      for (let m = 1; m <= 12; m++) {
        const key = `${y}-${two(m)}`;
        const v = months.get(key);
        const td = el("td", "num");
        if (v !== undefined) {
          year *= 1 + v / 100;
          td.textContent = signed(round(v), 1) + (partial && key === lastMonth ? "*" : "");
          td.style.background = `rgba(${v > 0 ? "56, 214, 138" : "255, 92, 77"}, ${v === 0 ? 0 : Math.min(0.55, 0.06 + (0.45 * Math.abs(v)) / deepest)})`;
          if (key >= data.rehearsal_from.slice(0, 7)) td.classList.add("new");
        }
        tr.append(td);
      }
      tr.append(el("td", `num year ${tone(round(100 * (year - 1)))}`, signed(round(100 * (year - 1)), 1)));
      tbody.append(tr);
    }
    table.append(thead, tbody);
    const scroll = el("div", "scroll");
    scroll.append(table);
    card.append(scroll);
    if (data.live) card.append(el("p", "st-foot", "* So far. The final number of a month comes on day 4 of the next one."));
    else if (partial) card.append(el("p", "st-foot", name === "bills" ? `* Until ${longDay(data.end)}.` : `* Until ${longDay(data.end)}. Funding for this month is not in yet: Binance publishes it when the month ends.`));
    return card;
  }

  // ---------- what to expect from the new test ----------
  function expectedCard() {
    const card = section("New test against what we expect", `from ${longDay(data.live_from)}`);
    const W = 560, H = 250, L = 44, R = 12, T = 10, B = 26, MAX = 12;
    const good = data.expected.good.filter((r) => r[0] <= MAX), none = data.expected.none.filter((r) => r[0] <= MAX);
    const lo = -30, hi = 80;
    const x = (m) => L + ((W - L - R) * m) / MAX, y = (v) => T + ((H - T - B) * (hi - v)) / (hi - lo);
    const svg = document.createElementNS(SVG_NS, "svg");
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Expected gain in the first 12 months of the new test");
    const add = (tag, attrs, text) => {
      const node = document.createElementNS(SVG_NS, tag);
      for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
      if (text !== undefined) node.textContent = text;
      svg.append(node);
    };
    const line = (rows, k) => rows.map((r, i) => `${i ? "L" : "M"}${x(r[0]).toFixed(1)} ${y(r[k]).toFixed(1)}`).join("");
    const band = (rows, a, b) => line(rows, b) + [...rows].reverse().map((r) => `L${x(r[0]).toFixed(1)} ${y(r[a]).toFixed(1)}`).join("") + "Z";
    for (const v of [-25, 0, 25, 50, 75]) {
      add("line", { x1: L, x2: W - R, y1: y(v), y2: y(v), class: v === 0 ? "zero" : "grid" });
      add("text", { x: L - 8, y: y(v) + 3.5, "text-anchor": "end" }, `${signed(v, 0)}%`);
    }
    add("path", { d: band(good, 1, 5), class: "band wide" });
    add("path", { d: band(good, 2, 4), class: "band" });
    add("path", { d: line(good, 3), class: "mid" });
    add("path", { d: line(none, 3), class: "none" });
    for (const m of [1, 3, 6, 9, 12]) add("text", { x: x(m), y: H - 8, "text-anchor": m === 12 ? "end" : "middle" }, m === 1 ? "month 1" : String(m));
    if (data.end >= data.live_from) {
      const from = indexOf(data.live_from), p = path(data.days.total, from, data.last);
      const rows = [[0, 0], ...p.value.map((v, i) => [((i + 1) * 12) / 365, 100 * (v - 1)])].filter((r) => r[0] <= MAX);
      add("path", { d: line(rows, 1), class: "real" });
    }
    const legend = el("div", "legend st-legend");
    for (const [cls, text] of [["real", "Real result"], ["mid", "As good as the backtest"], ["none", "No longer works"]]) {
      const k = el("span", "key");
      k.append(el("span", `st-key ${cls}`), document.createTextNode(text));
      legend.append(k);
    }
    const waiting = data.end < data.live_from ? `The yellow line starts ${data.live ? "on 1 January" : "with January, shown on 4 February"}. ` : "";
    card.append(legend, svg, el("p", "st-foot", `${waiting}Dark band: half of the good cases. Light band: 9 in 10. In the first months a good strategy and a dead one look almost the same. It takes about a year to tell them apart.`));
    return card;
  }

  // ---------- trades ----------
  function tradesCard() {
    const card = section("Trades", "result on the €10,000 account");
    const bar = el("div", "mk-tools");
    const left = el("div", "tools-group");
    const a = el("div", "seg"), b = el("div", "seg");
    a.setAttribute("role", "group"); a.setAttribute("aria-label", "Open or closed");
    b.setAttribute("role", "group"); b.setAttribute("aria-label", "Strategy");
    const change = (k) => (v) => { show = { ...show, [k]: v, page: 0 }; drawTrades(); };
    buildSeg(a, [["all", "All"], ["open", "Open"], ["closed", "Closed"]], show.state, change("state"));
    buildSeg(b, [["all", "Both"], ["0", "Trend"], ["1", "Flag"]], show.strategy, change("strategy"));
    left.append(a, b);
    refs.strategySeg = b;
    refs.tradeCount = el("span", "mid-spread");
    bar.append(left, refs.tradeCount);
    refs.trades = el("table", "st-trades");
    const scroll = el("div", "scroll");
    scroll.append(refs.trades);
    refs.pager = el("div", "trades-pager");
    card.append(bar, scroll, refs.pager);
    return card;
  }

  function drawTrades() {
    const list = data.trades.filter((t) => (show.state === "all" || (show.state === "open") === !t[3]) && (show.strategy === "all" || String(t[5]) === show.strategy));
    const pages = Math.max(1, Math.ceil(list.length / ROWS));
    const head = el("tr");
    for (const [label, num] of [["Coin"], ["Side"], ["Strategy"], ["In (UTC)"], ["Out (UTC)"], ["Days", 1], ["Result", 1]]) head.append(el("th", num ? "num" : null, label));
    const thead = el("thead"), tbody = el("tbody");
    thead.append(head);
    for (const [coin, side, entry, exit, gain, strategy] of list.slice(show.page * ROWS, (show.page + 1) * ROWS)) {
      const tr = el("tr", exit ? null : "is-open");
      const pill = el("td");
      pill.append(el("span", `pill ${SIDES[side]}`, SIDES[side].toUpperCase()));
      const out = el("td", "st-time");
      if (exit) out.textContent = exit; else out.append(el("span", "tr-status open", "OPEN"));
      const days = ((exit ? time(exit) : data.live ? Date.now() : Date.parse(data.end) + DAY) - time(entry)) / DAY;
      const money = (gain / 100) * data.capital;
      tr.append(el("td", "st-name", coin), pill, el("td", null, STRATEGIES[strategy]), el("td", "st-time", entry), out, el("td", "num", fmt(days, 1)), el("td", `num ${tone(money)}`, signedEuro(money, 2)));
      tbody.append(tr);
    }
    if (!list.length) { const tr = el("tr"), td = el("td", "empty-row", "No trades here"); td.colSpan = 7; tr.append(td); tbody.append(tr); }
    refs.trades.replaceChildren(thead, tbody);
    refs.tradeCount.textContent = `${fmt(list.length, 0)} trades, newest first`;
    const button = (label, step, off) => {
      const n = el("button", "pager-btn", label);
      n.type = "button";
      n.disabled = off;
      n.addEventListener("click", () => { show.page += step; drawTrades(); });
      return n;
    };
    refs.pager.replaceChildren(button("Newer", -1, show.page === 0), el("span", null, `page ${show.page + 1} of ${pages}`), button("Older", 1, show.page >= pages - 1));
  }

  // ---------- tab ----------
  function buildTab() {
    const tab = el("button", "tab st-tab");
    tab.type = "button";
    tab.setAttribute("role", "tab");
    tab.setAttribute("aria-selected", "false");
    const top = el("span", "tab-top"), bottom = el("span", "tab-bottom");
    top.append(el("span", "tab-name", "STRATEGY"), el("span", "tab-kind", "TEST"));
    refs.tabGain = el("span");
    refs.tabMonth = el("span", "tab-change flat");
    bottom.append(refs.tabGain, refs.tabMonth);
    tab.append(top, bottom);
    tab.addEventListener("click", () => showMarket(STRATEGY, true));
    $("market-tabs").append(tab);
    drawTab();
    return tab;
  }

  function drawTab() {
    const month = iso(data.last).slice(0, 7);
    const gain = [...byMonth(data.days.total, indexOf(`${month}-01`), data.last).values()][0];
    refs.tabGain.className = `tab-price ${tone(gain)}`;
    refs.tabGain.textContent = pct(gain, data.live ? 2 : 1);
    refs.tabMonth.textContent = `${MONTHS[Number(month.slice(5)) - 1]} ${data.live ? "so far" : `to day ${Number(data.end.slice(8))}`}`;
  }

  function open(on) {
    $("strategy").hidden = !on;
    refs.tab.setAttribute("aria-selected", String(on));
    if (!on || plots.all) return;
    build(); // the first visit builds the page; the charts need it to be visible
    draw();
    drawTrades();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { for (const p of Object.values(plots)) if (p) p.font(); });
  }

  async function startStrategy() {
    try {
      quote = await fetchNow(FILES.prices).catch(() => null);
      take(await fetchNow(FILES.live).catch(() => fetchNow(FILES.month)));
    } catch (err) {
      console.warn("strategy tab left out:", err);
      if (wantedMarket === STRATEGY) { wantedMarket = null; const first = Object.keys(panels)[0]; if (first) showMarket(first, false); }
      return;
    }
    refs.tab = buildTab();
    document.addEventListener("market", (e) => open(e.detail === STRATEGY));
    if (wantedMarket === STRATEGY) showMarket(STRATEGY, false);
    if (data.live) look();
  }
  startStrategy();
})();
