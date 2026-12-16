# Funding Rate Arbitrage Analyzer

[![CI](https://github.com/warfield2016/funding-rate-arbitrage/actions/workflows/ci.yml/badge.svg)](https://github.com/warfield2016/funding-rate-arbitrage/actions/workflows/ci.yml)

Finds cross-exchange funding rate spreads on perpetual futures and shows how long each one has to last to pay back trading fees.

Covers 18 exchanges, using public endpoints only. No API keys or accounts are needed.

- **Centralized:** Binance, Bybit, Gate, Bitget, MEXC, KuCoin, HTX, Phemex, BloFin
- **Decentralized or hybrid:** Hyperliquid, Paradex, dYdX, Lighter, Aster, Extended, Backpack, Pacifica, Orderly

**Live site: https://warfield2016.github.io/funding-rate-arbitrage/** (11 exchanges live in the browser, plus a saved scan of all 18; the other seven do not allow browser requests)

## The idea

Perpetual futures charge a periodic funding fee between longs and shorts. When two exchanges disagree on that fee, you can go long where funding is low and short where it is high. Price moves cancel out and the difference in funding is the return.

Two things make the raw numbers misleading, and this tool handles both:

- **Different payment schedules.** Some exchanges pay every hour, others every 2, 4 or 8, and it can differ per coin. The tool reads each schedule from the exchange where it is published, and rates are converted to APR before they are compared.
- **Fees.** You pay taker fees four times (open and close, two legs). The tool reports break-even days, not just the headline spread.

## Run it

```bash
pip install -e .
python -m fundingarb
```

```
2026-12-15 11:25 UTC | 462 rates | 18 venues

PAIR    LONG               APR   SHORT              APR    SPREAD   BREAKEVEN   NET 30D
ATOM    htx            -79.46%   extended        11.39%    90.85%        0.8d     7.28%
RENDER  phemex         -75.43%   bybit           10.95%    86.38%        1.0d     6.87%
FIL     lighter        -63.07%   htx             10.95%    74.02%        0.6d     5.96%
```

Options:

| Flag | Meaning |
|---|---|
| `--top N` | Rows to show |
| `--min-apr X` | Hide spreads below X percent APR |
| `--hold-days N` | Holding period for the net return column |
| `--pairs BTC ETH` | Scan specific symbols |
| `--json FILE` | Save the full snapshot ([example](docs/snapshot.json)) |

## How it works

```
venues.py     query 16 sources in parallel, normalize symbols and intervals
analysis.py   widest long/short pair per symbol, per-venue statistics
models.py     APR conversion, fees, break-even and net return
```

Each exchange has a pure parser function covered by unit tests. If one exchange is down or blocked in your region, the rest still run and the failure is shown in the output.

```bash
pip install -e ".[dev]" && pytest
```

## Limits

- One snapshot in time. Funding moves quickly, and a wide spread often closes within hours.
- Rates are the current or predicted values, not settled payments.
- Slippage, margin requirements, liquidation risk and transfer costs are not modeled.
- Fees are base-tier taker rates set in `models.py`. Edit them to match your account. Orderly is a shared order book, and the apps built on it add their own fee.

This is a research tool. It does not place trades, and it is not financial advice.
