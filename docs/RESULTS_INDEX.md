# Results index

## November 30, 2026 continuation checkpoint

- [Consolidated current results](CONTINUATION_20261130_RESULTS.md)
- [Independent review and resolved findings](CONTINUATION_20261130_REVIEW.md)
- [Source and evidence recovery](CONTINUATION_20261130_RECOVERY.md)
- [Causal control and admissible obstruction witnesses](CONTINUATION_CONTROL_20261130.md)
- [Native producer reset fix and complete comparison](NATIVE_CONTINUATION_20261130.md)
- [Serial computation and held-out timing qualification](../experiments/CONTINUATION_TIMING.md)

Tracked machine-readable evidence is in `experiments/receipts/`. Full raw
evidence and file manifests are in
`E:\Project11\Workcell_R\checkpoints\20261130_continuation`.
The final `checkpoint_receipt.json` identifies exact commits and hashes.
The small download contains source, reports and manifests; full raw/native
third-party assets remain in the checkpoint location.

The new control pilot completed 0/16 known tasks and did not open a formal
evaluation. The timing optimization retained identical decisions but failed
the 20 ms budget. These results do not replace the frozen baseline below.

## Frozen v0.12 G2 extended baseline

Location: `baselines/v0.12_g2_extended/`

Important files:

- `reports/Workcell_R_v12_G2_Extended_Experiment_Report_KO.md`
- `metrics/Workcell_R_v12_G2_Extended_Metrics.csv`
- `results/g2_feasibility_formal/feasibility_rows.csv`
- `results/g2_qualification_factorial/rows.csv`
- `results/g2_formal_qualified/rows.csv`
- `results/g2_control_search/rows.csv`
- `results/g2_sensing_geometry/rows.csv`
- `results/g2_dual_envelope/rows.csv`
- `results/g2_backup_capability_sweep/rows.csv`
- `verification/Workcell_R_v12_G2_Extended_Verification.json`
- `verification/package_file_hashes.sha256`

Run:

```bash
python workcell.py verify-baseline
```
