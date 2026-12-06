"""The real SDK constructor must take more than 50 symbols (it refused, and the feed died)."""

from app.feeds import _build_client


def test_real_sdk_client_takes_more_than_fifty_symbols():
    symbols = [f"S{i}" for i in range(500)]
    client = _build_client("x" * 20, "us", symbols)  # constructs only; nothing connects
    assert client._symbols == symbols
