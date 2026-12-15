"""Public funding rate endpoints. No API keys required.

Each venue has a pure `parse_*` function (unit tested) and a thin fetcher. Some
venues publish the rate and its payment interval on separate endpoints. Their
parsers take both responses and skip any symbol whose interval is unknown.
"""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable

import aiohttp

from .models import PAIRS, FundingRate

log = logging.getLogger(__name__)

# Some exchanges reject requests without a user agent.
HEADERS = {"User-Agent": "fundingarb/0.2"}

HYPERLIQUID_VENUES = {"HlPerp": "hyperliquid", "BinPerp": "binance", "BybitPerp": "bybit"}


def normalize_symbol(raw: str) -> str:
    """'SOLUSDT' -> 'SOL', 'ETH_USDT' -> 'ETH', 'kPEPE' and '1000PEPE' -> 'PEPE'."""
    s = raw.strip()
    # Hyperliquid lists low-priced tokens in units of 1000 with a 'k' prefix.
    if len(s) > 1 and s[0] == "k" and s[1].isupper():
        s = s[1:]
    s = re.sub(r"^1000+(?=[A-Z])", "", s.upper().replace("_", "").replace("-", ""))
    for quote in ("USDT", "USDC", "USD"):
        if s.endswith(quote) and len(s) > len(quote):
            s = s[: -len(quote)]
            break
    return "BTC" if s == "XBT" else s


def parse_hyperliquid(data: list) -> list[FundingRate]:
    """`predictedFundings` covers Hyperliquid, Binance and Bybit in one call."""
    rates = []
    for coin, venues in data:
        for name, info in venues:
            if name in HYPERLIQUID_VENUES and info:
                rates.append(
                    FundingRate(
                        HYPERLIQUID_VENUES[name],
                        normalize_symbol(coin),
                        float(info["fundingRate"]),
                        float(info.get("fundingIntervalHours", 8)),
                    )
                )
    return rates


def parse_paradex(data: dict) -> list[FundingRate]:
    """Perps only: the same endpoint also returns thousands of options.

    Funding accrues continuously, but the quoted rate covers 8 hours.
    """
    suffix = "-USD-PERP"
    return [
        FundingRate("paradex", normalize_symbol(m["symbol"].removesuffix(suffix)), float(m["funding_rate"]), 8)
        for m in data["results"]
        if m["symbol"].endswith(suffix) and m.get("funding_rate")
    ]


def parse_gate(data: list) -> list[FundingRate]:
    return [
        FundingRate("gate", normalize_symbol(c["name"]), float(c["funding_rate"]), c["funding_interval"] / 3600)
        for c in data
        if not c.get("in_delisting") and c.get("funding_interval")
    ]


def parse_bitget(data: dict) -> list[FundingRate]:
    return [
        FundingRate("bitget", normalize_symbol(i["symbol"]), float(i["fundingRate"]), float(i["fundingRateInterval"]))
        for i in data["data"]
        if i.get("fundingRate") and i.get("fundingRateInterval")
    ]


def parse_mexc(data: dict) -> list[FundingRate]:
    return [
        FundingRate("mexc", normalize_symbol(i["symbol"]), float(i["fundingRate"]), float(i["collectCycle"]))
        for i in data["data"]
        if i["symbol"].endswith("_USDT") and i.get("collectCycle")
    ]


def parse_kucoin(data: dict) -> list[FundingRate]:
    """Intervals are in milliseconds. Bitcoin is listed as XBT."""
    return [
        FundingRate(
            "kucoin",
            normalize_symbol(c["baseCurrency"]),
            float(c["fundingFeeRate"]),
            c["fundingRateGranularity"] / 3_600_000,
        )
        for c in data["data"]
        if c["quoteCurrency"] == "USDT"
        and c["status"] == "Open"
        and c.get("fundingFeeRate") is not None
        and c.get("fundingRateGranularity")
    ]


