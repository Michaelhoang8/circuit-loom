"""Keep the exact accepted source bytes; native jobs never reopen mutable models."""

import json
from pathlib import Path

from .contract import ROOT, sha


class Catalog:
    def __init__(self, directory=None):
        self.directory = Path(directory or ROOT / "sources/sky130")
        self.manifest_raw = (self.directory / "manifest.json").read_bytes()
        self.manifest = json.loads(self.manifest_raw)
        required = {"pr/LICENSE", "hd/LICENSE"}
        for device in ("nfet_01v8", "pfet_01v8_hvt"):
            required.update(
                f"pr/cells/{device}/sky130_fd_pr__{device}__{corner}.pm3.spice"
                for corner in ("ff", "tt", "ss")
            )
            required.add(
                f"pr/cells/{device}/sky130_fd_pr__{device}__mismatch.corner.spice"
            )
        required.update(
            f"hd/cells/{cell}/sky130_fd_sc_hd__{cell}_1.spice"
            for cell in ("inv", "nand2")
        )
        rows = self.manifest["files"]
        if len(rows) != len(required) or {item["file"] for item in rows} != required:
            raise ValueError(
                "Source inventory must contain the exact complete dependency subset"
            )
        self.files = {}
        for item in rows:
            raw = (self.directory / item["file"]).read_bytes()
            if len(raw) != item["bytes"] or sha(raw) != item["sha256"]:
                raise ValueError("Publisher source mismatch: " + item["file"])
            self.files[item["file"]] = raw
        self.sha256 = sha(self.manifest_raw)

    def unchanged(self):
        if (self.directory / "manifest.json").read_bytes() != self.manifest_raw:
            raise ValueError("Source manifest changed during execution")
        for name, raw in self.files.items():
            if (self.directory / name).read_bytes() != raw:
                raise ValueError("Publisher source changed during execution: " + name)

    def materialize(self, directory):
        for name, raw in self.files.items():
            path = directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        (directory / "manifest.json").write_bytes(self.manifest_raw)
