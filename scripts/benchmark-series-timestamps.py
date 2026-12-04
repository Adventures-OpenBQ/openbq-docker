# Copyright 2026 SecretoftheUniverse.com LLC. Licensed under the Apache License, Version 2.0.
# SPDX-License-Identifier: Apache-2.0
"""Fixed-work history-join CPU comparison; no provider or q connections."""
import argparse
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import time
import types

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "live-grid/app/series.py"


def load(source, name):
    module = types.ModuleType(name)
    sys.modules[name] = module
    exec(compile(source, name, "exec"), vars(module))
    return module


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-ref", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--current-ref", help="Use a committed candidate, or the same ref for A/A controls")
    args = parser.parse_args()
    revision = subprocess.check_output(
        ["git", "rev-parse", "--verify", args.baseline_ref+"^{commit}"], cwd=ROOT, text=True
    ).strip()
    baseline = subprocess.check_output(["git", "show", revision+":"+SOURCE], cwd=ROOT, text=True)
    current_ref = None
    if args.current_ref:
        current_ref = subprocess.check_output(
            ["git", "rev-parse", "--verify", args.current_ref+"^{commit}"], cwd=ROOT, text=True
        ).strip()
        current = subprocess.check_output(["git", "show", current_ref+":"+SOURCE], cwd=ROOT, text=True)
    else:
        current = (ROOT/SOURCE).read_text()
    modules = {"baseline": load(baseline, "series_baseline"),
               "current": load(current, "series_current")}
    observations = []
    for count in (2000, 8000):
        for shape in ("strings", "datetime", "native", "aware", "native_string_tail"):
            start = datetime(2025, 1, 1)
            dates = [start+timedelta(minutes=i) for i in range(count)]
            if shape in ("native", "native_string_tail"):
                dates = [pd.Timestamp(value) for value in dates]
            elif shape == "aware":
                dates = [pd.Timestamp(value, tz="UTC") for value in dates]
            elif shape == "strings":
                dates = [value.isoformat() for value in dates]
            if shape == "native_string_tail":
                dates[-1] = dates[-1].isoformat()
            rows = [{"date": value, "open": 1., "high": 2., "low": 0.,
                     "close": 1., "volume": 3., "vwap": None} for value in dates]
            boundary = start+timedelta(minutes=count-5)
            ticks = [{"date": boundary}, {"date": boundary+timedelta(minutes=8)}]
            expected = modules["baseline"].stitch(rows, ticks, boundary)
            for module in modules.values():
                cache = getattr(module, "_iso_datetime", None)
                if cache is not None:
                    cache.cache_clear()
                module.stitch(rows, ticks, boundary)  # One untimed warm-up.
            for trial in range(6):
                order = list(modules) if trial % 2 == 0 else list(reversed(modules))
                for variant in order:
                    function = modules[variant].stitch
                    began = time.thread_time_ns()
                    for _ in range(12):
                        actual = function(rows, ticks, boundary)
                    elapsed = (time.thread_time_ns()-began)/1e6
                    assert len(actual) == len(expected)
                    assert all(a is b for a, b in zip(actual, expected))
                    observations.append(dict(rows=count, shape=shape, trial=trial,
                                             variant=variant, calls=12, cpuMs=elapsed))
    summary = {}
    for count in (2000, 8000):
        for shape in ("strings", "datetime", "native", "aware", "native_string_tail"):
            medians = {variant: statistics.median(
                row["cpuMs"] for row in observations
                if row["rows"] == count and row["shape"] == shape and row["variant"] == variant
            ) for variant in modules}
            summary[f"{count}-{shape}"] = dict(
                medians=medians, ratio=medians["current"]/medians["baseline"])
    result = dict(
        method="Six alternating pairs/shape/size,12 calls/observation,one discarded warm-up. "
               "Full baseline/current modules; exact original-row identity parity outside timing. "
               "Thread CPU component measurement, not end-to-end latency or chart capacity.",
        baselineCommit=revision, currentCommit=current_ref, sourceSha256={
            "baseline": hashlib.sha256(baseline.encode()).hexdigest(),
            "current": hashlib.sha256(current.encode()).hexdigest()},
        harnessSha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        python=platform.python_version(), pandas=pd.__version__,
        pythonHashSeed=os.environ.get("PYTHONHASHSEED"),
        collectedUtc=datetime.now(timezone.utc).isoformat(),
        observations=observations, summary=summary)
    args.output.write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
