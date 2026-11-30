# Registered full-episode actuator qualification

Under both F0 and FEXP, GLOBAL, FAST_AUTH and PARTIAL_AUTH each completed **0/400 known development parents**, with zero scored failures. All 960 invalid-evidence comparisons matched the paired GLOBAL physical result and trajectory. The registered decision was `ACTUATOR_QUALIFICATION_NECESSARY_BUT_INSUFFICIENT`.

## Study population and evidence

Source registration `d93ead34190eda523824db8370e98a94fd0c7e29` binds both policies, all actuator arms, sample generation, controller, supervisor, analyzer and verifier. Each performance parent contributed six paired rows. Each equivalence parent contributed eight invalid-arm rows and two reference rollouts. All runs used eight workers and one thread per numerical library. No tuning followed the pilot. The four executed rosters contributed 5,694 rows from 909 disjoint parents.

| Roster | Namespace | Parents | Rows | Wall time (s) |
|---|---|---|---|---|
| smoke | 1310 | 9 | 54 | 22.60 |
| pilot | 1311 | 180 | 1080 | 198.80 |
| development | 1312 | 600 | 3600 | 584.67 |
| equivalence | 1313 | 120 | 960 | 167.94 |

The seed audit reserved 1,509 unique parents across all five namespaces and found zero overlaps with the historical identifiers checked. The invalidated b2b pilot and the unregistered study-v1 remain preserved under their original paths. Their metrics contribute to none of these tables.

## Development outcomes

The known set has 200 nominal and 200 joint-shift parents. All six rows reuse these same 400 parents. Failure rates use both the full parent count and the number of started parents as denominators.

| Policy | Arm | Parents | Started | Completed | Failed | Safe abort | Deferred | Completion | Failures / parents | Failures / starts |
|---|---|---|---|---|---|---|---|---|---|---|
| F0 | GLOBAL | 400 | 400 | 0 | 0 | 400 | 0 | 0.00% | 0.00% | 0.00% |
| F0 | FAST_AUTH | 400 | 400 | 0 | 0 | 400 | 0 | 0.00% | 0.00% | 0.00% |
| F0 | PARTIAL_AUTH | 400 | 400 | 0 | 0 | 400 | 0 | 0.00% | 0.00% | 0.00% |
| FEXP | GLOBAL | 400 | 399 | 0 | 0 | 399 | 1 | 0.00% | 0.00% | 0.00% |
| FEXP | FAST_AUTH | 400 | 399 | 0 | 0 | 399 | 1 | 0.00% | 0.00% | 0.00% |
| FEXP | PARTIAL_AUTH | 400 | 399 | 0 | 0 | 399 | 1 | 0.00% | 0.00% | 0.00% |

Across all three arms, all 400 known F0 parents started, then safely aborted and returned home. FEXP did the same on 399 parents and deferred one. No known parent reached the work position or completed dwell under either policy. A safe return after retreat counts as a home return and a safe abort.

### Out-of-bounds outcomes

| Policy | Arm | Parents | Started | Completed | Failed | Safe abort | Deferred | Completion | Failures / parents | Failures / starts |
|---|---|---|---|---|---|---|---|---|---|---|
| F0 | GLOBAL | 200 | 200 | 5 | 0 | 195 | 0 | 2.50% | 0.00% | 0.00% |
| F0 | FAST_AUTH | 200 | 200 | 14 | 0 | 186 | 0 | 7.00% | 0.00% | 0.00% |
| F0 | PARTIAL_AUTH | 200 | 200 | 10 | 0 | 190 | 0 | 5.00% | 0.00% | 0.00% |
| FEXP | GLOBAL | 200 | 200 | 6 | 0 | 194 | 0 | 3.00% | 0.00% | 0.00% |
| FEXP | FAST_AUTH | 200 | 200 | 19 | 0 | 181 | 0 | 9.50% | 0.00% | 0.00% |
| FEXP | PARTIAL_AUTH | 200 | 200 | 14 | 0 | 186 | 0 | 7.00% | 0.00% | 0.00% |

### Out-of-bounds cases

Each cell gives completions / failures. The denominator is the case's independent parent count. Case membership and simulated actuator realization are paired across all six cells.

| Case | Parents | F0 global | F0 fast | F0 partial | FEXP global | FEXP fast | FEXP partial |
|---|---|---|---|---|---|---|---|
| stationary | 53 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| drift | 43 | 0 / 0 | 1 / 0 | 0 / 0 | 0 / 0 | 1 / 0 | 1 / 0 |
| temporary intrusion | 58 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| recovery | 46 | 5 / 0 | 13 / 0 | 10 / 0 | 6 / 0 | 18 / 0 | 13 / 0 |

Recovery accounted for all five GLOBAL completions under F0 and all six under FEXP. FAST_AUTH completed 13 and 18 recovery parents, respectively, plus one drift parent per policy. No arm completed a stationary or temporary-intrusion parent. All six OOD cells had zero scored clearance failures. In the same 200 parents, the F0 fast/partial arms recorded 1,209/1,099 released permits whose actuator assumptions the actual response breached. FEXP recorded 1,324/1,206.

Out-of-bounds plants apply after 100 ms and retreat at 4 m/s². Both authorized mock boundaries exclude that response. The controller receives the arrived observations and runtime evidence. Actual response enters breach accounting after the rollout. The case table describes synthetic outcomes under this mismatch. It supplies no robustness claim.

### Paired differences against GLOBAL

