import copy
from concurrent.futures import ThreadPoolExecutor
import http.client
import json
from pathlib import Path
import socket
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from loom.contract import canonical, points, point_key, sha, specification
from loom.http import Server, strict_json
from loom.service import Owner, Service
from loom.store import Conflict, Store

SPEC = dict(
    arc="inv-a", corner="tt", slew_ps=80, load_ff=10, profile="standard", scope="point"
)
PAYLOAD = {
    "specification": SPEC,
    "implementation": {"sha256": "test"},
    "source_sha256": "test",
    "provider": {"sha256": "test"},
}


class ContractTests(unittest.TestCase):
    def test_exact_specification_and_grid(self):
        self.assertEqual(specification(SPEC), SPEC)
        self.assertEqual(len(points(dict(SPEC, scope="grid"))), 81)
        for changed in [
            dict(SPEC, x=1),
            dict(SPEC, slew_ps=True),
            dict(SPEC, slew_ps=10**1000),
            dict(SPEC, arc=[]),
            dict(SPEC, corner=None),
            dict(SPEC, scope="grid", profile="refined"),
        ]:
            with (
                self.subTest(changed=str(changed)[:100]),
                self.assertRaises(ValueError),
            ):
                specification(changed)

    def test_strict_json(self):
        for raw in (b'{"x":1,"x":2}', b'{"x":NaN}', b"{}{}", b"{} trailing"):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                strict_json(raw)


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = Store(Path(self.temp.name) / "ledger.sqlite")

    def start(self):
        ident, _ = self.store.submit("request", PAYLOAD)
        return self.store.claim()

    def report(self, ident):
        report = dict(
            copy.deepcopy(PAYLOAD),
            id=ident,
            cases=[dict(id=point_key(SPEC), specification=SPEC, accepted=True)],
            accepted=True,
        )
        return report, sha(canonical(report) + b"\n")

    def test_key_idempotency_under_concurrency(self):
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(
                pool.map(lambda _: self.store.submit("same", PAYLOAD), range(8))
            )
        self.assertEqual(len({ident for ident, _ in results}), 1)
        self.assertEqual(sum(created for _, created in results), 1)
        with self.assertRaises(Conflict):
            self.store.submit("same", dict(PAYLOAD, source_sha256="different"))

    def test_queue_capacity_and_claim_exclusivity(self):
        self.store.submit("one", PAYLOAD)
        self.store.submit("two", PAYLOAD)
        with self.assertRaises(Conflict):
            self.store.submit("three", PAYLOAD)
        with ThreadPoolExecutor(max_workers=4) as pool:
            claims = list(pool.map(lambda _: self.store.claim(), range(4)))
        self.assertEqual(len([v for v in claims if v]), 2)
        self.assertEqual(len({v[0] for v in claims if v}), 2)

    def test_cancel_revision_once_and_unknown_id(self):
        ident, _ = self.store.submit("one", PAYLOAD)
        self.store.cancel(ident, 1)
        with self.assertRaises(Conflict):
            self.store.cancel(ident, 1)
        self.assertEqual(self.store.get(ident)["status"], "cancelled")
        self.assertEqual(
            [v["type"] for v in self.store.get(ident)["events"]],
            ["admitted", "cancel-requested"],
        )
        with self.assertRaises(KeyError):
            self.store.cancel("absent", 1)

    def test_progress_contiguous_and_fenced(self):
        ident, token = self.start()
        for completed, total, worker in (
            (2, 1, token),
            (1, 81, token),
            (1, 1, "wrong"),
        ):
            with self.assertRaises(Conflict):
                self.store.progress(ident, worker, completed, total, "point")
        self.store.progress(ident, token, 1, 1, "point")
        with self.assertRaises(Conflict):
            self.store.progress(ident, token, 1, 1, "point")

    def test_publication_requires_full_progress_identity_and_digest(self):
        ident, token = self.start()
        report, digest = self.report(ident)
        with self.assertRaises(Conflict):
            self.store.finish(ident, token, "completed", report=report, digest=digest)
        self.store.progress(ident, token, 1, 1, "point")
        for changed in (
            dict(report, source_sha256="other"),
            dict(report, id="other"),
            dict(report, cases=[]),
            dict(report, specification=dict(SPEC, load_ff=3)),
        ):
            with self.assertRaises(Conflict):
                self.store.finish(
                    ident,
                    token,
                    "completed",
                    report=changed,
                    digest=sha(canonical(changed) + b"\n"),
                )
        with self.assertRaises(Conflict):
            self.store.finish(ident, token, "completed", report=report, digest="bad")
        self.store.finish(ident, token, "completed", report=report, digest=digest)
        self.assertEqual(Store(self.store.path).get(ident)["report_sha"], digest)

    def test_cancellation_wins_transactional_publication(self):
        ident, token = self.start()
        self.store.progress(ident, token, 1, 1, "point")
        self.store.cancel(ident, 2)
        report, digest = self.report(ident)
        self.store.finish(ident, token, "completed", report=report, digest=digest)
        row = self.store.get(ident)
        self.assertEqual(row["status"], "cancelled")
        self.assertIsNone(row["report_sha"])

    def test_recovery_invalidates_stale_worker_without_publication(self):
        ident, token = self.start()
        self.store.recover()
        with self.assertRaises(Conflict):
            self.store.finish(ident, token, "failed")
        self.assertEqual(self.store.get(ident)["status"], "interrupted")
        self.assertIsNone(self.store.get(ident)["report_sha"])


