# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
"""Download daily adjusted closes from a local V5 dashboard API."""
import argparse
from contextlib import nullcontext
import csv
from datetime import date
import json
import math
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlencode, urlsplit
from urllib.request import build_opener, HTTPRedirectHandler, ProxyHandler

SYMBOLS = "XLB XLC XLE XLF XLI XLK XLP XLRE XLU XLV XLY".split()
START, END = "2016-01-01", "2025-12-31"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def download(api):
    origin = urlsplit(api)
    if (origin.scheme not in ("http", "https") or
            origin.hostname not in ("127.0.0.1", "localhost", "::1") or
            origin.username is not None or origin.path not in ("", "/") or
            origin.query or origin.fragment):
        raise ValueError("Use a loopback HTTP(S) origin without credentials or API path.")
    opener = build_opener(ProxyHandler({}), NoRedirect())
    rows = []
    for symbol in SYMBOLS:
        query = urlencode(dict(symbol=symbol, start_date=START, end_date=END,
                               interval="1d", auto_adjust="false"))
        url = api.rstrip("/") + "/api/v1/yfinance/equity/historical?" + query
        with opener.open(url, timeout=90) as response:
            payload = json.load(response)
        if not isinstance(payload, dict) or not isinstance(payload.get("results"), list):
            raise ValueError(f"{symbol}: expected an API results array")
        prices = {}
        seen = set()
        for row in payload["results"]:
            if not isinstance(row, dict) or row.get("symbol") != symbol:
                raise ValueError(f"{symbol}: unexpected historical row")
            day = date.fromisoformat(row["date"]).isoformat()
            if not START <= day <= END or day in seen:
                raise ValueError(f"{symbol}: duplicate or out-of-range date {day}")
            seen.add(day)
            value = row["adjusted_close"]
            if value is None:
                continue
            if type(value) not in (int, float) or not math.isfinite(value) or value <= 0:
                raise ValueError(f"{symbol}: invalid adjusted close on {day}")
            prices[day] = value
        if not prices:
            raise ValueError(f"{symbol}: no usable prices")
        print(f"{symbol}: {len(prices)} rows, {min(prices)} to {max(prices)}, "
              f"{len(seen) - len(prices)} nulls skipped", file=sys.stderr)
        rows.extend((symbol, day, prices[day]) for day in sorted(prices))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("api", help="compose or local dashboard API origin including port")
    parser.add_argument("output", type=Path, help="New CSV file or - for stdout")
    args = parser.parse_args()
    try:
        stdout = args.output == Path("-")
        if not stdout and args.output.exists():
            parser.error("Choose a new CSV path. Output exists.")
        if args.api == "compose":
            if stdout:
                parser.error("Choose a new CSV path for compose.")
            # Execute inside the private API service. No ports or container files needed.
            data = subprocess.check_output(
                ["docker", "compose", "exec", "-T", "openbq-api", "python", "-I", "-",
                 "http://127.0.0.1:6900", "-"], input=Path(__file__).read_bytes())
            with args.output.open("xb") as stream:
                stream.write(data)
            return
        rows = download(args.api)
        with nullcontext(sys.stdout) if stdout else args.output.open("x", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(("symbol", "date", "adjusted_close"))
            writer.writerows(rows)
    except (OSError, subprocess.CalledProcessError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
