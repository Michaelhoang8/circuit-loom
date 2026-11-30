# Circuit Loom

A local standard-cell characterization workbench using **ngspice 47** and pinned **SKY130** transistor models. Inspect actual voltage/current samples, compare delay over slew and load, run a bounded experiment, and export raw waveforms or limited Liberty tables.

The original digital logic simulator remains at `/legacy`; its Boolean and simultaneous-register semantics are preserved.

[Actual browser recording](evidence/ci/46352509376/browser-workflow.mp4) · [Hosted workflow proof](evidence/ci/46352509376/actual-browser-workflow/workflow.json) · [Native and browser CI](https://github.com/Michaelhoang8/circuit-loom/actions/runs/46352509376)

## What runs

- Two publisher cell netlists: `sky130_fd_sc_hd__inv_1` and `sky130_fd_sc_hd__nand2_1`. The NAND has separate A-to-Y and B-to-Y arcs with the other input high.
- **81 native points:** three arcs × three authored process/voltage/temperature combinations × three 10–90% input slews × three lumped loads.
- Four edge measurements per point, independently reconstructed from native samples and checked against ngspice `.measure`. Duration, maximum timestep, input slew and settled rails are publication gates.
- Nine prescribed half-timestep comparisons; a deliberately short recording rejected despite native exit 0; a successful recovery.
- Actual native timeout, cancellation, parent-pipe loss and hard worker-loss drills. A guardian owns and reaps ngspice. Cancelled/interrupted work cannot export a verified report.
- Three Liberty timing libraries parsed with an external grammar parser; all **324** values are reconciled with the native reports.

These are **modeled predictions**, not measured silicon. The PVT combinations change process, voltage and temperature together; they do not isolate one physical cause. No extracted interconnect, layout verification, input-pin capacitance characterization, Monte Carlo, complete library or signoff claim is made.

## Retained local results

All 81 grid points passed, covering **226,285 raw native samples**. The independent processing path differed by at most **9.1e-13 ps** for threshold metrics and **2.9e-14 fJ** for integrated energy. The largest prescribed half-step edge change was **0.270 ps**, below its **0.646 ps** bound. All **19** corrupted-artifact/Liberty cases were rejected. Five real native lifecycle drills verified stop/reap behavior.

These are measurements of this bounded model experiment and its verification, not accuracy estimates against silicon. [Full measured results](evidence/measured-results.json) retain ranges and limits.

## Run

Python 3.13 serves the committed studies without extra packages:

```powershell
python run.py --port 8923
```

Open `http://127.0.0.1:8923`. Choose an arc/corner/slew/load, inspect edge waveforms or the timing surface, and export the selected evidence. The surface maps delay linearly within the selected arc/corner, displays its range and retains numerical labels. The cursor reads a displayed native sample; metrics use the full waveform.

To launch new native runs:

```powershell
python scripts/bootstrap.py
python run.py --port 8923
```

Windows needs 7-Zip on PATH or in its standard folder. Linux needs a C toolchain, make, bison and flex. Bootstrap verifies the official archive and installs locally under `.runtime/ngspice`, using two build jobs. No global simulator installation or arbitrary user SPICE commands are used.

## Verify or reproduce

```powershell
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m unittest discover -s tests -v
node --test
.venv/Scripts/python scripts/verify_reference.py --run studies/grid --output runtime/recheck.json
.venv/Scripts/python scripts/verify_liberty.py --run studies/grid --output runtime/liberty.json
.venv/Scripts/python scripts/verify_mutations.py --run studies/grid --output runtime/mutations.json
```

On Linux use `.venv/bin/python`. Fresh native qualification requires a new output directory:

```powershell
python scripts/qualify.py --output runtime/new-grid
python scripts/qualify_extended.py --grid runtime/new-grid --output runtime/new-extended
python scripts/verify_reference.py --run runtime/new-grid --output runtime/new-grid-oracle.json
python scripts/verify_lifecycle.py --output runtime/new-lifecycle
```

The NumPy oracle imports no application helpers. It parses the saved ASCII vectors, verifies publisher/admission/artifact bindings, reconstructs crossings, integrates signed supply energy and checks displayed samples. Both processing paths use the same SPICE solution; this is not a second transistor simulator.

## Inspect the evidence

- [Native grid and waveforms](studies/grid/) and [refinement/failure cases](studies/qualification/).
- [Independent reconciliation](evidence/grid-oracle.json), [Liberty checks](evidence/liberty-verification.json), [corruption checks](evidence/mutation-verification.json), [actual lifecycle drills](evidence/lifecycle/qualification.json).
- [Architecture and measurement contract](docs/ARCHITECTURE.md), [runbook](docs/RUNBOOK.md), [provenance](docs/PROVENANCE.md), [interview notes](docs/INTERVIEW.md), [original logic bench](docs/LEGACY.md), [hosted workflow scope](docs/CI.md).

## Actual running app

Fourteen captures come from the running local workbench. The [browser session](evidence/browser-session.json) records each UI version, actual submissions and narrow-layout checks. Earlier captures are retained with their original source versions; later ones show the shared-edge, cursor-label and voltage-axis corrections. [Downloaded artifacts](evidence/browser/) are reconciled against native files and the saved SQLite audit in the [independent browser-export report](evidence/browser-export-verification.json).

![Native voltage/current waveform and cell schematic.](docs/screenshots/overview.jpg)

Native voltage/current waveform and cell schematic.

![Rising output edge from the retained inverter study.](docs/screenshots/rising-edge.jpg)

Rising output edge from the retained inverter study.

![Threshold measurements and native sample cursor.](docs/screenshots/waveform-metrics.jpg)

Threshold measurements and native sample cursor.

![Rising delay surface; selected 103.86 ps agrees with the shared rising readout.](docs/screenshots/timing-surface.jpg)

Rising delay surface; selected 103.86 ps agrees with the shared rising readout.

![Pinned model, implementation and native provider identities.](docs/screenshots/source.jpg)

Pinned model, implementation and native provider identities.

![Bounded arc, corner, load, slew and profile configuration.](docs/screenshots/configure.jpg)

Bounded arc, corner, load, slew and profile configuration.

![Actual UI-created NAND-B / SS / 200 ps / 30 fF short recording: 221 samples, 1.05 ns, inference withheld and Liberty unavailable.](docs/screenshots/short-window.jpg)

Actual UI-created NAND-B / SS / 200 ps / 30 fF short recording: 221 samples, 1.05 ns, inference withheld and Liberty unavailable.

![Actual UI-created recovery at the same conditions: 1,620 samples, 391.07 ps falling delay, 604.82 ps transition and 82.55 fJ signed full-window energy.](docs/screenshots/browser-run.jpg)

Actual UI-created recovery at the same conditions: 1,620 samples, 391.07 ps falling delay, 604.82 ps transition and 82.55 fJ signed full-window energy.

![Actual UI grid cancelled after 33 of 81 reconciled points; no report export links.](docs/screenshots/cancellation.jpg)

Actual UI grid cancelled after 33 of 81 reconciled points; no report export links.

![Retained NAND-A / SS / 20 ps / 3 fF full 8 ns waveform with modeled undershoot and overshoot visible.](docs/screenshots/voltage-excursions.jpg)

Retained NAND-A / SS / 20 ps / 3 fF full 8 ns waveform with modeled undershoot and overshoot visible.

![390 px viewport: NAND-A / TT / 80 ps / 10 fF controls and legible stacked schematic.](docs/screenshots/mobile.jpg)

390 px viewport: NAND-A / TT / 80 ps / 10 fF controls and legible stacked schematic.

![Same narrow workflow with voltage and supply-current waveforms.](docs/screenshots/mobile-waveform.jpg)

Same narrow workflow with voltage and supply-current waveforms.

![Preserved digital logic workbench in its dark theme.](docs/screenshots/legacy.jpg)

Preserved digital logic workbench in its dark theme.

![Three actual clock edges after data inputs 1, 0, 0; final q0=0, q1=0, q2=1.](docs/screenshots/legacy-trace.jpg)

Three actual clock edges after data inputs 1, 0, 0; final q0=0, q1=0, q2=1.

## Job reference

Selected simulation, timing-data and scripting duties come from Ciena's employer-attributed **Mixed-Signal IP Integration Engineer – New Grad** reference in Ottawa. That LinkedIn posting is historical; a different official **Hardware Engineer – New Grad** posting corroborates related validation duties, not the identity of the mixed-signal vacancy. The [job-source record](docs/job-source.json) preserves this distinction and access limits. No employment, Cadence experience, board validation or eligibility is implied.

Original code is MIT. SKY130 is Apache-2.0; fonts are SIL OFL; ngspice has the component licences in its original COPYING. Optional test-only `liberty-parser` is GPL-3.0-or-later. See [provenance](docs/PROVENANCE.md).
