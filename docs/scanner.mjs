// Browser port of fundingarb/ (venues.py, models.py, analysis.py).
// tests/test_site_parity.py checks that both give the same results.
// Seven exchanges are missing here because their APIs do not allow browser requests:
// MEXC, KuCoin, HTX, Aster, Extended, Backpack and Phemex. The Python version has them.

export const HOURS_PER_YEAR = 8760;

export const TAKER_FEES = {
  binance: 0.0004, bybit: 0.00055, gate: 0.0005, bitget: 0.0006, hyperliquid: 0.00035, paradex: 0,
  dydx: 0.0005, lighter: 0, pacifica: 0.0004, orderly: 0.0003, blofin: 0.0006,
};

export const PAIRS = [
  "BTC", "ETH", "SOL", "AVAX", "LINK", "XRP", "BNB", "DOGE", "ARB", "OP",
  "SUI", "APT", "SEI", "TIA", "INJ", "NEAR", "AAVE", "UNI", "PEPE", "WIF",
  "JTO", "ADA", "DOT", "ATOM", "FIL", "RENDER", "STX", "PENDLE", "ENA",
];

const HL_VENUES = { HlPerp: "hyperliquid", BinPerp: "binance", BybitPerp: "bybit" };

export function normalizeSymbol(raw) {
  let s = raw.trim();
  if (/^k[A-Z]/.test(s)) s = s.slice(1);
  s = s.toUpperCase().replace(/[_-]/g, "").replace(/^1000+(?=[A-Z])/, "");
  for (const quote of ["USDT", "USDC", "USD"]) {
    if (s.endsWith(quote) && s.length > quote.length) { s = s.slice(0, -quote.length); break; }
  }
  return s === "XBT" ? "BTC" : s;
}

const quote = (venue, symbol, rate, hours) => ({
  venue, pair: normalizeSymbol(symbol), apr: (Number(rate) * HOURS_PER_YEAR) / Number(hours),
});

export const PARSERS = {
  hyperliquid: (data) =>
    data.flatMap(([coin, venues]) =>
      venues
        .filter(([name, info]) => HL_VENUES[name] && info)
        .map(([name, info]) => quote(HL_VENUES[name], coin, info.fundingRate, info.fundingIntervalHours ?? 8))),
  paradex: (data) =>
    data.results
      .filter((m) => m.symbol.endsWith("-USD-PERP") && m.funding_rate)
      .map((m) => quote("paradex", m.symbol.slice(0, -"-USD-PERP".length), m.funding_rate, 8)),
  gate: (data) =>
    data
      .filter((c) => !c.in_delisting && c.funding_interval)
      .map((c) => quote("gate", c.name, c.funding_rate, c.funding_interval / 3600)),
  bitget: (data) =>
    data.data
      .filter((i) => i.fundingRate && i.fundingRateInterval)
      .map((i) => quote("bitget", i.symbol, i.fundingRate, i.fundingRateInterval)),
  dydx: (data) =>
    Object.values(data.markets)
      .filter((m) => m.status === "ACTIVE" && m.nextFundingRate)
      .map((m) => quote("dydx", m.ticker, m.nextFundingRate, 1)),
  // Pays hourly but quotes this rate over 8 hours, and repeats other exchanges' rates.
  lighter: (data) =>
    data.funding_rates
      .filter((f) => f.exchange === "lighter")
      .map((f) => quote("lighter", f.symbol, f.rate, 8)),
  pacifica: (data) =>
    data.data
      .filter((m) => m.instrument_type === "perpetual" && m.next_funding_rate)
      .map((m) => quote("pacifica", m.symbol, m.next_funding_rate, 1)),
  orderly: (funding, info) => {
    const hours = new Map(info.data.rows
      .filter((m) => m.status === "ACTIVE" && m.funding_period).map((m) => [m.symbol, m.funding_period]));
    return funding.data.rows
      .filter((f) => f.est_funding_rate != null && hours.has(f.symbol))
      .map((f) => quote("orderly", f.symbol.replace(/^PERP_/, ""), f.est_funding_rate, hours.get(f.symbol)));
  },
  blofin: (data) =>
    data.data
      .filter((i) => i.instId.endsWith("-USDT") && i.fundingRate && i.fundingInterval && i.fundingIntervalUnit === "hour")
      .map((i) => quote("blofin", i.instId, i.fundingRate, i.fundingInterval)),
};

// Responses are passed to the parser in this order.
const REQUESTS = {
  hyperliquid: ["https://api.hyperliquid.xyz/info"],
  paradex: ["https://api.prod.paradex.trade/v1/markets/summary?market=ALL"],
  gate: ["https://api.gateio.ws/api/v4/futures/usdt/contracts"],
  bitget: ["https://api.bitget.com/api/v2/mix/market/current-fund-rate?productType=USDT-FUTURES"],
  dydx: ["https://indexer.dydx.trade/v4/perpetualMarkets"],
  lighter: ["https://mainnet.zklighter.elliot.ai/api/v1/funding-rates"],
  pacifica: ["https://api.pacifica.fi/api/v1/info"],
  orderly: ["https://api-evm.orderly.org/v1/public/funding_rates", "https://api-evm.orderly.org/v1/public/info"],
  blofin: ["https://openapi.blofin.com/api/v1/market/funding-rate"],
};
const OPTIONS = {
  hyperliquid: {
    method: "POST", headers: { "Content-Type": "application/json" }, body: '{"type":"predictedFundings"}',
  },
};

async function getJson(url, options) {
  const resp = await fetch(url, { ...options, signal: AbortSignal.timeout(25000) });
  if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
  return resp.json();
}

/** Asks every exchange at once. onAnswer gets the rates so far each time one of them answers. */
export async function fetchAll(onAnswer) {
  const sources = Object.keys(REQUESTS);
  const usable = (rates) => rates.filter((r) => PAIRS.includes(r.pair) && Number.isFinite(r.apr));
  const soFar = [];
  const results = await Promise.allSettled(sources.map(async (source) => {
    const rates = PARSERS[source](...await Promise.all(REQUESTS[source].map((url) => getJson(url, OPTIONS[source]))));
    soFar.push(...rates);
    onAnswer?.(usable(soFar));
    return rates;
  }));
  const rates = [], failed = [];
  results.forEach((r, i) => (r.status === "fulfilled" ? rates.push(...r.value) : failed.push(sources[i])));
  return { rates: usable(rates), failed };
}

export function findOpportunities(rates) {
  const byPair = Map.groupBy ? Map.groupBy(rates, (r) => r.pair) : rates.reduce(
    (m, r) => m.set(r.pair, [...(m.get(r.pair) ?? []), r]), new Map());
  const found = [];
  for (const [pair, quotes] of byPair) {
    if (new Set(quotes.map((q) => q.venue)).size < 2) continue;
    const long = quotes.reduce((a, b) => (b.apr < a.apr ? b : a));
    const short = quotes.reduce((a, b) => (b.apr > a.apr ? b : a));
    const spread = short.apr - long.apr;
    if (spread <= 0) continue;
    const cost = 2 * (TAKER_FEES[long.venue] + TAKER_FEES[short.venue]);
    found.push({ pair, long, short, spread, cost, breakevenDays: cost / (spread / 365) });
  }
  return found.sort((a, b) => b.spread - a.spread);
}

export const netReturn = (o, days) => (o.spread * days) / 365 - o.cost;
