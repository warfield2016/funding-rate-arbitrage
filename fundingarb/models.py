"""Domain models and venue metadata."""

from dataclasses import dataclass

HOURS_PER_YEAR = 8760

# Base-tier taker fees as a fraction of notional. Check your own fee tier.
TAKER_FEES = {
    "binance": 0.0004,
    "bybit": 0.00055,
    "gate": 0.0005,
    "bitget": 0.0006,
    "mexc": 0.0006,
    "hyperliquid": 0.00035,
    "paradex": 0.0,
    "kucoin": 0.0006,
    "htx": 0.0006,
    "dydx": 0.0005,
    "lighter": 0.0,
    "aster": 0.0004,
    "extended": 0.00035,
    "backpack": 0.0005,
    "pacifica": 0.0004,
    "phemex": 0.0006,
    "orderly": 0.0003,  # base fee; apps built on Orderly add their own on top
    "blofin": 0.0006,
}

PAIRS = [
    "BTC", "ETH", "SOL", "AVAX", "LINK", "XRP", "BNB", "DOGE", "ARB", "OP",
    "SUI", "APT", "SEI", "TIA", "INJ", "NEAR", "AAVE", "UNI", "PEPE", "WIF",
    "JTO", "ADA", "DOT", "ATOM", "FIL", "RENDER", "STX", "PENDLE", "ENA",
]


@dataclass(frozen=True)
class FundingRate:
    venue: str
    pair: str
    rate: float  # fraction of notional per interval, e.g. 0.0001 = 0.01%
    interval_hours: float

    @property
    def apr(self) -> float:
        """Simple annualized rate. Venues pay on different schedules, so raw
        rates are not comparable until they are on a common time base."""
        return self.rate * HOURS_PER_YEAR / self.interval_hours


@dataclass(frozen=True)
class Opportunity:
    """Delta-neutral pair: long the low-funding venue, short the high one."""

    pair: str
    long: FundingRate
    short: FundingRate

    @property
    def spread_apr(self) -> float:
        return self.short.apr - self.long.apr

    @property
    def round_trip_cost(self) -> float:
        """Taker fees to open and close both legs, as a fraction of notional."""
        return 2 * (TAKER_FEES[self.long.venue] + TAKER_FEES[self.short.venue])

    @property
    def breakeven_days(self) -> float:
        """Days the current spread must persist to pay back fees."""
        if self.spread_apr <= 0:
            return float("inf")
        return self.round_trip_cost / (self.spread_apr / 365)

    def net_return(self, days: float) -> float:
        """Return on one leg's notional if the spread holds for `days`."""
        return self.spread_apr * days / 365 - self.round_trip_cost
