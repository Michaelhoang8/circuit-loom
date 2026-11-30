# Hosted verification

The authored workflows are separate from retained local evidence:

- `test.yml`: original logic tests, new state/HTTP/analysis tests and source checks on Linux/Windows and Node 22/24.
- `characterization.yml`: builds/downloads pinned ngspice 47, runs all 81 points, nine refinements, expected rejection/recovery, independent raw-waveform and external Liberty reconciliation, 19 corruption cases, and five actual native lifecycle drills on Linux and Windows.
- Its browser job uses Playwright 1.58 on Ubuntu 24.04. It opens retained waveforms, checks the measured color scale, launches an actual rejected native point and successful recovery, downloads a report, cancels a grid and checks the narrow layout. Original WebM and workflow reports are uploaded with the actual native records.

The [first hosted native run, 46349077603](https://github.com/Michaelhoang8/circuit-loom/actions/runs/46349077603), completed every Windows qualification. Its original artifact is retained under `evidence/ci/46349077603`; a fresh local check reconciles all 226,285 raw samples and 324 Liberty values. Linux failed while compiling ngspice, before any simulation, and the dependent browser job was skipped. Both original artifact payloads and their GitHub ZIP digests are retained in the [run record](../evidence/ci/46349077603/run.json).

The [source diagnosis](../evidence/linux-bootstrap-diagnosis.json) traces the Linux failure to the explicit `--disable-xspice` option: the upstream non-XSPICE branch references a symbol declared only with XSPICE enabled. Bootstrap now uses `--enable-xspice`, matching upstream guidance. The next hosted run must prove the full Linux build and browser workflow. No successful Linux/browser run is claimed yet. The local browser screenshots remain a separate parent-operated workflow; the browser script was authored without local Playwright execution.

All application network activity is loopback. Bootstrap downloads public pinned distributions; no paid simulation service, cloud hardware or external hardware is contacted. Native figures are model predictions and hosted video is interface evidence, not hardware measurement.
