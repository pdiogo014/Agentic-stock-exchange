// The Research tab: what the studies say about the question of the project. It draws research/results.json, written by
// tools/research_page.py. Every number and verdict comes from that file; only ANSWER is written here.
// Helpers (el, $, fmt, tone, COLORS, showMarket) come from app.js.
(() => {
  const FILE = "research/results.json";
  const PAPER = { fast: "research/paper.json", slow: "strategy/live.json" }; // both written on the server, all the time
  const LINES = { slow: "#5b8cff", fast: "#ffa133" };
  const SIGNS = { "edge survives": ["up", "+"], "edge does not survive": ["down", "−"], "edge not shown": ["", "?"] };
  const ANSWER = "Not in seconds, yes in days. The fast strategy we tested stopped paying for whoever arrives late. The slow one keeps almost all of its gain with an hour of delay.";
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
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
    return out;
  }

  // the curves of the paper trading, with the trades that closed since the start
  function paperCurves(r, s) {
    const gainsOf = (line) => line.map((v, i) => v / (i ? line[i - 1] : 1) - 1);
    const fast = (name) => ({
      gains: gainsOf(s.fast.find((x) => x.name === name).line),
      trades: r.fast.trades.filter((t) => t[name].result === "traded").map((t) => [new Date(t.time_ms).toISOString().slice(0, 16).replace("T", " "), t.symbol.replace(/USDT$/, ""), t.side === "buy" ? 1 : -1, 0.1 * t[name].gain, null, t.rate]).reverse(),
    });
    return [
      { label: "Slow, the trend", gains: gainsOf(s.slow.line), trades: r.slow.trades.filter((t) => t[5] === 0 && t[3]).map((t) => [t[3], t[0], t[1], t[4] / 100, t[2]]) },
      { label: "Fast, from our server", ...fast("real") },
      { label: "Fast, as if from Tokyo", guess: true, ...fast("tokyo") },
    ];
  }

  // ---------- equity curves with their statistics ----------
  const dollars = (x) => `$${fmt(x, 0)}`;

  // curve: { gains: a share of the account by day, before: the same without fees, trades }
  // trades: [closed (UTC), coin, 1 or -1, result as a share of the account, opened or null, funding rate], newest first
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
    const trades = inside(curve.trades, days[from], days[to - 1]);
    const enough = n >= 30; // a yearly number from a few days means nothing
    return {
      line, money: now, drop: 100 * drop, year: enough ? yearly(gains) : null, before: enough && curve.before ? yearly(curve.before.slice(from, to)) : null,
      sharpe: enough && deviation > 0 ? (mean / deviation) * Math.sqrt(365) : null,
      trades: trades.length, won: trades.filter((t) => t[3] > 0).length,
      months: months.size, up: [...months.values()].filter((v) => v > 1).length,
    };
  }

  // the chart, the table of its numbers and the months. Every period starts again with the same money
  function equity(curves, start, capital) {
    const days = curves[0].gains.map((_, i) => new Date(Date.parse(start) + i * 864e5).toISOString().slice(0, 10));
    const years = [...new Set(days.map((d) => d.slice(0, 4)))];
    const periods = years.length > 1 ? [["All", 0, days.length], ...years.map((y) => [y, days.findIndex((d) => d.startsWith(y)), days.findLastIndex((d) => d.startsWith(y)) + 1])] : [["All", 0, days.length]];
    const top = el("div"), months = monthTable(curves, days, (month) => {
      show(month === shown ? periods[0] : month);
      if (root.getBoundingClientRect().top < 0) root.scrollIntoView({ block: "start" }); // the chart is above the table
    });
    const trades = tradesBox(curves, capital);
    const root = el("div", "rs-equity");
    let shown = null;

    // a period: [name, first day, the one after the last, the name again if it is a single month]
    function show(chosen) {
      shown = chosen;
      months.mark(chosen);
      const [, from, to] = chosen, stats = curves.map((c) => statistics(c, days, from, to));
      const pick = el("div", "rs-periods");
      const choices = chosen[3] ? [...periods, chosen] : periods; // a month chosen in the table is one more button
      for (const p of choices) {
        const button = el("button", "", p[0]);
        button.type = "button";
        button.setAttribute("aria-pressed", String(p === chosen));
        button.addEventListener("click", () => { show(p); top.querySelector('[aria-pressed="true"]').focus({ preventScroll: true }); });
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
      top.replaceChildren(...(choices.length > 1 ? [pick] : []), key, box, statTable(curves, stats, capital, chosen[3]));
      trades.show(days[from], days[to - 1]);
      requestAnimationFrame(() => box.isConnected && equityChart(box, curves, stats, days, from, capital, read));
    }
    show(periods[0]);
    root.append(top, el("h3", "", "Every month, gain in %"), months.box, el("p", "rs-note", `${months.partial ? "* So far. " : ""}Choose a month to see only that month in the chart and in the trades.`), trades.box);
    return root;
  }

  // one block for each year, with a row for each curve, so that a month is compared from top to bottom.
  // Returns { box, partial, mark }. pick(period) is called with the month chosen, mark(period) shows which one it is
  function monthTable(curves, days, pick) {
    const where = new Map(); // month -> its period
    days.forEach((d, i) => {
      const key = d.slice(0, 7);
      if (!where.has(key)) where.set(key, [`${MONTHS[Number(key.slice(5)) - 1]} ${key.slice(0, 4)}`, i, i, true]);
      where.get(key)[2] = i + 1;
    });
    const last = days.at(-1).slice(0, 7), partial = nextDay(days.at(-1)).slice(0, 7) === last;
    const gain = (c, from, to) => 100 * (c.gains.slice(from, to).reduce((v, g) => v * (1 + g), 1) - 1);
    const all = curves.flatMap((c) => [...where.values()].map(([, from, to]) => Math.abs(gain(c, from, to))));
    const deepest = Math.max(4, Math.min(10, Math.max(...all))); // the strongest colour, as in the Strategy tab
    const box = el("div", "scroll"), table = el("table", "st-months rs-months"), buttons = new Map();
    for (const year of new Set(days.map((d) => d.slice(0, 4)))) {
      const body = el("tbody"), head = el("tr", "rs-year");
      const keys = MONTHS.map((_, m) => `${year}-${String(m + 1).padStart(2, "0")}`);
      head.append(el("th", "", year), ...keys.map((key, m) => {
        const cell = el("th", "num");
        if (!where.has(key)) { cell.textContent = MONTHS[m]; return cell; }
        const button = el("button", "", MONTHS[m]);
        button.type = "button";
        button.setAttribute("aria-label", `Show ${where.get(key)[0]} in the chart`);
        button.addEventListener("click", () => pick(where.get(key)));
        buttons.set(where.get(key), button);
        cell.append(button);
        return cell;
      }), el("th", "num", "Year"));
      body.append(head);
      for (const c of curves) {
        const row = el("tr");
        row.append(el("th", "", c.label));
        for (const key of keys) {
          const cell = el("td", "num");
          if (where.has(key)) {
            const v = gain(c, ...where.get(key).slice(1, 3));
            cell.textContent = points(v) + (partial && key === last ? "*" : "");
            cell.style.background = `rgba(${v > 0 ? "56, 214, 138" : "255, 92, 77"}, ${Math.abs(v) < 0.05 ? 0 : Math.min(0.55, 0.06 + (0.45 * Math.abs(v)) / deepest)})`;
          }
          row.append(cell);
        }
        const inYear = [...where].filter(([key]) => key.startsWith(year)).map(([, p]) => p);
        const total = gain(c, inYear[0][1], inYear.at(-1)[2]);
        row.append(el("td", `num year ${Math.abs(total) < 0.05 ? "" : tone(total)}`, points(total)));
        body.append(row);
      }
      table.append(body);
    }
    box.append(table);
    return { box, partial, mark: (period) => buttons.forEach((button, p) => button.setAttribute("aria-pressed", String(p === period))) };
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

  // oneMonth: without the numbers that need more than a month
  function statTable(curves, stats, capital, oneMonth) {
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
    ].filter(([name]) => name !== "Before fees, a year" || curves.every((c) => c.before))
      .filter(([name]) => !oneMonth || !["Gain a year", "Before fees, a year", "Sharpe", "Months with a gain"].includes(name));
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

  // ---------- the trades of one curve in the period chosen ----------
  const cash = (x, d = 0) => `${x > 0 ? "+" : x < 0 ? "−" : ""}$${fmt(Math.abs(x), d)}`;
  const EDGES = [-40, -20, -10, 0, 10, 20, 50, 100]; // dollars, on an account of $10,000
  const ORDERS = { new: ["Newest", (a, b) => (a[0] < b[0] ? 1 : a[0] > b[0] ? -1 : 0)], best: ["Best", (a, b) => b[3] - a[3]], worst: ["Worst", (a, b) => a[3] - b[3]] };
  const ROWS = 15;
  const inside = (trades, first, last) => trades.filter((t) => t[0].slice(0, 10) >= first && t[0].slice(0, 10) <= last);

  // { box, show }. show(first day, last day) draws the trades that closed in between
  function tradesBox(curves, capital) {
    const box = el("div"), body = el("div"), tools = el("div", "mk-tools"), who = el("div", "seg rs-who");
    who.setAttribute("role", "group");
    who.setAttribute("aria-label", "Strategy");
    let curve = curves[0], order = "new", page = 0, days = ["", ""];
    buildSeg(who, curves.map((c, k) => [String(k), c.label]), "0", (k) => { curve = curves[Number(k)]; page = 0; draw(); });
    tools.append(who);
    box.append(el("h3", "", "Trades"), tools, body);

    function draw() {
      const list = inside(curve.trades, ...days);
      if (!list.length) { body.replaceChildren(el("p", "rs-note", "No trades closed in this period.")); return; }
      const two = el("div", "rs-two");
      two.append(endings(list, capital), summary(list, capital));
      const sort = el("div", "seg"), bar = el("div", "mk-tools rs-sort"), table = el("div");
      sort.setAttribute("role", "group");
      sort.setAttribute("aria-label", "Order");
      const rows = () => table.replaceChildren(...tradeList([...list].sort(ORDERS[order][1]), capital, page, (p) => { page = p; rows(); }));
      buildSeg(sort, Object.entries(ORDERS).map(([k, [label]]) => [k, label]), order, (k) => { order = k; page = 0; rows(); });
      bar.append(sort, el("span", "rs-day", `${fmt(list.length, 0)} ${list.length === 1 ? "trade" : "trades"}, result on an account of ${dollars(capital)}`));
      rows();
      body.replaceChildren(two, bar, table);
    }
    return { box, show: (first, last) => { days = [first, last]; page = 0; draw(); } };
  }

  // how many trades ended with each result
  function endings(list, capital) {
    const money = list.map((t) => capital * t[3]), box = el("div"), bins = el("div", "st-bins");
    const count = Array.from({ length: EDGES.length + 1 }, (_, i) => money.filter((x) => (i === 0 || x > EDGES[i - 1]) && (i === EDGES.length || x <= EDGES[i])).length);
    const name = (i) => (i === 0 ? `below ${cash(EDGES[0])}` : i === EDGES.length ? `above ${cash(EDGES.at(-1))}` : `${cash(EDGES[i - 1])} to ${cash(EDGES[i])}`);
    count.forEach((n, i) => {
      const row = el("div", "st-bin rs-bin"), bar = el("div", `st-bin-bar ${i <= EDGES.indexOf(0) ? "lost" : "won"}`), fill = el("i");
      fill.style.width = `${(100 * n) / Math.max(...count)}%`;
      if (!n) fill.style.minWidth = "0";
      bar.append(fill);
      row.append(el("span", "st-num", name(i)), bar, el("span", "st-num", fmt(n, 0)));
      bins.append(row);
    });
    box.append(el("h4", "", "How they ended"), bins);
    return box;
  }

  function summary(list, capital) {
    const money = list.map((t) => capital * t[3]), won = money.filter((x) => x > 0), lost = money.filter((x) => x <= 0);
    const sum = (a) => a.reduce((x, y) => x + y, 0), mean = (a) => (a.length ? cash(sum(a) / a.length, 2) : "none");
    const coins = new Map();
    list.forEach((t, i) => coins.set(t[1], (coins.get(t[1]) ?? 0) + money[i]));
    const order = [...coins].sort((a, b) => b[1] - a[1]), gave = order.filter(([, x]) => x > 0).slice(0, 3), cost = order.filter(([, x]) => x < 0).slice(-3).reverse();
    const names = (part) => part.map(([coin, x]) => `${coin} ${cash(x)}`).join(", ");
    const top = [...money].sort((a, b) => b - a), sold = list.filter((t) => t[2] < 0).length;
    const held = list.filter((t) => t[4]).map((t) => (utc(t[0]) - utc(t[4])) / 864e5);
    const rows = [
      ["Average trade", mean(money)], ["Average winner", mean(won)], ["Average loser", mean(lost)],
      ["Best and worst", `${cash(top[0])} and ${cash(top.at(-1))}`],
      list.length > 10 && ["All without the best 5", `${cash(sum(top.slice(5)))} of ${cash(sum(money))}`],
      ["Bought and sold short", `${fmt(list.length - sold, 0)} and ${fmt(sold, 0)}`],
      held.length && ["Average time held", `${fmt(sum(held) / held.length, 1)} days`],
      gave.length && ["Coins that gave most", names(gave)], cost.length && ["Coins that cost most", names(cost)],
    ].filter(Boolean);
    const box = el("div"), table = el("table", "rs-stats rs-sum"), body = el("tbody");
    for (const [name, value] of rows) {
      const row = el("tr");
      row.append(el("td", "", name), el("td", "num", value));
      body.append(row);
    }
    table.append(body);
    box.append(el("h4", "", "In numbers"), table);
    return box;
  }

  const utc = (text) => Date.parse(`${text.replace(" ", "T")}Z`);

  // one page of the list and the buttons to move
  function tradeList(list, capital, page, go) {
    const pages = Math.ceil(list.length / ROWS), slow = list.some((t) => t[4]);
    const box = el("div", "scroll"), table = el("table"), top = el("thead"), head = el("tr"), body = el("tbody");
    const heads = [["Coin", ""], ["Side", ""], ["Result", "num"], ...(slow ? [["In, UTC", "rs-when"], ["Out, UTC", "rs-when"], ["Days", "num"]] : [["Payment, UTC", "rs-when"], ["Funding", "num"], ["On the order", "num"]])];
    head.append(...heads.map(([text, cls]) => el("th", cls, text)));
    for (const [closed, coin, side, share, opened, rate] of list.slice(page * ROWS, (page + 1) * ROWS)) {
      const row = el("tr"), pill = el("td");
      pill.append(el("span", `pill ${side > 0 ? "long" : "short"}`, side > 0 ? "LONG" : "SHORT"));
      row.append(el("td", "", coin), pill, el("td", `num ${tone(share)}`, cash(capital * share, 2)), ...(slow
        ? [el("td", "rs-time", opened), el("td", "rs-time", closed), el("td", "num", fmt((utc(closed) - utc(opened)) / 864e5, 1))]
        : [el("td", "rs-time", closed), el("td", "num", `${points2(100 * rate)}%`), el("td", "num", `${points2(1000 * share)}%`)])); // each order is a tenth of the account
      body.append(row);
    }
    top.append(head);
    table.append(top, body);
    box.append(table);
    const pager = el("div", "trades-pager");
    const button = (label, to) => {
      const node = el("button", "pager-btn", label);
      node.type = "button";
      node.disabled = to < 0 || to >= pages;
      node.addEventListener("click", () => go(to));
      return node;
    };
    pager.append(button("Previous", page - 1), el("span", "", `page ${page + 1} of ${pages}`), button("Next", page + 1));
    return pages > 1 ? [box, pager] : [box];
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
