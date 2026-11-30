"""One local workspace owner and serial bounded native worker."""

import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import threading
import time

from .contract import ROOT, identity, sha, specification
from .native import executable, provider
from .source import Catalog
from .store import Conflict, Store

LOADED_METHOD = identity()


class Owner:
    def __init__(self, path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.file = path.open("a+b")
        try:
            self.file.seek(0)
            if self.file.read(1) == b"":
                self.file.write(b"0")
                self.file.flush()
            self.file.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self.file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.file.close()
            raise Conflict("Another service already owns this workspace") from None

    def close(self):
        self.file.close()


class Service:
    def __init__(self, directory=None, start=True):
        self.directory = Path(directory or ROOT / "runtime/workbench").resolve()
        self.owner = Owner(self.directory / "owner.lock")
        try:
            self.catalog = Catalog()
            self.store = Store(self.directory / "ledger.sqlite")
            self.store.recover()
            self.stop = threading.Event()
            self.thread = threading.Thread(target=self.work, daemon=True)
            self.last_worker_error = None
            self.retained = {}
            index = ROOT / "studies/catalog.json"
            if index.exists():
                self.retained = {
                    row["id"]: row for row in json.loads(index.read_bytes())["runs"]
                }
            if start:
                self.thread.start()
        except BaseException:
            self.owner.close()
            raise

    def submit(self, key, value):
        if not isinstance(key, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", key):
            raise ValueError(
                "Request key must contain 1-64 ASCII letters, digits, underscores or hyphens"
            )
        if self.stop.is_set() or identity() != LOADED_METHOD:
            raise Conflict(
                "Service source changed or is closing; restart before admission"
            )
        self.catalog.unchanged()
        payload = {
            "specification": specification(value),
            "implementation": LOADED_METHOD,
            "source_sha256": self.catalog.sha256,
            "provider": provider(executable()),
        }
        return self.store.submit(key, payload)

    def cancel(self, ident, revision):
        if type(revision) is not int or not 1 <= revision <= 1000:
            raise ValueError("Revision must be a positive integer")
        self.store.cancel(ident, revision)
        directory = self.directory / "runs" / ident
        if directory.exists():
            (directory / "cancel").write_text("requested", encoding="ascii")

    def work(self):
        while not self.stop.wait(0.05):
            try:
                claimed = self.store.claim()
                self.last_worker_error = None
            except sqlite3.OperationalError as error:
                self.last_worker_error = f"Queue temporarily unavailable: {error}"
                print(self.last_worker_error, file=sys.stderr, flush=True)
                self.stop.wait(0.2)
                continue
            if claimed is None:
                continue
            ident, token = claimed
            process, log = None, None
            try:
                directory = self.directory / "runs" / ident
                directory.mkdir(parents=True, exist_ok=False)
                log = (directory / "worker.log").open("wb")
                executable_path = getattr(sys, "_base_executable", sys.executable)
                process = subprocess.Popen(
                    [
                        executable_path,
                        "-m",
                        "loom.worker",
                        "--workspace",
                        str(self.directory),
                        "--id",
                        ident,
                        "--token",
                        token,
                    ],
                    cwd=ROOT,
                    stdin=subprocess.PIPE,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                )
                begun = time.monotonic()
                while process.poll() is None:
                    if self.stop.wait(0.03) or time.monotonic() - begun > 180:
                        process.stdin.close()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.terminate()
                            process.wait(timeout=3)
                        break
                row = self.store.get(ident)
                if row["status"] in ("running", "cancelling"):
                    self.store.finish(
                        ident,
                        token,
                        "failed",
                        error="Owned worker exited without a terminal receipt",
                    )
            except Exception as error:
                try:
                    self.store.finish(ident, token, "failed", error=str(error))
                except Conflict:
                    pass
            finally:
                if process:
                    if process.stdin and not process.stdin.closed:
                        process.stdin.close()
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=3)
                if log:
                    log.close()

    def close(self):
        self.stop.set()
        if self.thread.is_alive():
            self.thread.join(timeout=10)
        if self.thread.is_alive():
            raise RuntimeError("Worker has not stopped; ownership retained")
        self.owner.close()

    def report(self, ident):
        if ident in self.retained:
            row = self.retained[ident]
            directory, expected = ROOT / row["directory"], row["sha256"]
        else:
            row = self.store.get(ident)
            if row["status"] not in ("completed", "review") or not row["report_sha"]:
                raise Conflict("No verified terminal report is available")
            directory, expected = self.directory / "runs" / ident, row["report_sha"]
        raw = (directory / "report.json").read_bytes()
        if len(raw) > 25000000 or sha(raw) != expected:
            raise ValueError("Report integrity mismatch")
        result = json.loads(raw)
        if result["source_sha256"] != self.catalog.sha256:
            raise ValueError("Report source differs from loaded publisher files")
        return result, directory

    def listing(self):
        return [
            dict(row, retained=True, status=row.get("status", "completed"), revision=1)
            for row in self.retained.values()
        ] + [dict(row, retained=False) for row in self.store.listing()]
