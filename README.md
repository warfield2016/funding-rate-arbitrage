# Funding Rate Arbitrage Analyzer

Finds cross-exchange funding rate spreads on perpetual futures and shows how long each one has to last to pay back trading fees.

Covers Binance, Bybit, Gate, Bitget, MEXC, Hyperliquid and Paradex. Uses public endpoints only, so no API keys or accounts are needed.

**Live site: https://warfield2016.github.io/funding-rate-arbitrage/** (six exchanges; MEXC does not allow browser requests)

## The idea

Perpetual futures charge a periodic funding fee between longs and shorts. When two exchanges disagree on that fee, you can go long where funding is low and short where it is high. Price moves cancel out and the difference in funding is the return.

Two things make the raw numbers misleading, and this tool handles both:

- **Different payment schedules.** Hyperliquid pays hourly, most exchanges every 4 or 8 hours. Rates are converted to APR before they are compared.
- **Fees.** You pay taker fees four times (open and close, two legs). The tool reports break-even days, not just the headline spread.

## Run it

```bash
pip install -e .
python -m fundingarb
```

```
2026-12-15 06:48 UTC | 189 rates | 7 venues

PAIR    LONG               APR   SHORT              APR    SPREAD   BREAKEVEN   NET 30D
INJ     mexc           -49.71%   bybit            3.36%    53.08%        1.6d     4.13%
PEPE    hyperliquid    -47.69%   bybit            3.13%    50.82%        1.3d     4.00%
TIA     gate           -32.19%   hyperliquid     10.95%    43.14%        1.4d     3.38%
```

Options:

| Flag | Meaning |
|---|---|
| `--top N` | Rows to show |
| `--min-apr X` | Hide spreads below X percent APR |
| `--hold-days N` | Holding period for the net return column |
| `--pairs BTC ETH` | Scan specific symbols |
| `--json FILE` | Save the full snapshot ([example](examples/snapshot.json)) |

## How it works

```
venues.py     query 5 endpoints in parallel, normalize symbols and intervals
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
- Fees are base-tier taker rates set in `models.py`. Edit them to match your account.

This is a research tool. It does not place trades, and it is not financial advice.
