// The Findings screen of the Strategies page: what each strategy is, what we expect to see, what we tested and what we
// concluded. The words and the numbers with a date are written here, by hand, from the studies of December 2026. The
// other numbers come from research.js, so they are always the same as on the other screens.
const findings = (() => {
  const WRITTEN = "31 December 2026";
  const ANSWER = "It can, if the edge does not depend on arriving first. In 2026 the fast strategy lost almost all its gain with the delay of our server. The slow one barely notices an hour. What is still missing is proof that the edge of the slow one is real, and only new prices can give it.";
  // [claim, how sure we are, colour]
  const CLAIMS = [
    ["Tenths of a second decide the gain of the fast one", "Well supported", "up"],
    ["An hour late does not take the gain of the slow one", "Well supported", "up"],
    ["It takes far more money of rivals to end the slow one", "Estimate", "amber"],
    ["The edge of the slow one is real and will go on", "Not proven", "down"],
  ];

  // f: the numbers that research.js counts. Each row: [question, points of the fast one, points of the slow one]
  const rows = (f) => [
    ["What it is", [
      "When a coin pays funding of 1% or more, its price tends to jump right after the payment. This strategy goes with the jump and leaves one minute after the payment.",
      "Each trade uses 10% of the account, with a stop of 5%.",
    ], [
      "Follows trends, up and down, in the 30 most traded coins. A second part, the flag, buys Bitcoin after a strong rise and a calm pause.",
      "It decides every 4 hours and holds a trade for about three weeks. The money not in use sits in US Treasury bills.",
    ]],
    ["What we expect to see", [
      "The later it arrives, the less it gains. If being late changed nothing, the edge would not come from speed.",
      "The gain shrinks as more people follow the same jump.",
    ], [
      "Minutes or an hour of delay change little, because the trades last for weeks.",
      "Many small losses and a few large gains: about 3 in 10 trades win.",
      `In the first 12 months of new prices: about ${f.good} if it is as good as in the test, about ${f.none} if it has no edge. These are middle cases, and the two overlap a lot.`,
    ]],
    ["What we tested", [
      "Every payment of 1% or more since 2021, with the real trades of Binance, fees included, at four delays.",
      "The rules were chosen with 2025 and 2026. The years 2021 to 2024 were not used to choose them.",
      "The same jump on another exchange, OKX, with its real order book.",
    ], [
      "Six years of prices, with fees and funding, with delays from 1 minute to 3 days and with rivals.",
      "A second program, written from scratch, gave almost the same result and found no use of future prices.",
      "Hundreds of versions were tried on these same years, so the past flatters it.",
    ]],
    ["What we found", [
      `Gain in 2026 so far: ${f.fast2026}.`,
      "The drop comes from the delay, not from how we count: the same 2,284 trades of 2025 and 2026 earn 0.34% an order with no delay and 0.09% at the 0.26\u00a0s of our server, and two placebo tests show no drop.",
      "From October to 26 December 2026 the average trade lost money at every delay, even at 0.02\u00a0s.",
      "Binance may still charge the funding to whoever enters this soon. In 2026, from our server, 1 charge in about 100 trades is enough to lose the gain.",
      "About $7,000 of rivals ahead of us would take the whole gain, by our estimate. For the trend of the slow one it is about $1,000 million.",
      "The OKX contracts open to Europe lost 2.2% to 8.6% in three months.",
    ], [
      `${f.slowGain} a year since 2021, with a worst drop of ${f.slowDrop}.`,
      `The trend alone, a year: ${f.trend}.`,
      "Few months make most of the gain: +337% from 2021 to November 2026, but +89% without the best 6 of the 71 months.",
      "2025 and 2026 alone prove nothing: the real gain could be anything from −6% to +61% a year.",
      "The flag is the weakest part: 26 trades in six years, and almost no gain without the best 5.",
    ]],
    ["New prices so far", [f.fastNew], [f.slowNew]],
    ["Conclusion", [
      "Not a strategy to use. With our delay there is no proven edge today.",
      "It is still useful to measure what being late costs.",
    ], [
      "The only candidate, but not proven. Its rules are frozen and it uses no real money.",
      "If it is as good as in the test, it takes about two and a half years of new prices to confirm it. If it is half as good, almost ten.",
    ]],
  ];

  const list = (points, name) => {
    const box = el("ul", "fd-points");
    box.dataset.name = name; // shown on a narrow window, where the two strategies are not side by side
    box.append(...points.map((p) => el("li", "", p)));
    return box;
  };

  function answer() {
    const box = el("div", "fd-answer"), claims = el("div", "fd-claims");
    for (const [claim, state, colour] of CLAIMS) {
      const row = el("div");
      row.append(el("span", "", claim), el("b", colour, state));
      claims.append(row);
    }
    box.append(el("p", "", ANSWER), claims);
    return box;
  }

  function table(f) {
    const box = el("div", "fd-table");
    box.append(el("span"), el("h4", "", "The fast one"), el("h4", "", "The slow one"));
    for (const [question, fast, slow] of rows(f)) {
      const last = question === "Conclusion" ? " last" : "";
      const parts = [el("h4", "", question), list(fast, "Fast"), list(slow, "Slow")];
      for (const part of parts) part.className += last;
      box.append(...parts);
    }
    return box;
  }
  return { answer, table, WRITTEN };
})();
