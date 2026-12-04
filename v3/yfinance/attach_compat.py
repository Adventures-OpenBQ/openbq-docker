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

for path, content in changes:
    # A local resolver may hard-link a wheel from its cache into the environment.
    # Replace the installed inode so attaching here also preserves that cache.
    with NamedTemporaryFile(dir=path.parent, delete=False) as temp:
        temp.write(content)
        replacement = Path(temp.name)
    replacement.chmod(path.stat().st_mode)
    replacement.replace(path)
