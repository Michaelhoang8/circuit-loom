"""Transactional local queue, immutable requests and revisioned cancellation."""

from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3
import uuid

from .contract import canonical, now, sha, points, point_key


class Conflict(ValueError):
    pass


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS jobs(
                    id TEXT PRIMARY KEY, key TEXT UNIQUE NOT NULL,
                    payload TEXT NOT NULL, payload_sha TEXT NOT NULL,
                    status TEXT NOT NULL, revision INTEGER NOT NULL,
                    token TEXT, completed INTEGER NOT NULL DEFAULT 0,
                    total INTEGER NOT NULL, current_point TEXT,
                    error TEXT, report_sha TEXT, created TEXT NOT NULL,
                    updated TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS events(
                    sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id TEXT NOT NULL, at TEXT NOT NULL,
                    type TEXT NOT NULL, detail TEXT NOT NULL);
            """)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def event(self, db, ident, kind, detail):
        db.execute(
            "INSERT INTO events(job_id,at,type,detail) VALUES(?,?,?,?)",
            (ident, now(), kind, canonical(detail).decode()),
        )

    def get(self, ident):
        with self.transaction() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (ident,)).fetchone()
            if row is None:
                raise KeyError("Unknown characterization run")
            result = dict(row)
            result["payload"] = json.loads(result["payload"])
            result["events"] = [
                dict(item, detail=json.loads(item["detail"]))
                for item in db.execute(
                    "SELECT * FROM events WHERE job_id=? ORDER BY sequence", (ident,)
                )
            ]
            return result

    def listing(self):
        with self.transaction() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT id,status,revision,completed,total,current_point,error,created,updated FROM jobs ORDER BY created DESC LIMIT 80"
                )
            ]

    def submit(self, key, payload):
        encoded = canonical(payload).decode()
        digest = sha(encoded.encode())
        with self.transaction() as db:
            previous = db.execute(
                "SELECT id,payload_sha FROM jobs WHERE key=?", (key,)
            ).fetchone()
            if previous:
                if previous["payload_sha"] != digest:
                    raise Conflict("Request key is bound to different content")
                return previous["id"], False
            if (
                db.execute(
                    "SELECT count(*) FROM jobs WHERE status IN ('queued','running','cancelling')"
                ).fetchone()[0]
                >= 2
            ):
                raise Conflict("Two runs already occupy the bounded queue")
            if db.execute("SELECT count(*) FROM jobs").fetchone()[0] >= 80:
                raise Conflict(
                    "Workspace history reached its 80-run bound; choose a new workspace"
                )
            ident, stamp = str(uuid.uuid4()), now()
            total = 81 if payload["specification"]["scope"] == "grid" else 1
            db.execute(
                "INSERT INTO jobs(id,key,payload,payload_sha,status,revision,total,created,updated) VALUES(?,?,?,?, 'queued',1,?,?,?)",
                (ident, key, encoded, digest, total, stamp, stamp),
            )
            self.event(
                db, ident, "admitted", {"payload_sha256": digest, "points": total}
            )
            return ident, True

    def claim(self):
        with self.transaction() as db:
            row = db.execute(
                "SELECT id,payload FROM jobs WHERE status='queued' ORDER BY created LIMIT 1"
            ).fetchone()
            if not row:
                return None
            token = str(uuid.uuid4())
            db.execute(
                "UPDATE jobs SET status='running',token=?,revision=revision+1,updated=? WHERE id=?",
                (token, now(), row["id"]),
            )
            self.event(db, row["id"], "worker-claimed", {"token": token})
            return row["id"], token

    def owned(self, db, ident, token):
        row = db.execute("SELECT * FROM jobs WHERE id=?", (ident,)).fetchone()
        if (
            row is None
            or row["token"] != token
            or row["status"] not in ("running", "cancelling")
        ):
            raise Conflict("Worker no longer owns this run")
        return row

    def progress(self, ident, token, completed, total, key):
        with self.transaction() as db:
            row = self.owned(db, ident, token)
            if (
                total != row["total"]
                or completed != row["completed"] + 1
                or completed > total
            ):
                raise Conflict("Native progress is not contiguous")
            db.execute(
                "UPDATE jobs SET completed=?,current_point=?,updated=? WHERE id=?",
                (completed, key, now(), ident),
            )
            self.event(
                db, ident, "point-reconciled", {"completed": completed, "point": key}
            )

    def cancel(self, ident, revision):
        with self.transaction() as db:
            row = db.execute("SELECT * FROM jobs WHERE id=?", (ident,)).fetchone()
            if row is None:
                raise KeyError("Unknown run")
            if row["revision"] != revision or row["status"] not in (
                "queued",
                "running",
            ):
                raise Conflict("Run changed or is no longer cancellable")
            status = "cancelled" if row["status"] == "queued" else "cancelling"
            db.execute(
                "UPDATE jobs SET status=?,revision=revision+1,updated=? WHERE id=?",
                (status, now(), ident),
            )
            self.event(db, ident, "cancel-requested", {})

    def finish(self, ident, token, status, error=None, report=None, digest=None):
        if status not in ("completed", "review", "cancelled", "interrupted", "failed"):
            raise ValueError("Invalid terminal state")
        with self.transaction() as db:
            row = self.owned(db, ident, token)
            if row["status"] == "cancelling":
                status, report, digest = "cancelled", None, None
            if status in ("completed", "review"):
                payload = json.loads(row["payload"])
                if (
                    report is None
                    or report["id"] != ident
                    or any(
                        report[key] != payload[key]
                        for key in (
                            "specification",
                            "implementation",
                            "source_sha256",
                            "provider",
                        )
                    )
                ):
                    raise Conflict("Report does not match immutable admitted inputs")
                if (
                    row["completed"] != row["total"]
                    or len(report["cases"]) != row["total"]
                ):
                    raise Conflict("Incomplete grid cannot publish")
                expected = {
                    point_key(value): value
                    for value in points(payload["specification"])
                }
                cases = report["cases"]
                if (
                    {case.get("id") for case in cases} != set(expected)
                    or any(
                        case.get("specification") != expected.get(case.get("id"))
                        or type(case.get("accepted")) is not bool
                        for case in cases
                    )
                    or type(report.get("accepted")) is not bool
                    or report["accepted"] != all(case["accepted"] for case in cases)
                    or (status == "completed") != report["accepted"]
                ):
                    raise Conflict(
                        "Published case inventory or qualification state differs"
                    )
                if digest != sha(canonical(report) + b"\n"):
                    raise Conflict("Published report digest mismatch")
            elif report is not None or digest is not None:
                raise Conflict("Unverified terminal state cannot export a report")
            db.execute(
                "UPDATE jobs SET status=?,error=?,report_sha=?,token=NULL,revision=revision+1,updated=? WHERE id=?",
                (status, str(error)[:500] if error else None, digest, now(), ident),
            )
            self.event(
                db,
                ident,
                "terminal",
                {"status": status, "report_sha256": digest, "error": error},
            )

    def recover(self):
        with self.transaction() as db:
            for row in db.execute(
                "SELECT id FROM jobs WHERE status IN ('running','cancelling')"
            ).fetchall():
                db.execute(
                    "UPDATE jobs SET status='interrupted',token=NULL,revision=revision+1,error='Execution owner stopped before publication',updated=? WHERE id=?",
                    (now(), row["id"]),
                )
                self.event(db, row["id"], "recovered-unpublished", {})
