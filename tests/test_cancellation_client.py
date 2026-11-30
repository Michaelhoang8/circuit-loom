import importlib.util
from pathlib import Path
import unittest


class CancellationClient(unittest.TestCase):
    def test_claim_race_recovers_through_actual_http_and_sqlite(self):
        path = Path(__file__).resolve().parents[1] / "scripts/verify_cancel_race.py"
        spec = importlib.util.spec_from_file_location("cancel_race", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        report = module.verify()
        self.assertTrue(report["passed"])
        self.assertEqual(report["terminal_status"], "cancelled")
        self.assertEqual(report["cancel_request_events"], 1)


if __name__ == "__main__":
    unittest.main()
