// The Research tab: one page with the money each strategy made and what being late takes from it. It draws
// research/results.json, written by tools/research_page.py, and goes on with the live files of the server.
// Helpers (el, $, fmt, tone, COLORS, showMarket) come from app.js.
(() => {
  const FILE = "research/results.json";
  const PAPER = { fast: "research/paper.json", slow: "strategy/live.json" }; // both written on the server, all the time
  const LINES = { slow: "#5b8cff", real: "#ffa133", tokyo: "#ffa133" };
  const ANSWER = "With the slow strategy, yes: an hour late takes nothing that we can measure. With the fast one, not any more: 0.26 seconds late it earned in 2025 and almost nothing in 2026, and very little money ahead of us is enough to take the gain away.";
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  let studies = {}; // name -> study, as in the file
  let money = null; // the study with the curves, with the last days added
  let live = null; // the files of the paper trading
  let tab = null;

  const points = (x) => `${Math.abs(x) < 0.05 ? "" : x < 0 ? "−" : "+"}${fmt(Math.abs(x), 1)}`;
  const minus = (x) => `${x <= -0.05 ? "−" : ""}${fmt(Math.abs(x), 1)}`; // no "−0.0"
  // ---------- the days after the study ----------
  const nextDay = (day) => new Date(Date.parse(day) + 864e5).toISOString().slice(0, 10);

  // The study ends on a fixed day. From there on each curve goes on with what the server writes: the account of the
  // Strategy tab and the paper trading. So the last month is always there, even before it is over
  function upToDate(study, live) {
    const dayAt = (i) => new Date(Date.parse(study.start) + i * 864e5).toISOString().slice(0, 10);
    const curves = study.curves.map((c) => {
      const next = !live ? null : c.source === "slow" ? slowDays(live.slow) : c.source in live.fast.accounts ? paperDays(live.fast, c.source) : null;
      const last = dayAt(c.gains.length - 1);
      const from = next ? (Date.parse(last) - Date.parse(next.start)) / 864e5 + 1 : -1;
      if (from < 0 || from >= next.gains.length) return c; // nothing new, or a gap in between
      const gains = next.gains.slice(from), fees = next.fees.slice(from);
      return { ...c, gains: [...c.gains, ...gains], before: [...c.before, ...gains.map((g, i) => g + fees[i])], trades: [...next.trades.filter((t) => t[0].slice(0, 10) > last), ...c.trades] };
    });
    const n = Math.min(...curves.map((c) => c.gains.length)), end = dayAt(n - 1); // the last day that all of them have
    return { ...study, end, curves: curves.map((c) => ({ ...c, gains: c.gains.slice(0, n), before: c.before.slice(0, n), trades: c.trades.filter((t) => t[0].slice(0, 10) <= end) })) };
  }

  const slowDays = (slow) => ({ start: slow.start, gains: slow.days.total, fees: slow.costs.trend.map((x, i) => -(x + slow.costs.flag[i]) / 100), trades: slowTrades(slow) });
  const slowTrades = (slow) => slow.trades.filter((t) => t[3]).map((t) => [t[3], t[0], t[1], t[4] / 100, t[2]]).sort((a, b) => (a[0] < b[0] ? 1 : a[0] > b[0] ? -1 : 0));
  const fastTrades = (fast, name) => fast.trades.filter((t) => t[name].result === "traded").map((t) => [new Date(t.time_ms).toISOString().slice(0, 16).replace("T", " "), t.symbol.replace(/USDT$/, ""), t.side === "buy" ? 1 : -1, 0.1 * t[name].gain, null, t.rate]).reverse();

  // one account of the paper trading, day by day until its last update
  function paperDays(fast, name) {
    const days = fast.accounts[name].days, gains = [], fees = [], trades = fastTrades(fast, name);
    const last = fast.updated ? new Date(fast.updated).toISOString().slice(0, 10) : "";
    let money = fast.capital;
    for (let d = fast.start; d <= last; d = nextDay(d)) {
      const now = d in days ? days[d][0] : money;
      gains.push(now / money - 1);
      fees.push(0.0001 * trades.filter((t) => t[0].startsWith(d)).length); // two orders of 0.05%, on a tenth of the account
      money = now;
    }
    return { start: fast.start, gains, fees, trades };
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
    const long = n > 366, gain = (list) => (long ? yearly(list) : 100 * (grow(list) - 1));
    return {
      line, money: now, drop: 100 * drop, long, gain: gain(gains), before: gain(curve.before.slice(from, to)),
      sharpe: n >= 30 && deviation > 0 ? (mean / deviation) * Math.sqrt(365) : null,
      trades: trades.length, won: trades.filter((t) => t[3] > 0).length,
      months: months.size, up: [...months.values()].filter((v) => v > 1).length,
    };
  }

  // the chart, the table of its numbers and the months. Every period starts again with the same money
  // liveFrom: the first day of the paper trading
  function equity(curves, start, capital, liveFrom) {
    const days = curves[0].gains.map((_, i) => new Date(Date.parse(start) + i * 864e5).toISOString().slice(0, 10));
    const years = [...new Set(days.map((d) => d.slice(0, 4)))];
    const periods = [["Since 2025", 0, days.length], ...years.map((y) => [y, days.findIndex((d) => d.startsWith(y)), days.findLastIndex((d) => d.startsWith(y)) + 1])];
    if (days.includes(liveFrom)) periods.push(["Live, since 27 Dec", days.indexOf(liveFrom), days.length]);
    const top = el("div"), months = monthTable(curves, days, (month) => {
      show(month === shown ? wide : month); // the same month again goes back
      if (root.getBoundingClientRect().top < 0) root.scrollIntoView({ block: "start" }); // the chart is above the table
    });
    const trades = tradesBox(curves, capital);
    const root = el("div", "rs-equity");
    let shown = null, wide = periods[0]; // wide: the last period chosen that is not a month

    // a period: [name, first day, the one after the last, the name again if it is a single month]
    function show(chosen) {
      shown = chosen;
      if (!chosen[3]) wide = chosen;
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
      const values = curves.map((c) => {
        const item = el("span", `rs-line${c.guess ? " guess" : ""}`, c.label), value = el("b");
        item.style.setProperty("--c", LINES[c.source]);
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
      top.replaceChildren(pick, key, box, statTable(curves, stats, capital, chosen[3]));
      trades.show(days[from], days[to - 1]);
      requestAnimationFrame(() => box.isConnected && equityChart(box, curves, stats, days, from, capital, read));
    }
    show(periods[0]);
    const more = el("details", "rs-more");
    more.append(el("summary", "", "See the trades"), trades.box);
    root.append(top, el("h3", "", "Every month, gain in %"), months.box, el("p", "rs-note", `${months.partial ? "* So far. " : ""}Choose a month to see only that month in the chart and in the trades.`), more);
    return root;
  }

  // one block for each year, with a row for each curve, so that a month is compared from top to bottom.
  // Returns { box, partial, mark }. pick(period) is called with the month chosen, mark(period) shows which one it is
  // and leaves only the years of that period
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
    const box = el("div", "scroll"), table = el("table", "st-months rs-months"), buttons = new Map(), blocks = new Map();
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
      blocks.set(year, body);
    }
    box.append(table);
    const mark = (period) => {
      buttons.forEach((button, p) => button.setAttribute("aria-pressed", String(p === period)));
      const first = days[period[1]].slice(0, 4), end = days[period[2] - 1].slice(0, 4);
      blocks.forEach((body, year) => { body.hidden = year < first || year > end; });
    };
    return { box, partial, mark };
  }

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
      const series = plot.addLineSeries({ color: LINES[c.source], lineWidth: 2, lineStyle: c.guess ? LightweightCharts.LineStyle.Dashed : LightweightCharts.LineStyle.Solid, priceLineVisible: false });
      series.setData([{ time: before, value: capital }, ...stats[k].line.map((v, i) => ({ time: days[from + i], value: capital * v }))]);
      if (!k) series.createPriceLine({ price: capital, color: "rgba(241, 241, 238, 0.4)", lineWidth: 1, lineStyle: LightweightCharts.LineStyle.Dotted, axisLabelVisible: false, title: "" });
    });
    plot.subscribeCrosshairMove((e) => read(e.time && e.logical >= 1 ? Math.min(e.logical - 1, last) : last)); // 0 is the day before the start
    plot.timeScale().fitContent();
    plot.timeScale().subscribeSizeChange((width) => { if (width) plot.timeScale().fitContent(); }); // a new width shows the whole period again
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
    box.append(tools, body);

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
    const gains = curve.gains.filter((_, i) => days[i].startsWith(year)), n = gains.length;
    const mean = gains.reduce((a, g) => a + g, 0) / n;
    const error = (1.96 * Math.sqrt(gains.reduce((a, g) => a + (g - mean) ** 2, 0) / (n - 1))) / Math.sqrt(n);
    const total = 100 * (gains.reduce((v, g) => v * (1 + g), 1) - 1);
    return [`${points(total)}%`, n >= 30 && Math.abs(mean) > error ? tone(mean) : "rs-luck"];
  }

  function late() {
    const days = money.curves[0].gains.map((_, i) => new Date(Date.parse(money.start) + i * 864e5).toISOString().slice(0, 10));
    const years = [...new Set(days.map((d) => d.slice(0, 4)))];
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
  // both live files, or null where there is no program writing them
  async function loadPaper() {
    try {
      const [fast, slow] = await Promise.all(Object.values(PAPER).map(async (file) => {
        const res = await fetch(file, { cache: "no-store" });
        if (!res.ok) throw new Error(`${file}: ${res.status}`);
        return res.json();
      }));
      return { fast, slow };
    } catch (err) {
      console.info("no paper trading here:", err.message);
      return null;
    }
  }

  function draw() {
    const head = el("header"), first = el("section", "card rs-card"), second = el("section", "card rs-card");
    head.append(el("h2", "", "Can a slower trader keep an edge against faster ones?"), el("p", "rs-intro", ANSWER));
    first.append(el("p", "rs-question", money.question), el("p", "rs-note", money.answer),
      equity(money.curves.filter((c) => c.chart), money.start, money.capital, live?.fast.start));
    second.append(el("p", "rs-question", "What do being late and having rivals cost?"), el("p", "rs-note", "Grey numbers may be only luck: zero is inside their 95% interval. The rivals are an estimate: others with the same signals who always buy and sell just before us."), late());
    const notes = el("ul", "rs-notes"), how = el("details", "rs-more");
    notes.append(...money.notes.map((n) => el("li", "", n)));
    how.append(el("summary", "", "How this was calculated"), notes);
    second.append(how);
    $("research").replaceChildren(head, first, second);
  }

  function buildTab() {
    const t = el("button", "tab rs-tab");
    t.type = "button";
    t.setAttribute("role", "tab");
    t.setAttribute("aria-selected", "false");
    const top = el("span", "tab-top"), bottom = el("span", "tab-bottom");
    top.append(el("span", "tab-name", "RESEARCH"), el("span", "tab-kind", "SPEED"));
    bottom.append(el("span", "tab-price", "fast and slow"));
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
    if (live) refresh();
  }

  // the paper trading moves on: read it again when the tab opens
  async function refresh() {
    const next = await loadPaper();
    if (!next) return;
    live = next;
    money = upToDate(studies.equity, live);
    if (!$("research").hidden) draw();
  }

  async function start() {
    try {
      const res = await fetch(FILE, { cache: "no-store" });
      if (!res.ok) throw new Error(`${FILE}: ${res.status}`);
      studies = Object.fromEntries((await res.json()).map((s) => [s.name, s]));
      live = await loadPaper();
      money = upToDate(studies.equity, live);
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
