// The Research tab: what the studies say about the question of the project. It draws research/results.json, written by
// tools/research_page.py. Every number and verdict comes from that file; only ANSWER is written here.
// Helpers (el, $, fmt, showMarket) come from app.js.
(() => {
  const FILE = "research/results.json";
  const SIGNS = { "edge survives": ["up", "+"], "edge does not survive": ["down", "−"], "edge not shown": ["", "?"] };
  const ANSWER = "Not in seconds, yes in days. The fast strategy we tested stopped paying for whoever arrives late. The slow one keeps almost all of its gain with an hour of delay.";
  let results = [];
  let picked = null;
  let tab = null;

  const points = (x) => `${x < 0 ? "−" : "+"}${fmt(Math.abs(x), 1)}`;
  const minus = (x) => `${x <= -0.05 ? "−" : ""}${fmt(Math.abs(x), 1)}`; // no "−0.0"
  const capital = (text) => text[0].toUpperCase() + text.slice(1);
  const kindOf = (r) => (r.estimate ? "Estimate on real prices" : "Real prices");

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

  // ---------- the page ----------
  function facts(r) {
    const list = [["Market", r.market], ["Period", `${r.start} to ${r.end}`], ["Orders", fmt(r.orders, 0)]];
    const dl = el("dl", "rs-facts");
    for (const [k, v] of list) {
      const box = el("div");
      box.append(el("dt", "", k), el("dd", "", v));
      dl.append(box);
    }
    return dl;
  }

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
    card.append(el("span", "rs-kind", `${picked.strategy} · ${kindOf(picked)}`), el("p", "rs-question", picked.question), el("p", "rs-answer", picked.answer), ...study(picked), notes, facts(picked));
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
    if (on) draw();
  }

  async function start() {
    try {
      const res = await fetch(FILE, { cache: "no-store" });
      if (!res.ok) throw new Error(`${FILE}: ${res.status}`);
      results = await res.json();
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
