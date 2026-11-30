# Architecture and measurement contract

`loopback HTTP → immutable SQLite request → one worker → stdin-EOF guardian → ngspice`

One workspace has one OS lifetime lock. SQLite `BEGIN IMMEDIATE` serializes admission, claim, progress, cancellation and publication. There are at most two active requests and 80 historical requests. Every job freezes its specification, source hash, native-provider inventory and loaded-method identity. Worker tokens fence mutations; progress is contiguous and publication requires the exact complete case inventory and qualification state.

The simulator runs serially, with a 15-second per-point deadline and 2 MB log bound. The guardian owns/reaps ngspice and watches a private stdin pipe. Hard worker death closes that pipe even when the worker's finally block cannot execute. The service also bounds a worker to 180 seconds. Actual native exit receipts distinguish completion, EOF cancellation, timeout and failure. Forcible simultaneous termination of guardian and native process is outside this protocol.

Cancellation uses an observed revision. If it wins the publication transaction, no export digest is assigned. On restart, claimed unfinished work becomes interrupted; queued work remains queued. A new request can repeat an experiment without replacing evidence. This is local coordination, not distributed consensus or resumable SPICE execution.

Accepted publisher bytes are held in memory and copied into each run. Native execution uses those copies. Source/method/provider checks run at admission and before publication. Editing code requires restart and regeneration; loaded old code is not relabelled with new hashes. These detect observed drift, not an attacker who can rewrite all local files and receipts.

## Conditions

| Condition | Model | Voltage | Temperature |
|---|---|---:|---:|
| FF | ff | 1.95 V | −40°C |
| TT | tt | 1.80 V | 25°C |
| SS | ss | 1.60 V | 100°C |

These are authored combinations, not a foundry-approved operating envelope. Original netlists supply cell dimensions. Complete binned `nfet_01v8` and `pfet_01v8_hvt` models plus mismatch-parameter dependencies are included; randomized mismatch is not enabled.

The ideal PWL input starts rising at 1 ns and falling at 4 ns. Full ramp duration is the chosen 10–90% slew divided by 0.8. Loads are 3/10/30 fF; slews are 20/80/200 ps. Body and ground ties are explicit. NAND's nonswitching input stays at VDD.

Standard maximum timestep is `min(5 ps, full_ramp / 16)`; refinement halves it. Standard stop is 8 ns. The deliberate short-window case stops at 1.05 ns and lacks required crossings.

## Acceptance and units

Delay is output 50% crossing minus input 50% crossing. Transition is output 10–90% for rise or 90–10% for fall. Crossings must be unique in declared windows; interpolation is linear between native samples. Four edge metrics must be strictly between 0 and 2,000 ps.

Native `.measure` agrees with reconstruction within `max(0.001 ps, 1e-5 × absolute native value)`, accommodating printed precision. Input slew agrees within 1e-5 ps. Rails settle within 2% at 3.5 and 7.5 ns. Recorded stop agrees within 1e-20 s; observed timestep has at most 1e-9 relative roundoff beyond its declared maximum.

Net supply energy is `−VDD × integral(I(VDD) dt)` using trapezoids over the entire recorded window. Source current is positive into its positive terminal. This signed quantity includes leakage and returned energy; it is not isolated switching energy, ideal-driver energy, peak power or an internal-power Liberty table.

Nine prescribed 80 ps / 10 fF cases compare half-step and standard runs. Each edge metric must differ by at most `max(0.1 ps, 1% of standard result)`. This tests bounded timestep sensitivity, not global convergence.

## Exports and boundaries

Raw/CSV exports contain every native sample. The plot retains every `max(1, floor(count / 2400))`-th sample plus the endpoint. Display decimation never feeds measurements. The cursor chooses the nearest displayed native sample.

Liberty tables use 1 ns and pF units, 50% delay and 10/90% slew thresholds, three negative-unate arcs and NAND `when` conditions. Missing pin capacitance, power/leakage tables, constraints and parasitics prevent a complete-library/signoff claim. Grammar parsing is not STA validation.

HTTP is loopback only, with allowlisted paths/fields, bounded bodies, exact host/origin checks and a mutation header. Eight connection slots are acquired before headers, with idle and absolute deadlines. There is no public-network, authentication, TLS or multi-user tenancy claim. Privileged local file/process manipulation is outside the trust boundary.
