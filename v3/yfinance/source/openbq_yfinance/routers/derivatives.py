# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
"""Yahoo's standard option chain on its own route, while openbb-derivatives is not installed.

With openbb-derivatives installed, the same fetcher is registered as the standard OptionsChains
model and served by that extension on /derivatives/options/chains?provider=yfinance, so this
route is not mounted. This is the rule the OpenBB provider packages follow.
"""
from openbb_core.app.model.command_context import CommandContext
from openbb_core.app.model.obbject import OBBject
from openbb_core.app.provider_interface import ExtraParams, ProviderChoices, StandardParams
from openbb_core.app.query import Query
from openbb_core.app.router import Router
from openbq_yfinance.models.standard_chains import DERIVATIVES_INSTALLED, STANDARD_CHAINS_ALIAS

router = Router(prefix='/derivatives', description='Yahoo Finance derivatives data.')

if not DERIVATIVES_INSTALLED:

    @router.command(model=STANDARD_CHAINS_ALIAS, path='/options/chains')
    async def options_chains(
        cc: CommandContext,
        provider_choices: ProviderChoices,
        standard_params: StandardParams,
        extra_params: ExtraParams,
    ) -> OBBject:
        """Get every expiration of a symbol's option chain in OpenBB's standard chains shape."""
        return await OBBject.from_query(Query(**locals()))
