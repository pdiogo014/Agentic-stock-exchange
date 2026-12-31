// The Strategies tab: the money that the slow and the fast strategy made, side by side, and what being late and having
// rivals takes from it. The slow one comes from strategy.js (portfolio), always up to date. The fast one comes from
// research/results.json, written by tools/research_page.py, and goes on with research/paper.json, written on the server.
// Helpers (el, $, fmt, tone, buildSeg, COLORS, showPage) come from app.js.
(() => {
  const FILE = "research/results.json";
  const PAPER = "research/paper.json";
  const SLOW = { label: "Slow, our portfolio", small: "trend, flag and bills", source: "slow", chart: true };
  const LINES = { slow: "#ffffff", real: "#fb8b1e", tokyo: "#fb8b1e" };
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  let studies = {}; // name -> study, as in the file
  let paper = null; // the paper trading of the fast one, or null where no program writes it
  let money = null; // the study with the curves: every day since 2021, and the last days added
  let page = null; // what follows the prices and the period on the page, from equity()
  let chosen = "Since 2025"; // the name of the period
  let who = "slow"; // the strategy of the months and of the trades

  const points = (x) => `${Math.abs(x) < 0.05 ? "" : x < 0 ? "−" : "+"}${fmt(Math.abs(x), 1)}`;
  const minus = (x) => `${x <= -0.05 ? "−" : ""}${fmt(Math.abs(x), 1)}`; // no "−0.0"
  // ---------- the days of each curve ----------
  const nextDay = (day) => new Date(Date.parse(day) + 864e5).toISOString().slice(0, 10);
  const between = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 864e5);

  // Both start on 1 January 2021. The slow one always has every day. The study of the fast one ends on a fixed day, and
  // from there on it goes on with the paper trading, so the last month is always there
  function allDays() {
    const study = studies.equity, slow = portfolio.account();
    const fast = study.curves.map((c) => {
      const last = new Date(Date.parse(study.start) + (c.gains.length - 1) * 864e5).toISOString().slice(0, 10);
      const next = paper && c.source in paper.accounts ? paperDays(c.source) : null;
      const from = next ? between(next.start, last) + 1 : -1;
      if (from < 0 || from >= next.gains.length) return c; // nothing new, or a gap in between
      const gains = next.gains.slice(from), fees = next.fees.slice(from);
      return { ...c, gains: [...c.gains, ...gains], before: [...c.before, ...gains.map((g, i) => g + fees[i])], trades: [...next.trades.filter((t) => t[0].slice(0, 10) > last), ...c.trades] };
    });
    const curves = [{ ...SLOW, ...slow, before: slow.gains.map((g, i) => g + slow.fees[i]) }, ...fast];
    const n = Math.min(...curves.map((c) => c.gains.length)); // the last day that all of them have
    const days = Array.from({ length: n }, (_, i) => new Date(Date.parse(study.start) + i * 864e5).toISOString().slice(0, 10));
    return { ...study, days, curves: curves.map((c) => ({ ...c, gains: c.gains.slice(0, n), before: c.before.slice(0, n) })) };
  }

  // one account of the paper trading, day by day until its last update
  function paperDays(name) {
    const { days } = paper.accounts[name], gains = [], fees = [];
    const trades = paper.trades.filter((t) => t[name].result === "traded").map((t) => [new Date(t.time_ms).toISOString().slice(0, 16).replace("T", " "), t.symbol.replace(/USDT$/, ""), t.side === "buy" ? 1 : -1, 0.1 * t[name].gain, null, t.rate]).reverse();
    const last = paper.updated ? new Date(paper.updated).toISOString().slice(0, 10) : "";
    let account = paper.capital;
    for (let d = paper.start; d <= last; d = nextDay(d)) {
      const now = d in days ? days[d][0] : account;
      gains.push(now / account - 1);
      fees.push(0.0001 * trades.filter((t) => t[0].startsWith(d)).length); // two orders of 0.05%, on a tenth of the account
      account = now;
    }
    return { start: paper.start, gains, fees, trades };
  }

  // ---------- equity curves with their statistics ----------
  const dollars = (x) => `$${fmt(x, 0)}`;

  // curve: { gains: a share of the account by day, before: the same without fees, trades }
  // trades: [closed (UTC) or null, coin, 1 or -1, result as a share of the account, opened or null, funding rate, part], newest first
  // from and to: positions of the first day and of the one after the last
  function statistics(curve, days, from, to) {
    const gains = curve.gains.slice(from, to), n = gains.length;
    const grow = (list) => list.reduce((v, g) => v * (1 + g), 1);
    const yearly = (list) => 100 * (grow(list) ** (365 / n) - 1);
    let now = 1, top = 1, below = 0, longest = 0;
    const line = [], drops = [];
    for (const g of gains) {
      now *= 1 + g;
      top = Math.max(top, now);
      below = now < top ? below + 1 : 0;
      longest = Math.max(longest, below);
      line.push(now);
      drops.push(100 * (now / top - 1));
    }
    const mean = gains.reduce((a, g) => a + g, 0) / n;
    const deviation = n > 1 ? Math.sqrt(gains.reduce((a, g) => a + (g - mean) ** 2, 0) / (n - 1)) : 0;
    const fall = Math.sqrt(gains.reduce((a, g) => a + Math.min(g, 0) ** 2, 0) / n), year = Math.sqrt(365);
    const months = new Map();
    gains.forEach((g, i) => { const m = days[from + i].slice(0, 7); months.set(m, (months.get(m) ?? 1) * (1 + g)); });
    const trades = inside(curve.trades, days[from], days[to - 1]);
    const long = n > 366, gain = (list) => (long ? yearly(list) : 100 * (grow(list) - 1));
    const byMonth = [...months].map(([name, v]) => [name, 100 * (v - 1)]).sort((a, b) => b[1] - a[1]); // best first
    const average = (list) => (list.length ? list.reduce((a, x) => a + x, 0) / list.length : null);
    const part = (list) => list && average(list.slice(from, to));
    let worstYear = null; // the worst 365 days in a row
    for (let i = 365; i <= n; i++) worstYear = Math.min(worstYear ?? Infinity, 100 * (line[i - 1] / (i > 365 ? line[i - 366] : 1) - 1));
    return {
      line, drops, money: now, drop: Math.min(...drops), long, gain: gain(gains), before: gain(curve.before.slice(from, to)),
      sharpe: n >= 30 && deviation > 0 ? (mean / deviation) * year : null,
      sortino: n >= 30 && fall > 0 ? (mean / fall) * year : null, swing: n >= 30 ? 100 * deviation * year : null,
      total: 100 * (now - 1), worstYear, longest, below: (100 * drops.filter((d) => d < 0).length) / n,
      byMonth, good: average(byMonth.filter((m) => m[1] > 0).map((m) => m[1])), bad: average(byMonth.filter((m) => m[1] < 0).map((m) => m[1])),
      bestDay: 100 * Math.max(...gains), worstDay: 100 * Math.min(...gains),
      costs: 100 * (gains.reduce((a, g, i) => a + g - curve.before[from + i], 0) / n) * (long ? 365 : n),
      used: part(curve.used), idle: part(curve.idle), funding: curve.funding ? part(curve.funding) * (long ? 365 : n) : null,
      trades: trades.length, won: trades.filter((t) => t[3] > 0).length,
      months: months.size, up: [...months.values()].filter((v) => v > 1).length,
    };
  }

  // the chart, the main numbers beside it, and the parts that follow the period: all the numbers, months and trades.
  // Every period starts again with the same money. Returns those parts and what moves them
  function equity({ curves, days, capital }) {
    const years = [...new Set(days.map((d) => d.slice(0, 4)))], end = days.length;
    const periods = [["Since 2021", 0, end], ["Since 2025", days.indexOf("2025-01-01"), end], ...years.map((y) => [y, days.findIndex((d) => d.startsWith(y)), days.findLastIndex((d) => d.startsWith(y)) + 1])];
    const start = paper ? days.indexOf(paper.start) : -1; // the first day of the paper trading
    if (start >= 0) periods.push(["Live, since 27 Dec", start, end]);
    const pick = $("period-pick"), top = el("div", "rs-key"), curve = el("div", "rs-equity"), plots = el("div"), main = el("div"), numbers = el("div", "rs-groups");
    const months = monthTable(curves, days, (month) => show(month[0] === period[0] ? wide : month), choose); // the same month again goes back
    const trades = tradesBox(curves, capital, choose);
    curve.append(top, plots);
    let period = null, wide = null; // wide: the last period chosen that is not a month
    let stats = [], chart = null, read = null, pointed = null;

    const count = () => { stats = curves.map((c) => statistics(c, days, period[1], period[2])); };
    const fill = () => {
      main.replaceChildren(statTable(curves, stats, capital, period[3]));
      numbers.replaceChildren(...moreTables(curves, stats));
    };

    // the strategy of the months and of the trades is the same one
    function choose(source) {
      who = source;
      keepFocus(months.box, () => months.draw(period));
      keepFocus(trades.box, trades.choose);
    }

    // next: [name, first day, the one after the last, true if it is a single month]
    function show(next) {
      period = next;
      if (!next[3]) wide = next;
      chosen = next[0];
      const [, from, to] = next;
      count();
      keepFocus(months.box, () => months.draw(next));
      const choices = next[3] ? [...periods, next] : periods; // a month chosen in the table is one more choice
      buildSeg(pick, choices.map((p) => [p[0], p[0]]), next[0], (name) => show(choices.find((p) => p[0] === name)));
      const day = el("span", "rs-day");
      const values = curves.map((c) => {
        const item = el("span", `rs-line${c.guess ? " guess" : ""}`, c.label), value = el("b");
        item.style.setProperty("--c", LINES[c.source]);
        item.append(value);
        return [item, value];
      });
      read = (i) => { // the money at the end of day i, under the pointer, or the last one
        pointed = i;
        const at = i ?? to - from - 1;
        day.textContent = days[from + at];
        values.forEach(([, v], k) => { v.textContent = dollars(capital * stats[k].line[at]); });
      };
      read(null);
      top.replaceChildren(...values.map(([item]) => item), day);
      fill();
      if (chart) chart.remove();
      chart = equityChart(plots, curves, () => stats, days, from, capital, read);
      trades.show(days[from], days[to - 1]);
      portfolio.setPeriod({ from: days[from], to: days[to - 1] });
    }

    // the prices moved: only the last day of the slow one changes
    function live() {
      const last = curves[0].gains.length - 1, now = portfolio.account();
      if (now.gains.length - 1 !== last) return; // a new day, drawn with the next candle
      curves[0].gains[last] = now.gains[last];
      curves[0].before[last] = now.gains[last] + now.fees[last];
      if (!months.box.matches(":hover, :focus-within")) months.draw(period);
      if (period[2] - 1 !== last) return;
      count();
      fill();
      chart.live();
      read(pointed);
    }
    const all = [...periods, ...months.periods];
    return { curve, main, numbers, months: months.box, trades, live, start: () => show(all.find((p) => p[0] === chosen) ?? periods[0]), stop: () => chart && chart.remove() };
  }

  // One row for each year of the strategy chosen, or, when the period is inside one year, one row for each strategy, so
  // that they are compared month by month. Returns { box, periods, draw }. pick(period) is called with the month
  // chosen, and choose(source) with the strategy; draw(period) draws the years of that period
  function monthTable(curves, days, pick, choose) {
    const where = new Map(); // month -> its period
    days.forEach((d, i) => {
      const key = d.slice(0, 7);
      if (!where.has(key)) where.set(key, [`${MONTHS[Number(key.slice(5)) - 1]} ${key.slice(0, 4)}`, i, i, true]);
      where.get(key)[2] = i + 1;
    });
    const last = days.at(-1).slice(0, 7), partial = nextDay(days.at(-1)).slice(0, 7) === last;
    const gain = (c, from, to) => 100 * (c.gains.slice(from, to).reduce((v, g) => v * (1 + g), 1) - 1);
    const box = el("div");

    function row(name, c, year, period) {
      const node = el("tr");
      node.append(el("th", "", name));
      const inYear = [...where].filter(([key]) => key.startsWith(year));
      for (let m = 0; m < 12; m++) {
        const cell = el("td", "num"), found = inYear.find(([key]) => Number(key.slice(5)) === m + 1);
        node.append(cell);
        if (!found) continue;
        const [key, month] = found, v = gain(c, month[1], month[2]), button = el("button", "", points(v) + (partial && key === last ? "*" : ""));
        button.type = "button";
        button.setAttribute("aria-label", `${month[0]}: ${points(v)}%. Show this month in the chart`);
        button.setAttribute("aria-pressed", String(month[0] === period[0]));
        button.style.background = `rgba(${v > 0 ? "28, 140, 66" : "176, 32, 38"}, ${Math.abs(v) < 0.05 ? 0 : Math.min(0.85, 0.15 + 0.07 * Math.abs(v))})`; // the strongest colour from 10% on
        button.addEventListener("click", () => pick(month));
        cell.append(button);
      }
      const total = gain(c, inYear[0][1][1], inYear.at(-1)[1][2]);
      node.append(el("td", `num year ${Math.abs(total) < 0.05 ? "" : tone(total)}`, points(total)));
      return node;
    }

    function draw(period) {
      const first = Number(days[period[1]].slice(0, 4)), end = Number(days[period[2] - 1].slice(0, 4)), one = first === end;
      const table = el("table", "st-months rs-months"), top = el("thead"), head = el("tr"), body = el("tbody"), scroll = el("div", "scroll");
      head.append(el("th", "", one ? String(first) : ""), ...MONTHS.map((m) => el("th", "num", m)), el("th", "num", "Year"));
      const mine = curves.find((c) => c.source === who);
      body.append(...(one ? curves.map((c) => row(c.label, c, String(first), period)) : Array.from({ length: end - first + 1 }, (_, i) => row(String(first + i), mine, String(first + i), period))));
      top.append(head);
      table.append(top, body);
      scroll.append(table);
      const tools = el("div", "tools");
      tools.append(one ? el("span", "rs-day", "All three strategies") : group("Strategy", curves.map((c) => [c.source, c.label]), who, choose));
      tools.append(el("span", "rs-day", `Gain in %. ${partial && days[period[2] - 1].startsWith(last.slice(0, 4)) ? "* So far. " : ""}Click a month to see only that month on every screen, and again to go back.`));
      box.replaceChildren(tools, scroll);
    }
    return { box, periods: [...where.values()], draw };
  }

  // change() draws the buttons of box again; the one with the keyboard focus gets it back
  function keepFocus(box, change) {
    const name = (b) => b.getAttribute("aria-label") ?? b.textContent;
    const had = box.contains(document.activeElement) ? name(document.activeElement) : null;
    change();
    if (had) [...box.querySelectorAll("button")].find((b) => name(b) === had)?.focus({ preventScroll: true });
  }

  // a row of buttons where one is chosen
  function group(label, items, current, pick) {
    const seg = el("div", "seg");
    seg.setAttribute("role", "group");
    seg.setAttribute("aria-label", label);
    buildSeg(seg, items, current, pick);
    return seg;
  }

  // the money and, under it, the drop from the highest point. stats(): the numbers now, one for each curve
  function equityChart(box, curves, stats, days, from, capital, read) {
    const last = () => stats()[0].line.length - 1, before = new Date(Date.parse(days[from]) - 864e5).toISOString().slice(0, 10);
    const top = el("div", "rs-lines"), bottom = el("div", "rs-drops");
    box.className = "rs-plots";
    box.replaceChildren(top, el("div", "st-plot-title", "Drop from the highest point"), bottom);
    const make = (node, time, format) => LightweightCharts.createChart(node, {
      autoSize: true, handleScroll: false, handleScale: false,
      layout: { background: { type: "solid", color: "transparent" }, textColor: COLORS.text, fontFamily: monoFont(), fontSize: 13, attributionLogo: !time },
      grid: { vertLines: { color: COLORS.grid }, horzLines: { color: COLORS.grid } },
      rightPriceScale: { borderColor: COLORS.rule, minimumWidth: 76 }, timeScale: { borderColor: COLORS.rule, visible: time, fixLeftEdge: true, fixRightEdge: true, minBarSpacing: 0.05 },
      localization: { priceFormatter: format },
    });
    const account = make(top, false, dollars), drop = make(bottom, true, (v) => `${minus(v)}%`);
    const lines = (plot, start, value, label) => curves.map((c, k) => {
      const common = { priceLineVisible: false, lastValueVisible: label };
      const series = label && k === 0 // the money of the slow one, with its ground in blue
        ? plot.addAreaSeries({ ...common, lineColor: LINES[c.source], topColor: "rgba(20, 86, 196, 0.75)", bottomColor: "rgba(20, 86, 196, 0.12)", lineWidth: 2 })
        : plot.addLineSeries({ ...common, color: LINES[c.source], lineWidth: label ? 2 : 1, lineStyle: c.guess ? LightweightCharts.LineStyle.Dashed : LightweightCharts.LineStyle.Solid });
      series.setData([{ time: before, value: start }, ...stats()[k].line.map((_, i) => ({ time: days[from + i], value: value(stats()[k], i) }))]);
      return series;
    });
    const worth = (s, i) => capital * s.line[i], below = (s, i) => s.drops[i];
    const up = lines(account, capital, worth, true), down = lines(drop, 0, below, false);
    up[0].createPriceLine({ price: capital, color: "rgba(241, 241, 238, 0.4)", lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dotted, axisLabelVisible: false, title: "" });
    // one cursor for both charts
    const link = (plot, other, series, value) => plot.subscribeCrosshairMove((e) => {
      if (!e.sourceEvent) return; // moved by the other chart, or by new prices
      const i = e.time && e.logical >= 1 ? Math.min(e.logical - 1, last()) : null; // 0 is the day before the start
      read(i);
      if (i === null) other.clearCrosshairPosition(); else other.setCrosshairPosition(value(stats()[0], i), days[from + i], series);
    });
    link(account, drop, down[0], below);
    link(drop, account, up[0], worth);
    box.onpointerleave = () => { read(null); account.clearCrosshairPosition(); drop.clearCrosshairPosition(); };
    for (const plot of [account, drop]) {
      plot.timeScale().fitContent();
      plot.timeScale().subscribeSizeChange((width) => { if (width) plot.timeScale().fitContent(); }); // a new width shows the whole period again
    }
    return {
      live: () => {
        const i = last(), time = days[from + i];
        up[0].update({ time, value: worth(stats()[0], i) });
        down[0].update({ time, value: below(stats()[0], i) });
      },
      remove: () => { account.remove(); drop.remove(); },
    };
  }

  // oneMonth: without the numbers that need more than a month
  function statTable(curves, stats, capital, oneMonth) {
    const a = stats[0].long ? " a year" : "";
    const rows = [
      [`${dollars(capital)} became`, (s) => dollars(capital * s.money)],
      [`Gain${a}`, (s) => `${points(s.gain)}%`, (s) => s.gain],
      [`Before fees${a}`, (s) => `${points(s.before)}%`],
      ["Worst drop", (s) => `${minus(s.drop)}%`, (s) => s.drop],
      ["Sharpe", (s) => (s.sharpe === null ? "after 30 days" : `${s.sharpe <= -0.005 ? "−" : ""}${fmt(Math.abs(s.sharpe), 2)}`)],
      ["Trades closed", (s) => fmt(s.trades, 0)],
      ["Winners", (s) => (s.trades ? `${fmt((100 * s.won) / s.trades, 0)}%` : "none yet")],
      ["Months with a gain", (s) => `${s.up} of ${s.months}`],
    ].filter(([name]) => !oneMonth || !["Sharpe", "Months with a gain"].includes(name));
    return compare(curves, stats, rows);
  }

  // the numbers that are not in the main table. "none" where there are too few days to count
  // one table for each group
  function moreTables(curves, stats) {
    const a = stats[0].long ? " a year" : "", none = "none";
    const pc = (x, d = 1) => (x === null || x === undefined ? none : `${Math.abs(x) < 0.5 / 10 ** d ? "" : x < 0 ? "−" : "+"}${fmt(Math.abs(x), d)}%`);
    const share = (x) => (x === null || x === undefined ? none : `${fmt(x, 0)}%`), ratio = (x) => (x === null ? none : `${x <= -0.005 ? "−" : ""}${fmt(Math.abs(x), 2)}`);
    const month = (m) => `${pc(m[1])}, ${MONTHS[Number(m[0].slice(5)) - 1]} ${m[0].slice(0, 4)}`;
    const several = stats[0].months > 1;
    const groups = [["Gain", [
      ["Whole period", (s) => pc(s.total)],
      several && ["Average good month", (s) => pc(s.good)],
      several && ["Average bad month", (s) => pc(s.bad)],
      several && ["Best month", (s) => month(s.byMonth[0])],
      several && ["Worst month", (s) => month(s.byMonth.at(-1))],
      ["Best day", (s) => pc(s.bestDay)],
      ["Worst day", (s) => pc(s.worstDay)],
    ]], ["Risk", [
      ["Drop on the last day", (s) => pc(s.drops.at(-1))],
      ["Sortino", (s) => ratio(s.sortino)],
      stats[0].long && ["Gain a year / worst drop", (s) => ratio(s.drop < 0 ? s.gain / -s.drop : null)],
      ["Swing in a year", (s) => (s.swing === null ? none : `${fmt(s.swing, 1)}%`)],
      stats.some((s) => s.worstYear !== null) && ["Worst 12 months", (s) => pc(s.worstYear)],
      ["Days below the high", (s) => share(s.below)],
      ["Longest time below", (s) => `${s.longest} ${s.longest === 1 ? "day" : "days"}`],
    ]], ["Money and costs", [
      ["Account in use, on average", (s, c) => (c.used ? share(s.used) : "10% a trade")],
      ["In bills, on average", (s, c) => (c.idle ? share(s.idle) : "not counted")],
      [`Trading costs${a}`, (s) => pc(s.costs)],
      [`Funding${a}`, (s, c) => (c.funding ? pc(s.funding) : "not counted")],
    ]]];
    return groups.map(([title, rows]) => compare(curves, stats, rows.filter(Boolean), title));
  }

  // one column for each curve. rows: [name, (statistics, curve) => text, (statistics) => the number that gives the colour, if any]
  function compare(curves, stats, rows, title = "") {
    const box = el("div", "scroll"), table = el("table", "rs-stats"), top = el("thead"), head = el("tr"), body = el("tbody");
    head.append(el("th", "rs-group", title));
    for (const c of curves) {
      const cell = el("th", "num", c.label);
      if (c.small) cell.append(el("small", "", c.small));
      head.append(cell);
    }
    for (const [name, value, colour] of rows) {
      const row = el("tr");
      row.append(el("td", "", name), ...stats.map((s, k) => el("td", `num ${colour && Math.abs(colour(s)) >= 0.05 ? tone(colour(s)) : ""}`, value(s, curves[k]))));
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
  const ORDERS = { new: ["Newest", () => 0], best: ["Best", (a, b) => b[3] - a[3]], worst: ["Worst", (a, b) => a[3] - b[3]] };
  const ROWS = 25;
  const inside = (trades, first, last) => trades.filter((t) => t[0] && t[0].slice(0, 10) >= first && t[0].slice(0, 10) <= last);

  // { box, show, choose, part, live }. show(first day, last day) draws the trades that closed in between, and the open ones
  // if the period goes to the last day; part(name) leaves only one part of the slow one. pick(source): another strategy
  function tradesBox(curves, capital, pick) {
    const box = el("div"), body = el("div"), tools = el("div", "tools"), left = el("div", "tools-group"), count = el("span", "rs-day");
    const end = money.days.at(-1), mineNow = () => curves.find((c) => c.source === who);
    let curve = mineNow(), state = "all", part = "all", order = "new", page = 0, days = ["", ""];
    tools.append(left, count);
    box.append(tools, body);

    function choices() {
      const again = (change) => (k) => { change(k); page = 0; draw(); };
      left.replaceChildren(group("Strategy", curves.map((c) => [c.source, c.label]), who, pick));
      if (curve.source === "slow") left.append( // the fast one leaves after a minute and has one part
        group("Open or closed", [["all", "All"], ["open", "Open"], ["closed", "Closed"]], state, again((k) => { state = k; })),
        group("Part", [["all", "Both"], ["Trend", "Trend"], ["Flag", "Flag"]], part, again((k) => { part = k; })),
      );
      left.append(group("Order", Object.entries(ORDERS).map(([k, [label]]) => [k, label]), order, again((k) => { order = k; })));
    }

    function draw() {
      const slow = curve.source === "slow", mine = curve.trades.filter((t) => !slow || part === "all" || t[6] === part);
      const closed = slow && state === "open" ? [] : inside(mine, ...days);
      const open = !slow || state === "closed" || days[1] !== end ? [] : mine.filter((t) => !t[0]);
      const list = [...open, ...closed];
      count.textContent = [closed.length && `${fmt(closed.length, 0)} closed`, open.length && `${open.length} open`].filter(Boolean).join(", ");
      if (!list.length) { body.replaceChildren(el("p", "rs-note", "No trades here in this period.")); return; }
      const split = el("div", "rs-split"), table = el("div"), about = el("div");
      const sorted = [...list].sort(ORDERS[order][1]);
      const rows = () => table.replaceChildren(...tradeList(sorted, capital, page, slow, (p) => { page = p; rows(); }));
      rows();
      if (closed.length) about.append(endings(closed, capital), summary(closed, capital));
      split.append(table, about);
      body.replaceChildren(split, el("p", "rs-note", `Results on an account of ${dollars(capital)}, in the period chosen above.`));
    }
    const choose = () => { curve = mineNow(); page = 0; choices(); draw(); };
    return {
      box, choose,
      show: (first, last) => { days = [first, last]; choose(); },
      part: (name) => { part = name; state = "all"; pick("slow"); },
      live: () => { if (curve.source !== "slow" || box.matches(":hover, :focus-within")) return; curve.trades = portfolio.trades(); draw(); },
    };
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
    let run = 0, streak = 0;
    for (const x of money) { run = x <= 0 ? run + 1 : 0; streak = Math.max(streak, run); }
    const rows = [
      ["Average trade", mean(money)], ["Average winner", mean(won)], ["Average loser", mean(lost)],
      won.length && lost.length && ["Winner / loser", fmt((sum(won) / won.length) / -(sum(lost) / lost.length), 1)],
      won.length && lost.length && ["Won / lost in total", fmt(sum(won) / -sum(lost), 2)],
      ["Losses in a row", String(streak)],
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
  function tradeList(list, capital, page, slow, go) {
    const pages = Math.ceil(list.length / ROWS), now = Math.min(Date.now(), Date.parse(money.days.at(-1)) + 864e5);
    const box = el("div", "scroll"), table = el("table"), top = el("thead"), head = el("tr"), body = el("tbody");
    const heads = [["Coin", ""], ["Side", ""], ["Result", "num"], ...(slow ? [["Part", "rs-when"], ["In, UTC", "rs-when"], ["Out, UTC", "rs-when"], ["Days", "num"]] : [["Payment, UTC", "rs-when"], ["Funding", "num"], ["On the order", "num"]])];
    head.append(...heads.map(([text, cls]) => el("th", cls, text)));
    for (const [closed, coin, side, share, opened, rate, part] of list.slice(page * ROWS, (page + 1) * ROWS)) {
      const row = el("tr"), pill = el("td"), out = el("td", "rs-time", closed ?? "");
      if (!closed) out.append(el("span", "tr-status open", "OPEN"));
      pill.append(el("span", `pill ${side > 0 ? "long" : "short"}`, side > 0 ? "LONG" : "SHORT"));
      row.append(el("td", "", coin), pill, el("td", `num ${tone(share)}`, cash(capital * share, 2)), ...(slow
        ? [el("td", "rs-when", part), el("td", "rs-time", opened), out, el("td", "num", fmt(((closed ? utc(closed) : now) - utc(opened)) / 864e5, 1))]
        : [out, el("td", "num", `${points2(100 * rate)}%`), el("td", "num", `${points2(1000 * share)}%`)])); // each order is a tenth of the account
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

  // ---------- what being late and having rivals cost ----------
  // heads: the names of the columns. rows: [label, small text, ...cells], a cell is [text, class]
  function lateTable(title, text, heads, rows) {
    const box = el("div"), table = el("table", "rs-stats rs-late"), top = el("thead"), head = el("tr"), body = el("tbody");
    head.append(...heads.map((h, i) => el("th", i ? "num" : "", h)));
    for (const [label, small, ...cells] of rows) {
      const row = el("tr"), name = el("td", "", label);
      if (small) name.append(el("small", "", small));
      row.append(name, ...cells.map(([value, cls]) => el("td", `num ${cls}`, value)));
      body.append(row);
    }
    top.append(head);
    table.append(top, body);
    const scroll = el("div", "scroll");
    scroll.append(table);
    box.append(el("h4", "", title), el("p", "rs-note", text), scroll);
    return box;
  }

  // the gain of a curve in one year, coloured only if the 95% interval of its mean day leaves out zero
  function yearCell(curve, days, year) {
    const gains = curve.gains.filter((_, i) => days[i].startsWith(year)), n = gains.length;
    const mean = gains.reduce((a, g) => a + g, 0) / n;
    const error = (1.96 * Math.sqrt(gains.reduce((a, g) => a + (g - mean) ** 2, 0) / (n - 1))) / Math.sqrt(n);
    const total = 100 * (gains.reduce((v, g) => v * (1 + g), 1) - 1);
    return [`${points(total)}%`, n >= 30 && Math.abs(mean) > error ? tone(mean) : "rs-luck"];
  }

  function late() {
    const { days } = money, years = [...new Set(days.map((d) => d.slice(0, 4)))];
    const fast = money.curves.filter((c) => c.late).sort((a, b) => a.late - b.late);
    const change = (p) => [`${points(p.change.mean)} points`, p.change.low === null ? "" : p.change.high < 0 ? "down" : p.change.low > 0 ? "up" : "rs-luck"];
    const changes = (r) => r.points.filter((p) => p.change).map((p) => [p.label, "", change(p)]);
    const box = el("div", "rs-two rs-costs");
    box.append(
      lateTable("The fast one", "Gain in each year, with the stop of 5%.", ["Late by", ...years], fast.map((c) => [`${c.late} s`, c.where, ...years.map((y) => yearCell(c, days, y))])),
      lateTable("The slow one", "Only the trend, its main part. Taken from a gain of 20% a year since 2021.", ["Late by", "Change a year"], changes(studies["trend-delay"])),
      lateTable("The fast one with rivals", "Taken from a gain of 13% a year since 2025, 0.26 s late.", ["Money of the rivals", "Change a year"], changes(studies["fast-rivals"])),
      lateTable("The slow one with rivals", "Only the trend. Taken from a gain of 20% a year since 2021.", ["Money of the rivals", "Change a year"], changes(studies["trend-rivals"])),
    );
    return box;
  }

  // ---------- the numbers of the Findings screen ----------
  function facts() {
    const { days, curves } = money, end = days.length;
    const slow = curves.find((c) => c.source === "slow"), fast = curves.find((c) => c.source === "real");
    const since = (curve, day, to = "9") => { // null where there are no days yet
      const from = days.findIndex((d) => d >= day), after = days.findIndex((d) => d > to);
      return from < 0 ? null : statistics(curve, days, from, after < 0 ? end : after);
    };
    const byDelay = curves.filter((c) => c.late).sort((a, b) => a.late - b.late);
    const all = since(slow, "2021-01-01"), december = since(slow, "2026-12-01", "2026-12-31"), counted = since(slow, "2027-01-01");
    const paperFast = paper && since(fast, paper.start);
    const trend = ["No delay", "1 hour", "1 day", "3 days"].map((label) => studies["trend-delay"].points.find((p) => p.label === label));
    const middle = (kind) => `${points(portfolio.after12(kind))}%`;
    return {
      good: middle("good"), none: middle("none"),
      fast2026: byDelay.map((c) => `${points(since(c, "2026-01-01", "2026-12-31").total)}% at ${c.late}\u00a0s${c.where ? ` (${c.where})` : ""}`).join(", "),
      slowGain: `${points(all.gain)}%`, slowDrop: `${fmt(-all.drop, 1)}%`,
      trend: trend.map((p) => `${points(p.gain)}% with ${p.label === "No delay" ? "no delay" : `${p.label} of delay`}`).join(", "),
      fastNew: paperFast ? `Since 27 December 2026: ${paperFast.trades} trades and ${points2(paperFast.total)}% on the account. It proves nothing yet: it takes about 300 trades to tell a gain of 0.2% a trade from luck.` : "The paper trading runs only on our server.",
      slowNew: `December 2026, a rehearsal: ${points(december.total)}%. ${counted ? `Since 1 January 2027, the record that counts: ${points(counted.total)}%.` : "The record that counts starts on 1 January 2027."} It stops if the account drops 25% from its highest point.`,
    };
  }

  // ---------- the page ----------
  async function readPaper() {
    try {
      const res = await fetch(PAPER, { cache: "no-store" });
      if (!res.ok) throw new Error(`${PAPER}: ${res.status}`);
      return await res.json();
    } catch (err) {
      console.info("no paper trading here:", err.message);
      return null;
    }
  }

  // a panel of the page. on: the screen where it shows
  function panel(on, code, name, note, ...content) {
    const box = el("section", "p"), inside = el("div", "body");
    box.dataset.on = on;
    box.id = `p-${code.toLowerCase()}`;
    box.setAttribute("aria-label", name);
    inside.append(...content);
    box.append(panelHead(code, name, note), inside);
    return box;
  }

  // builds the whole page, with the period, the strategy and the part open before
  function draw() {
    money = allDays();
    const account = equity({ ...money, curves: money.curves.filter((c) => c.chart) });
    const notes = el("ul", "rs-notes"), [held, limits] = portfolio.holding();
    notes.append(...money.notes.map((n) => el("li", "", n)));
    if (page) page.stop();
    page = account;
    const places = new Map([...$("strategies").querySelectorAll(".p")].map((p) => [p.id, p.querySelector(".body").scrollTop]));
    $("strategies").replaceChildren(
      panel("EQ", "EQ", "What $10,000 became", "real prices, with fees, no real orders", account.curve),
      panel("EQ", "NUM", "Main numbers", "", account.main),
      panel("EQ", "MON", "Months", "", account.months),
      panel("FIND", "FIND", "Can a slower trader keep an edge?", `what we know on ${findings.WRITTEN}`, findings.answer()),
      panel("FIND", "BOTH", "The two strategies", "", findings.table(facts())),
      panel("TRD", "TRD", "Trades", "", account.trades.box),
      panel("LAT", "LAT", "Delay and rivals", "", el("p", "rs-note", "What being late and having rivals cost. Grey numbers may be only luck: zero is inside their 95% interval. The rivals are an estimate: others with the same signals who always buy and sell just before us."), late()),
      panel("HOLD", "HOLD", "Slow one, holding", "", held),
      panel("HOLD", "LIM", "Stop limits", "", limits),
      panel("SLOW", "SLOW", "Inside the slow one", "click a part to see its own curve and statistics", portfolio.parts()),
      panel("SLOW", "TEST", "The new test", "", portfolio.expected()),
      panel("ALL", "ALL", "All the numbers", "", account.numbers),
      panel("HOW", "HOW", "How it was calculated", "", notes),
    );
    terminal.addEnlarge($("strategies"));
    terminal.apply();
    account.start();
    for (const [id, top] of places) $(id).querySelector(".body").scrollTop = top;
    portfolio.showTrades = (part) => { account.trades.part(part); terminal.show("TRD"); };
  }

  let drawnAt = 0; // the trades have buttons, so they follow the prices once a minute
  async function follow(what) {
    if (!page || $("strategies").hidden) return;
    if (what === "candle") { // every 4 hours: a page left open gets the new days of the fast one too
      paper = (await readPaper()) ?? paper;
      if (!$("strategies").hidden) draw();
      return;
    }
    page.live();
    if (Date.now() - drawnAt < 60000) return;
    drawnAt = Date.now();
    page.trades.live();
  }

  // the paper trading moves on: read it again when the tab opens
  async function open(on) {
    $("strategies").hidden = !on;
    if (!on) return;
    draw();
    const next = await readPaper();
    if (!next || next.updated === paper?.updated) return;
    paper = next;
    if (!$("strategies").hidden) draw();
  }

  async function start() {
    const res = await fetch(FILE, { cache: "no-store" });
    if (!res.ok) throw new Error(`${FILE}: ${res.status}`);
    studies = Object.fromEntries((await res.json()).map((s) => [s.name, s]));
    [paper] = await Promise.all([readPaper(), portfolio.load()]);
    portfolio.onChange(follow);
    $("tab-strategies").hidden = false;
    document.addEventListener("page", (e) => open(e.detail === STRATEGIES));
    if (saved("page") === STRATEGIES) showPage(STRATEGIES, false);
  }
  start().catch((err) => console.warn("strategies tab left out:", err));
})();
