"""Run every race in ngspice, using the real transistor models in sources/.

Two kinds of run:
  solo   one switch on its own, over a grid of handoffs and weights
  race   four switches wired in a row, for every mix of weights

Needs ngspice on the path. python -m relay.record writes recorded.json.
"""

import json
import re
import subprocess
import tempfile
from itertools import product
from pathlib import Path

HERE = Path(__file__).parent
MODELS = HERE.parent / "sources" / "sky130"
DAYS = {"ff": (1.95, -40), "tt": (1.8, 25), "ss": (1.6, 100)}
TEAM = ("inv", "nand", "inv", "nand")
WIRES = (1, 8, 27)  # femtofarads of wire
HANDOFFS = (20, 80, 200, 400, 800)  # picoseconds, 10% to 90%
WEIGHTS = (3, 10, 30)  # femtofarads in total
STEPS = 60
CELL = {
    "inv": "{a} 0 0 vdd vdd {y} sky130_fd_sc_hd__inv_1",
    "nand": "{a} vdd 0 0 vdd vdd {y} sky130_fd_sc_hd__nand2_1",
}


def deck(day, cells, loads, handoff, start_high=False, stop=9):
    volts, heat = DAYS[day]
    pr = MODELS / "pr" / "cells"
    lines = ["relay", ".option scale=1e-6 reltol=1e-5 abstol=1e-13 vntol=1e-7", f".temp {heat}"]
    for kind in ("nfet_01v8", "pfet_01v8_hvt"):
        for part in ("_mismatch.corner", f"_{day}.pm3"):
            lines.append(f'.include "{pr}/{kind}/sky130_fd_pr__{kind}_{part}.spice"')
    for cell in ("inv/sky130_fd_sc_hd__inv_1", "nand2/sky130_fd_sc_hd__nand2_1"):
        lines.append(f'.include "{MODELS}/hd/cells/{cell}.spice"')
    low, high = (volts, 0) if start_high else (0, volts)
    ramp = handoff / 800  # nanoseconds for the whole ramp
    lines += [f"Vdd vdd 0 {volts}", f"Vin n0 0 PWL(0 {low} 1n {low} {1 + ramp:.6f}n {high} {stop}n {high})"]
    for i, (cell, load) in enumerate(zip(cells, loads, strict=True)):
        lines.append(f"X{i} " + CELL[cell].format(a=f"n{i}", y=f"n{i + 1}"))
        lines.append(f"C{i} n{i + 1} 0 {load}f")
    lines += [f".tran 2p {stop}n 0 2p", ".end"]
    return "\n".join(lines) + "\n"


def run(text, nodes):
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        (folder / "a.cir").write_text(text)
        (folder / "run.cir").write_text(
            "* run\n.control\nset ngbehavior=hsa\nset noaskquit\nsource a.cir\nrun\n"
            f"set wr_singlescale\nwrdata out.txt {' '.join(nodes)}\nquit\n.endc\n.end\n"
        )
        done = subprocess.run(["ngspice", "-b", "run.cir"], cwd=folder, capture_output=True, text=True, check=False)
        if not (folder / "out.txt").exists():
            raise RuntimeError(done.stdout[-500:] + done.stderr[-500:])
        rows = [[float(x) for x in line.split()] for line in (folder / "out.txt").read_text().splitlines()]
    times = [row[0] * 1e12 for row in rows]
    return times, [[row[i + 1] for row in rows] for i in range(len(nodes))]


def crossing(times, volts, level):
    """When the voltage first passes a level, in picoseconds."""
    above = volts[0] > level
    for i in range(1, len(volts)):
        if (volts[i] > level) != above:
            part = (level - volts[i - 1]) / (volts[i] - volts[i - 1])
            return times[i - 1] + part * (times[i] - times[i - 1])
    raise ValueError("never got there")


def sweep(times, volts, full):
    return abs(crossing(times, volts, 0.9 * full) - crossing(times, volts, 0.1 * full))


def solo(job):
    day, cell, falling, handoff, load = job
    full = DAYS[day][0]
    # An output that falls needs an input that rises.
    times, (a, y) = run(deck(day, [cell], [load], handoff, not falling), ["v(n0)", "v(n1)"])
    time = crossing(times, y, full / 2) - crossing(times, a, full / 2)
    return round(time, 2), round(sweep(times, y, full), 2)


def pin(job):
    """How much the next switch's own input weighs, from the charge it takes."""
    day, cell = job
    full = DAYS[day][0]
    times, (amps,) = run(deck(day, [cell], [10], 80), ["i(vin)"])
    charge = sum((b - a) * (x + y) / 2 for a, b, x, y in zip(times, times[1:], amps, amps[1:], strict=False))
    return round(abs(charge) * 1000 / full, 3)


def race(job):
    day, wires = job
    full = DAYS[day][0]
    times, nodes = run(deck(day, TEAM, wires, 20), [f"v(n{i})" for i in range(5)])
    gun = crossing(times, nodes[0], full / 2)
    passed = [crossing(times, node, full / 2) - gun for node in nodes[1:]]
    end = passed[-1] * 1.35 + 40
    picture, at = [[] for _ in nodes], 0
    for step in range(STEPS + 1):
        moment = gun - 20 + (end + 20) * step / STEPS
        while times[at + 1] < moment:
            at += 1
        part = (moment - times[at]) / (times[at + 1] - times[at])
        for line, node in zip(picture, nodes, strict=True):
            line.append(min(999, max(0, round(999 * (node[at] + part * (node[at + 1] - node[at])) / full))))
    return {"passed": [round(x, 2) for x in passed], "end": round(end, 1), "picture": picture}


def main():
    version = re.search(r"ngspice-(\S+)", subprocess.run(["ngspice", "-v"], capture_output=True, text=True).stdout)
    solos = list(product(DAYS, ("inv", "nand"), (True, False), HANDOFFS, WEIGHTS))
    races = list(product(DAYS, product(WIRES, repeat=4)))
    pins = list(product(DAYS, ("inv", "nand")))
    # One at a time: each run already uses every core.
    solo_out, pin_out, race_out = list(map(solo, solos)), list(map(pin, pins)), list(map(race, races))
    table = {}
    for (day, cell, falling, _, _), (time, change) in zip(solos, solo_out, strict=True):
        entry = table.setdefault(day, {}).setdefault(cell, {}).setdefault("falls" if falling else "rises", {})
        entry.setdefault("time", []).append(time)
        entry.setdefault("sweep", []).append(change)
    weigh = {}
    for (day, cell), value in zip(pins, pin_out, strict=True):
        weigh.setdefault(day, {})[cell] = value
    out = {
        "ngspice": version.group(1) if version else "",
        "days": {k: {"volts": v, "heat": t} for k, (v, t) in DAYS.items()},
        "team": TEAM,
        "wires": WIRES,
        "handoffs": HANDOFFS,
        "weights": WEIGHTS,
        "pins": weigh,
        "solo": table,
        "races": {
            day: {"".join(str(WIRES.index(w)) for w in wires): r for (d, wires), r in zip(races, race_out, strict=True) if d == day}
            for day in DAYS
        },
    }
    (HERE / "recorded.json").write_text(json.dumps(out, separators=(",", ":")) + "\n", newline="\n")


if __name__ == "__main__":
    main()
