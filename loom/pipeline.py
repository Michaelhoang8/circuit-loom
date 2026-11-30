"""Declared slew/load/corner experiment, native evidence and publication gates."""

import gzip
from pathlib import Path
import platform

from .analysis import qualify, read_raw
from .contract import (
    ARCS,
    CORNERS,
    identity,
    now,
    point_key,
    points,
    sha,
    write_json,
)
from .native import execute, provider, Cancelled

LOADED_METHOD = identity()


def deck(value):
    cell, pin = ARCS[value["arc"]]
    corner = CORNERS[value["corner"]]
    voltage, temperature = corner["voltage_v"], corner["temperature_c"]
    transition = value["slew_ps"] * 1e-12 / 0.8
    step = min(5e-12, transition / 16) * (0.5 if value["profile"] == "refined" else 1)
    stop = 1.05e-9 if value["profile"] == "short-window" else 8e-9
    lines = [
        "Circuit Loom bounded SKY130 characterization",
        ".option scale=1e-6 reltol=1e-5 abstol=1e-13 vntol=1e-7",
        f".temp {temperature}",
    ]
    for device in ("nfet_01v8", "pfet_01v8_hvt"):
        for suffix in ("mismatch.corner.spice", value["corner"] + ".pm3.spice"):
            lines.append(
                f'.include "../models/pr/cells/{device}/sky130_fd_pr__{device}__{suffix}"'
            )
    lines.extend(
        [
            f'.include "../models/hd/cells/{cell}/sky130_fd_sc_hd__{cell}_1.spice"',
            f"Vdd vdd 0 {voltage}",
            f"Vin a 0 PWL(0 0 1n 0 {1e-9 + transition:.16g} {voltage} 4n {voltage} {4e-9 + transition:.16g} 0 8n 0)",
        ]
    )
    if cell == "inv":
        lines.append("Xcell a 0 0 vdd vdd y sky130_fd_sc_hd__inv_1")
    else:
        nodes = "a vdd" if pin == "A" else "vdd a"
        lines.append(f"Xcell {nodes} 0 0 vdd vdd y sky130_fd_sc_hd__nand2_1")
    lines.extend(
        [
            f"Cload y 0 {value['load_ff']}f",
            f".tran {step:.16g} {stop:.16g} 0 {step:.16g}",
        ]
    )
    for name, source, source_direction, target, target_direction, first, second in (
        ("delay_fall", "a", "RISE", "y", "FALL", 0.5, 0.5),
        ("delay_rise", "a", "FALL", "y", "RISE", 0.5, 0.5),
        ("transition_fall", "y", "FALL", "y", "FALL", 0.9, 0.1),
        ("transition_rise", "y", "RISE", "y", "RISE", 0.1, 0.9),
    ):
        lines.append(
            f".measure tran {name} TRIG v({source}) VAL={first * voltage:.16g} {source_direction}=1 TARG v({target}) VAL={second * voltage:.16g} {target_direction}=1"
        )
    lines.extend([".end", ""])
    driver = """* Native batch driver; no user-provided SPICE commands.
.control
set ngbehavior=hsa
set num_threads=1
set noaskquit
set filetype=ascii
set numdgt=15
set measdgt=15
source simulation.cir
run
write waveform.raw v(a) v(y) i(vdd)
quit
.endc
.end
"""
    return "\n".join(lines), driver, step, stop


def compress(path):
    raw = path.read_bytes()
    compressed = gzip.compress(raw, compresslevel=9, mtime=0)
    destination = path.with_suffix(path.suffix + ".gz")
    destination.write_bytes(compressed)
    path.unlink()
    return {
        "file": destination.name,
        "bytes": len(compressed),
        "sha256": sha(compressed),
        "decoded_bytes": len(raw),
        "decoded_sha256": sha(raw),
    }


def run(directory, admitted, catalog, executable, stop, progress=lambda *_: None):
    method = admitted["implementation"]
    if (
        identity() != method
        or method != LOADED_METHOD
        or catalog.sha256 != admitted["source_sha256"]
    ):
        raise ValueError("Admitted source/method differs from loaded experiment")
    native_provider = provider(executable)
    if native_provider != admitted["provider"]:
        raise ValueError("Native provider changed after admission")
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    catalog.materialize(directory / "models")
    write_json(directory / "request.json", admitted)
    cases = []
    begun = now()
    for index, value in enumerate(points(admitted["specification"])):
        if stop.is_set():
            raise Cancelled("Cancelled between native points")
        key = point_key(value)
        stage = directory / key
        stage.mkdir(exist_ok=False)
        circuit, driver, step, stop_s = deck(value)
        (stage / "simulation.cir").write_text(circuit, encoding="ascii", newline="\n")
        (stage / "driver.cir").write_text(driver, encoding="ascii", newline="\n")
        receipt = execute(executable, stage, stop)
        raw = (stage / "waveform.raw").read_bytes()
        rows = read_raw(raw)
        log = (stage / "native.log").read_bytes().decode("utf-8", errors="replace")
        result = qualify(
            rows,
            CORNERS[value["corner"]]["voltage_v"],
            value["slew_ps"],
            log,
            stop_s=stop_s,
            maximum_step_s=step,
        )
        result.update(
            {
                "id": key,
                "specification": value,
                "condition": CORNERS[value["corner"]],
                "maximum_step_s": step,
                "requested_stop_s": stop_s,
                "native": receipt,
                "artifacts": {
                    "waveform": compress(stage / "waveform.raw"),
                    "log": compress(stage / "native.log"),
                    "deck_sha256": sha(circuit.encode()),
                    "driver_sha256": sha(driver.encode()),
                    "exit_sha256": sha((stage / "native-exit.json").read_bytes()),
                },
            }
        )
        # Display decimation is explicit and never used for metrics or the oracle.
        stride = max(1, len(rows) // 2400)
        display = rows[::stride]
        if display[-1] != rows[-1]:
            display.append(rows[-1])
        result["display"] = {
            "columns": ["time_s", "input_v", "output_v", "supply_current_a"],
            "stride": stride,
            "rows": display,
        }
        write_json(stage / "result.json", result)
        cases.append(result)
        progress(index + 1, len(points(admitted["specification"])), key)
    catalog.unchanged()
    if identity() != method or provider(executable) != native_provider:
        raise ValueError("Implementation or native provider changed during execution")
    if stop.is_set():
        raise Cancelled("Cancelled before report publication")
    report = {
        "schema": "circuit-characterization/v1",
        "id": admitted["id"],
        "specification": admitted["specification"],
        "implementation": method,
        "source_sha256": catalog.sha256,
        "provider": native_provider,
        "host": platform.platform(),
        "started_utc": begun,
        "finished_utc": now(),
        "cases": cases,
        "accepted": all(item["accepted"] for item in cases),
        "scope": "Modeled transistor-level prediction for two official SKY130 cells under authored conditions. No measured silicon, extracted interconnect, full standard-cell library, timing signoff or foundry qualification.",
    }
    write_json(directory / "report.json", report)
    return report
