# v0.10 controller changes and scope

## Fixed before development outcomes

The new scheduler uses wait offsets `(0, 0.12, 0.36, 0.60)` seconds, candidate speeds inherited from the declared config, clearance deficit weight `4.0`, and task-finish-time weight `0.05`. Its utility cost is

`4 * max(0, forecast_margin - mean_path_minimum_clearance) + 0.05 * (task_end - now)`.

These are transparent fixed heuristic weights, not probabilities or fitted safety parameters. They were set before the six-parent development check, are not tuned on v0.9 heldout results, and must be frozen before the new study. A future candidate never commits a future start. It causes one normal wait at protected home, followed by a new causal decision. If the forecast is constant and clear, the earliest completing action wins. Candidate task completion must fit the unchanged absolute task deadline.

## Safety and utility separation

`joint_schedule_retry` compares immediate slow starts and wait-then-fast starts on the same whole-task causal mean forecast. It omits the old utility-only speed-state/coarse-monitor hard veto. It retains the complete physical guard for every actual start and monitor decision. The guard checks all declared fixed actuator models through the nominal permission and each complete backup. Its motion, sensor, actuator, and timing assumptions are not relaxed by utility selection. An inaccurate utility forecast can lower completion or raise cost; it does not itself authorize motion. No synthetic future measurement is inserted into the actual state bank.

Legacy modes remain available, and the new `speed_adaptive` ablation changes adaptive subdivision only while keeping a single-position speed-bound state. v0.9 code and results are untouched.

## Cache scope and functional equivalence

`enable_cache` switches a rollout-local cache of immutable Observation-to-Packet adaptations and older/newer velocity-ball geometry. It is keyed by observation object identity, not just a capture identifier, so revised interpretations receive new computations. The current time, arrived-set selection, newest invalid observation, freshness, physical guard, and scheduling are re-evaluated every decision. The cache does not reuse an old approval or assume that a previous valid packet remains current. Cached and uncached runs must produce identical decisions and motion geometry under the fixed reserved clock; measured runtime may of course differ.

## Optional observation validity conditions

`max_capture_age_s` defaults to None for legacy compatibility. An explicitly selected limit invalidates a state once the latest capture is too old. The bound already includes capture age; this gate is an additional operational constraint, not a replacement for motion expansion.

`require_motion_consistency` defaults to False for legacy compatibility. When enabled it rejects observed pairs whose minimum possible displacement exceeds declared speed times capture separation. It also checks necessary intersections between same-time velocity support balls and with the speed ball. Passing these necessary checks does not prove a nonempty joint support and never guarantees future compliance. Only arrived observations, public residual/map support, and declared motion parameters are used. Neither domain nor case nor true obstacle motion enters decisions.

## Attempt and failure observability

`retries` remains compatible with v0.9 and counts re-entry into retry search. `retry_search_entries` explicitly names the same event. `actual_reapproaches=max(attempts-1,0)` counts actual approaches after the first. `attempt_records` gives the start, planned finish, chosen speed, ending reason, abort command/application times, and home return for each actual approach. `first_abort_reason`, `first_abort_at`, and `first_abort_applied_at` are immutable first-intervention records. `last_search_reason` is updated only during start/search, separately from the legacy final trigger. A trace start has a proposed one-based attempt index and an explicit `attempt_committed` flag; a rejected or timed-out start is not added to actual attempt records.

## Verification and limits

Focused tests cover exact legacy behavior, the missing ablation, cache equivalence, constant-safe no-wait behavior, an actual wait-then-fast choice, physical-guard veto, future poison packet exclusion, invalid reinterpretations, stale observations, observed support contradictions, complete delayed backup bounds, and intervention/retry semantics. A six-parent development comparison is separately labeled and is not a heldout efficacy result. The independent final study and measured timing track are owned by the study runner.

The simulator remains a point-tool workcell. Its explicit finite actuator catalog is not a continuous-parameter or time-varying-plant guarantee. It does not supply real detector error calibration, hardware watchdog timing, real physical health estimates, or mobile measurements.
