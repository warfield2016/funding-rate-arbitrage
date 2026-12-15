"""The website repeats the Python logic in JavaScript. Both must agree."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from fundingarb import venues
from fundingarb.analysis import find_opportunities
from fundingarb.models import PAIRS, TAKER_FEES

from test_fundingarb import NEW_VENUES

# These exchanges refuse requests from a web page.
PYTHON_ONLY = {"mexc", "kucoin", "htx", "aster", "extended", "backpack", "phemex"}
DOCS = Path(__file__).resolve().parents[1] / "docs"
PAYLOADS = {
    "hyperliquid": [
        ["BTC", [["HlPerp", {"fundingRate": "0.0000125", "fundingIntervalHours": 1}],
                 ["BinPerp", {"fundingRate": "0.0001", "fundingIntervalHours": 8}], ["BybitPerp", None]]],
        ["kPEPE", [["HlPerp", {"fundingRate": "-0.00005", "fundingIntervalHours": 1}],
                   ["BybitPerp", {"fundingRate": "0.00002", "fundingIntervalHours": 4}]]],
        ["SOL", [["BinPerp", {"fundingRate": "0.0002"}], ["Other", {"fundingRate": "9"}]]],
    ],
    "paradex": {"results": [{"symbol": "BTC-USD-PERP", "funding_rate": "-0.0003"},
                            {"symbol": "BTC-USD-100000-C", "funding_rate": "5"},
                            {"symbol": "SOL-USD-PERP", "funding_rate": ""}]},
    "gate": [{"name": "SOL_USDT", "funding_rate": "-0.0004", "funding_interval": 14400, "in_delisting": False},
             {"name": "ETH_USDT", "funding_rate": "0.01", "funding_interval": 28800, "in_delisting": True}],
    "bitget": {"data": [{"symbol": "PEPEUSDT", "fundingRate": "0.0003", "fundingRateInterval": "8"},
                        {"symbol": "ETHUSDT", "fundingRate": "0.0001", "fundingRateInterval": ""}]},
}
# Every parser takes a list of responses.
PAYLOADS = {source: [data] for source, data in PAYLOADS.items()} | {
    venue: responses for venue, (_, responses, _) in NEW_VENUES.items() if venue not in PYTHON_ONLY
}
SCRIPT = """
import { PARSERS, findOpportunities, PAIRS, TAKER_FEES } from "./scanner.mjs";
let raw = ""; for await (const chunk of process.stdin) raw += chunk;
const payloads = JSON.parse(raw);
const rates = Object.entries(payloads).flatMap(([source, data]) => PARSERS[source](...data));
console.log(JSON.stringify({ PAIRS, TAKER_FEES, rates: rates.map((r) => [r.venue, r.pair, r.apr]), found: findOpportunities(rates).map(
  (o) => [o.pair, o.long.venue, o.short.venue, o.spread, o.cost, o.breakevenDays]) }));
"""


@pytest.mark.skipif(not shutil.which("node"), reason="needs Node.js")
def test_website_matches_python():
    run = subprocess.run(["node", "--input-type=module", "-e", SCRIPT], cwd=DOCS, input=json.dumps(PAYLOADS),
                         capture_output=True, text=True, check=True)
    site = json.loads(run.stdout)
    rates = [r for source, data in PAYLOADS.items() for r in getattr(venues, f"parse_{source}")(*data)]
    expected = find_opportunities(rates)

    assert site["PAIRS"] == PAIRS
    assert site["TAKER_FEES"] == {k: v for k, v in TAKER_FEES.items() if k not in PYTHON_ONLY}
    assert [row[:2] for row in site["rates"]] == [[r.venue, r.pair] for r in rates]
    assert [row[2] for row in site["rates"]] == pytest.approx([r.apr for r in rates])
    assert len(expected) == 3
    assert [row[:3] for row in site["found"]] == [[o.pair, o.long.venue, o.short.venue] for o in expected]
    for row, o in zip(site["found"], expected):
        assert row[3:] == pytest.approx([o.spread_apr, o.round_trip_cost, o.breakeven_days])
