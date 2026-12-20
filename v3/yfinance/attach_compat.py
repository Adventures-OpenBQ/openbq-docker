# Copyright 2026 SecretoftheUniverse.com LLC. SPDX-License-Identifier: Apache-2.0
"""Attach the dashboard routes to the two entry points owned by the upstream wheel."""

import json
from hashlib import sha256
from importlib.metadata import distribution, version
from pathlib import Path
from tempfile import NamedTemporaryFile

provider = distribution("openbb-yfinance")
if provider.version != "2.1.0" or version("openbq-yfinance-compat") != "1.0.2":
    raise RuntimeError(
        "Review dashboard route attachment for this provider/adapter version"
    )

hooks = (
    (
        "__init__.py",
        "d382d212a6474db894964febc729e55669fc65b30cf2bd0b82d9fa2ad8c8bc3b",
        "add_models",
        "yfinance_provider",
    ),
    (
        "yfinance_router.py",
        "e6121ed2a427f125111393c2074d25a54a9887e5a480fdde80a42ed97ec25d83",
        "add_routes",
        "router",
    ),
)
overlay = Path(__file__).with_name("options-discovery")
files = json.loads((overlay / "files.json").read_text())
attachments = {name: (digest, register, target) for name, digest, register, target in hooks}
changes = []
for filename in sorted(files.keys() | attachments.keys()):
    path = provider.locate_file(f"openbb_yfinance/{filename}")
    installed = path.read_bytes()
    content = installed
    hook = b""
    if filename in attachments:
        expected, register, target = attachments[filename]
        hook = (
            f"\n# OpenBQ dashboard compatibility attachment\n"
            f"from openbq_yfinance_compat import {register}\n{register}({target})\n"
        ).encode()
        content = installed.removesuffix(hook)
    digest = sha256(content).hexdigest()
    if filename in files:
        hashes = files[filename]
        if digest not in (hashes["original"], hashes["patched"]):
            raise RuntimeError(f"Unexpected upstream contents in {filename}")
        content = (overlay / filename).read_bytes()
        if sha256(content).hexdigest() != hashes["patched"]:
            raise RuntimeError(f"Unexpected options discovery overlay in {filename}")
    elif digest != expected:
        raise RuntimeError(f"Unexpected upstream contents in {filename}")
    if content + hook != installed:
        changes.append((path, content + hook))

# The equity screener exposes bundled presets in directory enumeration order.
# Apply only the reviewed comprehension change, preserving users' preset lookup.
presets = provider.locate_file("openbb_yfinance/utils/screener_presets.py")
installed = presets.read_bytes()
original = "6dd0983ca4f36a3cfd05d16698bcb7569951b88701beec74ab69f657edcf5af8"
patched = "100950e3298cfe0d73dc5307bcc45aa2cba598236493918f7ff18f1d4b3ea74f"
if sha256(installed).hexdigest() != patched:
    if sha256(installed).hexdigest() != original:
        raise RuntimeError("Unexpected upstream bundled preset discovery")
    content = installed.replace(
        b"for filepath in _DEFAULT_PRESETS_DIR.iterdir()\n",
        b"for filepath in sorted(_DEFAULT_PRESETS_DIR.iterdir())\n",
    )
    if sha256(content).hexdigest() != patched:
        raise RuntimeError("Unexpected bundled preset ordering patch")
    changes.append((presets, content))

# Danglewood 2.1.0 ignores the advertised IPO symbol and limit, and drops
# the SDK's Symbol index. Guard both sides of the local provider repair.
ipo = provider.locate_file("openbb_yfinance/models/calendar_ipo.py")
installed = ipo.read_bytes()
original = "e62854e3981754dd68966d15f02b9f523b0fb2555bf99d4578806056b0ad60bb"
patched = "d7ef8fd8b846c68e9eec3da8c6cf1d6597e3b1908664adcbdc3af09eb503f204"
if sha256(installed).hexdigest() != patched:
    if sha256(installed).hexdigest() != original:
        raise RuntimeError("Unexpected upstream Yahoo IPO calendar")
    content = installed.replace(
        b'''        df = Calendars(
            start=query.start_date, end=query.end_date
        ).get_ipo_info_calendar()
        if df is None or df.empty:
            raise EmptyDataError()
        return df.to_dict("records")''',
        b'''        from yfinance.calendars import CalendarQuery

        ticker = (query.symbol or "").strip().upper()
        limit = min(100, max(1, query.limit or 100))

        class IpoCalendar(Calendars):
            def _get_data(self, calendar_type, query, **options):
                # Keep Yahoo's three alternative dates together under the ticker condition.
                if ticker:
                    match = CalendarQuery("eq", ["ticker", ticker])
                    query = CalendarQuery("and", [query, match])
                return super()._get_data(calendar_type=calendar_type, query=query, **options)

        df = IpoCalendar(
            start=query.start_date, end=query.end_date
        ).get_ipo_info_calendar(limit=limit)
        if df is None or df.empty:
            raise EmptyDataError()
        if df.index.name == "Symbol" and "Symbol" not in df.columns:
            df = df.reset_index()
        if ticker:
            if "Symbol" not in df.columns:
                raise EmptyDataError()
            df = df[df["Symbol"].astype("string").str.upper() == ticker]
            if df.empty:
                raise EmptyDataError()
        return df.head(limit).to_dict("records")''',
    )
    if sha256(content).hexdigest() != patched:
        raise RuntimeError("Unexpected Yahoo IPO calendar patch")
    changes.append((ipo, content))

for path, content in changes:
    # A local resolver may hard-link a wheel from its cache into the environment.
    # Replace the installed inode so attaching here also preserves that cache.
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(content)
        replacement = Path(temp.name)
    replacement.chmod(path.stat().st_mode)
    replacement.replace(path)
