"""Command line interface: python -m fundingarb"""

import argparse
import asyncio
import json
from dataclasses import asdict
from datetime import datetime, timezone

from .analysis import find_opportunities, venue_stats
from .models import PAIRS
from .venues import fetch_all


def main() -> int:
    parser = argparse.ArgumentParser(prog="fundingarb", description="Rank cross-exchange funding rate spreads.")
    parser.add_argument("--top", type=int, default=15, help="rows to show (default: 15)")
    parser.add_argument("--min-apr", type=float, default=0.0, help="minimum spread in percent APR")
    parser.add_argument("--hold-days", type=float, default=30, help="holding period for the net return column")
    parser.add_argument("--pairs", nargs="+", metavar="SYM", help="symbols to scan (default: built-in list)")
    parser.add_argument("--json", metavar="FILE", help="also write the snapshot to a JSON file")
    args = parser.parse_args()

    pairs = [p.upper() for p in args.pairs] if args.pairs else PAIRS
    taken_at = datetime.now(timezone.utc)
    rates, errors = asyncio.run(fetch_all(pairs))
    if not rates:
        print("No venue returned data:", errors)
        return 1

    opportunities = find_opportunities(rates, args.min_apr / 100)
    stats = venue_stats(rates)

    print(f"{taken_at:%Y-%m-%d %H:%M} UTC | {len(rates)} rates | {len(stats)} venues")
    for source, error in errors.items():
        print(f"  unavailable: {source} ({error})")

    net = f"NET {args.hold_days:g}D"
    print(f"\n{'PAIR':8}{'LONG':13}{'APR':>9}   {'SHORT':13}{'APR':>9}{'SPREAD':>10}{'BREAKEVEN':>12}{net:>10}")
    for o in opportunities[: args.top]:
        print(
            f"{o.pair:8}{o.long.venue:13}{o.long.apr:>9.2%}   {o.short.venue:13}{o.short.apr:>9.2%}"
            f"{o.spread_apr:>10.2%}{o.breakeven_days:>11.1f}d{o.net_return(args.hold_days):>10.2%}"
        )

    print(f"\n{'VENUE':13}{'PAIRS':>6}{'MEDIAN':>9}{'MIN':>10}{'MAX':>9}{'POSITIVE':>10}")
    for venue, s in stats.items():
        print(
            f"{venue:13}{s['pairs']:>6}{s['median_apr']:>9.2%}{s['min_apr']:>10.2%}"
            f"{s['max_apr']:>9.2%}{s['positive_share']:>10.0%}"
        )

    if args.json:
        snapshot = {
            "taken_at": taken_at.isoformat(),
            "errors": errors,
            "rates": [asdict(r) | {"apr": r.apr} for r in rates],
            "opportunities": [
                {
                    "pair": o.pair,
                    "long": o.long.venue,
                    "short": o.short.venue,
                    "spread_apr": o.spread_apr,
                    "round_trip_cost": o.round_trip_cost,
                    "breakeven_days": o.breakeven_days,
                }
                for o in opportunities
            ],
        }
        with open(args.json, "w") as f:
            json.dump(snapshot, f, indent=2)
        print(f"\nSnapshot written to {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