class OwnershipTests(unittest.TestCase):
    def test_owner_exclusion_and_release(self):
        with tempfile.TemporaryDirectory() as folder:
            owner = Owner(Path(folder) / "owner")
            try:
                with self.assertRaises(Conflict):
                    Owner(Path(folder) / "owner")
            finally:
                owner.close()
            Owner(Path(folder) / "owner").close()

    def test_catalog_failure_explicitly_releases_owner(self):
        with tempfile.TemporaryDirectory() as folder:
            original = Path.read_bytes

            def broken(path):
                return b"{invalid" if path.name == "catalog.json" else original(path)

            with (
                patch.object(Path, "read_bytes", broken),
                self.assertRaises(ValueError),
            ):
                Service(folder, start=False)
            Owner(Path(folder) / "owner.lock").close()

    def test_real_sqlite_lock_does_not_kill_queue_thread(self):
        with tempfile.TemporaryDirectory() as folder:
            service = Service(folder, start=False)
            blocker = sqlite3.connect(service.store.path)
            blocker.execute("BEGIN IMMEDIATE")
            service.thread.start()
            try:
                deadline = time.monotonic() + 8
                while service.last_worker_error is None and time.monotonic() < deadline:
                    time.sleep(0.04)
                self.assertIn("locked", service.last_worker_error or "")
                self.assertTrue(service.thread.is_alive())
                blocker.rollback()
                deadline = time.monotonic() + 3
                while service.last_worker_error and time.monotonic() < deadline:
                    time.sleep(0.04)
                self.assertIsNone(service.last_worker_error)
                self.assertTrue(service.thread.is_alive())
            finally:
                blocker.close()
                service.close()


class HTTPTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.service = Service(cls.temp.name, start=False)
        cls.server = Server(("127.0.0.1", 0), cls.service)
        cls.thread = threading.Thread(target=cls.server.serve_forever)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join()
        cls.server.server_close()
        cls.service.close()
        cls.temp.cleanup()

    def request(self, path, method="GET", raw=None, headers=None):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.server_port, timeout=8
        )
        try:
            connection.request(method, path, raw, headers or {})
            response = connection.getresponse()
            return response.status, dict(response.headers), response.read()
        finally:
            connection.close()

    def test_host_static_traversal_and_csp(self):
        self.assertEqual(self.request("/", headers={"Host": "foreign.invalid"})[0], 400)
        self.assertEqual(self.request("/../loom/store.py")[0], 404)
        code, headers, raw = self.request("/")
        self.assertEqual(code, 200)
        self.assertIn(b"Switch timer", raw)
        self.assertNotIn("unsafe-eval", headers["Content-Security-Policy"])
        self.assertEqual(self.request("/legacy")[0], 200)
        code, headers, raw = self.request("/relay/")
        self.assertEqual(code, 200)
        self.assertIn(b"Four switches, one relay race", raw)
        self.assertIn("default-src 'none'", headers["Content-Security-Policy"])
        self.assertNotIn(
            "unsafe-inline", self.request("/")[1]["Content-Security-Policy"]
        )

    def test_malformed_mutations_have_no_admission(self):
        headers = {"Content-Type": "application/json", "X-Circuit-Request": "1"}
        for raw in (
            b'{"key":"x","key":"y"}',
            b"{}{}",
            b"null",
            b'{"key":"x","specification":NaN}',
            json.dumps(
                {"key": "x", "specification": dict(SPEC, slew_ps=10**1000)}
            ).encode(),
        ):
            with self.subTest(raw=raw[:50]):
                self.assertEqual(
                    self.request("/api/runs", "POST", raw, headers)[0], 400
                )
        self.assertEqual(self.service.store.listing(), [])

    def test_origin_and_custom_header_required(self):
        raw = json.dumps({"key": "x", "specification": SPEC}).encode()
        # Repeat real connections: unread bodies previously caused occasional
        # Windows resets instead of a complete rejection response.
        for _ in range(12):
            self.assertEqual(
                self.request(
                    "/api/runs", "POST", raw, {"Content-Type": "application/json"}
                )[0],
                400,
            )
            self.assertEqual(
                self.request(
                    "/api/runs",
                    "POST",
                    raw,
                    {
                        "Content-Type": "application/json",
                        "X-Circuit-Request": "1",
                        "Origin": "http://evil.invalid",
                    },
                )[0],
                400,
            )
        self.assertEqual(self.service.store.listing(), [])

    def test_idle_preheader_slots_are_released(self):
        sockets = [
            socket.create_connection(self.server.server_address, timeout=2)
            for _ in range(8)
        ]
        try:
            time.sleep(2.4)
            self.assertEqual(self.request("/api/source")[0], 200)
        finally:
            for item in sockets:
                item.close()


if __name__ == "__main__":
    unittest.main()
