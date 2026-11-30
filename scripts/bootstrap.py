"""Download the pinned official ngspice 47 distribution into the ignored runtime."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import urllib.request

ROOT = Path(__file__).resolve().parents[1]


def run(command, directory, logfile, timeout):
    with logfile.open("wb") as output:
        subprocess.run(
            command,
            cwd=directory,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            timeout=timeout,
            check=True,
        )


def main():
    manifest = json.loads((ROOT / "sources/ngspice/manifest.json").read_bytes())
    filename = "ngspice-47_64.7z" if os.name == "nt" else "ngspice-47.tar.gz"
    archive = next(row for row in manifest["archives"] if row["file"] == filename)
    cache = ROOT / ".runtime/downloads"
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / filename
    if not path.exists():
        request = urllib.request.Request(
            archive["url"],
            headers={
                "User-Agent": "CircuitLoom/1.0 (https://github.com/Michaelhoang8/circuit-loom)"
            },
        )
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read(archive["bytes"] + 1)
        if (
            len(raw) != archive["bytes"]
            or hashlib.sha256(raw).hexdigest() != archive["sha256"]
        ):
            raise ValueError("Official archive does not match the pinned bytes")
        path.write_bytes(raw)
    raw = path.read_bytes()
    if (
        len(raw) != archive["bytes"]
        or hashlib.sha256(raw).hexdigest() != archive["sha256"]
    ):
        raise ValueError("Cached archive failed its length/hash check")
    runtime = ROOT / ".runtime/ngspice"
    runtime.mkdir(exist_ok=True)
    if os.name == "nt":
        seven = shutil.which("7z") or "C:/Program Files/7-Zip/7z.exe"
        if not Path(seven).is_file():
            raise ValueError("Install 7-Zip or put its 7z executable on PATH")
        run(
            [seven, "x", str(path), "-o" + str(runtime), "-y"],
            ROOT,
            runtime / "extract.log",
            60,
        )
        executable = runtime / "Spice64/bin/ngspice_con.exe"
        commands = [[seven, "x", filename, "-o.runtime/ngspice", "-y"]]
    else:
        build = ROOT / ".runtime/ngspice-build"
        build.mkdir(exist_ok=True)
        source = build / "ngspice-47"
        if not source.exists():
            with tarfile.open(path) as stream:
                stream.extractall(build, filter="data")
        release = build / "release"
        release.mkdir(exist_ok=True)
        commands = [
            [
                str(source / "configure"),
                "--prefix=" + str(runtime),
                "--with-x=no",
                "--with-readline=no",
                "--disable-osdi",
                "--disable-xspice",
                "CFLAGS=-O2",
            ],
            ["make", "-j2"],
            ["make", "install"],
        ]
        for index, command in enumerate(commands):
            run(command, release, runtime / f"build-{index}.log", 600)
        executable = runtime / "bin/ngspice"
    result = subprocess.run(
        [str(executable), "--version"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=5,
        check=True,
    )
    if "ngspice-47" not in result.stdout:
        raise ValueError("Unexpected provider version after installation")
    receipt = {
        "source_archive": archive,
        "commands": commands,
        "version_output": result.stdout,
        "executable_sha256": hashlib.sha256(executable.read_bytes()).hexdigest(),
        "license": "See sources/ngspice/COPYING for the complete component notices",
    }
    (runtime / "bootstrap.json").write_text(
        json.dumps(receipt, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(
        json.dumps(
            {"installed": str(executable), "sha256": receipt["executable_sha256"]}
        )
    )


if __name__ == "__main__":
    main()
