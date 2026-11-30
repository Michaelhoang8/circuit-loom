"""Independent NumPy reconciliation of native ASCII SPICE artifacts.

No loom imports. This verifies saved numerical evidence, not transistor-model
physics or silicon accuracy. Native .measure and exported sample interpolation
share the same ngspice solution; they are not independent circuit simulators.
"""

import argparse
import gzip
import hashlib
import io
import itertools
import json
from pathlib import Path
import re

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
METHOD = {
    f"loom/{name}.py"
    for name in (
        "contract",
        "source",
        "analysis",
        "native",
        "pipeline",
        "store",
        "service",
        "worker",
        "export",
        "guardian",
    )
}
CORNERS = {"ff": (1.95, -40), "tt": (1.8, 25), "ss": (1.6, 100)}
METRICS = ("delay_fall_ps", "delay_rise_ps", "transition_fall_ps", "transition_rise_ps")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode()


def key(spec):
    return f"{spec['arc']}-{spec['corner']}-{spec['slew_ps']}ps-{spec['load_ff']}ff-{spec['profile']}"


def binding(directory, artifact, filename, maximum):
    require(artifact["file"] == filename, "Unexpected native artifact name")
    raw = (directory / filename).read_bytes()
    require(
        len(raw) == artifact["bytes"] and sha(raw) == artifact["sha256"],
        "Native compressed bytes changed",
    )
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        decoded = stream.read(maximum + 1)
    require(
        len(decoded) <= maximum
        and len(decoded) == artifact["decoded_bytes"]
        and sha(decoded) == artifact["decoded_sha256"],
        "Native decoded bytes changed",
    )
    return decoded


def decode_wave(raw):
    header, body = raw.decode("ascii").replace("\r\n", "\n").split("Values:\n", 1)
    require("Flags: real" in header, "Expected real transient samples")
    names = re.findall(
        r"^\s*(\d+)\s+(\S+)\s+\S+\s*$", header.split("Variables:\n")[1], re.M
    )
    require(
        names == [("0", "time"), ("1", "v(a)"), ("2", "v(y)"), ("3", "i(vdd)")],
        "Native vector inventory differs",
    )
    count = int(re.search(r"No\. Points:\s*(\d+)", header)[1])
    require(100 <= count <= 40000, "Native point count outside bounds")
    tokens = body.split()
    require(len(tokens) == count * 5, "Native sample count mismatch")
    matrix = np.asarray(tokens, dtype=np.float64).reshape(count, 5)
    require(np.isfinite(matrix).all(), "Nonfinite native sample")
    require(
        np.array_equal(matrix[:, 0], np.arange(count)), "Native sample indices differ"
    )
    rows = matrix[:, 1:]
    require(
        rows[0, 0] == 0 and np.all(np.diff(rows[:, 0]) > 0), "Nonmonotonic sample time"
    )
    return rows


def edges(rows, voltage):
    result = {}
    for name, column, upward, start, end in (
        ("input-rise", 1, True, 0.9e-9, 3.5e-9),
        ("output-fall", 2, False, 0.9e-9, 3.5e-9),
        ("input-fall", 1, False, 3.9e-9, 7.5e-9),
        ("output-rise", 2, True, 3.9e-9, 7.5e-9),
    ):
        values = rows[:, column]
        result[name] = {}
        for pct in (10, 50, 90):
            threshold = pct * voltage / 100
            indices = np.flatnonzero(
                (values[:-1] < threshold) & (values[1:] >= threshold)
                if upward
                else (values[:-1] > threshold) & (values[1:] <= threshold)
            )
            t = rows[indices, 0] + (threshold - values[indices]) / (
                values[indices + 1] - values[indices]
            ) * (rows[indices + 1, 0] - rows[indices, 0])
            t = t[(t >= start) & (t <= end)]
            require(len(t) == 1, "Required unique edge absent")
            result[name][str(pct)] = float(t[0])
    return result


