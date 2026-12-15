import pytest

from fundingarb.analysis import find_opportunities, venue_stats
from fundingarb.models import PAIRS, TAKER_FEES, FundingRate
from fundingarb.venues import (
    HYPERLIQUID_VENUES,
    SOURCES,
    normalize_symbol,
    parse_aster,
    parse_backpack,
    parse_bitget,
    parse_blofin,
    parse_dydx,
    parse_extended,
    parse_gate,
    parse_htx,
    parse_hyperliquid,
    parse_kucoin,
    parse_lighter,
    parse_mexc,
    parse_orderly,
    parse_pacifica,
    parse_paradex,
    parse_phemex,
)


@pytest.mark.parametrize(
    "raw, expected",
    [("SOLUSDT", "SOL"), ("ETH_USDT", "ETH"), ("kPEPE", "PEPE"), ("BTC", "BTC"), ("USDT", "USDT"),
     ("1000PEPEUSDT", "PEPE"), ("BTC-USD", "BTC"), ("XBT", "BTC"), ("1000", "1000")],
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


# Each case holds one good row, then rows the parser must drop.
NEW_VENUES = {
    "kucoin": (parse_kucoin, [{"data": [
        {"baseCurrency": "XBT", "quoteCurrency": "USDT", "status": "Open", "fundingFeeRate": 0.0001,
         "fundingRateGranularity": 28800000},
        {"baseCurrency": "XBT", "quoteCurrency": "USD", "status": "Open", "fundingFeeRate": 9,
         "fundingRateGranularity": 28800000},
        {"baseCurrency": "ETH", "quoteCurrency": "USDT", "status": "Open", "fundingFeeRate": 9,
         "fundingRateGranularity": None}]}], 8),
    "htx": (parse_htx, [
        {"data": [{"contract_code": "BTC-USDT", "funding_rate": "0.0001"},
                  {"contract_code": "ETH-USDT", "funding_rate": None},
                  {"contract_code": "OLD-USDT", "funding_rate": "9"}]},
        {"data": [{"contract_code": "BTC-USDT", "contract_status": 1, "settlement_period": "4"},
                  {"contract_code": "ETH-USDT", "contract_status": 1, "settlement_period": "8"},
                  {"contract_code": "OLD-USDT", "contract_status": 0, "settlement_period": "8"}]}], 4),
    "dydx": (parse_dydx, [{"markets": {
        "BTC-USD": {"ticker": "BTC-USD", "status": "ACTIVE", "nextFundingRate": "0.0001"},
        "OLD-USD": {"ticker": "OLD-USD", "status": "FINAL_SETTLEMENT", "nextFundingRate": "9"}}}], 1),
    "lighter": (parse_lighter, [{"funding_rates": [
        {"exchange": "lighter", "symbol": "BTC", "rate": 0.0001},
        {"exchange": "binance", "symbol": "BTC", "rate": 9}]}], 8),
    "aster": (parse_aster, [
        [{"symbol": "BTCUSDT", "lastFundingRate": "0.0001"}, {"symbol": "BTCUSD", "lastFundingRate": "9"},
         {"symbol": "NEWUSDT", "lastFundingRate": "9"}],
        [{"symbol": "BTCUSDT", "fundingIntervalHours": 4}, {"symbol": "BTCUSD", "fundingIntervalHours": 2}]], 4),
    "extended": (parse_extended, [{"data": [
        {"name": "BTC-USD", "status": "ACTIVE", "type": "PERPETUAL", "marketStats": {"fundingRate": "0.0001"}},
        {"name": "ETH-USD", "status": "ACTIVE", "type": "SPOT", "marketStats": {"fundingRate": "9"}},
        {"name": "OLD-USD", "status": "DELISTED", "type": "PERPETUAL", "marketStats": {"fundingRate": "9"}}]}], 1),
    "backpack": (parse_backpack, [
        [{"symbol": "BTC_USDC_PERP", "fundingRate": "0.0001"}, {"symbol": "BTC_USDC", "fundingRate": "9"}],
        [{"symbol": "BTC_USDC_PERP", "marketType": "PERP", "fundingInterval": 3600000},
         {"symbol": "BTC_USDC", "marketType": "SPOT", "fundingInterval": 28800000}]], 1),
    "pacifica": (parse_pacifica, [{"data": [
        {"symbol": "BTC", "instrument_type": "perpetual", "next_funding_rate": "0.0001"},
        {"symbol": "SOL", "instrument_type": "spot", "next_funding_rate": "9"}]}], 1),
    "phemex": (parse_phemex, [
        {"result": [{"symbol": "BTCUSDT", "fundingRateRr": "0.0001"}, {"symbol": "ANTUSDT", "fundingRateRr": "9"}]},
        {"data": {"perpProductsV2": [
            {"symbol": "BTCUSDT", "status": "Listed", "quoteCurrency": "USDT", "fundingInterval": 14400},
            {"symbol": "ANTUSDT", "status": "Delisted", "quoteCurrency": "USDT", "fundingInterval": 28800}]}}], 4),
    "orderly": (parse_orderly, [
        {"data": {"rows": [{"symbol": "PERP_BTC_USDC", "est_funding_rate": 0.0001},
                           {"symbol": "PERP_NEW_USDC", "est_funding_rate": 9}]}},
        {"data": {"rows": [{"symbol": "PERP_BTC_USDC", "status": "ACTIVE", "funding_period": 8}]}}], 8),
    "blofin": (parse_blofin, [{"data": [
        {"instId": "BTC-USDT", "fundingRate": "0.0001", "fundingInterval": "4", "fundingIntervalUnit": "hour"},
        {"instId": "BTC-USDC", "fundingRate": "9", "fundingInterval": "8", "fundingIntervalUnit": "hour"}]}], 4),
}


@pytest.mark.parametrize("venue", NEW_VENUES)
def test_venue_parsers_use_the_published_interval_and_drop_bad_rows(venue):
    parse, responses, hours = NEW_VENUES[venue]
    (rate,) = parse(*responses)
    assert rate == FundingRate(venue, "BTC", 0.0001, hours)


def test_covers_18_exchanges():
    assert len(set(HYPERLIQUID_VENUES.values()) | set(SOURCES)) == 18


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
    assert set(HYPERLIQUID_VENUES.values()) | set(SOURCES) == set(TAKER_FEES)
    assert len(PAIRS) == len(set(PAIRS))
