"""Execute half-step, deliberate short-window and recovery cases, then export tables."""

import argparse
import json
from pathlib import Path
import sys
import threading
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from loom.contract import identity, write_json
from loom.export import liberty
from loom.native import executable, provider
from loom.pipeline import run
from loom.source import Catalog
from scripts.verify_reference import verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grid", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("Choose a new extended qualification directory")
    args.output.mkdir(parents=True)
    baseline = json.loads((args.grid / "report.json").read_bytes())
    catalog, native = Catalog(), executable()
    provider_record = provider(native)
    results = []
    for arc in ("inv-a", "nand-a", "nand-b"):
        for corner in ("ff", "tt", "ss"):
            spec = dict(
                arc=arc,
                corner=corner,
                slew_ps=80,
                load_ff=10,
                profile="refined",
                scope="point",
            )
            admitted = dict(
                id=str(uuid.uuid4()),
                specification=spec,
                implementation=identity(),
                source_sha256=catalog.sha256,
                provider=provider_record,
            )
            folder = args.output / (arc + "-" + corner)
            report = run(folder, admitted, catalog, native, threading.Event())
            reconciliation = verify(folder)
            case = report["cases"][0]
            previous = next(
                row
                for row in baseline["cases"]
                if all(
                    row["specification"][name] == spec[name]
                    for name in ("arc", "corner", "slew_ps", "load_ff")
                )
            )
            changes = {}
            for metric in (
                "delay_fall_ps",
                "delay_rise_ps",
                "transition_fall_ps",
                "transition_rise_ps",
            ):
                delta = abs(case["metrics"][metric] - previous["metrics"][metric])
                bound = max(0.1, 0.01 * abs(previous["metrics"][metric]))
                if delta > bound:
                    raise ValueError(
                        f"Refinement gate failed: {arc}/{corner}/{metric}: {delta}>{bound}"
                    )
                changes[metric] = dict(absolute_difference_ps=delta, bound_ps=bound)
            results.append(
                dict(
                    arc=arc, corner=corner, changes=changes, independent=reconciliation
                )
            )
            print(f"Refinement {arc}/{corner} passed", flush=True)
    failures = []
    for name, profile in (("short-window", "short-window"), ("recovery", "standard")):
        spec = dict(
            arc="inv-a",
            corner="tt",
            slew_ps=80,
            load_ff=10,
            profile=profile,
            scope="point",
        )
        admitted = dict(
            id=str(uuid.uuid4()),
            specification=spec,
            implementation=identity(),
            source_sha256=catalog.sha256,
            provider=provider_record,
        )
        folder = args.output / name
        report = run(folder, admitted, catalog, native, threading.Event())
        if report["accepted"] != (name == "recovery"):
            raise ValueError(
                "Expected short-window rejection followed by successful recovery"
            )
        failures.append(
            dict(
                name=name,
                independent=verify(folder),
                accepted=report["accepted"],
                native_exit=report["cases"][0]["native"]["exit_code"],
            )
        )
    exports = args.grid / "liberty"
    exports.mkdir(exist_ok=True)
    for corner in ("ff", "tt", "ss"):
        (exports / (corner + ".lib")).write_bytes(liberty(baseline, corner))
    result = dict(
        passed=True,
        predeclared_refinement_bound="Each of four edge metrics: max(0.1 ps, 1% of standard value), nine prespecified 80 ps / 10 fF points",
        refinement=results,
        failure_recovery=failures,
        scope="Timestep sensitivity at nine points, not process convergence or silicon validation",
    )
    write_json(args.output / "qualification.json", result)
    print(
        json.dumps(
            {
                "passed": True,
                "refinement_points": len(results),
                "failure_recovery_cases": len(failures),
            }
        )
    )


if __name__ == "__main__":
    main()
