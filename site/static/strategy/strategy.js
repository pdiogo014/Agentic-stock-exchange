// The Strategy tab: the frozen rules (trend on 30 coins, a Bitcoin flag, idle money in Treasury bills).
// Everything on it is computed here from strategy/strategy.json, which a monthly run writes. Nothing trades and
// nothing is live. Helpers (el, fmt, signed, tone, buildSeg, COLORS, showMarket) come from app.js.
(() => {
  const FILE = "strategy/strategy.json";
  const DAY = 86400000;
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const LONG_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const PAST = "#c9c9c4"; // the backtest
  const NEW = "#ffd84a"; // days the rules had never seen
  const ROWS = 12; // trades per page
  const SIDES = { 1: "long", "-1": "short" };
  const STRATEGIES = ["Trend", "Flag"];

  let data = null;
  let period = "all";
  let show = { state: "all", strategy: "all", page: 0 };
  const charts = {};
  const refs = {};

  const iso = (i) => new Date(data.t0 + i * DAY).toISOString().slice(0, 10);
  const indexOf = (day) => Math.round((Date.parse(day) - data.t0) / DAY);
  const longDay = (day) => `${Number(day.slice(8, 10))} ${LONG_MONTHS[Number(day.slice(5, 7)) - 1]} ${day.slice(0, 4)}`;
  const shortDay = (day) => `${day.slice(8, 10)} ${MONTHS[Number(day.slice(5, 7)) - 1]} ${day.slice(2, 4)}`;
  const pct = (x, d = 1) => `${signed(x, d)}%`;
  const euro = (x, d = 0) => `€${fmt(x, d)}`;
  const signedEuro = (x, d = 0) => (x > 0 ? "+" : x < 0 ? "-" : "") + euro(Math.abs(x), d);
  const mean = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : NaN);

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

  function numbers() {
    const from = periods().find(([k]) => k === period)[2];
    const to = data.last;
    const n = to - from + 1;
    const p = path(data.days.total, from, to);
    const g = data.days.total.slice(from, to + 1);
    const m = mean(g);
    const sd = Math.sqrt(g.reduce((s, x) => s + (x - m) ** 2, 0) / (g.length - 1));
    const months = [...byMonth(data.days.total, from, to)];
    const trades = closedIn(from, to);
    const wins = trades.filter((t) => t[4] > 0).map((t) => t[4]);
    const losses = trades.filter((t) => t[4] <= 0).map((t) => t[4]);
    let run = 0, longest = 0;
    for (const d of p.drop) { run = d < 0 ? run + 1 : 0; longest = Math.max(longest, run); }
    const good = months.filter(([, v]) => v > 0), bad = months.filter(([, v]) => v <= 0);
    return {
      from, to, n, ...p, months, trades, wins, losses, longest, good, bad,
      years: n / 365,
      yearly: n >= 360 ? 100 * (p.last ** (365 / n) - 1) : null,
      sharpe: (m / sd) * Math.sqrt(365),
      below: 100 * p.drop.filter((d) => d < 0).length / n,
      idle: 100 * mean(data.idle.slice(from, to + 1)),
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
    name.append(el("h2", null, "Trend + flag"), el("span", "kind", "TEST · NO REAL MONEY"));
    refs.headline = el("p", "st-headline");
    id.append(name, refs.headline);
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
    const seg = el("div", "seg");
    seg.setAttribute("role", "group");
    seg.setAttribute("aria-label", "Period");
    const key = el("div", "legend");
    for (const [color, label] of [[PAST, "Backtest"], [NEW, live ? "New prices" : "Rehearsal"]]) {
      const k = el("span", "key");
      const s = el("span", "swatch");
      s.style.background = color;
      k.append(s, document.createTextNode(label));
      key.append(k);
    }
    tools.append(seg, key);
    buildSeg(seg, periods().map(([k, label]) => [k, label]), period, (k) => { period = k; draw(); });

    const body = el("div", "st-body");
    const plots = el("div", "st-plots");
    refs.read = el("div", "ohlc");
    refs.account = el("div", "st-account");
    const dropHead = el("div", "st-plot-title", "Drop from the highest point");
    refs.drop = el("div", "st-drop");
    refs.account.append(refs.read);
    plots.append(refs.account, dropHead, refs.drop);
    const side = el("aside", "mk-side st-side");
    side.append(limitsBox(), holdingBox());
    body.append(plots, side);
    main.append(head, tools, body);

    const results = section("Results");
    refs.resultsNote = el("span", "st-note");
    results.querySelector("h2").append(refs.resultsNote);
    refs.stats = el("div", "stat-groups");
    results.append(refs.stats);

    const pair = el("div", "st-pair");
    pair.append(monthsCard(), expectedCard());

    const how = section("How it works");
    refs.how = el("div", "st-how");
    how.append(refs.how);

    root.append(main, results, pair, how, tradesCard());
  }

  // how close the running test is to the two give-up limits
  function limitsBox() {
    const live = iso(data.last) >= data.live_from;
    const from = indexOf(live ? data.live_from : data.rehearsal_from);
    const box = el("div", "st-limits");
    const top = el("div", "side-head");
    top.append(el("h3", null, "Stop limits"), el("span", "mid-spread", live ? "worst drop so far" : "rehearsal"));
    box.append(top);
    for (const [label, gains, limit, then] of [["Whole account", data.days.total, data.limits.total, "stop everything"], ["Flag alone", data.days.flag, data.limits.flag, "remove the flag"]]) {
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
    top.append(el("h3", null, "Holding"), el("span", "mid-spread", `end of ${shortDay(data.end)}`));
    const used = data.holding.reduce((s, h) => s + Math.abs(h[1]), 0);
    const longs = data.holding.filter((h) => h[1] > 0).length;
    const sum = el("div", "st-split");
    const bar = el("div", "st-bar two");
    const i = el("i");
    i.style.width = `${used}%`;
    bar.append(i);
    sum.append(el("div", "st-limit-line"), bar, el("div", "st-sub", `${longs} long, ${data.holding.length - longs} short`));
    sum.firstChild.append(el("span", null, `In coins ${fmt(used, 0)}%`), el("span", null, `In bills ${fmt(100 - used, 0)}%`));
    const list = el("div", "tape st-list");
    const headRow = el("div", "row head");
    headRow.append(el("span", null, "Coin"), el("span", null, "Of account"), el("span", null, "So far"));
    list.append(headRow);
    const widest = Math.max(...data.holding.map((h) => Math.abs(h[1])));
    for (const [coin, weight, since, gain, strategy] of data.holding) {
      const row = el("div", `row ${weight > 0 ? "bid" : "ask"}`);
      row.style.setProperty("--w", `${(100 * Math.abs(weight)) / widest}%`);
      row.title = `${STRATEGIES[strategy]}, ${weight > 0 ? "long" : "short"} since ${longDay(since)}`;
      const name = el("span", "st-coin");
      name.append(el("b", weight > 0 ? "up" : "down", weight > 0 ? "▲" : "▼"), document.createTextNode(` ${coin}`));
      row.append(name, el("span", null, `${fmt(Math.abs(weight), 1)}%`), el("span", tone(gain), signedEuro((gain / 100) * data.capital)));
      list.append(row);
    }
    box.append(top, sum, list);
    return box;
  }

  function buildCharts() {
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
    charts.account = LightweightCharts.createChart(refs.account, { ...base(false), localization: { priceFormatter: (v) => euro(v) } });
    charts.past = charts.account.addLineSeries({ ...quiet, color: PAST });
    charts.fresh = charts.account.addLineSeries({ ...quiet, color: NEW });
    charts.startLine = charts.past.createPriceLine({ price: data.capital, color: "rgba(241, 241, 238, 0.4)", lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dashed, axisLabelVisible: false, title: "" });
    charts.dropChart = LightweightCharts.createChart(refs.drop, { ...base(true), layout: { ...base(true).layout, attributionLogo: false }, rightPriceScale: { borderColor: COLORS.rule, minimumWidth: 76, scaleMargins: { top: 0.02, bottom: 0.08 } }, localization: { priceFormatter: (v) => `${fmt(v, 0)}%` } });
    charts.dropArea = charts.dropChart.addBaselineSeries({
      ...quiet, lineWidth: 1, baseValue: { type: "price", price: 0 }, bottomLineColor: COLORS.down, bottomFillColor1: "rgba(255, 92, 77, 0.3)", bottomFillColor2: "rgba(255, 92, 77, 0.3)", topLineColor: COLORS.down,
      autoscaleInfoProvider: () => ({ priceRange: { minValue: -data.limits.total - 1, maxValue: 0 } }),
    });
    charts.dropArea.createPriceLine({ price: -data.limits.total, color: COLORS.down, lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dashed, axisLabelVisible: true, title: "stop limit" });

    // one cursor for both charts, and its day at the top left
    const link = (from, to, series) => from.subscribeCrosshairMove((param) => {
      const i = param.time === undefined ? null : indexOf(param.time) - charts.n.from;
      if (!param.sourceEvent && i !== null) return;
      if (i === null || !(i in charts.n.value)) { to.clearCrosshairPosition(); readout(charts.n.value.length - 1); return; }
      to.setCrosshairPosition(series === charts.dropArea ? 100 * charts.n.drop[i] : data.capital * charts.n.value[i], param.time, series);
      readout(i);
    });
    link(charts.account, charts.dropChart, charts.dropArea);
    link(charts.dropChart, charts.account, charts.past);
  }

  function readout(i) {
    const n = charts.n;
    const gain = 100 * data.days.total[n.from + i];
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
    refs.read.replaceChildren(line);
  }

  // ---------- parts that follow the period ----------
  function draw() {
    const n = (charts.n = numbers());
    const end = data.capital * n.last;
    const label = periods().find(([k]) => k === period)[1];
    refs.headline.replaceChildren(
      document.createTextNode(`${euro(data.capital)} on ${longDay(iso(n.from))} would be `),
      el("strong", null, euro(end)),
      document.createTextNode(` on ${longDay(iso(n.to))}`),
    );

    const points = n.value.map((v, i) => ({ time: iso(n.from + i), value: data.capital * v }));
    if (n.from > 0) points.unshift({ time: iso(n.from - 1), value: data.capital });
    const split = data.rehearsal_from;
    const before = points.filter((p) => p.time < split);
    charts.past.setData(before.length > 1 ? before : []);
    charts.fresh.setData([...before.slice(-1), ...points.filter((p) => p.time >= split)]);
    // the drop starts on the same day as the account, so the two charts stay lined up
    charts.dropArea.setData([...(n.from > 0 ? [{ time: iso(n.from - 1), value: 0 }] : []), ...n.drop.map((d, i) => ({ time: iso(n.from + i), value: 100 * d }))]);
    charts.account.timeScale().fitContent();
    charts.dropChart.timeScale().fitContent();
    readout(n.value.length - 1);

    refs.resultsNote.textContent = `${label}, costs included`;
    const best = [...n.months].sort((a, b) => b[1] - a[1]);
    const monthName = (k) => `${MONTHS[Number(k.slice(5)) - 1]} ${k.slice(0, 4)}`;
    const group = (title, big, bigClass, sub, rows) => {
      const g = el("div", "stat-group");
      const hero = el("div", "hero-main");
      hero.append(el("div", `hero-value ${bigClass}`, big), el("div", "hero-sub", sub));
      g.append(el("h4", null, title), hero, kv(rows));
      return g;
    };
    const total = 100 * (n.last - 1);
    const money = (list) => (list.length ? signedEuro((mean(list) / 100) * data.capital, 2) : "none");
    const several = n.months.length > 1;
    refs.stats.replaceChildren(
      group("Gain", pct(n.yearly ?? total), tone(n.yearly ?? total), n.yearly === null ? "in the period" : "per year on average", [
        ["Whole period", pct(total), tone(total)],
        ["Best month", several ? `${pct(best[0][1])}  ${monthName(best[0][0])}` : "one month only"],
        ["Worst month", several ? `${pct(best.at(-1)[1])}  ${monthName(best.at(-1)[0])}` : "one month only"],
        ["Months up / down", `${n.good.length} / ${n.bad.length}`],
      ]),
      group("Risk", `${fmt(100 * n.worst, 1)}%`, "down", "worst drop from a high", [
        ["Drop today", `${fmt(100 * n.drop.at(-1), 1)}%`],
        ["Sharpe", fmt(n.sharpe, 2)],
        ["Days below the high", `${fmt(n.below, 0)}%`],
        ["Longest time below", `${n.longest} days`],
      ]),
      group("Trades", n.years >= 1 ? fmt(n.trades.length / n.years, 0) : fmt(n.trades.length, 0), "", n.years >= 1 ? "closed per year" : "closed in the period", [
        ["Winners", n.trades.length ? `${fmt((100 * n.wins.length) / n.trades.length, 0)}%` : "none"],
        ["Average win", money(n.wins), "up"],
        ["Average loss", money(n.losses), "down"],
        ["Closed in total", fmt(n.trades.length, 0)],
      ]),
      group("Idle money", `${fmt(n.idle, 0)}%`, "", "of the account in bills, on average", [
        ["Average good month", n.good.length ? pct(mean(n.good.map((m) => m[1]))) : "none", n.good.length ? "up" : ""],
        ["Average bad month", n.bad.length ? pct(mean(n.bad.map((m) => m[1]))) : "none", n.bad.length ? "down" : ""],
        ["Gain without bills", pct(100 * (path(data.days.no_bills, n.from, n.to).last - 1))],
      ]),
    );
    drawHow(n);
  }

  function drawHow(n) {
    const rate = (gains) => {
      const p = path(gains, n.from, n.to);
      return { gain: 100 * (n.yearly === null ? p.last - 1 : p.last ** (365 / n.n) - 1), worst: 100 * p.worst };
    };
    const word = n.yearly === null ? "In the period" : "Per year";
    const count = (s) => {
      const c = closedIn(n.from, n.to, s).length;
      return n.years >= 1 ? `${fmt(c / n.years, 0)} per year` : fmt(c, 0);
    };
    const trend = rate(data.days.trend), flag = rate(data.days.flag);
    const bills = rate(data.days.total).gain - rate(data.days.no_bills).gain;
    const card = (tag, title, text, rows) => {
      const c = el("div", "about-card");
      const top = el("div", "about-card-top");
      top.append(el("span", "about-asset", title), el("span", "about-tag", tag));
      c.append(top, el("p", null, text), kv(rows));
      return c;
    };
    refs.how.replaceChildren(
      card("30 COINS", "Trend", "Follows moves that have already started. It buys coins that are rising and sells short coins that are falling. Each month it takes the 30 most traded coins, with a small part of the account in each. Many small losses, a few large wins.", [
        [word, pct(trend.gain), tone(trend.gain)], ["Worst drop", `${fmt(trend.worst, 1)}%`], ["Trades", count(0)],
      ]),
      card("BITCOIN", "Flag", "Waits for a strong Bitcoin rise followed by a short, calm pause. It buys when the price breaks out of the pause. It uses at most 25% of the account and trades rarely.", [
        [word, pct(flag.gain), tone(flag.gain)], ["Worst drop", `${fmt(flag.worst, 1)}%`], ["Trades", count(1)],
      ]),
      card("BIL", "Treasury bills", "Money that no strategy is using sits in BIL, a fund of short US government bills. The strategies always come first: when they need money, it leaves BIL.", [
        [`Adds ${word.toLowerCase()}`, pct(bills), tone(bills)], ["Idle on average", `${fmt(n.idle, 0)}%`],
      ]),
    );
  }

  // ---------- months ----------
  function monthsCard() {
    const card = section("Every month", "gain in %");
    const months = byMonth(data.days.total, 0, data.last);
    const table = el("table", "st-months");
    const head = el("tr");
    head.append(el("th", null, ""), ...MONTHS.map((m) => el("th", "num", m)), el("th", "num", "Year"));
    const thead = el("thead");
    thead.append(head);
    const tbody = el("tbody");
    const lastMonth = iso(data.last).slice(0, 7);
    const partial = iso(data.last + 1).slice(0, 7) === lastMonth;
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
          td.textContent = signed(v, 1) + (partial && key === lastMonth ? "*" : "");
          td.style.background = `rgba(${v > 0 ? "56, 214, 138" : "255, 92, 77"}, ${Math.min(0.55, 0.06 + Math.abs(v) / 22)})`;
          if (key >= data.rehearsal_from.slice(0, 7)) td.classList.add("new");
        }
        tr.append(td);
      }
      tr.append(el("td", `num year ${tone(year - 1)}`, signed(100 * (year - 1), 1)));
      tbody.append(tr);
    }
    table.append(thead, tbody);
    const scroll = el("div", "scroll");
    scroll.append(table);
    card.append(scroll);
    if (partial) card.append(el("p", "st-foot", `* Until ${longDay(data.end)}. Funding for this month is not in yet: Binance publishes it when the month ends.`));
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
    const waiting = data.end < data.live_from ? "The yellow line starts with January, shown on 4 February. " : "";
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
      const until = exit ? Date.parse(`${exit.replace(" ", "T")}Z`) : Date.parse(data.end) + DAY;
      const days = (until - Date.parse(`${entry.replace(" ", "T")}Z`)) / DAY;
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
    const month = iso(data.last).slice(0, 7);
    const gain = [...byMonth(data.days.total, indexOf(`${month}-01`), data.last).values()][0];
    const top = el("span", "tab-top"), bottom = el("span", "tab-bottom");
    top.append(el("span", "tab-name", "STRATEGY"), el("span", "tab-kind", "TEST"));
    bottom.append(el("span", `tab-price ${tone(gain)}`, pct(gain)), el("span", "tab-change flat", `${MONTHS[Number(month.slice(5)) - 1]} to day ${Number(data.end.slice(8))}`));
    tab.append(top, bottom);
    tab.addEventListener("click", () => showMarket(STRATEGY, true));
    $("market-tabs").append(tab);
    return tab;
  }

  function open(on) {
    $("strategy").hidden = !on;
    refs.tab.setAttribute("aria-selected", String(on));
    if (!on || charts.account) return;
    build(); // the first visit builds the page; the charts need it to be visible
    buildCharts();
    draw();
    drawTrades();
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => { for (const c of [charts.account, charts.dropChart]) c.applyOptions({ layout: { fontFamily: monoFont() } }); });
  }

  async function startStrategy() {
    try {
      data = await getJSON(FILE);
    } catch (err) {
      console.warn("strategy tab left out:", err);
      if (wantedMarket === STRATEGY) { wantedMarket = null; const first = Object.keys(panels)[0]; if (first) showMarket(first, false); }
      return;
    }
    data.t0 = Date.parse(data.start);
    data.last = data.days.total.length - 1;
    refs.tab = buildTab();
    document.addEventListener("market", (e) => open(e.detail === STRATEGY));
    if (wantedMarket === STRATEGY) showMarket(STRATEGY, false);
  }
  startStrategy();
})();
