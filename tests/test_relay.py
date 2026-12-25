"""Check the relay race a second way, without its own code."""

import json
import unittest
from pathlib import Path

import numpy as np

from relay import build

ROOT = Path(__file__).resolve().parents[1]
BOOK = json.loads((ROOT / "relay/recorded.json").read_text(encoding="utf-8"))


def lookup(values, handoff, weight):
    """Straight-line lookup, solved as a small system of equations."""
    rows, cols = np.array(BOOK["handoffs"], float), np.array(BOOK["weights"], float)
    i = min(max(int(np.searchsorted(rows, handoff)) - 1, 0), len(rows) - 2)
    j = min(max(int(np.searchsorted(cols, weight)) - 1, 0), len(cols) - 2)
    corners = [(r, c) for r in (i, i + 1) for c in (j, j + 1)]
    system = np.array([[1, rows[r], cols[c], rows[r] * cols[c]] for r, c in corners])
    seen = np.array([values[r * len(cols) + c] for r, c in corners])
    k = np.linalg.solve(system, seen)
    return float(k @ [1, handoff, weight, handoff * weight])


def planned(day, mix, careful):
    total, handoff = 0.0, BOOK["handoffs"][0]
    for i, wire in enumerate(mix):
        weight = BOOK["wires"][int(wire)]
        if i < 3:
            weight += BOOK["pins"][day][BOOK["team"][i + 1]]
        solo = BOOK["solo"][day][BOOK["team"][i]]["rises" if i % 2 else "falls"]
        total += lookup(solo["time"], handoff, weight)
        if careful:
            handoff = lookup(solo["sweep"], handoff, weight)
    return total


class RelayTests(unittest.TestCase):
    def test_solo_times_match_the_study_run_with_a_newer_simulator(self):
        report = json.loads((ROOT / "studies/grid/report.json").read_text(encoding="utf-8"))
        compared = 0
        for case in report["cases"]:
            spec = case["specification"]
            if spec["arc"] == "nand-b":
                continue
            at = BOOK["handoffs"].index(spec["slew_ps"]) * 3
            at += BOOK["weights"].index(spec["load_ff"])
            solo = BOOK["solo"][spec["corner"]][spec["arc"].split("-")[0]]
            for ours, edge in (("falls", "fall"), ("rises", "rise")):
                for name, theirs in (("time", "delay"), ("sweep", "transition")):
                    value = case["metrics"][f"{theirs}_{edge}_ps"]
                    self.assertAlmostEqual(solo[ours][name][at], value, delta=max(0.5, value * 0.005))
                    compared += 1
        self.assertEqual(compared, 216)

    def test_the_headline_numbers(self):
        simple, careful = [], []
        for day, races in BOOK["races"].items():
            for mix, race in races.items():
                finish = race["passed"][3]
                simple.append(planned(day, mix, False) / finish - 1)
                careful.append(planned(day, mix, True) / finish - 1)
        self.assertEqual(len(simple), 243)
        self.assertEqual(sum(x < 0 for x in simple), 240)
        self.assertEqual(round(100 * np.mean(np.abs(simple))), 21)
        self.assertEqual(round(100 * max(map(abs, simple))), 39)
        self.assertEqual(round(100 * np.mean(np.abs(careful)), 1), 1.4)
        self.assertLess(max(map(abs, careful)), 0.055)

    def test_the_drawn_lines_cross_halfway_when_the_baton_is_passed(self):
        for races in BOOK["races"].values():
            for race in races.values():
                times = np.linspace(-20, race["end"], len(race["picture"][0]))
                for line, passed in zip(race["picture"][1:], race["passed"]):
                    height = np.interp(passed, times, line)
                    self.assertAlmostEqual(height, 499.5, delta=60)

    def test_the_committed_page_is_current(self):
        page = (ROOT / "relay/index.html").read_text(encoding="utf-8")
        self.assertEqual(page, build.page())


if __name__ == "__main__":
    unittest.main()
