# Git branch and worktree plan

## Protected branch

- `main`: frozen, reviewed, reproducible state only

## Baseline tag

- `v0.12-g2-extended-baseline`

## Recommended branches

| Branch | Scope |
|---|---|
| `exp/margin-attribution` | no behavior change, diagnostic decomposition |
| `exp/actuator-qualification` | physical attestation and PHT adapter |
| `exp/operational-envelope` | operational-to-fault transition contract |
| `exp/global-viability-controller` | staging, viability, commit, retreat alternatives |
| `exp/native-slam` | actual ORB-SLAM3 execution and task-frame recovery |
| `exp/abc-slam-3d-support` | detector, depth, SLAM, and 3D support integration |
| `review/independent-audit` | independent verification of another branch |

## Merge requirements

- all tests pass
- baseline verification passes
- source and result manifests are updated
- assumptions and benchmark ID are explicit
- no unsupported claim is introduced
- new results use independent parents where required
- reviewer records material caveats
