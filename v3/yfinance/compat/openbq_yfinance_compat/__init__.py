# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
"""Register only the models and paths used by existing OpenBQ dashboards and clients."""


def add_models(provider):
    from .prices import HistoricalFetcher, QuoteFetcher
    from .statements import BalanceFetcher, CashFetcher, IncomeFetcher

    additions = {
        "YfinanceEquityHistorical": HistoricalFetcher,
        "YfinanceEquityQuote": QuoteFetcher,
        "YfinanceFuturesHistorical": HistoricalFetcher,
        "YfinanceIncomeStatement": IncomeFetcher,
        "YfinanceBalanceSheet": BalanceFetcher,
        "YfinanceCashFlowStatement": CashFetcher,
    }
    collisions = provider.fetcher_dict.keys() & additions.keys()
    if collisions:
        raise RuntimeError(
            f"Yahoo compatibility models already registered: {sorted(collisions)}"
        )
    provider.fetcher_dict.update(additions)


def add_routes(router):
    from . import equity, fundamental, futures

    for group in (equity, fundamental, futures):
        router.include_router(group.router)
