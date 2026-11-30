"""Corrupt isolated evidence copies and require the independent verifier to reject."""

import argparse
import copy
import json
from pathlib import Path
import shutil
import tempfile

from verify_reference import verify
from verify_liberty import verify as verify_tables


def write(path, value):
    path.write_text(json.dumps(value) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    original = json.loads((args.run / "report.json").read_bytes())
    mutations = [
        ("empty-method-inventory", lambda r: r["implementation"].update(files={})),
        ("wrong-source", lambda r: r.update(source_sha256="0" * 64)),
        ("missing-case", lambda r: r["cases"].pop()),
        (
            "duplicate-case",
            lambda r: r["cases"].__setitem__(0, copy.deepcopy(r["cases"][1])),
        ),
        ("wrong-delay", lambda r: r["cases"][0]["metrics"].update(delay_fall_ps=999)),
        (
            "wrong-energy",
            lambda r: r["cases"][0]["metrics"].update(delivered_energy_fj=-999),
        ),
        (
            "wrong-display",
            lambda r: r["cases"][0]["display"]["rows"][0].__setitem__(2, 999),
        ),
        (
            "wrong-threshold",
            lambda r: r["cases"][0]["thresholds_s"]["input-rise"].update({"50": 0}),
        ),
        (
            "wrong-native-measure",
            lambda r: r["cases"][0]["native_measures"].update(delay_rise_ps=999),
        ),
        ("wrong-acceptance", lambda r: r.update(accepted=False)),
        ("wrong-step", lambda r: r["cases"][0].update(maximum_step_s=1e-9)),
        ("wrong-corner", lambda r: r["cases"][0]["condition"].update(voltage_v=5)),
    ]
    results = []
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary) / "evidence"
        shutil.copytree(args.run, directory)
        for name, mutate in mutations:
            report = copy.deepcopy(original)
            mutate(report)
            write(directory / "report.json", report)
            # Rebind case JSON so numerical mutations are not merely caught by
            # disagreement between duplicate report/result records.
            for case in report["cases"]:
                write(directory / case["id"] / "result.json", case)
            try:
                verify(directory)
            except ValueError as error:
                results.append({"name": name, "rejected": True, "reason": str(error)})
            else:
                raise ValueError("Oracle accepted mutation: " + name)
            for case in original["cases"]:
                write(directory / case["id"] / "result.json", case)
        write(directory / "report.json", original)
        waveform = directory / original["cases"][0]["id"] / "waveform.raw.gz"
        raw = waveform.read_bytes()
        waveform.write_bytes(raw[:-8])
        try:
            verify(directory)
        except ValueError as error:
            results.append(
                {
                    "name": "truncated-native-archive",
                    "rejected": True,
                    "reason": str(error),
                }
            )
        else:
            raise ValueError("Oracle accepted truncated archive")
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary)
        originals = {
            name: (args.run / "liberty" / name).read_text()
            for name in ("ff.lib", "tt.lib", "ss.lib")
        }
        for name, before, after in (
            (
                "duplicate-liberty-pin",
                "pin (A) { direction : input; }",
                "pin (A) { direction : input; } pin (A) { direction : input; }",
            ),
            (
                "duplicate-liberty-cell",
                "cell (sky130_fd_sc_hd__nand2_1)",
                "cell (sky130_fd_sc_hd__inv_1)",
            ),
            ("duplicate-related-pin", 'related_pin : "B";', 'related_pin : "A";'),
            (
                "wrong-liberty-threshold",
                "input_threshold_pct_rise : 50;",
                "input_threshold_pct_rise : 49;",
            ),
            ("wrong-liberty-time-unit", 'time_unit : "1ns";', 'time_unit : "1ps";'),
            (
                "wrong-liberty-load-axis",
                'index_2 ("0.003, 0.01, 0.03");',
                'index_2 ("3, 10, 30");',
            ),
        ):
            for filename, raw in originals.items():
                (folder / filename).write_text(raw, encoding="utf-8")
            path = folder / "tt.lib"
            raw = path.read_text()
            if before not in raw:
                raise ValueError("Liberty mutation did not target a real field")
            path.write_text(raw.replace(before, after), encoding="utf-8")
            try:
                verify_tables(original, folder)
            except ValueError as error:
                results.append({"name": name, "rejected": True, "reason": str(error)})
            else:
                raise ValueError("Oracle accepted Liberty mutation: " + name)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    write(
        args.output,
        {
            "passed": True,
            "mutations": results,
            "scope": "Isolated copied evidence only; original runs are untouched",
        },
    )
    print(json.dumps({"passed": True, "rejected_mutations": len(results)}))


if __name__ == "__main__":
    main()
