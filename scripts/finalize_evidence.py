"""Check retained bindings and generate an exact file/screenshot inventory."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from loom.contract import identity


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def raw_file(path):
    name = path.relative_to(ROOT).as_posix()
    return (
        name.startswith(
            (
                "sources/sky130/",
                "web/fonts/",
                "studies/",
                "evidence/lifecycle/",
                "evidence/ci/",
                "evidence/browser-",
                "evidence/browser/",
                "evidence/ui-before-",
            )
        )
        or name == "sources/ngspice/COPYING"
        or path.suffix in {".gz", ".sqlite", ".png", ".jpg", ".mp4", ".webm"}
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-browser", action="store_true")
    args = parser.parse_args()
    current = identity()
    catalog = json.loads((ROOT / "studies/catalog.json").read_bytes())
    for entry in catalog["runs"]:
        raw = (ROOT / entry["directory"] / "report.json").read_bytes()
        report = json.loads(raw)
        assert sha(raw) == entry["sha256"]
        assert report["implementation"] == current
        assert entry["status"] == ("completed" if report["accepted"] else "review")
    for path in [ROOT / "README.md", *(ROOT / "docs").glob("*.md")]:
        text = path.read_text(encoding="utf-8")
        for match in re.findall(r"\]\(([^)]+)\)", text):
            if "://" in match or match.startswith("#"):
                continue
            relative = unquote(match.split("#", 1)[0].strip("<>"))
            if not (path.parent / relative).exists():
                raise ValueError(
                    f"Broken documentation link: {path.name} -> {relative}"
                )
    session = ROOT / "evidence/browser-session.json"
    if args.require_browser and not session.exists():
        raise ValueError("Actual parent-operated browser session record is required")
    screenshots = []
    for path in sorted((ROOT / "docs/screenshots").glob("*.jpg")):
        with Image.open(path) as image:
            width, height = image.size
            assert image.format == "JPEG"
        screenshots.append(
            {
                "file": path.relative_to(ROOT).as_posix(),
                "bytes": path.stat().st_size,
                "sha256": sha(path.read_bytes()),
                "width": width,
                "height": height,
            }
        )
    if screenshots:
        (ROOT / "evidence/screenshots.json").write_text(
            json.dumps(
                {
                    "kind": "Actual running app captures; workflow descriptions and source chronology are in browser-session.json",
                    "screenshots": screenshots,
                },
                indent=2,
            )
            + "\n",
            encoding="utf-8",
            newline="\n",
        )
    skip = {
        ".git",
        ".runtime",
        ".venv",
        "runtime",
        "node_modules",
        "__pycache__",
        ".ruff_cache",
    }
    entries = []
    for path in sorted(ROOT.rglob("*")):
        if (
            not path.is_file()
            or (
                path.relative_to(ROOT).parts[0] != "evidence"
                and any(part in skip for part in path.relative_to(ROOT).parts)
            )
            or path.name == "file-inventory.json"
        ):
            continue
        raw = path.read_bytes()
        mode = "raw" if raw_file(path) else "LF-normalized text"
        accepted = raw if mode == "raw" else raw.replace(b"\r\n", b"\n")
        entries.append(
            {
                "file": path.relative_to(ROOT).as_posix(),
                "bytes": len(accepted),
                "sha256": sha(accepted),
                "mode": mode,
            }
        )
    result = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "implementation_sha256": current["sha256"],
        "files": entries,
        "browser_record_present": session.exists(),
        "screenshots": len(screenshots),
    }
    (ROOT / "evidence/file-inventory.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(
        json.dumps(
            {
                "files": len(entries),
                "screenshots": len(screenshots),
                "method": current["sha256"],
            }
        )
    )


if __name__ == "__main__":
    main()
