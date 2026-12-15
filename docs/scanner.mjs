// Browser port of fundingarb/ (venues.py, models.py, analysis.py).
// tests/test_site_parity.py checks that both give the same results.
// MEXC is missing here because its API does not allow browser requests.

export const HOURS_PER_YEAR = 8760;

export const TAKER_FEES = {
  binance: 0.0004, bybit: 0.00055, gate: 0.0005, bitget: 0.0006, hyperliquid: 0.00035, paradex: 0,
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
  s = s.toUpperCase().replaceAll("_", "");
  for (const quote of ["USDT", "USDC", "USD"]) {
    if (s.endsWith(quote) && s.length > quote.length) return s.slice(0, -quote.length);
  }
  return s;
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
};

const REQUESTS = {
  hyperliquid: ["https://api.hyperliquid.xyz/info", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: '{"type":"predictedFundings"}',
  }],
  paradex: ["https://api.prod.paradex.trade/v1/markets/summary?market=ALL"],
  gate: ["https://api.gateio.ws/api/v4/futures/usdt/contracts"],
  bitget: ["https://api.bitget.com/api/v2/mix/market/current-fund-rate?productType=USDT-FUTURES"],
};

export async function fetchAll() {
  const sources = Object.keys(REQUESTS);
  const results = await Promise.allSettled(sources.map(async (source) => {
    const [url, options] = REQUESTS[source];
    const resp = await fetch(url, { ...options, signal: AbortSignal.timeout(25000) });
    if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
    return PARSERS[source](await resp.json());
  }));
  const rates = [], failed = [];
  results.forEach((r, i) => (r.status === "fulfilled" ? rates.push(...r.value) : failed.push(sources[i])));
  return { rates: rates.filter((r) => PAIRS.includes(r.pair) && Number.isFinite(r.apr)), failed };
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
