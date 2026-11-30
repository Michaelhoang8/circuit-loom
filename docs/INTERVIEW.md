# Explaining Circuit Loom

“I built a small cell-characterization workflow around a real circuit simulator. I used two published SKY130 netlists and their model dependencies, drove them at declared slews and loads, and made the resulting timing measurements inspectable. The UI shows actual native voltage and current samples and exports raw vectors or a limited Liberty subset.”

The grid contains 81 actual ngspice executions. NAND has separate timing arcs because A and B exercise different transistor positions; its other input is held high so the output can switch.

Native exit 0 is insufficient. A shortened recording still exits successfully but misses crossings and fails qualification. Duration, timestep, rail settling and input slew are additional gates. A separate NumPy path parses raw vectors and reconstructs the measurements. It uses the same solver solution, not a second device simulator.

Nine prescribed half-step comparisons test sensitivity within an explicit tolerance. Small differences support those selected timestep choices; they do not establish all possible cases are converged.

Process ownership is part of the project. A private pipe connects worker to guardian; the guardian owns ngspice. Killing the worker closes the pipe, so native cleanup does not rely on the worker's finally block. Actual loss/cancellation drills retain process receipts and verify native termination.

Files appearing on disk are not publication. SQLite requires the frozen request, exact case inventory, completed progress, qualification state and digest. Revisioned cancellation wins if it commits first. Restarted unfinished work is interrupted; repeats create new history.

The timing surface uses actual delay values and a visible within-arc/corner scale. The cursor selects a native displayed sample, while all measurements use full data.

Be precise about limits: these are modeled predictions, not measured silicon; PVT combinations change three factors together; full-window supply energy includes leakage; exported Liberty omits required production library data; there is no Cadence, extracted layout, hardware, STA or signoff claim. The preserved digital logic bench separately uses zero-delay Boolean semantics.
