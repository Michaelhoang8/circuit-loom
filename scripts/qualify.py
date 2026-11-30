"""Execute the real standard 81-point transistor-level characterization grid."""

import argparse
import json
from pathlib import Path
import sys
import threading
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from loom.contract import identity
from loom.native import executable, provider
from loom.pipeline import run
from loom.source import Catalog


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Choose a new output directory")
    catalog, native = Catalog(), executable()
    admitted = {
        "id": str(uuid.uuid4()),
        "specification": {
            "arc": "inv-a",
            "corner": "tt",
            "slew_ps": 80,
            "load_ff": 10,
            "profile": "standard",
            "scope": "grid",
        },
        "implementation": identity(),
        "source_sha256": catalog.sha256,
        "provider": provider(native),
    }

    def progress(done, total, key):
        if done % 9 == 0:
            print(f"{done}/{total}: {key}", flush=True)

    report = run(args.output, admitted, catalog, native, threading.Event(), progress)
    print(
        json.dumps(
            {
                "id": report["id"],
                "accepted": report["accepted"],
                "cases": len(report["cases"]),
                "failures": [
                    {"id": row["id"], "failures": row["failures"]}
                    for row in report["cases"]
                    if not row["accepted"]
                ],
            }
        )
    )
    if not report["accepted"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
