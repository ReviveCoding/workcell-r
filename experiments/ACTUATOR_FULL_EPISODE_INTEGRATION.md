# Full-episode actuator qualification integration

**Development evidence · SYNTHETIC_FIXTURE_ONLY · BLOCKED_REAL_ACTUATOR_EVIDENCE**

The regression suite exercises two independent generated parents. Both use query 0 and roster index 0 from the formal G2 seed function. The nominal parent runs under F0 and FEXP for equivalence. The out-of-bounds parent runs under F0 with paired actual actuator settings. All policy rows, arms and runtime updates reuse these parents. This receipt makes no performance claim.

## Episode contract

The reference is the reserved-time schedule runner from v0.12-g2-extended. It uses the 4 m/s obstacle speed bound, 16 m/s² acceleration bound, 0.08 m vertical bound, full sensor inflation, 0.4 m clearance, 0.005 m required margin, full dwell and home return by 5 s. The planning reservation is 20 ms and the monitor interval is 100 ms. The global catalog pairs each of 40 and 100 ms delay with each of 4 and 8 m/s² retreat deceleration.

GLOBAL and the statistical-only, expired, out-of-support and provenance-mismatch arms use that catalog. The tests compare every behavioral result and trajectory array with the legacy runner. They fix the instrumentation clock so timing-derived output can also be compared exactly.

The mock authority supplies FAST_AUTH (40 ms, 8 m/s²) and PARTIAL_AUTH (60 ms, 6 m/s²) for the mock device and supported operating region during simulation seconds 0 through 5. On the nominal F0 fixture each qualified boundary propagates through start, permit release, monitoring, retreat, retry assessment and waiting for retry. Events bind command, evidence times, plan and frame. Changing the map epoch between inspection and permit release invalidates the lease and selects the global fallback for retreat.

The out-of-bounds check varies the simulated plant response while holding the parent and attestation fixed. It compares guard decisions through first retreat issue, before the changed response can alter subsequent motion. The breach marker is added after scoring. This check concerns the information available to the controller and makes no robustness claim.

## Reproduction

With the repository virtual environment active, set PYTHONPATH to src and run the focused module, then the repository checks.

```powershell
$env:PYTHONPATH = 'src'
python -m pytest -q src/workcell_r_v12/tests/test_actuator_full_episode.py
python workcell.py test
python workcell.py preflight
python workcell.py verify-baseline
```
