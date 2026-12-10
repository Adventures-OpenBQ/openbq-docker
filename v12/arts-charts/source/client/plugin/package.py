# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Business Source License 1.1.
# SPDX-License-Identifier: BUSL-1.1
"""Build an installable workspace package with reproducible ZIP metadata.

Stages the files as <out>/package/<id>/<version>/ (the layout FINOS's plugin_check reads), writes the
package checksum into the staged plugin.json, then zips the staged files.
"""
from base64 import urlsafe_b64encode
from hashlib import sha256
from pathlib import Path
from shutil import rmtree
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo
import json
import sys

client = Path(__file__).resolve().parents[1]
MANIFEST = "plugin.json"


def checksum(files: dict[str, bytes]) -> str:
    """FINOS's package checksum: sorted `path\\0sha256hex\\n` lines for every file except plugin.json, base64url without padding."""
    lines = "".join(f"{p}\0{sha256(files[p]).hexdigest()}\n" for p in sorted(files) if p != MANIFEST)
    return "sha256-" + urlsafe_b64encode(sha256(lines.encode()).digest()).decode().rstrip("=")


def build(build_dir: Path, out_dir: Path) -> Path:
    manifest = json.loads((client / "plugin" / MANIFEST).read_text())
    others = {p.name: p.read_bytes() for p in [build_dir / "entry.js", build_dir / "entry.css",
              client / "LICENSE", client / "THIRD_PARTY_NOTICES.md", client / "ARTS_CHARTS_TERMS.md"]}
    manifest["checksum"] = checksum(others)
    files = {MANIFEST: (json.dumps(manifest, indent=2) + "\n").encode(), **others}
    stage = out_dir / "package" / manifest["id"] / manifest["version"]
    rmtree(stage.parent, ignore_errors=True)
    stage.mkdir(parents=True)
    archive = out_dir / f"{manifest['id']}-{manifest['version']}.zip"
    with ZipFile(archive, "w") as package:
        for name, data in files.items():
            (stage / name).write_bytes(data)
            info = ZipInfo(name)
            info.external_attr = 0o100644 << 16
            package.writestr(info, data, compress_type=ZIP_DEFLATED)
    return archive


if __name__ == "__main__":
    print(build(Path(sys.argv[1]) if len(sys.argv) > 1 else client / "dist/plugin",
                Path(sys.argv[2]) if len(sys.argv) > 2 else client / "dist"))
