"""Actual native timeout, cancellation, parent EOF and hard worker-loss drills."""

import argparse
import ctypes
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from loom.contract import identity, write_json
from loom.native import Cancelled, execute, executable, provider
from loom.pipeline import deck
from loom.source import Catalog
from loom.store import Store


def require(condition, message):
    if not condition:
        raise ValueError(message)


def alive(pid):
    if os.name == "nt":
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.OpenProcess.restype = ctypes.c_void_p
        kernel.OpenProcess.argtypes = (ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32)
        kernel.GetExitCodeProcess.argtypes = (
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_uint32),
        )
        kernel.CloseHandle.argtypes = (ctypes.c_void_p,)
        handle = kernel.OpenProcess(0x1000, 0, pid)
        if not handle:
            return False
        code = ctypes.c_uint32()
        try:
            require(
                kernel.GetExitCodeProcess(handle, ctypes.byref(code)),
                "Cannot inspect owned native PID",
            )
            return code.value == 259
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
        # A reparented guardian can briefly be a zombie until init reaps it.
        status = Path(f"/proc/{pid}/stat")
        return not status.exists() or status.read_text().split(") ", 1)[1][0] != "Z"
    except ProcessLookupError:
        return False


def await_native(directory, process):
    deadline = time.monotonic() + 25
    while time.monotonic() < deadline:
        require(process.poll() is None, "Worker ended before active native evidence")
        for path in directory.glob("*/native-start.json"):
            if not path.with_name("native-exit.json").exists():
                value = json.loads(path.read_bytes())
                if alive(value["pid"]):
                    return path.parent, value
        time.sleep(0.005)
    raise TimeoutError("No active owned ngspice process observed")


def await_exit(stage, native_pid):
    deadline = time.monotonic() + 8
    path = stage / "native-exit.json"
    while time.monotonic() < deadline:
        if path.exists():
            receipt = json.loads(path.read_bytes())
            if receipt["reaped"] and not alive(native_pid):
                return receipt
        time.sleep(0.02)
    raise TimeoutError("Native process was not reaped after loss/cancel")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    require(not output.exists(), "Choose a new lifecycle evidence directory")
    output.mkdir(parents=True)
    catalog, native = Catalog(), executable()
    source_method = identity()
    native_provider = provider(native)
    results = []
    for name in ("timeout", "direct-cancel"):
        directory = output / name
        stage = directory / "point"
        stage.mkdir(parents=True)
        catalog.materialize(directory / "models")
        spec = dict(
            arc="inv-a",
            corner="tt",
            slew_ps=80,
            load_ff=10,
            profile="standard",
            scope="point",
        )
        circuit, driver, _, _ = deck(spec)
        # Deliberately long authored simulation, stopped before completion.
        circuit = circuit.replace(
            ".tran 5e-12 8e-09 0 5e-12", ".tran 1e-13 1e-6 0 1e-13"
        )
        (stage / "simulation.cir").write_text(circuit, encoding="ascii", newline="\n")
        (stage / "driver.cir").write_text(driver, encoding="ascii", newline="\n")
        stop = threading.Event()
        timer = None
        if name == "direct-cancel":
            timer = threading.Timer(0.3, stop.set)
            timer.start()
        expected = TimeoutError if name == "timeout" else Cancelled
        try:
            execute(native, stage, stop, timeout_s=0.3 if name == "timeout" else 15)
            raise ValueError("Long native workload unexpectedly completed")
        except expected:
            pass
        finally:
            if timer:
                timer.cancel()
                timer.join()
        receipt = json.loads((stage / "native-exit.json").read_bytes())
        require(
            receipt["reaped"] and receipt["pid"] and not alive(receipt["pid"]),
            "Stopped native PID still alive",
        )
        require(
            receipt["reason"] == ("timeout" if name == "timeout" else "parent_eof"),
            "Native stop reason differs",
        )
        results.append(dict(name=name, native=receipt, no_live_native_pid=True))
    for name in ("user-cancel", "parent-eof", "hard-worker-loss"):
        workspace = output / name
        store = Store(workspace / "ledger.sqlite")
        payload = dict(
            specification=dict(
                arc="inv-a",
                corner="tt",
                slew_ps=80,
                load_ff=10,
                profile="standard",
                scope="grid",
            ),
            implementation=source_method,
            source_sha256=catalog.sha256,
            provider=native_provider,
        )
        ident, _ = store.submit(name, payload)
        claimed, token = store.claim()
        require(claimed == ident, "Claim identity differs")
        directory = workspace / "runs" / ident
        directory.mkdir(parents=True)
        process = None
        with (directory / "worker.log").open("wb") as log:
            try:
                process = subprocess.Popen(
                    [
                        getattr(sys, "_base_executable", sys.executable),
                        "-m",
                        "loom.worker",
                        "--workspace",
                        str(workspace),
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
                stage, started = await_native(directory, process)
                if name == "user-cancel":
                    store.cancel(ident, store.get(ident)["revision"])
                    (directory / "cancel").write_text("requested", encoding="ascii")
                elif name == "parent-eof":
                    process.stdin.close()
                else:
                    process.kill()
                process.wait(timeout=12)
                receipt = await_exit(stage, started["pid"])
                if name == "hard-worker-loss":
                    store.recover()
                row = store.get(ident)
                expected = "cancelled" if name == "user-cancel" else "interrupted"
                require(
                    row["status"] == expected and row["report_sha"] is None,
                    "Lost/cancelled worker published a report",
                )
                require(
                    receipt["reason"] == "parent_eof",
                    "Guardian did not observe parent cancellation/loss",
                )
                results.append(
                    dict(
                        name=name,
                        id=ident,
                        worker_pid=process.pid,
                        worker_exit=process.returncode,
                        observed_active_native=started,
                        native=receipt,
                        state=row["status"],
                        no_export=row["report_sha"] is None,
                        no_live_native_pid=True,
                        events=row["events"],
                    )
                )
            finally:
                if process:
                    if process.stdin and not process.stdin.closed:
                        process.stdin.close()
                    if process.poll() is None:
                        process.kill()
                        process.wait(timeout=5)
        print(f"Actual {name}: terminal and native cleanup verified", flush=True)
    require(
        identity() == source_method, "Method changed during lifecycle qualification"
    )
    write_json(
        output / "qualification.json",
        dict(
            passed=True,
            implementation=source_method,
            provider=native_provider,
            source_sha256=catalog.sha256,
            cases=results,
            scope="Actual local ngspice subprocesses and SQLite workspaces; no browser, remote simulator or arbitrary process cleanup. Hard worker loss is tested; forcible simultaneous guardian/native termination is outside this protocol.",
        ),
    )
    print(json.dumps({"passed": True, "actual_native_lifecycle_cases": len(results)}))


if __name__ == "__main__":
    main()
