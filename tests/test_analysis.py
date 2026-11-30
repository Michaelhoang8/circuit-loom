import copy
import json
from pathlib import Path
import shutil
import tempfile
import unittest

from loom.analysis import crossing, interpolate, metrics, qualify, read_raw
from loom.contract import ROOT
from loom.export import liberty
from loom.source import Catalog


class AnalysisTests(unittest.TestCase):
    def test_interpolated_crossing_and_unique_edge(self):
        rows = [(0.0, 0.0), (1.0, 0.4), (2.0, 1.0)]
        self.assertAlmostEqual(crossing(rows, 1, 0.5, True, 0, 2), 1 + 0.1 / 0.6)
        self.assertAlmostEqual(interpolate(rows, 1, 1.5), 0.7)
        for rows in ([(0, 0), (1, 0.3)], [(0, 0), (1, 1), (2, 0), (3, 1)]):
            with self.assertRaises(ValueError):
                crossing(rows, 1, 0.5, True, 0, 4)

    def test_native_parser_dimensions_indices_and_finiteness(self):
        header = "Flags: real\nNo. Variables: 4\nNo. Points: 100\nVariables:\n0 time time\n1 v(a) voltage\n2 v(y) voltage\n3 i(vdd) current\nValues:\n"
        raw = (
            header + "\n".join(f"{i}\t{i * 1e-12}\t0\t1\t-1e-6" for i in range(100))
        ).encode()
        self.assertEqual(len(read_raw(raw.replace(b"\n", b"\r\n"))), 100)
        for corrupt in (
            raw[:-7],
            raw.replace(b"99\t", b"98\t"),
            raw.replace(b"0\t0.0", b"0\tnan"),
            raw.replace(b"v(a)", b"v(z)"),
        ):
            with self.assertRaises(ValueError):
                read_raw(corrupt)

    def test_analytical_pwl_delay_slew_and_signed_energy(self):
        def input_at(t):
            if t <= 1e-9:
                return 0.0
            if t < 1.2e-9:
                return (t - 1e-9) / 0.2e-9 * 2
            if t <= 4e-9:
                return 2.0
            if t < 4.2e-9:
                return (4.2e-9 - t) / 0.2e-9 * 2
            return 0.0

        times = sorted(
            set(
                [i * 0.01e-9 for i in range(801)]
                + [1e-9, 1.2e-9, 1.1e-9, 1.3e-9, 4e-9, 4.2e-9, 4.1e-9, 4.3e-9]
            )
        )
        rows = [(t, input_at(t), 2 - input_at(t - 0.1e-9), -1e-6) for t in times]
        result, _ = metrics(rows, 2)
        for name in ("delay_fall_ps", "delay_rise_ps"):
            self.assertAlmostEqual(result[name], 100, places=8)
        for name in (
            "input_rise_ps",
            "input_fall_ps",
            "transition_fall_ps",
            "transition_rise_ps",
        ):
            self.assertAlmostEqual(result[name], 160, places=8)
        self.assertAlmostEqual(result["delivered_energy_fj"], 16, places=8)
        log = "delay_fall = 1e-10\ndelay_rise = 1e-10\ntransition_fall = 1.6e-10\ntransition_rise = 1.6e-10\n"
        self.assertTrue(
            qualify(rows, 2, 160, log, stop_s=8e-9, maximum_step_s=0.011e-9)["accepted"]
        )
        shortened = qualify(
            [row for row in rows if row[0] <= 7.6e-9],
            2,
            160,
            log,
            stop_s=8e-9,
            maximum_step_s=0.011e-9,
        )
        self.assertIsNotNone(shortened["metrics"])
        self.assertFalse(shortened["accepted"])
        self.assertIn(
            "Native waveform does not reach the requested stop time",
            shortened["failures"],
        )
        too_coarse = qualify(rows, 2, 160, log, stop_s=8e-9, maximum_step_s=0.005e-9)
        self.assertFalse(too_coarse["accepted"])
        reversed_current = [(t, a, y, 1e-6) for t, a, y, _ in rows]
        self.assertAlmostEqual(
            metrics(reversed_current, 2)[0]["delivered_energy_fj"], -16, places=8
        )

    def test_incomplete_and_bad_native_measurements_are_withheld(self):
        result = qualify(
            [(0, 0, 1.8, 0), (1e-9, 0, 1.8, 0)],
            1.8,
            80,
            "",
            stop_s=8e-9,
            maximum_step_s=5e-12,
        )
        self.assertFalse(result["accepted"])
        self.assertIsNone(result["metrics"])
        self.assertIn(
            "Native waveform does not reach the requested stop time", result["failures"]
        )
        self.assertIn(
            "Native timestep exceeds the requested maximum", result["failures"]
        )

    def test_source_materialization_uses_accepted_snapshot_and_detects_drift(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            shutil.copytree(ROOT / "sources/sky130", source)
            catalog = Catalog(source)
            name = next(iter(catalog.files))
            (source / name).write_bytes(b"modified")
            target = Path(temp) / "models"
            catalog.materialize(target)
            self.assertEqual((target / name).read_bytes(), catalog.files[name])
            with self.assertRaises(ValueError):
                catalog.unchanged()

    def test_source_empty_inventory_rejected(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp)
            (source / "manifest.json").write_text(json.dumps({"files": []}))
            with self.assertRaises(ValueError):
                Catalog(source)

    def test_liberty_missing_and_duplicate_grid_rejected(self):
        report = {"accepted": True, "specification": {"scope": "grid"}, "cases": []}
        for corner in ("tt", "absent"):
            with self.assertRaises(ValueError):
                liberty(report, corner)
        rejected = copy.deepcopy(report)
        rejected["accepted"] = False
        with self.assertRaises(ValueError):
            liberty(rejected, "tt")


if __name__ == "__main__":
    unittest.main()
