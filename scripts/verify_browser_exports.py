"""Read-only reconciliation of parent-operated browser downloads and saved ledger."""

import argparse
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import sqlite3

import numpy as np

from verify_reference import decode_wave, verify
from verify_liberty import verify as verify_liberty

ROOT = Path(__file__).resolve().parents[1]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshots", type=Path, required=True)
    parser.add_argument("--downloads", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    checks = []
    connection = sqlite3.connect(
        (args.snapshots / "ledger.sqlite").resolve().as_uri() + "?mode=ro", uri=True
    )
    connection.row_factory = sqlite3.Row
    try:
        for filename, expected in (
            ("short-report.json", "review"),
            ("recovery-report.json", "completed"),
        ):
            raw = (args.downloads / filename).read_bytes()
            report = json.loads(raw)
            stage = args.snapshots / report["id"]
            require(
                (stage / "report.json").read_bytes() == raw,
                "Downloaded report differs from published native file",
            )
            row = connection.execute(
                "SELECT * FROM jobs WHERE id=?", (report["id"],)
            ).fetchone()
            require(
                row is not None
                and row["status"] == expected
                and row["report_sha"] == sha(raw),
                "Downloaded report differs from terminal ledger",
            )
            payload = json.loads(row["payload"])
            require(
                all(
                    report[key] == payload[key]
                    for key in (
                        "specification",
                        "implementation",
                        "source_sha256",
                        "provider",
                    )
                ),
                "Report/request binding differs",
            )
            events = [
                dict(value, detail=json.loads(value["detail"]))
                for value in connection.execute(
                    "SELECT * FROM events WHERE job_id=? ORDER BY sequence",
                    (report["id"],),
                )
            ]
            require(
                events[-1]["type"] == "terminal"
                and events[-1]["detail"]["report_sha256"] == sha(raw),
                "Terminal event differs",
            )
            checks.append(
                {
                    "file": filename,
                    "id": report["id"],
                    "status": expected,
                    "sha256": sha(raw),
                    "independent_native_verification": verify(stage),
                    "events": events,
                }
            )
            if expected == "completed":
                case = report["cases"][0]
                original = gzip.decompress(
                    (stage / case["id"] / "waveform.raw.gz").read_bytes()
                )
                downloaded = (args.downloads / "recovery-raw.txt").read_bytes()
                require(
                    original == downloaded
                    and sha(downloaded)
                    == case["artifacts"]["waveform"]["decoded_sha256"],
                    "Raw download differs from original native bytes",
                )
                vectors = decode_wave(original)
                raw_csv = (args.downloads / "recovery-waveform.csv").read_bytes()
                parsed = list(csv.reader(io.StringIO(raw_csv.decode())))
                require(
                    parsed[0] == ["time_s", "input_v", "output_v", "supply_current_a"],
                    "CSV units/columns differ",
                )
                require(
                    np.array_equal(np.asarray(parsed[1:], dtype=float), vectors),
                    "CSV samples differ from complete native waveform",
                )
                checks[-1]["raw_download"] = {
                    "bytes": len(downloaded),
                    "sha256": sha(downloaded),
                }
                checks[-1]["csv_download"] = {
                    "bytes": len(raw_csv),
                    "sha256": sha(raw_csv),
                    "rows": len(vectors),
                    "all_four_columns_exact": True,
                }
        cancelled = []
        for row in connection.execute("SELECT * FROM jobs WHERE status='cancelled'"):
            stage = args.snapshots / row["id"]
            if not stage.exists():
                continue
            require(
                row["report_sha"] is None and not (stage / "report.json").exists(),
                "Cancelled run has a publication",
            )
            receipts = [
                json.loads(path.read_bytes())
                for path in stage.glob("*/native-exit.json")
            ]
            require(
                receipts and all(value["reaped"] for value in receipts),
                "Cancelled native child lacks a reap receipt",
            )
            worker = json.loads((stage / "worker-exit.json").read_bytes())
            require(
                worker["stop_requested"] is True and worker["parent_lost"] is False,
                "Unexpected worker cancellation reason",
            )
            events = [
                dict(value, detail=json.loads(value["detail"]))
                for value in connection.execute(
                    "SELECT * FROM events WHERE job_id=? ORDER BY sequence",
                    (row["id"],),
                )
            ]
            require(
                sum(v["type"] == "cancel-requested" for v in events) == 1
                and events[-1]["detail"]["status"] == "cancelled",
                "Cancellation audit differs",
            )
            require(
                sum(v["type"] == "point-reconciled" for v in events)
                == row["completed"],
                "Cancellation progress differs",
            )
            cancelled.append(
                {
                    "id": row["id"],
                    "completed": row["completed"],
                    "total": row["total"],
                    "report_sha256": None,
                    "native_exit_receipts": len(receipts),
                    "all_reaped": True,
                    "events": events,
                }
            )
        library = (args.downloads / "baseline-ss.lib").read_bytes()
        require(
            library == (ROOT / "studies/grid/liberty/ss.lib").read_bytes(),
            "Downloaded Liberty differs from the retained native grid export",
        )
        library_checks = verify_liberty(
            json.loads((ROOT / "studies/grid/report.json").read_bytes()),
            ROOT / "studies/grid/liberty",
        )
        trace_bytes = (args.downloads / "legacy-shift-trace.csv").read_bytes()
        trace = list(csv.reader(io.StringIO(trace_bytes.decode())))
        require(
            trace[0]
            == [
                "edge",
                "in:data",
                "before:q0",
                "before:q1",
                "before:q2",
                "after:q0",
                "after:q1",
                "after:q2",
                "out:q0",
                "out:q1",
                "out:q2",
            ],
            "Legacy trace columns differ",
        )
        require(len(trace) == 4, "Expected exactly three captured clock edges")
        state = [0, 0, 0]
        for edge, (line, data) in enumerate(zip(trace[1:], (1, 0, 0)), start=1):
            # Independent simultaneous shift-register recurrence, no legacy imports.
            following = [data, state[0], state[1]]
            require(
                list(map(int, line)) == [edge, data, *state, *following, *following],
                "Legacy CSV differs from simultaneous register updates",
            )
            state = following
        result = {
            "passed": True,
            "reports": checks,
            "cancelled": cancelled,
            "liberty_download": {
                "file": "baseline-ss.lib",
                "bytes": len(library),
                "sha256": sha(library),
                "exact_retained_export": True,
                "external_parse_and_table_reconciliation": library_checks,
            },
            "legacy_trace_download": {
                "file": "legacy-shift-trace.csv",
                "bytes": len(trace_bytes),
                "sha256": sha(trace_bytes),
                "clock_edges": 3,
                "data_inputs": [1, 0, 0],
                "final_q0_q1_q2": state,
                "independent_simultaneous_recurrence": True,
            },
            "scope": "Exact actual-browser report/raw/CSV bytes against immutable native snapshots, independent raw-waveform processing and read-only SQLite audit. The downloaded SS Liberty is byte-equal to the retained export; external parsing verifies all three retained libraries. Legacy CSV is independently replayed using simultaneous register updates. Reap receipts are verified here; live-process absence is recorded separately at snapshot time.",
        }
        args.output.write_text(
            json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
        )
        print(
            json.dumps(
                {
                    "passed": True,
                    "reports": len(checks),
                    "cancelled_runs": len(cancelled),
                    "csv_rows": next(
                        v["csv_download"]["rows"] for v in checks if "csv_download" in v
                    ),
                }
            )
        )
    finally:
        connection.close()


if __name__ == "__main__":
    main()
