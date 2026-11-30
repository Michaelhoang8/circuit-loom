"""Explicit characterization conditions, strict requests and method identities."""

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ARCS = {"inv-a": ("inv", "A"), "nand-a": ("nand2", "A"), "nand-b": ("nand2", "B")}
CORNERS = {
    "ff": {"voltage_v": 1.95, "temperature_c": -40},
    "tt": {"voltage_v": 1.8, "temperature_c": 25},
    "ss": {"voltage_v": 1.6, "temperature_c": 100},
}
SLEWS_PS = (20, 80, 200)
LOADS_FF = (3, 10, 30)
METHOD_FILES = (
    "loom/contract.py",
    "loom/source.py",
    "loom/analysis.py",
    "loom/native.py",
    "loom/guardian.py",
    "loom/pipeline.py",
    "loom/store.py",
    "loom/service.py",
    "loom/worker.py",
    "loom/export.py",
)


def canonical(value):
    return json.dumps(
        value,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write_json(path, value):
    path.write_bytes(canonical(value) + b"\n")


def now():
    return datetime.now(timezone.utc).isoformat()


def identity():
    files = {
        name: sha((ROOT / name).read_bytes().replace(b"\r\n", b"\n"))
        for name in METHOD_FILES
    }
    return {
        "schema": "circuit-method/v1",
        "sha256": sha(canonical(files)),
        "files": files,
    }


def specification(value):
    expected = {"arc", "corner", "slew_ps", "load_ff", "profile", "scope"}
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError("Choose arc, corner, slew_ps, load_ff, profile and scope only")
    for key, allowed in (
        ("arc", ARCS),
        ("corner", CORNERS),
        ("profile", ("standard", "refined", "short-window")),
        ("scope", ("point", "grid")),
    ):
        if not isinstance(value[key], str) or value[key] not in allowed:
            raise ValueError("Unknown " + key)
    for key, allowed in (("slew_ps", SLEWS_PS), ("load_ff", LOADS_FF)):
        if type(value[key]) is not int or value[key] not in allowed:
            raise ValueError("Choose a declared " + key)
    if value["scope"] == "grid" and value["profile"] != "standard":
        raise ValueError(
            "Grid runs use the standard step; refinement and failure drills are single points"
        )
    return dict(value)


def points(value):
    value = specification(value)
    if value["scope"] == "point":
        return [value]
    return [
        {
            "arc": arc,
            "corner": corner,
            "slew_ps": slew,
            "load_ff": load,
            "profile": "standard",
            "scope": "point",
        }
        for arc in ARCS
        for corner in CORNERS
        for slew in SLEWS_PS
        for load in LOADS_FF
    ]


def point_key(value):
    return f"{value['arc']}-{value['corner']}-{value['slew_ps']}ps-{value['load_ff']}ff-{value['profile']}"
