// The terminal around the panels: the screens of each page, the command line, the help and the line of coin prices.
// A part of the page shows on the screens named in its data-on. app.js, strategy.js and research.js fill the parts.
const terminal = (() => {
  // page -> its screens, in the order of the menu: [code, name]
  const SCREENS = {
    [MARKETS]: [["GP", "Market"], ["LB", "Agents"], ["AG", "One agent"]],
    [STRATEGIES]: [["EQ", "Overview"], ["TRD", "Trades"], ["LAT", "Delay and rivals"], ["HOLD", "Holding"], ["SLOW", "Inside the slow one"], ["ALL", "All the numbers"], ["HOW", "How it was calculated"]],
  };
  // the other codes: a panel inside one of the screens
  const PANELS = { OB: ["Order book", "GP"], TS: ["Market trades", "GP"], PNL: ["Profit over time", "LB"], FILL: ["Recent trades of the agents", "LB"], NUM: ["Main numbers", "EQ"], MON: ["Months", "EQ"] };
  const pageOf = (code) => Object.keys(SCREENS).find((page) => SCREENS[page].some(([c]) => c === code));
  const first = (page) => { const old = saved(`screen ${page}`); return pageOf(old) === page ? old : SCREENS[page][0][0]; };
  let page = MARKETS;
  const now = { [MARKETS]: first(MARKETS), [STRATEGIES]: first(STRATEGIES) };

  // shows the parts of the screen in view. research.js calls it too, after it builds its page again
  function apply() {
    const code = now[page];
    for (const node of document.querySelectorAll("[data-on]")) node.hidden = !node.dataset.on.split(" ").includes(code);
    $("page-markets").hidden = page !== MARKETS;
    $(page === MARKETS ? "page-markets" : "strategies").dataset.screen = code;
    $("screens").replaceChildren(...SCREENS[page].map(([c, name]) => {
      const button = el("button", null, name);
      button.type = "button";
      button.title = c;
      button.setAttribute("aria-current", String(c === code));
      button.addEventListener("click", () => { show(c); $("screens").querySelector('[aria-current="true"]').focus({ preventScroll: true }); });
      return button;
    }));
  }

  function show(code) {
    const next = pageOf(code);
    if (next === STRATEGIES && $("tab-strategies").hidden) return false; // its data is not there
    collapse();
    now[next] = code;
    remember(`screen ${next}`, code);
    if (next !== page) showPage(next, true); // it comes back through the event below
    else apply();
    if (code === "GP") refreshMarket(); // its chart had no width while it was hidden
    return true;
  }
  document.addEventListener("page", (e) => { page = e.detail; apply(); });

  // ---------- enlarge ----------
  // every panel gets a button that makes it fill the window
  function addEnlarge(root) {
    for (const head of root.querySelectorAll(".p > header")) {
      if (head.querySelector(".max")) continue;
      const button = el("button", "max", "Enlarge");
      button.type = "button";
      button.addEventListener("click", () => {
        const panel = head.parentElement, on = !panel.classList.contains("wide");
        collapse();
        panel.classList.toggle("wide", on);
        button.textContent = on ? "Close" : "Enlarge";
      });
      head.append(button);
    }
  }

  // ---------- command line ----------
  const COMMANDS = {
    MKT: ["Markets page", () => showPage(MARKETS, true)],
    STRAT: ["Strategies page", () => !$("tab-strategies").hidden && showPage(STRATEGIES, true)],
    ...Object.fromEntries(Object.values(SCREENS).flat().map(([code, name]) => [code, [name, () => show(code)]])),
    ...Object.fromEntries(Object.entries(PANELS).map(([code, [name, screen]]) => [code, [name, () => show(screen)]])),
    BTC: ["Real Bitcoin", () => pickMarket("BTCUSDT")],
    SIM: ["Simulated market", () => pickMarket("SIM")],
    HELP: ["This help", () => $("help").showModal()],
  };
  function pickMarket(asset) {
    if (!panels[asset]) return false; // its feed is not there yet
    show("GP");
    showMarket(asset, true);
  }

  // text: a code, the number of a screen, a candle size (15M), or a period of the Strategies page (2025, SINCE 2021)
  function run(text) {
    const asked = text.trim().toUpperCase();
    if (COMMANDS[asked]) return COMMANDS[asked][1]() !== false;
    if (/^\d$/.test(asked)) { const screen = SCREENS[page][asked - 1]; return screen ? show(screen[0]) : false; }
    const size = asked.toLowerCase();
    if (INTERVALS[size]) { show("GP"); return pickSize(size); }
    const pick = $("period-pick"), period = [...pick.options].find((o) => o.textContent.toUpperCase() === asked);
    if (!period) return false;
    if (!pick.closest("[data-on]").dataset.on.split(" ").includes(now[STRATEGIES])) now[STRATEGIES] = "EQ"; // a screen without periods
    show(now[STRATEGIES]);
    pick.value = period.value;
    pick.dispatchEvent(new Event("change"));
    return true;
  }
  const pickSize = (size) => {
    const shown = Object.values(panels).find((p) => !p.card.hidden);
    const button = shown && shown.card.querySelector(`.sizes button[data-key="${size}"]`);
    if (button) button.click();
    return Boolean(button);
  };

  const input = $("command-text"), HINT = input.placeholder;
  $("command").addEventListener("submit", (e) => {
    e.preventDefault();
    if (!input.value.trim()) return;
    input.placeholder = run(input.value) ? HINT : `No command "${input.value.slice(0, 20)}". HELP shows them all`;
    input.value = "";
  });
  // typing anywhere goes to the command line
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { collapse(); return; }
    if (e.ctrlKey || e.metaKey || e.altKey || $("help").open || e.target.closest("input, select, textarea")) return;
    if (/^[a-z0-9]$/i.test(e.key)) input.focus();
  });

  // ---------- help ----------
  $("help-btn").addEventListener("click", () => $("help").showModal());
  $("help-close").addEventListener("click", () => $("help").close());
  $("command-list").append(...Object.entries(COMMANDS).map(([code, [name]]) => {
    const button = el("button", null, "");
    button.type = "button";
    button.append(el("b", null, code), document.createTextNode(name));
    button.addEventListener("click", () => { $("help").close(); run(code); });
    return button;
  }), ...[["1 to 7", "A screen of the menu"], ["1M to 1D", "Candle size"], ["2025", "A year, or SINCE 2021"]].map(([code, name]) => {
    const row = el("span", null, "");
    row.append(el("b", null, code), document.createTextNode(name));
    return row;
  }));

  // ---------- prices of other coins ----------
  // straight from the public market data of Binance, no key. Without it the line stays empty
  const COINS = ["BTC", "ETH", "SOL", "BNB", "XRP", "DOGE"];
  const COINS_URL = `https://data-api.binance.vision/api/v3/ticker/24hr?type=MINI&symbols=${encodeURIComponent(JSON.stringify(COINS.map((c) => `${c}USDT`)))}`;
  async function readCoins() {
    if (document.hidden) return;
    try {
      const res = await fetch(COINS_URL);
      if (!res.ok) throw new Error(String(res.status));
      const by = Object.fromEntries((await res.json()).map((x) => [x.symbol, x]));
      $("coins").replaceChildren(...COINS.filter((c) => by[`${c}USDT`]).map((c) => {
        const x = by[`${c}USDT`], last = Number(x.lastPrice), change = 100 * (last / Number(x.openPrice) - 1), item = el("span");
        item.append(el("b", null, c), document.createTextNode(fmt(last, last < 10 ? 4 : 2)), el("i", tone(change), `${signed(change)}%`));
        return item;
      }));
    } catch (err) {
      console.info("prices of other coins:", err.message);
      $("coins").replaceChildren(); // old prices are not shown as if they were new
    }
  }
  readCoins();
  setInterval(readCoins, 10000);
  document.addEventListener("visibilitychange", readCoins);

  addEnlarge(document);
  apply();
  return { show, apply, addEnlarge };
})();
