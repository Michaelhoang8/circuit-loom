"""Process-isolated worker; parent EOF and cancellation stop its owned simulator."""

import argparse
import os
from pathlib import Path
import threading

from .contract import identity, sha, write_json
from .native import Cancelled, executable
from .pipeline import run
from .source import Catalog
from .store import Conflict, Store

LOADED_METHOD = identity()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--id", required=True)
    parser.add_argument("--token", required=True)
    args = parser.parse_args()
    directory = args.workspace / "runs" / args.id
    store = Store(args.workspace / "ledger.sqlite")
    row = store.get(args.id)
    admitted = dict(row["payload"], id=args.id)
    stop, parent_lost = threading.Event(), threading.Event()

    def parent():
        os.read(0, 1)
        parent_lost.set()
        stop.set()

    def cancellation():
        while not stop.wait(0.04):
            if (directory / "cancel").exists():
                stop.set()

    threading.Thread(target=parent, daemon=True).start()
    threading.Thread(target=cancellation, daemon=True).start()
    try:
        if admitted["implementation"] != LOADED_METHOD or identity() != LOADED_METHOD:
            raise ValueError("Loaded worker differs from admitted implementation")
        catalog = Catalog()
        report = run(
            directory,
            admitted,
            catalog,
            executable(),
            stop,
            lambda done, total, key: store.progress(
                args.id, args.token, done, total, key
            ),
        )
        if identity() != LOADED_METHOD:
            raise ValueError("Worker source changed before publication")
        if stop.is_set():
            raise Cancelled("Cancelled before transactional publication")
        # Raw-file cross-check is performed independently during qualification.
        # Runtime publication itself uses the native/.measure and waveform gates.
        raw = (directory / "report.json").read_bytes()
        store.finish(
            args.id,
            args.token,
            "completed" if report["accepted"] else "review",
            report=report,
            digest=sha(raw),
        )
    except Cancelled as error:
        try:
            store.finish(
                args.id,
                args.token,
                "interrupted" if parent_lost.is_set() else "cancelled",
                error=str(error),
            )
        except Conflict:
            pass
    except Conflict:
        # A newer workspace owner already fenced this worker; do not overwrite it.
        pass
    except Exception as error:
        try:
            store.finish(
                args.id, args.token, "failed", error=f"{type(error).__name__}: {error}"
            )
        except Conflict:
            pass
    finally:
        requested = stop.is_set()
        stop.set()
        write_json(
            directory / "worker-exit.json",
            {
                "pid": os.getpid(),
                "parent_lost": parent_lost.is_set(),
                "stop_requested": requested,
            },
        )


if __name__ == "__main__":
    main()
