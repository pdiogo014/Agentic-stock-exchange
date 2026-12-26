// The Strategies tab: the money that the slow and the fast strategy made, side by side, and what being late and having
// rivals takes from it. The slow one comes from strategy.js (portfolio), always up to date. The fast one comes from
// research/results.json, written by tools/research_page.py, and goes on with research/paper.json, written on the server.
// Helpers (el, $, fmt, tone, buildSeg, COLORS, showPage) come from app.js.
(() => {
  const FILE = "research/results.json";
  const PAPER = "research/paper.json";
  const LINES = { slow: "#5b8cff", real: "#ffa133", tokyo: "#ffa133" };
  const ANSWER = "With the slow strategy, yes: an hour late takes nothing that we can measure. With the fast one, not any more: 0.26 seconds late it earned in 2025 and almost nothing in 2026, and very little money ahead of us is enough to take the gain away.";
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  let studies = {}; // name -> study, as in the file
  let paper = null; // the paper trading of the fast one, or null where no program writes it
  let money = null; // the study with the curves: every day since 2021, and the last days added
  let page = null; // what follows the prices and the period on the page, from equity()
  let chosen = "Since 2025"; // the name of the period
  let numbersOpen = false; // "All the numbers" stays as the person left it when the page is drawn again

  const points = (x) => `${Math.abs(x) < 0.05 ? "" : x < 0 ? "−" : "+"}${fmt(Math.abs(x), 1)}`;
  const minus = (x) => `${x <= -0.05 ? "−" : ""}${fmt(Math.abs(x), 1)}`; // no "−0.0"
  // ---------- the days of each curve ----------
  const nextDay = (day) => new Date(Date.parse(day) + 864e5).toISOString().slice(0, 10);
  const between = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 864e5);

  // The slow one has every day since 2021. The study of the fast one starts in 2025 and ends on a fixed day, and from
  // there on it goes on with the paper trading, so the last month is always there. All curves count the days from the
  // start of the slow one. first: the first day that a curve has; the days before it are zeros that nothing shows
  function allDays() {
    const study = studies.equity, slow = portfolio.account(), first = between(slow.start, study.start);
    const curves = study.curves.map((c) => {
      if (c.source === "slow") return { ...c, ...slow, before: slow.gains.map((g, i) => g + slow.fees[i]), first: 0 };
      const last = new Date(Date.parse(study.start) + (c.gains.length - 1) * 864e5).toISOString().slice(0, 10);
      const next = paper && c.source in paper.accounts ? paperDays(c.source) : null;
      const from = next ? between(next.start, last) + 1 : -1;
      const add = from >= 0 && from < next.gains.length ? { gains: next.gains.slice(from), fees: next.fees.slice(from), trades: next.trades.filter((t) => t[0].slice(0, 10) > last) } : { gains: [], fees: [], trades: [] };
      const zeros = Array(first).fill(0);
      return { ...c, first, gains: [...zeros, ...c.gains, ...add.gains], before: [...zeros, ...c.before, ...add.gains.map((g, i) => g + add.fees[i])], trades: [...add.trades, ...c.trades] };
    });
    const n = Math.min(...curves.map((c) => c.gains.length)); // the last day that all of them have
    const days = Array.from({ length: n }, (_, i) => new Date(Date.parse(slow.start) + i * 864e5).toISOString().slice(0, 10));
    return { ...study, days, first, curves: curves.map((c) => ({ ...c, gains: c.gains.slice(0, n), before: c.before.slice(0, n) })) };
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

  // the chart, the table of its numbers, the months and the trades. Every period starts again with the same money.
  // Returns the parts of the page and what moves them
  function equity({ curves, days, first, capital }) {
    const years = [...new Set(days.slice(first).map((d) => d.slice(0, 4)))], end = days.length;
    const periods = [["Since 2021, slow only", 0, end], ["Since 2025", first, end], ...years.map((y) => [y, days.findIndex((d) => d.startsWith(y)), days.findLastIndex((d) => d.startsWith(y)) + 1])];
    const start = paper ? days.indexOf(paper.start) : -1; // the first day of the paper trading
    if (start >= 0) periods.push(["Live, since 27 Dec", start, end]);
    const root = el("div", "rs-equity"), top = el("div"), body = el("div", "rs-account"), plots = el("div"), numbers = el("div"), rest = el("div");
    const more = el("details", "rs-more"), months = monthTable(curves, days, (month) => {
      show(month === period ? wide : month); // the same month again goes back
      if (root.getBoundingClientRect().top < 0) root.scrollIntoView({ block: "start" }); // the chart is above the table
    });
    const trades = tradesBox(curves, capital);
    body.append(plots, portfolio.side());
    more.append(el("summary", "", "All the numbers"), rest);
    more.open = numbersOpen;
    more.addEventListener("toggle", () => { numbersOpen = more.open; });
    root.append(top, body, numbers, more, el("h3", "", "Every month, gain in %"), months.box, el("p", "rs-note", `${months.partial ? "* So far. " : ""}Choose a month to see only that month in the chart and in the trades.`));
    let period = null, wide = null; // wide: the last period chosen that is not a month
    let shown = [], stats = [], chart = null, read = null, pointed = null;

    const count = () => { stats = shown.map((c) => statistics(c, days, period[1], period[2])); };
    const fill = () => {
      numbers.replaceChildren(statTable(shown, stats, capital, period[3]));
      rest.replaceChildren(moreTable(shown, stats));
    };

    // next: [name, first day, the one after the last, true if it is a single month]
    function show(next) {
      period = next;
      if (!next[3]) wide = next;
      chosen = next[0];
      const [, from, to] = next;
      shown = curves.filter((c) => (next === periods[0] ? !c.first : c.first <= from)); // only the curves that have the whole period
      count();
      months.mark(next, shown);
      const pick = el("div", "rs-periods");
      for (const p of next[3] ? [...periods, next] : periods) { // a month chosen in the table is one more button
        const button = el("button", "", p[0]);
        button.type = "button";
        button.setAttribute("aria-pressed", String(p === next));
        button.addEventListener("click", () => { show(p); top.querySelector('[aria-pressed="true"]').focus({ preventScroll: true }); });
        pick.append(button);
      }
      const key = el("div", "rs-key"), day = el("span", "rs-day");
      const values = shown.map((c) => {
        const item = el("span", `rs-line${c.guess ? " guess" : ""}`, c.label), value = el("b");
        item.style.setProperty("--c", LINES[c.source]);
        item.append(value);
        key.append(item);
        return value;
      });
      key.append(day);
      read = (i) => { // the money at the end of day i, under the pointer, or the last one
        pointed = i;
        const at = i ?? to - from - 1;
        day.textContent = days[from + at];
        values.forEach((v, k) => { v.textContent = dollars(capital * stats[k].line[at]); });
      };
      read(null);
      top.replaceChildren(pick, key);
      fill();
      if (chart) chart.remove();
      chart = equityChart(plots, shown, () => stats, days, from, capital, read);
      trades.show(days[from], days[to - 1], shown);
      portfolio.setPeriod({ from: days[from], to: days[to - 1] });
    }

    // the prices moved: only the last day of the slow one changes
    function live() {
      const last = curves[0].gains.length - 1, now = portfolio.account();
      if (now.gains.length - 1 !== last) return; // a new day, drawn with the next candle
      curves[0].gains[last] = now.gains[last];
      curves[0].before[last] = now.gains[last] + now.fees[last];
      months.live();
      if (period[2] - 1 !== last) return;
      count();
      fill();
      chart.live();
      read(pointed);
    }
    const all = [...periods, ...months.periods];
    return { root, trades, live, start: () => show(all.find((p) => p[0] === chosen) ?? periods[1]), stop: () => chart && chart.remove() };
  }

  // one block for each year, with a row for each curve, so that a month is compared from top to bottom.
  // Returns { box, partial, periods, mark, live }. pick(period) is called with the month chosen; mark(period, curves) shows
  // which one it is and leaves only the years of that period and the rows of those curves; live() counts the last month again
  function monthTable(curves, days, pick) {
    const where = new Map(); // month -> its period
    days.forEach((d, i) => {
      const key = d.slice(0, 7);
      if (!where.has(key)) where.set(key, [`${MONTHS[Number(key.slice(5)) - 1]} ${key.slice(0, 4)}`, i, i, true]);
      where.get(key)[2] = i + 1;
    });
    const last = days.at(-1).slice(0, 7), partial = nextDay(days.at(-1)).slice(0, 7) === last;
    const gain = (c, from, to) => 100 * (c.gains.slice(from, to).reduce((v, g) => v * (1 + g), 1) - 1);
    const all = curves.flatMap((c) => [...where.values()].filter(([, from]) => from >= c.first).map(([, from, to]) => Math.abs(gain(c, from, to))));
    const deepest = Math.max(4, Math.min(10, Math.max(...all))); // the strongest colour
    const box = el("div", "scroll"), table = el("table", "st-months rs-months"), buttons = new Map(), blocks = new Map(), rows = [], moving = [];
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
        if (days[c.first].slice(0, 4) > year) continue; // it starts later
        const row = el("tr");
        rows.push([row, c]);
        row.append(el("th", "", c.label));
        for (const key of keys) {
          const cell = el("td", "num");
          const draw = () => {
            const v = gain(c, ...where.get(key).slice(1, 3));
            cell.textContent = points(v) + (partial && key === last ? "*" : "");
            cell.style.background = `rgba(${v > 0 ? "56, 214, 138" : "255, 92, 77"}, ${Math.abs(v) < 0.05 ? 0 : Math.min(0.55, 0.06 + (0.45 * Math.abs(v)) / deepest)})`;
          };
          if (where.has(key)) draw();
          if (key === last) moving.push(draw);
          row.append(cell);
        }
        const inYear = [...where].filter(([key]) => key.startsWith(year)).map(([, p]) => p);
        const sum = el("td");
        const drawSum = () => {
          const total = gain(c, inYear[0][1], inYear.at(-1)[2]);
          sum.className = `num year ${Math.abs(total) < 0.05 ? "" : tone(total)}`;
          sum.textContent = points(total);
        };
        drawSum();
        if (last.startsWith(year)) moving.push(drawSum);
        row.append(sum);
        body.append(row);
      }
      table.append(body);
      blocks.set(year, body);
    }
    box.append(table);
    const mark = (period, shown) => {
      buttons.forEach((button, p) => button.setAttribute("aria-pressed", String(p === period)));
      const first = days[period[1]].slice(0, 4), end = days[period[2] - 1].slice(0, 4);
      blocks.forEach((body, year) => { body.hidden = year < first || year > end; });
      rows.forEach(([row, c]) => { row.hidden = !shown.includes(c); });
    };
    return { box, partial, periods: [...where.values()], mark, live: () => moving.forEach((draw) => draw()) };
  }

  // the money and, under it, the drop from the highest point. stats(): the numbers now, one for each curve
  function equityChart(box, curves, stats, days, from, capital, read) {
    const last = () => stats()[0].line.length - 1, before = new Date(Date.parse(days[from]) - 864e5).toISOString().slice(0, 10);
    const top = el("div", "rs-lines"), bottom = el("div", "rs-drops");
    box.className = "rs-plots";
    box.replaceChildren(top, el("div", "st-plot-title", "Drop from the highest point"), bottom);
    const make = (node, time, format) => LightweightCharts.createChart(node, {
      autoSize: true, handleScroll: false, handleScale: false,
      layout: { background: { type: "solid", color: "transparent" }, textColor: COLORS.text, fontSize: 11, attributionLogo: !time },
      grid: { vertLines: { color: COLORS.grid }, horzLines: { color: COLORS.grid } },
      rightPriceScale: { borderColor: COLORS.rule, minimumWidth: 76 }, timeScale: { borderColor: COLORS.rule, visible: time, fixLeftEdge: true, fixRightEdge: true, minBarSpacing: 0.05 },
      localization: { priceFormatter: format },
    });
    const account = make(top, false, dollars), drop = make(bottom, true, (v) => `${minus(v)}%`);
    const lines = (plot, start, value, label) => curves.map((c, k) => {
      const series = plot.addLineSeries({ color: LINES[c.source], lineWidth: label ? 2 : 1, lineStyle: c.guess ? LightweightCharts.LineStyle.Dashed : LightweightCharts.LineStyle.Solid, priceLineVisible: false, lastValueVisible: label });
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
      [`Gain${a}`, (s) => `${points(s.gain)}%`],
      [`Before fees${a}`, (s) => `${points(s.before)}%`],
      ["Worst drop", (s) => `${minus(s.drop)}%`],
      ["Sharpe", (s) => (s.sharpe === null ? "after 30 days" : `${s.sharpe <= -0.005 ? "−" : ""}${fmt(Math.abs(s.sharpe), 2)}`)],
      ["Trades closed", (s) => fmt(s.trades, 0)],
      ["Winners", (s) => (s.trades ? `${fmt((100 * s.won) / s.trades, 0)}%` : "none yet")],
      ["Months with a gain", (s) => `${s.up} of ${s.months}`],
    ].filter(([name]) => !oneMonth || !["Sharpe", "Months with a gain"].includes(name));
    return compare(curves, stats, rows);
  }

  // the numbers that are not in the main table. "none" where there are too few days to count
  function moreTable(curves, stats) {
    const a = stats[0].long ? " a year" : "", none = "none";
    const pc = (x, d = 1) => (x === null || x === undefined ? none : `${Math.abs(x) < 0.5 / 10 ** d ? "" : x < 0 ? "−" : "+"}${fmt(Math.abs(x), d)}%`);
    const share = (x) => (x === null || x === undefined ? none : `${fmt(x, 0)}%`), ratio = (x) => (x === null ? none : `${x <= -0.005 ? "−" : ""}${fmt(Math.abs(x), 2)}`);
    const month = (m) => `${pc(m[1])}, ${MONTHS[Number(m[0].slice(5)) - 1]} ${m[0].slice(0, 4)}`;
    const several = stats[0].months > 1;
    return compare(curves, stats, [
      ["Gain"],
      ["Whole period", (s) => pc(s.total)],
      several && ["Average good month", (s) => pc(s.good)],
      several && ["Average bad month", (s) => pc(s.bad)],
      several && ["Best month", (s) => month(s.byMonth[0])],
      several && ["Worst month", (s) => month(s.byMonth.at(-1))],
      ["Best day", (s) => pc(s.bestDay)],
      ["Worst day", (s) => pc(s.worstDay)],
      ["Risk"],
      ["Drop on the last day", (s) => pc(s.drops.at(-1))],
      ["Sortino", (s) => ratio(s.sortino)],
      stats[0].long && ["Gain a year / worst drop", (s) => ratio(s.drop < 0 ? s.gain / -s.drop : null)],
      ["Swing in a year", (s) => (s.swing === null ? none : `${fmt(s.swing, 1)}%`)],
      stats.some((s) => s.worstYear !== null) && ["Worst 12 months", (s) => pc(s.worstYear)],
      ["Days below the high", (s) => share(s.below)],
      ["Longest time below", (s) => `${s.longest} ${s.longest === 1 ? "day" : "days"}`],
      ["Money and costs"],
      ["Account in use, on average", (s, c) => (c.used ? share(s.used) : "10% a trade")],
      ["In bills, on average", (s, c) => (c.idle ? share(s.idle) : "not counted")],
      [`Trading costs${a}`, (s) => pc(s.costs)],
      [`Funding${a}`, (s, c) => (c.funding ? pc(s.funding) : "not counted")],
    ].filter(Boolean));
  }

  // one column for each curve. rows: [name, (statistics, curve) => text], or [name] alone for the title of a group
  function compare(curves, stats, rows) {
    const box = el("div", "scroll"), table = el("table", "rs-stats"), top = el("thead"), head = el("tr"), body = el("tbody");
    head.append(el("th"));
    for (const c of curves) {
      const cell = el("th", "num", c.label);
      if (c.small) cell.append(el("small", "", c.small));
      head.append(cell);
    }
    for (const [name, value] of rows) {
      const row = el("tr");
      if (value) row.append(el("td", "", name), ...stats.map((s, k) => el("td", "num", value(s, curves[k]))));
      else { const group = el("th", "rs-group", name); group.colSpan = curves.length + 1; row.append(group); }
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
  const ROWS = 15;
  const inside = (trades, first, last) => trades.filter((t) => t[0] && t[0].slice(0, 10) >= first && t[0].slice(0, 10) <= last);

  // { box, show, part, live }. show(first day, last day, curves) draws the trades that closed in between, and the open ones
  // if the period goes to the last day; part(name) leaves only one part of the slow one
  function tradesBox(curves, capital) {
    const box = el("section", "card st-card rs-trades"), title = el("h2", "", "Trades"), body = el("div"), tools = el("div", "mk-tools"), left = el("div", "tools-group");
    title.append(el("span", "st-note", `result on an account of ${dollars(capital)}, in the period chosen above`));
    const group = (label, items, current, pick) => {
      const seg = el("div", "seg");
      seg.setAttribute("role", "group");
      seg.setAttribute("aria-label", label);
      buildSeg(seg, items, current, pick);
      return seg;
    };
    const end = money.days.at(-1);
    let curve = curves[0], state = "all", part = "all", order = "new", page = 0, days = ["", ""], shown = curves;
    tools.append(left);
    box.append(title, tools, body);

    function choices() {
      const again = (change) => (k) => { change(k); page = 0; choices(); draw(); };
      left.replaceChildren(group("Strategy", shown.map((c) => [c.source, c.label]), curve.source, again((k) => { curve = curves.find((c) => c.source === k); })));
      if (curve.source !== "slow") return; // the fast one leaves after a minute and has one part
      left.append(
        group("Open or closed", [["all", "All"], ["open", "Open"], ["closed", "Closed"]], state, again((k) => { state = k; })),
        group("Part", [["all", "Both"], ["Trend", "Trend"], ["Flag", "Flag"]], part, again((k) => { part = k; })),
      );
    }

    function draw() {
      const slow = curve.source === "slow", mine = curve.trades.filter((t) => !slow || part === "all" || t[6] === part);
      const closed = slow && state === "open" ? [] : inside(mine, ...days);
      const open = !slow || state === "closed" || days[1] !== end ? [] : mine.filter((t) => !t[0]);
      const list = [...open, ...closed];
      if (!list.length) { body.replaceChildren(el("p", "rs-note", "No trades here in this period.")); return; }
      const two = el("div", "rs-two");
      if (closed.length) two.append(endings(closed, capital), summary(closed, capital));
      const bar = el("div", "mk-tools rs-sort"), table = el("div");
      const rows = () => table.replaceChildren(...tradeList([...list].sort(ORDERS[order][1]), capital, page, slow, (p) => { page = p; rows(); }));
      const sort = group("Order", Object.entries(ORDERS).map(([k, [label]]) => [k, label]), order, (k) => { order = k; page = 0; rows(); });
      bar.append(sort, el("span", "rs-day", [closed.length && `${fmt(closed.length, 0)} closed`, open.length && `${open.length} open`].filter(Boolean).join(", ")));
      rows();
      body.replaceChildren(two, bar, table);
    }
    return {
      box,
      show: (first, last, visible) => { days = [first, last]; shown = visible; if (!shown.includes(curve)) curve = shown[0]; page = 0; choices(); draw(); },
      part: (name) => { curve = curves[0]; part = name; state = "all"; page = 0; choices(); draw(); },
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
      won.length && lost.length && ["Average winner / average loser", fmt((sum(won) / won.length) / -(sum(lost) / lost.length), 1)],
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
    box.append(el("h4", "", title), el("p", "rs-note", text), table);
    return box;
  }

  // the gain of a curve in one year, coloured only if the 95% interval of its mean day leaves out zero
  function yearCell(curve, days, year) {
    const gains = curve.gains.filter((_, i) => i >= curve.first && days[i].startsWith(year)), n = gains.length;
    const mean = gains.reduce((a, g) => a + g, 0) / n;
    const error = (1.96 * Math.sqrt(gains.reduce((a, g) => a + (g - mean) ** 2, 0) / (n - 1))) / Math.sqrt(n);
    const total = 100 * (gains.reduce((v, g) => v * (1 + g), 1) - 1);
    return [`${points(total)}%`, n >= 30 && Math.abs(mean) > error ? tone(mean) : "rs-luck"];
  }

  function late() {
    const { days } = money, years = [...new Set(days.slice(money.first).map((d) => d.slice(0, 4)))];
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

  // builds the whole page, with the period chosen before
  function draw() {
    money = allDays();
    const place = scrollY, account = equity({ ...money, curves: money.curves.filter((c) => c.chart) });
    const head = el("header"), first = el("section", "card rs-card"), second = el("section", "card rs-card");
    head.append(el("h2", "", "Can a slower trader keep an edge against faster ones?"), el("p", "rs-intro", ANSWER), portfolio.statusLine());
    first.append(el("p", "rs-question", money.question), el("p", "rs-note", money.answer), account.root);
    second.append(el("p", "rs-question", "What do being late and having rivals cost?"), el("p", "rs-note", "Grey numbers may be only luck: zero is inside their 95% interval. The rivals are an estimate: others with the same signals who always buy and sell just before us."), late());
    const notes = el("ul", "rs-notes"), how = el("details", "rs-more rs-how");
    notes.append(...money.notes.map((n) => el("li", "", n)));
    how.append(el("summary", "", "How this was calculated"), notes);
    if (page) page.stop();
    page = account;
    $("strategies").replaceChildren(head, first, second, portfolio.parts(), portfolio.expected(), account.trades.box, how);
    account.start();
    portfolio.showTrades = (part) => { account.trades.part(part); account.trades.box.scrollIntoView({ block: "start" }); };
    scrollTo({ top: place, behavior: "instant" });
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
