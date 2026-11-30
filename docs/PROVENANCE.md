# Provenance and licences

## Models

[The exact source manifest](../sources/sky130/manifest.json) retains URLs, lengths, hashes and Apache-2.0 attribution for 12 original files / 7,313,125 bytes:

- [Primitive models](https://github.com/google/skywater-pdk-libs-sky130_fd_pr), commit `f62031a1be9aefe902d6d54cddd6f59b57627436`.
- [HD cell netlists](https://github.com/google/skywater-pdk-libs-sky130_fd_sc_hd), commit `ac7fb61f06e6470b94e8afdf7c25268f62fbd7b1`.

Both Google repositories were archived in April 2024. They are immutable source references, not a maintained foundry-release claim. Original licences and model headers remain. This is a complete dependency subset for these cells, not the full PDK.

Waveforms are newly computed model predictions under authored conditions, not measured hardware, a public silicon benchmark or data supplied by Ciena.

## Simulator

The [official download page](https://ngspice.sourceforge.io/download.html) and [documentation](https://ngspice.sourceforge.io/docs.html) identify ngspice 47. [Archive pins](../sources/ngspice/manifest.json) include original byte lengths and SHA256. Actual runs retain executable/provider inventories; Windows/Linux binaries need not be byte-identical.

The complete original [COPYING](../sources/ngspice/COPYING) is retained. It lists mixed component licences; ngspice is not described as all MIT. Executables are downloaded or built locally and are not committed.

## Fonts and verification

Saira and Fira Mono are locally bundled with original SIL OFL licences. [Font provenance](../web/fonts/provenance.json) pins Google Fonts commit `5026800714d07231937d92eb4cceabf06e05d74e` and each file hash. Runtime makes no third-party font request.

The application/orchestration uses Python's standard library. Optional verification dependencies are pinned in `requirements-dev.txt`. NumPy supplies independently formulated array calculations. External `liberty-parser 0.0.29` is **GPL-3.0-or-later**, used only by verification tooling; its Lark/SymPy dependencies are not vendored into the app. Original application code is MIT; third-party licences remain separately scoped.

## Evidence

Each point retains its authored deck/driver, compressed original raw/log bytes, native process receipts and result. Gzip uses `mtime=0`; decoded hashes remain available. Reports bind source, method inventory, provider, specification and cases. Commit and execution times are not backdated.

Grid, refinement, rejection/recovery and lifecycle evidence are separate. The NumPy oracle imports no application helpers; it checks saved numerical processing, not independent device physics. External Liberty parsing checks syntax and values, not production readiness. Peer records distinguish source review from executed native tests. Fourteen actual local browser screenshots are retained with explicit UI-source chronology in [browser-session.json](../evidence/browser-session.json) and exact image hashes/dimensions in [screenshots.json](../evidence/screenshots.json). Three captures predate shared-edge synchronization, three use the shared-edge client, three use the corrected input label, and the final five use either the final extrema-aware client or the separately preserved legacy route. Exact intermediate UI assets remain under `evidence/ui-before-*`; native method and waveform bytes did not change for these presentation fixes.

The actual short/recovery/cancel runs retain full native directories and a read-only SQLite backup under `evidence/browser-native`. Downloads preserve their original bytes, including native raw-text line endings. [Independent export reconciliation](../evidence/browser-export-verification.json) checks reports, all 1,620 CSV samples, raw waveform, SS Liberty and the legacy three-edge CSV. [Process checks](../evidence/browser-process-cleanup.json) record that all 36 observed native child PIDs were gone after terminal results. Hosted recordings remain pending until actual execution is retained; local screenshots are not called recordings.

The [job record](job-source.json) distinguishes the historical employer-attributed mixed-signal role from a different primary Ciena hardware role. Titles do not waive the posted experience/tooling requirements; no employment or eligibility is implied.

A later hosted workflow exposed a queued-to-claimed cancellation revision race. The corrected client pins the target, reads its current state and bounds conflict re-observation to three attempts; the transactional API remains unchanged. [Actual HTTP/SQLite client verification](../evidence/cancellation-race-verification.json) retains the forced claim interleaving and single cancellation audit event. The [pre-fix client](../evidence/ui-before-cancel-race/app.js) preserves the 14 local screenshots' original attribution; no new local captures are claimed for this follow-up.
