"""Discover Yahoo options widgets through the published API and bundled app."""

from openbb_core.api.rest_api import app
from openbb_core.app.route_iter import iter_api_routes
from openbb_platform_api.service.widgets_service import get_widgets_json

from openbb_yfinance import DERIVATIVES_INSTALLED
from openbb_yfinance.utils.apps import build_yfinance_apps


def test_options_routes_and_dashboard_agree():
    schema = app.openapi()
    catalog = get_widgets_json(True, schema, [], app=app)
    layout_ids = {
        item["i"]
        for dashboard in build_yfinance_apps()
        for tab in dashboard["tabs"].values()
        for item in tab["layout"]
    }
    paths = [r.path for r in iter_api_routes(app.router) if "GET" in r.methods]
    root = "/api/v1/yfinance/derivatives/options"
    selector = f"{root}/get_tickers"
    assert paths.count(selector) == 1
    selectors = set()
    for view in (
        "term_structure",
        "stats",
        "smile",
        "surface",
        "straddle",
        "strangle",
        "spreads",
    ):
        widget_id = f"yfinance_derivatives_options_{view}_custom_obb"
        assert widget_id in layout_ids
        widget = catalog[widget_id]
        assert "/" + widget["endpoint"].lstrip("/") == f"{root}/{view}"
        assert paths.count(f"{root}/{view}") == 1
        for param in widget["params"]:
            if param.get("optionsEndpoint", "").endswith("/get_tickers"):
                assert "/" + param["optionsEndpoint"].lstrip("/") == selector
                assert param["optionsParams"]["symbol"] == "$symbol"
                selectors.update(param["optionsParams"])
    assert {"expiry_list", "strike_list"} <= selectors

    standalone_chain = "yfinance_derivatives_options_chains_custom_obb"
    canonical_chain = "derivatives_options_chains_yfinance_obb"
    active, inactive = (
        (canonical_chain, standalone_chain)
        if DERIVATIVES_INSTALLED
        else (standalone_chain, canonical_chain)
    )
    assert active in layout_ids and active in catalog
    assert inactive not in layout_ids and inactive not in catalog
    for command in ("options/chains", "futures/curve", "futures/historical"):
        assert paths.count(f"/api/v1/yfinance/derivatives/{command}") == int(
            not DERIVATIVES_INSTALLED
        )
        assert paths.count(f"/api/v1/derivatives/{command}") == int(
            DERIVATIVES_INSTALLED
        )


if __name__ == "__main__":
    test_options_routes_and_dashboard_agree()
    print("PASS: Yahoo Options dashboard and installed routes agree")
