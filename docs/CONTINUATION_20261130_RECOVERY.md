# Historical continuation checkpoint recovery

For a new computer or a changed drive letter, start with the
[portable workspace guide](PORTABLE_WORKSPACE_KO.md). The paths below identify
the original research machine. The transfer kit preserves those archives and
their identities while restoring a new working environment.

## Checkpoint contents

The durable checkpoint root is
`E:\Project11\Workcell_R\checkpoints\20261130_continuation`.
The final `checkpoint_receipt.json` identifies the integrated source commit,
individual experiment commits, verification receipts, byte sizes and SHA-256
digests. Check that receipt before using any copied artifact.

| Artifact | Purpose |
|---|---|
| `before/workcell_before.bundle` | Complete Git history and refs before continuation edits |
| `before/before_raw_evidence.zip` | Historical baseline and experiment evidence |
| `before/before_evidence_manifest.json` | Historical file sizes, byte hashes and original modification times |
| `after/workcell_after.bundle` | Final integrated source and all preserved research branches |
| `after/after_raw_evidence.zip` | Historical evidence plus the new native, control and timing outputs |
| `after/after_evidence_manifest.json` | Complete raw archive inventory and member hashes |
| `validation/validation_receipt.json` | Integrated test, baseline and preflight results |
| `checkpoint_receipt.json` | Final cross-reference between source and evidence artifacts |

The historical compact checkpoint contains source history, reports, manifests
and validation receipts. The full raw archive and native third-party binaries
remain at the checkpoint root. Their presence in the historical manifest does
not mean that their bytes are included in the compact checkpoint.

The source distribution has a separate inventory and checksums. It does
not replace or rewrite the sealed historical checkpoint. Restore the original
checkpoint from its own manifests when exact historical source bytes are needed.

## Restore source and raw evidence

Use a new destination. The restoration helper rejects an existing file with
different bytes and rejects paths escaping the destination.

```powershell
git clone --branch checkpoint/continuation-20261130 `
  E:\Project11\Workcell_R\checkpoints\20261130_continuation\after\workcell_after.bundle `
  E:\Workcell_R_recovered\repo

python E:\Workcell_R_recovered\repo\scripts\restore_evidence_checkpoint.py `
  --manifest E:\Project11\Workcell_R\checkpoints\20261130_continuation\after\after_evidence_manifest.json `
  --archive E:\Project11\Workcell_R\checkpoints\20261130_continuation\after\after_raw_evidence.zip `
  --destination E:\Workcell_R_recovered
```

The helper verifies the archive hash, complete member inventory, each member's
size and SHA-256 before accepting its bytes. The `--source` option separately
checks that original files still have the recorded bytes and modification times.
Recovered files are byte-identical; a fresh extraction has its own filesystem
modification times.
On Windows the helper validates path containment before using extended-length
filesystem paths, so deeply nested historical evidence can be restored without
shortening or renaming archive members.

## Reproduce a registered experiment

Each experiment was evaluated on its own source branch. The integrated branch
contains additions from all three streams. A source registration deliberately
rejects an altered or enlarged source closure, even when an added module is not
used by that experiment. Reproduction therefore starts from the experiment's
registered commit, as recorded in its receipt, rather than from the integrated
branch.

1. Create a detached checkout at the recorded registration commit.
2. Use the pinned Python environment and explicit checkout `src` path. Install
   optional timing dependencies in a separate `local/runtime` directory.
3. Restore the required inputs and compare their hashes with the experiment's
   registration or protocol.
4. Select a new output directory. Preserve prior attempts, including failures.
5. Run the experiment's readback audit after completion. Keep independent
   parents separate from policy rows and repeated native runs.

Control commands and the advancement rule are in
`experiments/CONTINUATION_CONTROL_PROTOCOL.md`. Timing commands, the quiet-host
interval and cold-versus-warm accounting are in
`experiments/CONTINUATION_TIMING.md`. Native build and replay details are in
`docs/NATIVE_CONTINUATION_20261130.md`.

## Native source and runtime recovery

`worktrees/continuation-native/experiment_runs/native-build-20261130` contains
the pinned upstream ORB Git bundle, generated producer patch and patched source,
build recipe and compiler/linker flags, wrapper and producer library, vocabulary,
resolved non-system runtime libraries, package inventory and preservation receipt.
The receipt maps each copied runtime library to its original Linux path and hash.

The Linux workspace used for the corrected run is
`/home/bjw-0/workcell-native-continuation-20261130` in Ubuntu-22.04. Dataset
associations, settings, evaluation ground truth and image provenance are recorded
in the matrix protocol. The original TUM image datasets remain under the
project's dataset storage; the raw evidence archive does not duplicate those
datasets. Compare image and association hashes before a rerun.

Copied libraries and a package inventory are not an operating-system image.
Rebuilding requires a compatible Linux toolchain and system libraries. Never
overwrite a different installed library merely to satisfy an old absolute path.
Use a fresh workspace and adjust an explicitly new reproduction manifest when
paths change. A changed build or runtime must receive a new artifact identity.

## Verify without changing frozen evidence

The packaged baseline verifier rewrites and restores a receipt. To preserve the
original file's modification time, validation runs in a separate tracked-file
copy:

```powershell
$env:WORKCELL_KERNEL_RUNTIME = 'E:\Project11\Workcell_R\worktrees\continuation-timing\local\runtime'
python scripts/validate_continuation.py `
  --repo E:\Workcell_R_recovered\repo `
  --output E:\Workcell_R_recovered\validation-new `
  --kernel-runtime E:\Project11\Workcell_R\worktrees\continuation-timing\local\runtime
```

The validator runs the complete v0.12 test suite, frozen baseline verification
and environment preflight, then checks the source baseline's bytes and original
modification times. Native C++ assertion-enabled self-tests and source/packet
audits are recorded separately in the native stream.
The explicit kernel-runtime argument also verifies that the pinned compiled path
is available, so a Python fallback cannot silently stand in for its tests.

## Interpretation after recovery

The frozen global G2 result remains 0/400 for F0 and FEXP. Synthetic development
results do not certify a physical actuator or task frame. Missing physical
command receipts, brake onset measurements, external anchors and complete ORB
writer qualification remain missing after an archive is restored. F1/F2 and
final-test work require their original feasibility gates.
