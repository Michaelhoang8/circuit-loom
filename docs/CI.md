# Hosted verification

The authored workflows are separate from the saved studies:

- `test.yml`: original logic tests, new state/HTTP/analysis tests and source checks on Linux/Windows and Node 22/24.
- `characterization.yml`: builds/downloads pinned ngspice 47, runs all 81 points, nine refinements, expected rejection/recovery, independent raw-waveform and external Liberty reconciliation, 19 corruption cases, and five actual native lifecycle drills on Linux and Windows.
- Its browser job uses Playwright 1.58 on Ubuntu 24.04. It opens retained waveforms, checks the measured color scale, launches an actual rejected native point and successful recovery, downloads a report, cancels a grid and checks the narrow layout. Original WebM and workflow reports are uploaded with the actual native records.

The [source diagnosis](../evidence/linux-bootstrap-diagnosis.json) traces the Linux failure to the explicit `--disable-xspice` option: the upstream non-XSPICE branch references a symbol declared only with XSPICE enabled. Bootstrap now uses `--enable-xspice`, matching upstream guidance.

All application network activity is loopback. Bootstrap downloads public pinned distributions; no paid simulation service, cloud hardware or external hardware is contacted. Native figures are model predictions and hosted video is interface evidence, not hardware measurement.
