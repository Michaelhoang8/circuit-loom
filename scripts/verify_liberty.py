"""Parse actual Liberty exports with liberty-parser, then check every timing cell."""

import argparse
import hashlib
import json
from pathlib import Path

from liberty.parser import parse_liberty
import numpy as np


def require(condition, message):
    if not condition:
        raise ValueError(message)


def verify(report, directory):
    counts = 0
    hashes = {}
    for corner, voltage, temperature in (
        ("ff", 1.95, -40),
        ("tt", 1.8, 25),
        ("ss", 1.6, 100),
    ):
        path = directory / (corner + ".lib")
        raw = path.read_bytes()
        parsed = parse_liberty(raw.decode())
        require(
            parsed.group_name == "library"
            and parsed.args == ["circuit_loom_" + corner],
            "Library identity differs",
        )
        require(
            str(parsed["time_unit"]) == '"1ns"'
            and parsed["capacitive_load_unit"] == [1, "pf"],
            "Timing or load units differ",
        )
        require(
            float(parsed["nom_voltage"]) == voltage
            and float(parsed["nom_temperature"]) == temperature,
            "Corner differs",
        )
        template = parsed.get_group("lu_table_template", "slew_load")
        require(
            np.array_equal(template.get_array("index_1").ravel(), [0.02, 0.08, 0.2]),
            "Slew axis differs",
        )
        require(
            np.array_equal(template.get_array("index_2").ravel(), [0.003, 0.01, 0.03]),
            "Load axis differs",
        )
        for attribute, expected in {
            "input_threshold_pct_rise": 50,
            "input_threshold_pct_fall": 50,
            "output_threshold_pct_rise": 50,
            "output_threshold_pct_fall": 50,
            "slew_lower_threshold_pct_rise": 10,
            "slew_upper_threshold_pct_rise": 90,
            "slew_lower_threshold_pct_fall": 10,
            "slew_upper_threshold_pct_fall": 90,
        }.items():
            require(parsed[attribute] == expected, "Threshold declaration differs")
        cells = parsed.get_groups("cell")
        require(
            len(cells) == 2
            and {cell.args[0] for cell in cells}
            == {"sky130_fd_sc_hd__inv_1", "sky130_fd_sc_hd__nand2_1"},
            "Expected exact unique cell inventory",
        )
        for cell in cells:
            name = cell.args[0]
            require(
                name in ("sky130_fd_sc_hd__inv_1", "sky130_fd_sc_hd__nand2_1"),
                "Unknown cell",
            )
            nand = "nand2" in name
            output = cell.get_group("pin", "Y")
            require(
                str(output["function"]) == ('"!(A & B)"' if nand else '"!A"'),
                "Boolean function differs",
            )
            arcs = output.get_groups("timing")
            require(
                len(arcs) == (2 if nand else 1)
                and {str(arc["related_pin"]).strip('"') for arc in arcs}
                == ({"A", "B"} if nand else {"A"}),
                "Arc inventory differs",
            )
            require(
                len(cell.get_groups("pin")) == (3 if nand else 2)
                and {pin.args[0] for pin in cell.get_groups("pin")}
                == ({"A", "B", "Y"} if nand else {"A", "Y"}),
                "Cell pin inventory differs",
            )
            for arc in arcs:
                pin = str(arc["related_pin"]).strip('"')
                require(pin in (("A", "B") if nand else ("A",)), "Related pin differs")
                require(
                    arc["timing_sense"] == "negative_unate"
                    and arc["timing_type"] == "combinational",
                    "Timing sense differs",
                )
                if nand:
                    require(
                        str(arc["when"]) == ('"B"' if pin == "A" else '"A"'),
                        "Sensitizing condition differs",
                    )
                arc_name = ("nand-" if nand else "inv-") + pin.lower()
                for table, metric in (
                    ("cell_rise", "delay_rise_ps"),
                    ("cell_fall", "delay_fall_ps"),
                    ("rise_transition", "transition_rise_ps"),
                    ("fall_transition", "transition_fall_ps"),
                ):
                    exported = arc.get_group(table).get_array("values")
                    expected = [
                        [
                            next(
                                row
                                for row in report["cases"]
                                if row["specification"]["arc"] == arc_name
                                and row["specification"]["corner"] == corner
                                and row["specification"]["slew_ps"] == slew
                                and row["specification"]["load_ff"] == load
                            )["metrics"][metric]
                            / 1000
                            for load in (3, 10, 30)
                        ]
                        for slew in (20, 80, 200)
                    ]
                    require(
                        exported.shape == (3, 3)
                        and np.allclose(exported, expected, rtol=1e-11, atol=1e-13),
                        "Timing values or ps-to-ns conversion differ",
                    )
                    counts += exported.size
        hashes[path.name] = hashlib.sha256(raw).hexdigest()
    return {
        "passed": True,
        "parser": "liberty-parser 0.0.29 (GPL-3.0-or-later), test-only",
        "libraries": 3,
        "parsed_timing_values": counts,
        "sha256": hashes,
        "scope": "External Liberty grammar parse plus exact axes, units, conditions, negative-unate arcs and all 324 rounded table values. Not a complete library or STA signoff.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = verify(
        json.loads((args.run / "report.json").read_bytes()), args.run / "liberty"
    )
    args.output.write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8", newline="\n"
    )
    print(json.dumps(result))


if __name__ == "__main__":
    main()
