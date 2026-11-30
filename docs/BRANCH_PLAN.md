# Git branch and worktree plan

## Main and release tags

- `main`: reviewed source and documentation for ongoing development. New work
  starts from the current `origin/main` in the private
  [GitHub repository](https://github.com/ReviveCoding/workcell-r).
- `v0.12.1`: fixed distribution release. Later changes use new commits and, when
  released, a new tag; the existing tag is not moved or overwritten.

## Research baseline and historical registrations

The frozen benchmark is `v0.12-g2-extended`, with its packaged evidence under
`baselines/v0.12_g2_extended/`. This benchmark identifier is separate from the
distribution's Git tags.

The distribution has its own initial history. Original experiment branches,
registration commits, and historical tags remain in the offline research
checkpoint. Do not assume they are available from `origin`, or import that
entire history into the distribution to reproduce one study. Restore the
matching bundle in a separate workspace using the
[historical recovery guide](CONTINUATION_20261130_RECOVERY.md).

## Recommended branches

These are examples for new work, not a list of branches already on the remote.
Create one branch per hypothesis, and register the exact source before running
a new evaluation. See [remote setup](GIT_REMOTE_SETUP_KO.md).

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

The formal global feasibility gate remains a prerequisite for F1/F2 selector
development. A documentation or packaging update does not change a historical
study's registered source identity. Preserve original registrations and record
new experiment sources separately, as described in
[CONTRIBUTING.md](../CONTRIBUTING.md).
