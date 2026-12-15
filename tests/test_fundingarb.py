import pytest

from fundingarb.analysis import find_opportunities, venue_stats
from fundingarb.models import PAIRS, TAKER_FEES, FundingRate
from fundingarb.venues import (
    HYPERLIQUID_VENUES,
    SOURCES,
    normalize_symbol,
    parse_bitget,
    parse_gate,
    parse_hyperliquid,
    parse_mexc,
    parse_paradex,
)


@pytest.mark.parametrize(
    "raw, expected",
    [("SOLUSDT", "SOL"), ("ETH_USDT", "ETH"), ("kPEPE", "PEPE"), ("BTC", "BTC"), ("USDT", "USDT")],
)
def test_normalize_symbol(raw, expected):
    assert normalize_symbol(raw) == expected


def test_hourly_and_8h_rates_share_one_time_base():
    hourly = FundingRate("hyperliquid", "BTC", 0.0000125, 1)
    eight_hour = FundingRate("binance", "BTC", 0.0001, 8)
    assert hourly.apr == pytest.approx(eight_hour.apr) == pytest.approx(0.1095)


def test_paradex_skips_options_and_uses_8h_period():
    data = {
        "results": [
            {"symbol": "ETH-USD-PERP", "funding_rate": "0.0001"},
            {"symbol": "ETH-USD-15DEC26-1200-C", "funding_rate": "0.5"},
            {"symbol": "ETH-USD", "funding_rate": ""},
        ]
    }
    (rate,) = parse_paradex(data)
    assert (rate.pair, rate.interval_hours) == ("ETH", 8)
    assert rate.apr == pytest.approx(0.1095)


def test_hyperliquid_maps_venues_and_ignores_unknown_or_empty():
    data = [
        [
            "kPEPE",
            [
                ["HlPerp", {"fundingRate": "0.00001", "fundingIntervalHours": 1}],
                ["BinPerp", {"fundingRate": "0.00005", "fundingIntervalHours": 4}],
                ["BybitPerp", None],
                ["OtherPerp", {"fundingRate": "1"}],
            ],
        ]
    ]
    rates = parse_hyperliquid(data)
    assert [(r.venue, r.pair, r.interval_hours) for r in rates] == [("hyperliquid", "PEPE", 1), ("binance", "PEPE", 4)]


def test_gate_bitget_mexc_parsers():
    (gate,) = parse_gate(
        [
            {"name": "BTC_USDT", "funding_rate": "0.0001", "funding_interval": 28800},
            {"name": "OLD_USDT", "funding_rate": "0.1", "funding_interval": 28800, "in_delisting": True},
        ]
    )
    (bitget,) = parse_bitget({"data": [{"symbol": "BTCUSDT", "fundingRate": "0.0001", "fundingRateInterval": "8"}]})
    (mexc,) = parse_mexc(
        {
            "data": [
                {"symbol": "BTC_USDT", "fundingRate": 0.0001, "collectCycle": 8},
                {"symbol": "BTC_USD", "fundingRate": 0.2, "collectCycle": 8},
            ]
        }
    )
    for rate in (gate, bitget, mexc):
        assert (rate.pair, rate.interval_hours) == ("BTC", 8)


def test_opportunity_goes_long_low_and_short_high():
    rates = [
        FundingRate("binance", "SOL", 0.0001, 8),
        FundingRate("bybit", "SOL", -0.0002, 8),
        FundingRate("gate", "SOL", 0.0, 8),
        FundingRate("gate", "ONLYONE", 0.01, 8),
    ]
    (best,) = find_opportunities(rates)
    assert (best.long.venue, best.short.venue) == ("bybit", "binance")
    assert best.spread_apr == pytest.approx(0.0003 * 1095)


def test_breakeven_pays_back_exactly_the_fees():
    (best,) = find_opportunities(
        [FundingRate("binance", "SOL", 0.0001, 8), FundingRate("bybit", "SOL", -0.0002, 8)]
    )
    assert best.round_trip_cost == pytest.approx(2 * (0.0004 + 0.00055))
    assert best.net_return(best.breakeven_days) == pytest.approx(0)
    assert best.net_return(1) < 0 < best.net_return(30)


def test_min_spread_filter_and_stats():
    rates = [FundingRate("binance", "BTC", 0.0001, 8), FundingRate("bybit", "BTC", 0.00009, 8)]
    assert find_opportunities(rates, min_spread_apr=0.05) == []
    assert venue_stats(rates)["binance"]["positive_share"] == 1


def test_every_venue_has_a_fee():
    assert set(HYPERLIQUID_VENUES.values()) | set(SOURCES) <= set(TAKER_FEES)
    assert len(PAIRS) == len(set(PAIRS))
