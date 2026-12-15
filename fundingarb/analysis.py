"""Cross-venue spread ranking and per-venue statistics."""

from collections import defaultdict
from statistics import median

from .models import FundingRate, Opportunity


def find_opportunities(rates: list[FundingRate], min_spread_apr: float = 0.0) -> list[Opportunity]:
    """Widest long/short venue combination for each pair, largest spread first."""
    by_pair: dict[str, list[FundingRate]] = defaultdict(list)
    for rate in rates:
        by_pair[rate.pair].append(rate)

    opportunities = []
    for pair, quotes in by_pair.items():
        if len({q.venue for q in quotes}) < 2:
            continue
        best = Opportunity(
            pair,
            long=min(quotes, key=lambda q: q.apr),
            short=max(quotes, key=lambda q: q.apr),
        )
        if best.spread_apr > min_spread_apr:
            opportunities.append(best)
    return sorted(opportunities, key=lambda o: o.spread_apr, reverse=True)


def venue_stats(rates: list[FundingRate]) -> dict[str, dict[str, float]]:
    by_venue: dict[str, list[float]] = defaultdict(list)
    for rate in rates:
        by_venue[rate.venue].append(rate.apr)
    return {
        venue: {
            "pairs": len(aprs),
            "median_apr": median(aprs),
            "min_apr": min(aprs),
            "max_apr": max(aprs),
            "positive_share": sum(a > 0 for a in aprs) / len(aprs),
        }
        for venue, aprs in sorted(by_venue.items())
    }