Gains and losses count individual paired parent transitions within policy. Δ is the authorized-arm count minus the GLOBAL count.

| Population | Policy | Arm | Start Δ | Work arrival Δ | Full dwell Δ | Completion gained / lost | Failure gained / lost |
|---|---|---|---|---|---|---|---|
| known | F0 | FAST_AUTH | 0 | 0 | 0 | 0 / 0 | 0 / 0 |
| out_of_bounds | F0 | FAST_AUTH | 0 | 17 | 17 | 9 / 0 | 0 / 0 |
| known | F0 | PARTIAL_AUTH | 0 | 0 | 0 | 0 / 0 | 0 / 0 |
| out_of_bounds | F0 | PARTIAL_AUTH | 0 | 8 | 8 | 5 / 0 | 0 / 0 |
| known | FEXP | FAST_AUTH | 0 | 0 | 0 | 0 / 0 | 0 / 0 |
| out_of_bounds | FEXP | FAST_AUTH | 0 | 22 | 16 | 13 / 0 | 0 / 0 |
| known | FEXP | PARTIAL_AUTH | 0 | 0 | 0 | 0 / 0 | 0 / 0 |
| out_of_bounds | FEXP | PARTIAL_AUTH | 0 | 13 | 10 | 8 / 0 | 0 / 0 |

### Timing, evidence use and actuator breaches

Development totals below span 600 parents per policy/arm. Observation counts sum distinct captures used within each rollout. Guard counts are controller decision ticks. Percentiles pool measured controller calls. The 20 ms reservation governs the simulated schedule. No selector ran.

| Policy | Arm | Observations | Guards | p50 ms | p95 ms | p99 ms | >20 ms | Qualified / global decisions | Fallback decisions | Breached permits |
|---|---|---|---|---|---|---|---|---|---|---|
| F0 | GLOBAL | 25413 | 8444 | 67.258 | 114.001 | 135.238 | 8216 | 0 / 12363 | 0 | 0 |
| F0 | FAST_AUTH | 26656 | 8985 | 49.978 | 87.536 | 106.757 | 6732 | 11938 / 1660 | 1660 | 1209 |
| F0 | PARTIAL_AUTH | 26237 | 8796 | 52.262 | 87.573 | 105.867 | 7002 | 11482 / 1607 | 1607 | 1099 |
| FEXP | GLOBAL | 27761 | 9385 | 112.334 | 208.322 | 247.406 | 9152 | 0 / 13498 | 0 | 0 |
| FEXP | FAST_AUTH | 29180 | 9987 | 77.945 | 187.808 | 223.149 | 7667 | 13008 / 1823 | 1823 | 1324 |
| FEXP | PARTIAL_AUTH | 28789 | 9820 | 87.395 | 191.701 | 227.007 | 7913 | 12551 / 1846 | 1846 | 1206 |

## Equivalence and confirmation

The equivalence roster compared four invalid arms with 240 parent-policy GLOBAL references on 120 independent parents. All 20,088 invalid-arm decision events used the four-model global catalog. Every comparison matched the full physical result and trajectory. The confirmation roster remained unrun because no authorized arm met the known-outcome gate.

## Contract and validation

The benchmark is `v0.12-g2-global` under frozen baseline `v0.12-g2-extended`. Obstacle support is 4 m/s and 16 m/s² with a 0.08 m vertical bound. Full sensor inflation adds √3 × 0.035 m. Policies use 0.4 m clearance, 0.005 m required margin, 20 ms reserved planning, 100 ms monitoring, zero dispatch jitter, full dwell, and home return by 5 s. GLOBAL checks (0.04, 8), (0.10, 8), (0.04, 4), and (0.10, 4) in seconds and m/s². FAST_AUTH bounds delay at 0.04 s and deceleration at or above 8 m/s². PARTIAL_AUTH uses 0.06 s and 6 m/s². Nominal and joint-shift plants use (0.04, 8).

All 16 focused tests passed. The full repository suite passed 162 tests and 9 subtests. Preflight passed, the packaged baseline verifier passed 28 checks over 31 result files, and the study verifier reproduced the receipt. An independent recount of 81,776 development decision events matched the row-level actuator breach counts. Both baseline-writing commands ran on a byte-verified copy. The original 44 frozen baseline files retained their raw SHA-256 values and nanosecond mtimes. Each roster passed source-manifest checks before and after execution. The source manifest digest was `35bb68640551e91dde039832449c5224ef3dcc5e579bf1760fd5f4aa981d5300` throughout.

Evidence class is registered synthetic development. Physical actuator qualification remains `BLOCKED_REAL_ACTUATOR_EVIDENCE`. The formal global G2 baseline remains at 0/400 known completions per policy. F1/F2 remains blocked by its formal feasibility gate.

The receipt contains the full domain and case tables, paired differences, timing, roster and row hashes, source manifest, validation log digests and gate. Local raw rows, compressed event audits and logs are under `experiment_runs/actuator-full-episode/study-v2`. [Registered protocol](ACTUATOR_FULL_EPISODE_PROTOCOL.md) · [Study receipt](receipts/actuator-full-episode-v2.json) · [b2b pilot invalidation](receipts/actuator-full-episode-b2b-pilot-invalidation.json) · [study-v1 status](receipts/actuator-full-episode-study-v1-invalidation.json)

To verify the tracked receipt against the retained raw study, run the following command from the repository root.

```powershell
python experiments/verify_actuator_full_episode.py --receipt experiments/receipts/actuator-full-episode-v2.json
```