def parse_htx(funding: dict, contracts: dict) -> list[FundingRate]:
    hours = {
        c["contract_code"]: float(c["settlement_period"])
        for c in contracts["data"]
        if c["contract_status"] == 1 and c.get("settlement_period")
    }
    return [
        FundingRate("htx", normalize_symbol(f["contract_code"]), float(f["funding_rate"]), hours[f["contract_code"]])
        for f in funding["data"]
        if f.get("funding_rate") and f["contract_code"] in hours
    ]


def parse_dydx(data: dict) -> list[FundingRate]:
    """dYdX pays every hour. Settled markets stay in the response."""
    return [
        FundingRate("dydx", normalize_symbol(m["ticker"]), float(m["nextFundingRate"]), 1)
        for m in data["markets"].values()
        if m["status"] == "ACTIVE" and m.get("nextFundingRate")
    ]


def parse_lighter(data: dict) -> list[FundingRate]:
    """Lighter pays hourly but quotes this rate over 8 hours, and repeats other
    exchanges' rates in the same list."""
    return [
        FundingRate("lighter", normalize_symbol(f["symbol"]), float(f["rate"]), 8)
        for f in data["funding_rates"]
        if f["exchange"] == "lighter"
    ]


def parse_aster(premium: list, info: list) -> list[FundingRate]:
    hours = {i["symbol"]: float(i["fundingIntervalHours"]) for i in info if i.get("fundingIntervalHours")}
    return [
        FundingRate("aster", normalize_symbol(p["symbol"]), float(p["lastFundingRate"]), hours[p["symbol"]])
        for p in premium
        if p["symbol"].endswith("USDT") and p.get("lastFundingRate") and p["symbol"] in hours
    ]


def parse_extended(data: dict) -> list[FundingRate]:
    """Extended pays every hour."""
    return [
        FundingRate("extended", normalize_symbol(m["name"]), float(m["marketStats"]["fundingRate"]), 1)
        for m in data["data"]
        if m["status"] == "ACTIVE" and m["type"] == "PERPETUAL" and m["marketStats"].get("fundingRate")
    ]


def parse_backpack(prices: list, markets: list) -> list[FundingRate]:
    hours = {
        m["symbol"]: m["fundingInterval"] / 3_600_000
        for m in markets
        if m["marketType"] == "PERP" and m.get("fundingInterval")
    }
    return [
        FundingRate(
            "backpack", normalize_symbol(p["symbol"].removesuffix("_PERP")), float(p["fundingRate"]), hours[p["symbol"]]
        )
        for p in prices
        if p.get("fundingRate") and p["symbol"] in hours
    ]


def parse_pacifica(data: dict) -> list[FundingRate]:
    """Pacifica pays every hour. `next_funding_rate` is the current estimate."""
    return [
        FundingRate("pacifica", normalize_symbol(m["symbol"]), float(m["next_funding_rate"]), 1)
        for m in data["data"]
        if m["instrument_type"] == "perpetual" and m.get("next_funding_rate")
    ]


def parse_phemex(tickers: dict, products: dict) -> list[FundingRate]:
    """Intervals are in seconds. Delisted contracts stay in both responses."""
    hours = {
        p["symbol"]: p["fundingInterval"] / 3600
        for p in products["data"]["perpProductsV2"]
        if p["status"] == "Listed" and p["quoteCurrency"] == "USDT" and p.get("fundingInterval")
    }
    return [
        FundingRate("phemex", normalize_symbol(t["symbol"]), float(t["fundingRateRr"]), hours[t["symbol"]])
        for t in tickers["result"]
        if t.get("fundingRateRr") and t["symbol"] in hours
    ]


def parse_orderly(funding: dict, info: dict) -> list[FundingRate]:
    hours = {
        m["symbol"]: float(m["funding_period"])
        for m in info["data"]["rows"]
        if m["status"] == "ACTIVE" and m.get("funding_period")
    }
    return [
        FundingRate(
            "orderly", normalize_symbol(f["symbol"].removeprefix("PERP_")), float(f["est_funding_rate"]), hours[f["symbol"]]
        )
        for f in funding["data"]["rows"]
        if f.get("est_funding_rate") is not None and f["symbol"] in hours
    ]


