# Runbook

Serve studies with `python run.py --port 8923`. `--workspace runtime/another-workspace` creates separate history. One OS owner lock protects each workspace.

Run `python scripts/bootstrap.py` before new native work. It verifies official archive length/SHA256 and writes `.runtime/ngspice/bootstrap.json`. Windows uses the official 7z bundle; Linux compiles with two build jobs and a local prefix. Binaries and temporary builds are ignored by Git.

Choose arc, corner, slew and load, then **Characterize**. A point uses those settings; the grid runs all 81 declared conditions. Changing selectors inspects a different record without editing an existing run. History distinguishes retained studies from local UUIDs.

**Short window** deliberately fails the crossing gate even though ngspice exits 0. Run **Standard** afterward to demonstrate recovery. Rejected evidence remains inspectable.

Cancel through the configuration drawer and wait for a terminal status. Cancellation is revisioned; pending or cancelled work has no report export. Logs, `native-exit.json` and `runtime/workbench/ledger.sqlite` preserve the actual result. On restart, incomplete claimed work is interrupted, not resumed or relabelled successful.

For code/model changes, stop the owned service, edit, restart and regenerate studies. Loaded-source checks reject admission after on-disk code changes. Keep provisional experiments under ignored `.runtime/`; retain a coherent final source/evidence set.

`/api/health` reports worker liveness and temporary queue errors. SQLite lock timeouts are retried. Persistent external locks require releasing their owner; the service does not delete or replace the database.

Admission stops at two active requests or 80 total records. Preserve a full workspace and choose a new one rather than deleting evidence. Native grids use more disk than points; no automated retention deletion runs.

`verify_reference.py` checks saved evidence without ngspice. `verify_mutations.py` modifies temporary copies only. `verify_lifecycle.py` deliberately stops its own local processes in a newly created workspace. Hosted workflows author Windows/Linux native checks and an actual Chromium recording; authored CI is not a successful hosted execution until a run completes.

To reconcile the actual browser downloads without launching the simulator:

```powershell
.venv/Scripts/python scripts/verify_browser_exports.py --snapshots evidence/browser-native --downloads evidence/browser --output runtime/browser-recheck.json
```

This verifies the two terminal reports and immutable request/audit bindings, complete recovery raw/CSV samples, the downloaded SS Liberty and the independent legacy shift-register recurrence. It reads the saved SQLite snapshot; it does not alter the live workbench.

A Cancel click remains bound to that run if selection changes. The client reads the current revision and re-observes only an HTTP 409 conflict, at most three attempts; a queued-to-running claim can legitimately change the revision. Terminal states are shown as observed, and network failures are not automatically retried. `scripts/verify_cancel_race.py --output runtime/cancel-race.json` exercises this boundary through actual HTTP and SQLite with a controlled claim interleaving, without a browser or native simulator.