def verify(directory):
    directory = Path(directory)
    report_bytes = (directory / "report.json").read_bytes()
    report = json.loads(report_bytes)
    require(
        report["schema"] == "circuit-characterization/v1", "Unexpected report schema"
    )
    method = report["implementation"]
    require(
        set(method["files"]) == METHOD
        and sha(canonical(method["files"])) == method["sha256"],
        "Method inventory mismatch",
    )
    for path, digest in method["files"].items():
        require(
            sha((ROOT / path).read_bytes().replace(b"\r\n", b"\n")) == digest,
            "Method source changed",
        )
    source_raw = (ROOT / "sources/sky130/manifest.json").read_bytes()
    source = json.loads(source_raw)
    require(sha(source_raw) == report["source_sha256"], "Source manifest mismatch")
    expected_sources = {
        "pr/LICENSE",
        "hd/LICENSE",
        *[
            f"hd/cells/{cell}/sky130_fd_sc_hd__{cell}_1.spice"
            for cell in ("inv", "nand2")
        ],
        *[
            f"pr/cells/{device}/sky130_fd_pr__{device}__{suffix}"
            for device in ("nfet_01v8", "pfet_01v8_hvt")
            for suffix in (
                "ff.pm3.spice",
                "tt.pm3.spice",
                "ss.pm3.spice",
                "mismatch.corner.spice",
            )
        ],
    }
    require(
        len(source["files"]) == 12
        and {entry["file"] for entry in source["files"]} == expected_sources,
        "Source file inventory mismatch",
    )
    for entry in source["files"]:
        original = (ROOT / "sources/sky130" / entry["file"]).read_bytes()
        require(
            len(original) == entry["bytes"] and sha(original) == entry["sha256"],
            "Pinned source bytes changed",
        )
        require(
            (directory / "models" / entry["file"]).read_bytes() == original,
            "Materialized model differs from publisher",
        )
    provider = report["provider"]
    require(
        provider["version"] == "47"
        and provider["files"]
        and provider["sha256"] == sha(canonical(provider["files"])),
        "Native provider identity mismatch",
    )
    request = json.loads((directory / "request.json").read_bytes())
    require(
        all(
            request[name] == report[name]
            for name in (
                "id",
                "specification",
                "implementation",
                "source_sha256",
                "provider",
            )
        ),
        "Report/admission mismatch",
    )
    spec = report["specification"]
    expected = (
        {
            key(
                dict(
                    arc=arc,
                    corner=corner,
                    slew_ps=slew,
                    load_ff=load,
                    profile="standard",
                )
            )
            for arc, corner, slew, load in itertools.product(
                ("inv-a", "nand-a", "nand-b"), CORNERS, (20, 80, 200), (3, 10, 30)
            )
        }
        if spec["scope"] == "grid"
        else {key(spec)}
    )
    require(
        len(report["cases"]) == len(expected)
        and {row["id"] for row in report["cases"]} == expected,
        "Case inventory missing/duplicate",
    )
    max_delay_delta, max_energy_delta, sample_count = 0.0, 0.0, 0
    accepted = []
    for case in report["cases"]:
        require(key(case["specification"]) == case["id"], "Case key/spec mismatch")
        stage = directory / case["id"]
        require(
            json.loads((stage / "result.json").read_bytes()) == case,
            "Case/report bytes disagree",
        )
        artifacts = case["artifacts"]
        for filename, field in (
            ("simulation.cir", "deck_sha256"),
            ("driver.cir", "driver_sha256"),
            ("native-exit.json", "exit_sha256"),
        ):
            require(
                sha((stage / filename).read_bytes()) == artifacts[field],
                "Native input/exit binding mismatch",
            )
        exit_record = json.loads((stage / "native-exit.json").read_bytes())
        require(
            exit_record["reaped"] is True
            and exit_record["exit_code"] == 0
            and case["native"]["reaped"] is True
            and case["native"]["exit_code"] == 0
            and case["native"]["pid"] == exit_record["pid"],
            "Native child did not finish cleanly",
        )
        s = case["specification"]
        voltage, temperature = CORNERS[s["corner"]]
        require(
            case["condition"] == {"voltage_v": voltage, "temperature_c": temperature},
            "Corner conditions differ",
        )
        maximum_step = min(5e-12, s["slew_ps"] * 1e-12 / 0.8 / 16) * (
            0.5 if s["profile"] == "refined" else 1
        )
        stop = 1.05e-9 if s["profile"] == "short-window" else 8e-9
        require(
            case["maximum_step_s"] == maximum_step and case["requested_stop_s"] == stop,
            "Requested timing differs",
        )
        deck = (stage / "simulation.cir").read_text(encoding="ascii")
        require(
            f".temp {temperature}\n" in deck
            and f"Vdd vdd 0 {voltage}\n" in deck
            and f"Cload y 0 {s['load_ff']}f\n" in deck,
            "Deck load/corner differs",
        )
        tran = next(
            line for line in deck.splitlines() if line.startswith(".tran ")
        ).split()
        require(
            np.allclose(
                list(map(float, tran[1:])),
                [maximum_step, stop, 0, maximum_step],
                rtol=2e-15,
                atol=1e-30,
            ),
            "Deck timestep differs",
        )
        cell = "inv" if s["arc"] == "inv-a" else "nand2"
        nodes = {"inv-a": "a", "nand-a": "a vdd", "nand-b": "vdd a"}[s["arc"]]
        require(
            f"Xcell {nodes} 0 0 vdd vdd y sky130_fd_sc_hd__{cell}_1\n" in deck,
            "Cell/pin connection differs",
        )
        include = {
            line.split('"')[1]
            for line in deck.splitlines()
            if line.startswith(".include ")
        }
        expected_include = {
            f"../models/hd/cells/{cell}/sky130_fd_sc_hd__{cell}_1.spice",
            *[
                f"../models/pr/cells/{device}/sky130_fd_pr__{device}__{suffix}"
                for device in ("nfet_01v8", "pfet_01v8_hvt")
                for suffix in ("mismatch.corner.spice", s["corner"] + ".pm3.spice")
            ],
        }
        require(include == expected_include, "Deck model dependency selection differs")
        rows = decode_wave(
            binding(stage, artifacts["waveform"], "waveform.raw.gz", 4_000_000)
        )
        log = binding(stage, artifacts["log"], "native.log.gz", 2_000_000).decode(
            "utf-8", errors="replace"
        )
        require(
            len(rows) == case["rows"]
            and abs(rows[-1, 0] - stop) < 1e-20
            and case["duration_s"] == rows[-1, 0],
            "Sample count/duration differs",
        )
        require(
            np.max(np.diff(rows[:, 0])) <= maximum_step * (1 + 1e-9),
            "Native step exceeds request",
        )
        stride = max(1, len(rows) // 2400)
        shown = rows[::stride]
        if not np.array_equal(shown[-1], rows[-1]):
            shown = np.vstack((shown, rows[-1]))
        require(
            case["display"]["stride"] == stride
            and np.array_equal(shown, case["display"]["rows"]),
            "Displayed samples do not match raw solution",
        )
        sample_count += len(rows)
        if s["profile"] == "short-window":
            require(
                case["accepted"] is False
                and case["metrics"] is None
                and case["thresholds_s"] is None
                and case["failures"],
                "Incomplete waveform must withhold metrics",
            )
            accepted.append(False)
            continue
        crossed = edges(rows, voltage)
        for name, levels in crossed.items():
            for pct, value in levels.items():
                require(
                    abs(value - case["thresholds_s"][name][pct]) < 1e-21,
                    "Stored threshold differs",
                )
        pairs = (
            ("output-fall", "50", "input-rise", "50"),
            ("output-rise", "50", "input-fall", "50"),
            ("output-fall", "10", "output-fall", "90"),
            ("output-rise", "90", "output-rise", "10"),
        )
        for metric, (a, pa, b, pb) in zip(METRICS, pairs):
            value = (crossed[a][pa] - crossed[b][pb]) * 1e12
            delta = abs(value - case["metrics"][metric])
            max_delay_delta = max(max_delay_delta, delta)
            require(delta < 1e-8 and 0 < value < 2000, "Stored edge metric differs")
            native = re.search(
                rf"^{metric.removesuffix('_ps')}\s*=\s*([-+0-9.eE]+)", log, re.M
            )
            require(native is not None, "Native measurement missing")
            measured = float(native[1]) * 1e12
            require(
                abs(value - measured) <= max(0.001, abs(measured) * 1e-5)
                and measured == case["native_measures"][metric],
                "Native measurement differs",
            )
        for name, a, b in (
            ("input_rise_ps", "input-rise", 1),
            ("input_fall_ps", "input-fall", -1),
        ):
            measured = (crossed[a]["90"] - crossed[a]["10"]) * 1e12 * b
            require(
                abs(measured - s["slew_ps"]) < 1e-5
                and abs(measured - case["metrics"][name]) < 1e-8,
                "Input slew differs",
            )
        for name, when, target in (
            ("low_settled_v", 3.5e-9, 0),
            ("high_settled_v", 7.5e-9, voltage),
        ):
            value = float(np.interp(when, rows[:, 0], rows[:, 2]))
            require(
                abs(value - target) <= 0.02 * voltage
                and abs(value - case["metrics"][name]) < 1e-10,
                "Rail settling differs",
            )
        energy = float(np.trapezoid(-voltage * rows[:, 3], x=rows[:, 0])) * 1e15
        delta = abs(energy - case["metrics"]["delivered_energy_fj"])
        max_energy_delta = max(max_energy_delta, delta)
        require(delta < 1e-8, "Supply-energy integration differs")
        require(
            case["accepted"] is True and case["failures"] == [],
            "Complete passing point mislabeled",
        )
        accepted.append(True)
    require(report["accepted"] is all(accepted), "Aggregate acceptance differs")
    return {
        "passed": True,
        "report_sha256": sha(report_bytes),
        "implementation_sha256": method["sha256"],
        "source_sha256": report["source_sha256"],
        "cases": len(expected),
        "raw_samples": sample_count,
        "accepted_cases": sum(accepted),
        "max_threshold_metric_difference_ps": max_delay_delta,
        "max_energy_difference_fj": max_energy_delta,
        "scope": "Independent source/admission/raw-byte/display binding, NumPy threshold interpolation and trapezoid integration, native .measure, settling and timestep reconciliation. No application imports; not independent transistor physics or silicon validation.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = verify(args.run)
    result["verifier_sha256_lf"] = sha(
        Path(__file__).read_bytes().replace(b"\r\n", b"\n")
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
