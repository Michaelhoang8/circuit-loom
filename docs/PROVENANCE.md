# Provenance and licences

## Models

[The exact source manifest](../sources/sky130/manifest.json) retains URLs, lengths, hashes and Apache-2.0 attribution for 12 original files / 7,313,125 bytes:

- [Primitive models](https://github.com/google/skywater-pdk-libs-sky130_fd_pr), commit `f62031a1be9aefe902d6d54cddd6f59b57627436`.
- [HD cell netlists](https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hd), commit `ac7fb61f06e6470b94e8afdf7c25268f62fbd7b1`.

Both Google repositories were archived in April 2024. They are immutable source references, not a maintained foundry-release claim. Original licences and model headers remain. This is a complete dependency subset for these cells, not the full PDK.

## Simulator

The [official download page](https://ngspice.sourceforge.io/download.html) and [documentation](https://ngspice.sourceforge.io/docs.html) identify ngspice 47. [Archive pins](../sources/ngspice/manifest.json) include original byte lengths and SHA256. Actual runs retain executable/provider inventories; Windows/Linux binaries need not be byte-identical.

The complete original [COPYING](../sources/ngspice/COPYING) is retained. It lists mixed component licences; ngspice is not described as all MIT. Executables are downloaded or built locally and are not committed.

## Fonts and verification

Graduate and Instrument Sans are bundled with their SIL Open Font Licences in `web/fonts/` and `relay/page/`. The app makes no font requests.

The application/orchestration uses Python's standard library. Optional verification dependencies are pinned in `requirements-dev.txt`. NumPy supplies independently formulated array calculations. External `liberty-parser 0.0.29` is **GPL-3.0-or-later**, used only by verification tooling; its Lark/SymPy dependencies are not vendored into the app. Original application code is MIT; third-party licences remain separately scoped.

## Evidence

Each point keeps its deck and driver, the compressed raw and log files, process records and the result. Reports bind the source files, method, simulator and cases together with hashes.

The NumPy checker shares no code with the app. It checks the arithmetic on saved voltages, not the physics. The Liberty parser checks syntax and values, not whether a table is ready for real chips.

## Relay race

`relay/record.py` uses the same model files with ngspice 42. Its solo times agree with the ngspice 47 study within about 1%, and a test holds it there.
