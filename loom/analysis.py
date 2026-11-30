"""Read native ASCII output and compute explicit threshold/settling/energy checks."""

import math
import re

FIELDS = ("time", "v(a)", "v(y)", "i(vdd)")


def read_raw(raw):
    if len(raw) > 4000000:
        raise ValueError("Native waveform exceeds 4 MB bound")
    text = raw.decode("ascii").replace("\r\n", "\n")
    header, values = text.split("Values:\n", 1)
    count = int(re.search(r"No\. Points:\s*(\d+)", header)[1])
    if (
        not 100 <= count <= 40000
        or int(re.search(r"No\. Variables:\s*(\d+)", header)[1]) != 4
    ):
        raise ValueError("Unexpected native waveform dimensions")
    names = re.findall(
        r"^\s*\d+\s+(\S+)\s+\S+\s*$", header.split("Variables:\n")[1], re.M
    )
    if tuple(names) != FIELDS:
        raise ValueError("Native vector names/order differ")
    tokens = values.split()
    if len(tokens) != count * 5:
        raise ValueError("Truncated or extra native sample values")
    rows = []
    for i in range(count):
        item = tokens[5 * i : 5 * i + 5]
        if int(item[0]) != i:
            raise ValueError("Discontinuous native sample index")
        row = tuple(map(float, item[1:]))
        if not all(math.isfinite(x) for x in row) or (rows and row[0] <= rows[-1][0]):
            raise ValueError("Nonfinite or nonmonotonic native waveform")
        rows.append(row)
    if rows[0][0] != 0:
        raise ValueError("Native waveform must begin at time zero")
    return rows


def crossing(rows, column, threshold, rising, start, end):
    found = []
    for left, right in zip(rows, rows[1:]):
        a, b = left[column], right[column]
        crosses = a < threshold <= b if rising else a > threshold >= b
        if crosses:
            time = left[0] + (threshold - a) * (right[0] - left[0]) / (b - a)
            if start <= time <= end:
                found.append(time)
    if len(found) != 1:
        raise ValueError(
            f"Expected one {'rising' if rising else 'falling'} crossing, found {len(found)}"
        )
    return found[0]


def interpolate(rows, column, target):
    if not rows[0][0] <= target <= rows[-1][0]:
        raise ValueError("Required settling time is outside native output")
    for left, right in zip(rows, rows[1:]):
        if left[0] <= target <= right[0]:
            fraction = (target - left[0]) / (right[0] - left[0])
            return left[column] + fraction * (right[column] - left[column])
    raise ValueError("Missing interpolation interval")


def metrics(rows, voltage):
    edges = {}
    for name, rising, start, end in (
        ("input-rise", True, 0.9e-9, 3.5e-9),
        ("input-fall", False, 3.9e-9, 7.5e-9),
    ):
        edges[name] = {
            str(percent): crossing(rows, 1, percent / 100 * voltage, rising, start, end)
            for percent in (10, 50, 90)
        }
        output_name = "output-fall" if rising else "output-rise"
        edges[output_name] = {
            str(percent): crossing(
                rows, 2, percent / 100 * voltage, not rising, start, end
            )
            for percent in (10, 50, 90)
        }
    result = {
        "delay_fall_ps": (edges["output-fall"]["50"] - edges["input-rise"]["50"])
        * 1e12,
        "delay_rise_ps": (edges["output-rise"]["50"] - edges["input-fall"]["50"])
        * 1e12,
        "transition_fall_ps": (edges["output-fall"]["10"] - edges["output-fall"]["90"])
        * 1e12,
        "transition_rise_ps": (edges["output-rise"]["90"] - edges["output-rise"]["10"])
        * 1e12,
        "input_rise_ps": (edges["input-rise"]["90"] - edges["input-rise"]["10"]) * 1e12,
        "input_fall_ps": (edges["input-fall"]["10"] - edges["input-fall"]["90"]) * 1e12,
        "low_settled_v": interpolate(rows, 2, 3.5e-9),
        "high_settled_v": interpolate(rows, 2, 7.5e-9),
    }
    # Source current is positive into Vdd's positive terminal; delivery is -V*I.
    result["delivered_energy_fj"] = (
        -voltage
        * math.fsum((b[0] - a[0]) * (a[3] + b[3]) / 2 for a, b in zip(rows, rows[1:]))
        * 1e15
    )
    return result, edges


def native_measures(log):
    values = {}
    for name in ("delay_fall", "delay_rise", "transition_fall", "transition_rise"):
        match = re.search(rf"^{name}\s*=\s*([-+0-9.eE]+)", log, re.M)
        if match:
            value = float(match[1]) * 1e12
            if not math.isfinite(value):
                raise ValueError("Nonfinite native measure")
            values[name + "_ps"] = value
    return values


def qualify(rows, voltage, slew, log, *, stop_s, maximum_step_s):
    failures = []
    if abs(rows[-1][0] - stop_s) > 1e-20:
        failures.append("Native waveform does not reach the requested stop time")
    if any(b[0] - a[0] > maximum_step_s * (1 + 1e-9) for a, b in zip(rows, rows[1:])):
        failures.append("Native timestep exceeds the requested maximum")
    native = native_measures(log)
    calculated = edges = None
    try:
        calculated, edges = metrics(rows, voltage)
    except ValueError as error:
        failures.append(str(error))
    if len(native) != 4:
        failures.append("Native .measure output lacks all four edge measurements")
    if calculated:
        for name, value in native.items():
            if abs(calculated[name] - value) > max(0.001, abs(value) * 1e-5):
                failures.append("Native threshold measure disagrees: " + name)
        for name in (
            "delay_fall_ps",
            "delay_rise_ps",
            "transition_fall_ps",
            "transition_rise_ps",
        ):
            if not 0 < calculated[name] < 2000:
                failures.append("Edge is outside declared 0-2000 ps bound: " + name)
        if any(
            abs(calculated[name] - slew) > 1e-5
            for name in ("input_rise_ps", "input_fall_ps")
        ):
            failures.append("Stimulus 10-90 percent slew differs from requested value")
        if (
            abs(calculated["low_settled_v"]) > voltage * 0.02
            or abs(calculated["high_settled_v"] - voltage) > voltage * 0.02
        ):
            failures.append("Output does not settle within two percent of its rail")
    return {
        "accepted": not failures,
        "failures": failures,
        "metrics": calculated,
        "thresholds_s": edges,
        "native_measures": native,
        "rows": len(rows),
        "duration_s": rows[-1][0],
    }
