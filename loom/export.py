"""Verified raw-waveform exports and deliberately limited Liberty timing tables."""

import csv
import gzip
import io

from .analysis import read_raw
from .contract import ARCS, CORNERS, LOADS_FF, SLEWS_PS, point_key, sha


def waveform(directory, case):
    artifact = case["artifacts"]["waveform"]
    raw = (directory / case["id"] / "waveform.raw.gz").read_bytes()
    if len(raw) != artifact["bytes"] or sha(raw) != artifact["sha256"]:
        raise ValueError("Native waveform archive changed")
    with gzip.GzipFile(fileobj=io.BytesIO(raw)) as stream:
        decoded = stream.read(4000001)
    if (
        len(decoded) > 4000000
        or len(decoded) != artifact["decoded_bytes"]
        or sha(decoded) != artifact["decoded_sha256"]
    ):
        raise ValueError("Native waveform decoded identity mismatch")
    return decoded


def waveform_csv(directory, case):
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["time_s", "input_v", "output_v", "supply_current_a"])
    writer.writerows(read_raw(waveform(directory, case)))
    return output.getvalue().encode()


def measurements_csv(report):
    output = io.StringIO(newline="")
    writer = csv.writer(output, lineterminator="\n")
    names = [
        "delay_fall_ps",
        "delay_rise_ps",
        "transition_fall_ps",
        "transition_rise_ps",
        "delivered_energy_fj",
    ]
    writer.writerow(
        ["arc", "corner", "input_slew_10_90_ps", "load_ff", "accepted", *names]
    )
    for case in report["cases"]:
        spec = case["specification"]
        writer.writerow(
            [
                spec["arc"],
                spec["corner"],
                spec["slew_ps"],
                spec["load_ff"],
                case["accepted"],
                *[(case["metrics"] or {}).get(name) for name in names],
            ]
        )
    return output.getvalue().encode()


def liberty(report, corner):
    if (
        corner not in CORNERS
        or not report["accepted"]
        or report["specification"]["scope"] != "grid"
    ):
        raise ValueError(
            "Liberty timing export requires a fully accepted standard 81-point grid"
        )
    cases = {case["id"]: case for case in report["cases"]}
    expected = {
        point_key(
            {
                "arc": arc,
                "corner": c,
                "slew_ps": slew,
                "load_ff": load,
                "profile": "standard",
            }
        )
        for arc in ARCS
        for c in CORNERS
        for slew in SLEWS_PS
        for load in LOADS_FF
    }
    if set(cases) != expected or len(report["cases"]) != 81:
        raise ValueError("Timing grid has missing, duplicate or unexpected points")
    condition = CORNERS[corner]
    lines = [
        "/* Authored modeled timing subset. Not a complete or signoff library.",
        f"   Source {report['source_sha256']}; method {report['implementation']['sha256']}.",
        "   No pin capacitance, internal power, leakage tables, layout parasitics or constraints. */",
        f"library (circuit_loom_{corner}) {{",
        "  delay_model : table_lookup;",
        '  time_unit : "1ns";',
        '  voltage_unit : "1V";',
        '  current_unit : "1mA";',
        "  capacitive_load_unit (1,pf);",
        f"  nom_voltage : {condition['voltage_v']};",
        f"  nom_temperature : {condition['temperature_c']};",
        "  input_threshold_pct_rise : 50;",
        "  input_threshold_pct_fall : 50;",
        "  output_threshold_pct_rise : 50;",
        "  output_threshold_pct_fall : 50;",
        "  slew_lower_threshold_pct_rise : 10;",
        "  slew_upper_threshold_pct_rise : 90;",
        "  slew_lower_threshold_pct_fall : 10;",
        "  slew_upper_threshold_pct_fall : 90;",
        "  lu_table_template (slew_load) {",
        "    variable_1 : input_net_transition;",
        "    variable_2 : total_output_net_capacitance;",
        '    index_1 ("0.02, 0.08, 0.2");',
        '    index_2 ("0.003, 0.01, 0.03");',
        "  }",
    ]
    for cell, arcs in (("inv", ("inv-a",)), ("nand2", ("nand-a", "nand-b"))):
        lines.append(f"  cell (sky130_fd_sc_hd__{cell}_1) {{")
        for pin in ("A",) if cell == "inv" else ("A", "B"):
            lines.append(f"    pin ({pin}) {{ direction : input; }}")
        function = "!A" if cell == "inv" else "!(A & B)"
        lines.extend([f'    pin (Y) {{ direction : output; function : "{function}";'])
        for arc in arcs:
            pin = ARCS[arc][1]
            lines.extend(
                [
                    "      timing () {",
                    f'        related_pin : "{pin}";',
                    "        timing_sense : negative_unate;",
                    "        timing_type : combinational;",
                ]
            )
            if cell == "nand2":
                lines.append(f'        when : "{"B" if pin == "A" else "A"}";')
            for table, metric in (
                ("cell_rise", "delay_rise_ps"),
                ("cell_fall", "delay_fall_ps"),
                ("rise_transition", "transition_rise_ps"),
                ("fall_transition", "transition_fall_ps"),
            ):
                lines.append(f"        {table} (slew_load) {{")
                rows = []
                for slew in SLEWS_PS:
                    values = [
                        cases[
                            point_key(
                                {
                                    "arc": arc,
                                    "corner": corner,
                                    "slew_ps": slew,
                                    "load_ff": load,
                                    "profile": "standard",
                                }
                            )
                        ]["metrics"][metric]
                        / 1000
                        for load in LOADS_FF
                    ]
                    rows.append(
                        '"' + ", ".join(f"{value:.12g}" for value in values) + '"'
                    )
                lines.append("          values (" + ", ".join(rows) + ");")
                lines.append("        }")
            lines.append("      }")
        lines.extend(["    }", "  }"])
    lines.extend(["}", ""])
    return "\n".join(lines).encode()
