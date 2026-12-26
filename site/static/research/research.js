// The Research tab: what the studies say about the question of the project. It draws research/results.json, written by
// tools/research_page.py. Every number and verdict comes from that file; only ANSWER is written here.
// Helpers (el, $, fmt, tone, COLORS, showMarket) come from app.js.
(() => {
  const FILE = "research/results.json";
  const PAPER = { fast: "research/paper.json", slow: "strategy/live.json" }; // both written on the server, all the time
  const LINES = { slow: "#5b8cff", fast: "#ffa133" };
  const SIGNS = { "edge survives": ["up", "+"], "edge does not survive": ["down", "−"], "edge not shown": ["", "?"] };
  const ANSWER = "Not in seconds, yes in days. The fast strategy we tested stopped paying for whoever arrives late. The slow one keeps almost all of its gain with an hour of delay.";
  let results = [];
  let picked = null;
  let tab = null;

  const points = (x) => `${Math.abs(x) < 0.05 ? "" : x < 0 ? "−" : "+"}${fmt(Math.abs(x), 1)}`;
  const minus = (x) => `${x <= -0.05 ? "−" : ""}${fmt(Math.abs(x), 1)}`; // no "−0.0"
  const capital = (text) => text[0].toUpperCase() + text.slice(1);
  const kindOf = (r) => (r.live ? "Paper trading, live" : r.estimate ? "Estimate on real prices" : "Real prices");

  // ---------- charts ----------
  // round steps that cover from low to high, about five of them
  function ticks(low, high) {
    const rough = (high - low) / 5 || 1;
    const size = 10 ** Math.floor(Math.log10(rough));
    const step = [1, 2, 5, 10].map((k) => k * size).find((s) => s >= rough);
    const out = [];
    for (let i = Math.floor(low / step); i <= Math.ceil(high / step); i++) out.push(i * step);
    return out;
  }

  // rows: [{ label, small, mean, faint, estimate, value, range, verdict: [tone, sign, text, small] }]. marks: the scale
  function chart(heads, rows, marks) {
    const from = marks[0], width = marks.at(-1) - from;
    const at = (x) => `${((x - from) / width) * 100}%`;
    const plot = () => {
      const box = el("div", "rs-plot");
      for (const m of marks) {
        const line = el("i", `rs-grid${m === 0 ? " zero" : ""}`);
        line.style.left = at(m);
        box.append(line);
      }
      return box;
    };
    const place = (cls, left, size) => {
      const node = el("i", cls);
      node.style.left = at(left);
      node.style.width = `${(size / width) * 100}%`;
      return node;
    };
    const out = el("div", "rs-chart");
    const head = el("div", "rs-row head");
    head.append(...heads.map((h) => el("span", "", h)));
    out.append(head);
    for (const r of rows) {
      const row = el("div", "rs-row");
      const label = el("div", "rs-label", r.label);
      if (r.small) label.append(el("small", "", r.small));
      const box = plot();
      box.append(place(`rs-bar${r.estimate ? " estimate" : ""}${r.faint ? " faint" : ""}${r.mean < 0 ? " loss" : ""}`, Math.min(0, r.mean), Math.abs(r.mean)));
      const num = el("div", "rs-num", r.value);
      if (r.range) num.append(el("small", "", r.range));
      const verdict = el("div", `rs-verdict ${r.verdict[0]}`), text = el("span", "", r.verdict[2]);
      if (r.verdict[3]) text.append(el("small", "", r.verdict[3]));
      verdict.append(text);
      verdict.dataset.sign = r.verdict[1];
      row.append(label, box, num, verdict);
      out.append(row);
    }
    const axis = el("div", "rs-row axis");
    const scale = el("div", "rs-plot");
    for (const m of marks) {
      const text = el("span", "", `${fmt(m, Math.abs(m) % 1 ? 1 : 0)}%`);
      text.style.left = at(m);
      scale.append(text);
    }
    axis.append(el("span"), scale, el("span"), el("span"));
    out.append(axis);
    return out;
  }

  // the verdict of one row: from its own interval, or how much it changes from the first row
  function verdictOf(r, p) {
    if (p.verdict) return [...SIGNS[p.verdict], capital(p.verdict), ""];
    const c = p.change;
    if (!c) return ["", "", "The base", ""];
    if (c.low === null) return ["", "≈", `${points(c.mean)} points`, ""];
    const [tone, sign] = c.high < 0 ? ["down", "−"] : c.low > 0 ? ["up", "+"] : ["", "?"];
    return [tone, sign, `${points(c.mean)} points`, `${points(c.low)} to ${points(c.high)}`];
  }

  // one chart for each group of points (or one for all), with the same scale
  function study(r) {
    const gains = r.points.map((p) => p.gain);
    const marks = ticks(Math.min(0, ...gains), Math.max(0, ...gains));
    const last = r.points[0].verdict ? "Verdict" : r.estimate ? "Change" : "Change, 95% interval";
    const out = [];
    for (const group of new Set(r.points.map((p) => p.group))) {
      const rows = r.points.filter((p) => p.group === group).map((p) => ({
        label: p.label, small: p.gain_before_fees === undefined ? "" : `${points(p.gain_before_fees)}% before fees`,
        mean: p.gain, estimate: r.estimate, faint: p.verdict === "edge not shown", value: `${points(p.gain)}% a year`,
        range: `drop ${minus(p.worst_drop)}%, Sharpe ${minus(p.sharpe)}`, verdict: verdictOf(r, p),
      }));
      out.push(el("h3", "", group || "Gain a year"), chart([r.varies, "Gain a year", "Gain, worst drop", last], rows, marks));
    }
    return out;
  }

  // ---------- paper trading: both strategies live, from the same day and with the same money ----------
  const nextDay = (day) => new Date(Date.parse(day) + 864e5).toISOString().slice(0, 10);

  // { days, slow, fast: { name: { gain, charged, drop, trades } }, line } or null before the first day is on record.
  // slow: gains of the trend by day. fast: the money at the end of each day, which stays the same on days without trades
  function sideBySide(fast, slow) {
    const start = fast.start, last = slow.end;
    if (last < start) return null;
    const days = [];
    for (let d = start; d <= last; d = nextDay(d)) days.push(d);
    const from = slow.days.trend.length - days.length;
    let money = 1;
    const slowLine = days.map((_, i) => (money *= 1 + slow.days.trend[from + i]));
    const lineOf = (account, which) => {
      let now = 1;
      return days.map((d) => (now = d in account.days ? account.days[d][which] / fast.capital : now));
    };
    const drop = (line) => {
      let top = 1, worst = 0;
      for (const v of line) { top = Math.max(top, v); worst = Math.min(worst, v / top - 1); }
      return 100 * worst;
    };
    const gain = (line) => 100 * (line.at(-1) - 1);
    const rows = Object.entries(fast.accounts).map(([name, account]) => {
      const line = lineOf(account, 0), done = fast.trades.filter((t) => t[name].result === "traded");
      return { name, line, gain: gain(line), drop: drop(line), charged: gain(lineOf(account, 1)), trades: done.length, late: done.length ? done.reduce((a, t) => a + t[name].late_ms, 0) / done.length : null };
    });
    return { days, slow: { line: slowLine, gain: gain(slowLine), drop: drop(slowLine) }, fast: rows };
  }

  function paper(r) {
    const s = sideBySide(r.fast, r.slow);
    if (!s) return [el("p", "rs-note", `The record starts on ${r.fast.start}, at 00:00 UTC. Nothing has counted yet.`)];
    const names = { real: ["Fast, from our server", (x) => (x.late === null ? "no trades yet" : `${fmt(x.late / 1000, 2)} s late on average`)], tokyo: ["Fast, as if from Tokyo", () => "0.02 s late, a guess"], "0.1 s": ["Fast, if 0.1 s late", () => "to compare"], "0.5 s": ["Fast, if 0.5 s late", () => "to compare"] };
    const rows = [{ label: "Slow, the trend", small: `${r.slow.holding.filter((h) => h[4] === 0).length} positions open`, mean: s.slow.gain, value: `${points(s.slow.gain)}%`, range: `worst drop ${minus(s.slow.drop)}%`, verdict: ["", "", "", ""] },
      ...s.fast.map((x) => ({
        label: names[x.name][0], small: names[x.name][1](x), mean: x.gain, faint: x.name !== "real", value: `${points(x.gain)}%`, range: `worst drop ${minus(x.drop)}%`,
        verdict: ["", "", `${x.trades} ${x.trades === 1 ? "trade" : "trades"}`, x.trades ? `${points(x.charged)}% if charged` : ""],
      }))];
    const all = rows.map((x) => x.mean);
    const out = [el("h3", "", `Gain since ${r.fast.start}`), chart(["Strategy", "Gain", "Gain, worst drop", "Trades"], rows, ticks(Math.min(0, ...all), Math.max(0.5, ...all)))];
    out.push(el("h3", "", "Equity"), equity(paperCurves(r, s), r.fast.start, r.fast.capital));
    const recent = r.fast.trades.slice(-10).reverse();
    if (recent.length) out.push(el("h3", "", "Last trades of the fast strategy"), tradeTable(recent));
    return out;
  }

  // the curves of the paper trading. slow trades: those of the trend that closed since the start
  function paperCurves(r, s) {
    const gainsOf = (line) => line.map((v, i) => v / (i ? line[i - 1] : 1) - 1);
    const byDay = (list) => {
      const days = new Map();
      for (const [day, gain] of list) {
        const [n, won] = days.get(day) ?? [0, 0];
        days.set(day, [n + 1, won + (gain > 0 ? 1 : 0)]);
      }
      return [...days].map(([day, count]) => [s.days.indexOf(day), ...count]).filter(([i]) => i >= 0);
    };
    const fast = (name) => ({
      gains: gainsOf(s.fast.find((x) => x.name === name).line),
      trades: byDay(r.fast.trades.filter((t) => t[name].result === "traded").map((t) => [new Date(t.time_ms).toISOString().slice(0, 10), t[name].gain])),
    });
    return [
      { label: "Slow, the trend", gains: gainsOf(s.slow.line), trades: byDay(r.slow.trades.filter((t) => t[5] === 0 && t[3]).map((t) => [t[3].slice(0, 10), t[4]])) },
      { label: "Fast, from our server", ...fast("real") },
      { label: "Fast, as if from Tokyo", guess: true, ...fast("tokyo") },
    ];
  }

  // ---------- equity curves with their statistics ----------
  const dollars = (x) => `$${fmt(x, 0)}`;

  // curve: { gains: a share of the account by day, before: the same without fees, trades: [[day, how many, winners]] }
  // from and to: positions of the first day and of the one after the last
  function statistics(curve, days, from, to) {
    const gains = curve.gains.slice(from, to), n = gains.length;
    const grow = (list) => list.reduce((v, g) => v * (1 + g), 1);
    const yearly = (list) => 100 * (grow(list) ** (365 / n) - 1);
    let now = 1, top = 1, drop = 0;
    const line = gains.map((g) => {
      now *= 1 + g;
      top = Math.max(top, now);
      drop = Math.min(drop, now / top - 1);
      return now;
    });
    const mean = gains.reduce((a, g) => a + g, 0) / n;
    const deviation = Math.sqrt(gains.reduce((a, g) => a + (g - mean) ** 2, 0) / (n - 1));
    const months = new Map();
    gains.forEach((g, i) => { const m = days[from + i].slice(0, 7); months.set(m, (months.get(m) ?? 1) * (1 + g)); });
    const trades = curve.trades.filter(([i]) => i >= from && i < to);
    const enough = n >= 30; // a yearly number from a few days means nothing
    return {
      line, money: now, drop: 100 * drop, year: enough ? yearly(gains) : null, before: enough && curve.before ? yearly(curve.before.slice(from, to)) : null,
      sharpe: enough && deviation > 0 ? (mean / deviation) * Math.sqrt(365) : null,
      trades: trades.reduce((a, t) => a + t[1], 0), won: trades.reduce((a, t) => a + t[2], 0),
      months: months.size, up: [...months.values()].filter((v) => v > 1).length,
    };
  }

  // the chart, the years to choose from and the table. Every period starts again with the same money
  function equity(curves, start, capital) {
    const days = curves[0].gains.map((_, i) => new Date(Date.parse(start) + i * 864e5).toISOString().slice(0, 10));
    const years = [...new Set(days.map((d) => d.slice(0, 4)))];
    const periods = years.length > 1 ? [["All", 0, days.length], ...years.map((y) => [y, days.findIndex((d) => d.startsWith(y)), days.findLastIndex((d) => d.startsWith(y)) + 1])] : [["All", 0, days.length]];
    const root = el("div", "rs-equity");

    function show(chosen) {
      const [, from, to] = chosen, stats = curves.map((c) => statistics(c, days, from, to));
      const pick = el("div", "rs-periods");
      for (const p of periods) {
        const button = el("button", "", p[0]);
        button.type = "button";
        button.setAttribute("aria-pressed", String(p === chosen));
        button.addEventListener("click", () => { show(p); root.querySelector('[aria-pressed="true"]').focus({ preventScroll: true }); });
        pick.append(button);
      }
      const key = el("div", "rs-key"), box = el("div", "rs-lines");
      const day = el("span", "rs-day");
      const values = curves.map((c, k) => {
        const item = el("span", `rs-line${c.guess ? " guess" : ""}`, c.label), value = el("b");
        item.style.setProperty("--c", colorOf(k));
        item.append(value);
        key.append(item);
        return value;
      });
      key.append(day);
      const read = (i) => { // the money at the end of day i, under the pointer or the last one
        day.textContent = days[from + i];
        values.forEach((v, k) => { v.textContent = dollars(capital * stats[k].line[i]); });
      };
      read(to - from - 1);
      root.replaceChildren(...(periods.length > 1 ? [pick] : []), key, box, statTable(curves, stats, capital));
      requestAnimationFrame(() => box.isConnected && equityChart(box, curves, stats, days, from, capital, read));
    }
    show(periods[0]);
    return root;
  }

  const colorOf = (k) => (k ? LINES.fast : LINES.slow); // the first curve is the slow one

  function equityChart(box, curves, stats, days, from, capital, read) {
    const last = stats[0].line.length - 1, before = new Date(Date.parse(days[from]) - 864e5).toISOString().slice(0, 10);
    const plot = LightweightCharts.createChart(box, {
      autoSize: true, handleScroll: false, handleScale: false,
      layout: { background: { type: "solid", color: "transparent" }, textColor: COLORS.text, fontSize: 11 },
      grid: { vertLines: { color: COLORS.grid }, horzLines: { color: COLORS.grid } },
      rightPriceScale: { borderColor: COLORS.rule }, timeScale: { borderColor: COLORS.rule, fixLeftEdge: true, fixRightEdge: true, minBarSpacing: 0.1 },
      localization: { priceFormatter: dollars },
    });
    curves.forEach((c, k) => {
      const series = plot.addLineSeries({ color: colorOf(k), lineWidth: 2, lineStyle: c.guess ? LightweightCharts.LineStyle.Dashed : LightweightCharts.LineStyle.Solid, priceLineVisible: false });
      series.setData([{ time: before, value: capital }, ...stats[k].line.map((v, i) => ({ time: days[from + i], value: capital * v }))]);
      if (!k) series.createPriceLine({ price: capital, color: "rgba(241, 241, 238, 0.4)", lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dotted, axisLabelVisible: false, title: "" });
    });
    plot.subscribeCrosshairMove((e) => read(e.time && e.logical >= 1 ? Math.min(e.logical - 1, last) : last)); // 0 is the day before the start
    plot.timeScale().fitContent();
    plot.timeScale().subscribeSizeChange((width) => { if (width) plot.timeScale().fitContent(); }); // a new width shows the whole period again
  }

  function statTable(curves, stats, capital) {
    const wait = "after 30 days", rate = (x) => (x === null ? wait : `${points(x)}%`);
    const rows = [
      [`${dollars(capital)} became`, (s) => dollars(capital * s.money)],
      ["Gain a year", (s) => rate(s.year)],
      ["Before fees, a year", (s) => rate(s.before)],
      ["Worst drop", (s) => `${minus(s.drop)}%`],
      ["Sharpe", (s) => (s.sharpe === null ? wait : `${s.sharpe <= -0.005 ? "−" : ""}${fmt(Math.abs(s.sharpe), 2)}`)],
      ["Trades closed", (s) => fmt(s.trades, 0)],
      ["Winners", (s) => (s.trades ? `${fmt((100 * s.won) / s.trades, 0)}%` : "none yet")],
      ["Months with a gain", (s) => `${s.up} of ${s.months}`],
    ].filter(([name]) => name !== "Before fees, a year" || curves.every((c) => c.before));
    const box = el("div", "scroll"), table = el("table", "rs-stats"), top = el("thead"), head = el("tr"), body = el("tbody");
    head.append(el("th"));
    for (const c of curves) {
      const cell = el("th", "num", c.label);
      if (c.small) cell.append(el("small", "", c.small));
      head.append(cell);
    }
    for (const [name, value] of rows) {
      const row = el("tr");
      row.append(el("td", "", name), ...stats.map((s) => el("td", "num", value(s))));
      body.append(row);
    }
    top.append(head);
    table.append(top, body);
    box.append(table);
    return box;
  }

  function tradeTable(trades) {
    const box = el("div", "scroll"), table = el("table"), head = el("tr"), body = el("tbody");
    for (const [text, cls] of [["Payment, UTC", ""], ["Contract", ""], ["Result", "num"], ["Funding", "num"], ["Side", ""], ["Late", "num"]]) head.append(el("th", cls, text));
    for (const t of trades) {
      const row = el("tr"), done = t.real.result === "traded";
      row.append(el("td", "", new Date(t.time_ms).toISOString().slice(0, 16).replace("T", " ")), el("td", "", t.symbol),
        el("td", `num ${done ? tone(t.real.gain) : "muted"}`, done ? `${points2(100 * t.real.gain)}%` : t.real.result), el("td", "num", `${points2(100 * t.rate)}%`), el("td", "", t.side),
        el("td", "num", done ? `${fmt(t.real.late_ms / 1000, 2)} s` : ""));
      body.append(row);
    }
    const top = el("thead");
    top.append(head);
    table.append(top, body);
    box.append(table);
    return box;
  }
  const points2 = (x) => `${x < 0 ? "−" : "+"}${fmt(Math.abs(x), 2)}`;

  // both files, or null where there is no program writing them
  async function loadPaper() {
    try {
      const [fast, slow] = await Promise.all(Object.values(PAPER).map(async (file) => {
        const res = await fetch(file, { cache: "no-store" });
        if (!res.ok) throw new Error(`${file}: ${res.status}`);
        return res.json();
      }));
      return {
        name: "paper", live: true, strategy: "Fast and slow", question: "How do the two strategies do from now on, side by side?",
        answer: "Paper trading on live prices, with no real orders. Both start on the same day with $10,000. It will take months to say anything.",
        fast, slow, market: "Binance USDT perpetuals", start: fast.start, end: "now",
        notes: [
          "The fast one waits for a funding payment of 1% or more, goes with the jump, and leaves one minute after the payment. Each trade uses 10% of the account and pays a fee of 0.05% on each order.",
          "Its delay is measured on our server: the time a price takes to arrive plus the time an order would take to go back.",
          "The exchange receives its orders in Tokyo. The other rows use the same prices but pretend that the order arrived sooner or later, to see what a server there would change.",
          "Binance may still charge the funding to whoever enters this soon. The gain \"if charged\" is the same account if it always did. Paper trading cannot tell which one is true.",
          "The slow one is the trend part of the Strategy tab, with its own fees and funding. It is counted every 4 hours and its delay is not included.",
        ],
      };
    } catch (err) {
      console.info("no paper trading here:", err.message);
      return null;
    }
  }

  // ---------- the page ----------
  function facts(r) {
    const list = [["Market", r.market], ["Period", `${r.start} to ${r.end}`], r.live ? ["Payments followed", fmt(r.fast.payments, 0)] : r.curves ? ["Money at the start", dollars(r.capital)] : ["Orders", fmt(r.orders, 0)]];
    const dl = el("dl", "rs-facts");
    for (const [k, v] of list) {
      const box = el("div");
      box.append(el("dt", "", k), el("dd", "", v));
      dl.append(box);
    }
    return dl;
  }

  const bodyOf = (r) => (r.live ? paper(r) : r.curves ? [el("h3", "", "Equity"), equity(r.curves, r.start, r.capital)] : study(r));

  function draw() {
    const list = el("div", "rs-list");
    for (const r of results) {
      const item = el("button", "rs-item");
      item.type = "button";
      item.setAttribute("aria-pressed", String(r === picked));
      item.append(el("span", "rs-kind", `${r.strategy} · ${kindOf(r)}`), el("strong", "", r.question), el("span", "rs-short", r.answer));
      item.addEventListener("click", () => {
        picked = r;
        draw();
        $("research").querySelector('.rs-item[aria-pressed="true"]').focus({ preventScroll: true });
      });
      list.append(item);
    }
    const head = el("header");
    head.append(el("h2", "", "Can a slower trader keep an edge against faster ones?"),
      el("p", "rs-intro", ANSWER), el("p", "rs-note", "An edge survives only if the whole 95% interval of its gain is above zero."));
    const card = el("section", "card rs-card");
    card.setAttribute("aria-live", "polite");
    const notes = el("ul", "rs-notes");
    notes.append(...picked.notes.map((n) => el("li", "", n)));
    card.append(el("span", "rs-kind", `${picked.strategy} · ${kindOf(picked)}`), el("p", "rs-question", picked.question), el("p", "rs-answer", picked.answer), ...bodyOf(picked), notes, facts(picked));
    $("research").replaceChildren(head, list, card);
  }

  function buildTab() {
    const t = el("button", "tab rs-tab");
    t.type = "button";
    t.setAttribute("role", "tab");
    t.setAttribute("aria-selected", "false");
    const top = el("span", "tab-top"), bottom = el("span", "tab-bottom");
    top.append(el("span", "tab-name", "RESEARCH"), el("span", "tab-kind", "SPEED"));
    bottom.append(el("span", "tab-price", `${results.length} ${results.length === 1 ? "result" : "results"}`));
    t.append(top, bottom);
    t.addEventListener("click", () => showMarket(RESEARCH, true));
    $("market-tabs").append(t);
    return t;
  }

  function open(on) {
    $("research").hidden = !on;
    tab.setAttribute("aria-selected", String(on));
    if (!on) return;
    draw();
    if (results[0].live) refresh();
  }

  // the paper trading moves on: read it again when the tab opens
  async function refresh() {
    const live = await loadPaper();
    if (!live) return;
    if (picked === results[0]) picked = live;
    results[0] = live;
    if (!$("research").hidden) draw();
  }

  async function start() {
    try {
      const res = await fetch(FILE, { cache: "no-store" });
      if (!res.ok) throw new Error(`${FILE}: ${res.status}`);
      results = await res.json();
      const live = await loadPaper();
      if (live) results.unshift(live);
      picked = results[0];
      if (!picked) throw new Error("no results yet");
    } catch (err) {
      console.warn("research tab left out:", err);
      if (wantedMarket === RESEARCH) { wantedMarket = null; const first = Object.keys(panels)[0]; if (first) showMarket(first, false); }
      return;
    }
    tab = buildTab();
    document.addEventListener("market", (e) => open(e.detail === RESEARCH));
    if (wantedMarket === RESEARCH) showMarket(RESEARCH, false);
  }
  start();
})();
