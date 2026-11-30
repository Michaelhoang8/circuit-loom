"""One serial ngspice child, no shell or user-selected netlist commands."""

import hashlib
import os
import json
import sys
from pathlib import Path
import shutil
import subprocess
import time

from .contract import ROOT, canonical, sha


class Cancelled(Exception):
    pass


def file_sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def executable():
    configured = os.environ.get("CIRCUIT_NGSPICE")
    if configured:
        path = Path(configured).resolve()
    elif os.name == "nt":
        path = ROOT / ".runtime/ngspice/Spice64/bin/ngspice_con.exe"
    else:
        path = ROOT / ".runtime/ngspice/bin/ngspice"
        if not path.exists():
            found = shutil.which("ngspice")
            if found:
                path = Path(found)
    if not path.is_file():
        raise ValueError("Install pinned ngspice 47 with scripts/bootstrap.py")
    return path


def provider(path):
    result = subprocess.run(
        [str(path), "--version"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=5,
        check=True,
    )
    if "ngspice-47 " not in result.stdout and "ngspice-47\n" not in result.stdout:
        raise ValueError("This characterization protocol requires ngspice 47")
    files = {path.name: file_sha(path)}
    if os.name == "nt":
        base = path.parent.parent
        for item in sorted(base.rglob("*")):
            if item.is_file() and (
                item.suffix.lower() in (".dll", ".cm", ".osdi") or item.name == "spinit"
            ):
                files[item.relative_to(base).as_posix()] = file_sha(item)
    return {
        "version": "47",
        "version_output": result.stdout,
        "files": files,
        "sha256": sha(canonical(files)),
    }


def execute(path, directory, stop, timeout_s=15):
    if stop.is_set():
        raise Cancelled("Cancelled before native launch")
    if not 0 < timeout_s <= 15:
        raise ValueError("Native time budget must be in (0, 15] seconds")
    directory = Path(directory).resolve()
    process = None
    begun = time.monotonic()
    try:
        with (directory / "guardian.log").open("wb") as output:
            process = subprocess.Popen(
                [
                    getattr(sys, "_base_executable", sys.executable),
                    "-m",
                    "loom.guardian",
                    "--executable",
                    str(path.resolve()),
                    "--directory",
                    str(directory),
                    "--timeout",
                    str(timeout_s),
                ],
                cwd=ROOT,
                stdin=subprocess.PIPE,
                stdout=output,
                stderr=subprocess.STDOUT,
            )
            while process.poll() is None:
                if stop.wait(0.02) and not process.stdin.closed:
                    process.stdin.close()
                if time.monotonic() - begun > timeout_s + 6:
                    raise TimeoutError(
                        "Native guardian did not finish within its cleanup budget"
                    )
            receipt = json.loads((directory / "native-exit.json").read_bytes())
            if stop.is_set() or receipt["reason"] == "parent_eof":
                raise Cancelled("Cancellation reached the owned native process")
            if receipt["reason"] == "timeout":
                raise TimeoutError("Owned ngspice process exceeded its time budget")
            if process.returncode or receipt["exit_code"] != 0 or not receipt["reaped"]:
                raise ValueError(
                    "Native ngspice did not finish cleanly; inspect retained logs"
                )
            return {
                "exit_code": receipt["exit_code"],
                "elapsed_s": receipt["elapsed_s"],
                "pid": receipt["pid"],
                "guardian_pid": process.pid,
                "reaped": True,
            }
    finally:
        if process is not None:
            if process.stdin and not process.stdin.closed:
                process.stdin.close()
            if process.poll() is None:
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    # The guardian itself has a bounded native timeout. Preserve
                    # its exit receipt or explicit failure rather than claiming reaping.
                    process.kill()
                    process.wait(timeout=2)
