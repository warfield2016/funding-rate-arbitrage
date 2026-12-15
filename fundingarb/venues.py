"""Public funding rate endpoints. No API keys required.

Each venue has a pure `parse_*` function (unit tested) and a thin fetcher.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable

import aiohttp

from .models import PAIRS, FundingRate

log = logging.getLogger(__name__)

HYPERLIQUID_VENUES = {"HlPerp": "hyperliquid", "BinPerp": "binance", "BybitPerp": "bybit"}


def normalize_symbol(raw: str) -> str:
    """'SOLUSDT' -> 'SOL', 'ETH_USDT' -> 'ETH', 'kPEPE' -> 'PEPE'."""
    s = raw.strip()
    # Hyperliquid lists low-priced tokens in units of 1000 with a 'k' prefix.
    if len(s) > 1 and s[0] == "k" and s[1].isupper():
        s = s[1:]
    s = s.upper().replace("_", "")
    for quote in ("USDT", "USDC", "USD"):
        if s.endswith(quote) and len(s) > len(quote):
            return s[: -len(quote)]
    return s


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


def _get(url: str, parse: Callable) -> Callable[[aiohttp.ClientSession], Awaitable[list[FundingRate]]]:
    async def fetch(session: aiohttp.ClientSession) -> list[FundingRate]:
        async with session.get(url) as resp:
            resp.raise_for_status()
            return parse(await resp.json())

    return fetch


async def _hyperliquid(session: aiohttp.ClientSession) -> list[FundingRate]:
    async with session.post("https://api.hyperliquid.xyz/info", json={"type": "predictedFundings"}) as resp:
        resp.raise_for_status()
        return parse_hyperliquid(await resp.json())


SOURCES = {
    "hyperliquid": _hyperliquid,
    "paradex": _get("https://api.prod.paradex.trade/v1/markets/summary?market=ALL", parse_paradex),
    "gate": _get("https://api.gateio.ws/api/v4/futures/usdt/contracts", parse_gate),
    "bitget": _get(
        "https://api.bitget.com/api/v2/mix/market/current-fund-rate?productType=USDT-FUTURES", parse_bitget
    ),
    "mexc": _get("https://contract.mexc.com/api/v1/contract/funding_rate", parse_mexc),
}


async def fetch_all(pairs: list[str] = PAIRS, timeout: float = 25) -> tuple[list[FundingRate], dict[str, str]]:
    """Query every source in parallel. One venue failing never blocks the rest.

    Returns (rates, errors by source).
    """
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=timeout)) as session:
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
