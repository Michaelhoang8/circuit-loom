"""Own one native process; parent pipe EOF also works after a hard worker kill."""

import argparse
import os
from pathlib import Path
import subprocess
import threading
import time

from .contract import write_json


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--executable", type=Path, required=True)
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--timeout", type=float, required=True)
    args = parser.parse_args()
    if not 0 < args.timeout <= 15:
        raise ValueError("Native time budget must be in (0, 15] seconds")
    stopped = threading.Event()

    def parent():
        os.read(0, 1)
        stopped.set()

    threading.Thread(target=parent, daemon=True).start()
    process = None
    reason = "completed"
    begun = time.monotonic()
    directory = args.directory
    try:
        with (directory / "native.log").open("wb") as output:
            if stopped.is_set():
                reason = "parent_eof"
                return 125
            process = subprocess.Popen(
                [str(args.executable), "-n", "-b", "driver.cir"],
                cwd=directory,
                env=dict(os.environ, OMP_NUM_THREADS="1"),
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
            write_json(
                directory / "native-start.json",
                {
                    "pid": process.pid,
                    "guardian_pid": os.getpid(),
                    "executable": str(args.executable),
                },
            )
            while process.poll() is None:
                if stopped.wait(0.02):
                    reason = "parent_eof"
                    return 125
                if time.monotonic() - begun > args.timeout:
                    reason = "timeout"
                    return 124
                if (directory / "native.log").stat().st_size > 2_000_000:
                    reason = "log_limit"
                    return 123
            if process.returncode:
                reason = "native_failure"
                return 122
            return 0
    finally:
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=2)
        write_json(
            directory / "native-exit.json",
            {
                "pid": process.pid if process else None,
                "guardian_pid": os.getpid(),
                "exit_code": process.returncode if process else None,
                "reaped": process is not None and process.poll() is not None,
                "stop_requested": stopped.is_set(),
                "reason": reason,
                "elapsed_s": time.monotonic() - begun,
            },
        )


if __name__ == "__main__":
    raise SystemExit(main())