def parse_blofin(data: dict) -> list[FundingRate]:
    return [
        FundingRate("blofin", normalize_symbol(i["instId"]), float(i["fundingRate"]), float(i["fundingInterval"]))
        for i in data["data"]
        if i["instId"].endswith("-USDT")
        and i.get("fundingRate")
        and i.get("fundingInterval")
        and i.get("fundingIntervalUnit") == "hour"
    ]


async def _json(session: aiohttp.ClientSession, url: str):
    async with session.get(url) as resp:
        resp.raise_for_status()
        # HTX labels its JSON as text/plain, so the content type is not checked.
        return await resp.json(content_type=None)


def _get(parse: Callable, *urls: str) -> Callable[[aiohttp.ClientSession], Awaitable[list[FundingRate]]]:
    async def fetch(session: aiohttp.ClientSession) -> list[FundingRate]:
        return parse(*await asyncio.gather(*(_json(session, url) for url in urls)))

    return fetch


async def _hyperliquid(session: aiohttp.ClientSession) -> list[FundingRate]:
    async with session.post("https://api.hyperliquid.xyz/info", json={"type": "predictedFundings"}) as resp:
        resp.raise_for_status()
        return parse_hyperliquid(await resp.json())


SOURCES = {
    "hyperliquid": _hyperliquid,
    "paradex": _get(parse_paradex, "https://api.prod.paradex.trade/v1/markets/summary?market=ALL"),
    "gate": _get(parse_gate, "https://api.gateio.ws/api/v4/futures/usdt/contracts"),
    "bitget": _get(
        parse_bitget, "https://api.bitget.com/api/v2/mix/market/current-fund-rate?productType=USDT-FUTURES"
    ),
    "mexc": _get(parse_mexc, "https://contract.mexc.com/api/v1/contract/funding_rate"),
    "kucoin": _get(parse_kucoin, "https://api-futures.kucoin.com/api/v1/contracts/active"),
    "htx": _get(
        parse_htx,
        "https://api.hbdm.com/linear-swap-api/v1/swap_batch_funding_rate",
        "https://api.hbdm.com/linear-swap-api/v1/swap_contract_info?business_type=swap",
    ),
    "dydx": _get(parse_dydx, "https://indexer.dydx.trade/v4/perpetualMarkets"),
    "lighter": _get(parse_lighter, "https://mainnet.zklighter.elliot.ai/api/v1/funding-rates"),
    "aster": _get(
        parse_aster,
        "https://fapi.asterdex.com/fapi/v1/premiumIndex",
        "https://fapi.asterdex.com/fapi/v1/fundingInfo",
    ),
    "extended": _get(parse_extended, "https://api.starknet.extended.exchange/api/v1/info/markets"),
    "backpack": _get(
        parse_backpack,
        "https://api.backpack.exchange/api/v1/markPrices",
        "https://api.backpack.exchange/api/v1/markets",
    ),
    "pacifica": _get(parse_pacifica, "https://api.pacifica.fi/api/v1/info"),
    "phemex": _get(
        parse_phemex,
        "https://api.phemex.com/md/v3/ticker/24hr/all",
        "https://api.phemex.com/public/products",
    ),
    "orderly": _get(
        parse_orderly,
        "https://api-evm.orderly.org/v1/public/funding_rates",
        "https://api-evm.orderly.org/v1/public/info",
    ),
    "blofin": _get(parse_blofin, "https://openapi.blofin.com/api/v1/market/funding-rate"),
}


async def fetch_all(pairs: list[str] = PAIRS, timeout: float = 25) -> tuple[list[FundingRate], dict[str, str]]:
    """Query every source in parallel. One venue failing never blocks the rest.

    Returns (rates, errors by source).
    """
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout), headers=HEADERS) as session:
        results = await asyncio.gather(*(fetch(session) for fetch in SOURCES.values()), return_exceptions=True)

    wanted = set(pairs)
    rates: list[FundingRate] = []
    errors: dict[str, str] = {}
    for source, result in zip(SOURCES, results):
        if isinstance(result, BaseException):
            errors[source] = repr(result)
            log.warning("%s failed: %r", source, result)
        else:
            rates.extend(r for r in result if r.pair in wanted)
    return rates, errors
