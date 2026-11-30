# Recovery and backup rules

The active Git repository is not the archive.

For a move to another computer, follow the
[portable workspace guide](PORTABLE_WORKSPACE_KO.md). It separates the current
development clone from the original source history, raw evidence, and external
native inputs.

## Archive policy

- Keep the original frozen ZIP under the project `archives` directory.
- Never overwrite a frozen baseline archive.
- Create a new dated archive for a new release candidate.
- Store source manifest, result manifest, test log, and verification receipt together.

## Choose the material for the intended task

| Task | Required material |
|---|---|
| Continue development from the current source | A clone of the private repository and a newly created Python environment |
| Inspect the fixed v0.12.1 distribution | The release source archive and its checksum |
| Inspect exported continuation results | The separate release evidence export and its manifest; this is a selected subset |
| Reproduce an original registered study | Its original source bundle or verified checkout, complete required evidence and inputs, and the matching environment |
| Rebuild or rerun native RGB-D tracking | The pinned native source and build recipe, original image inputs, vocabulary, and compatible Linux dependencies |

The release source and selected evidence export do not replace the full original
checkpoint or datasets. Historical commit IDs in receipts refer to the original
research history, which is not included in the distribution's Git history.
See [distribution scope](DISTRIBUTION.md) and
[historical checkpoint recovery](CONTINUATION_20261130_RECOVERY.md).

## Copy and verify before resuming work

1. Copy the archives, their manifests, checksums, and receipts to the destination.
2. Compare archive sizes and SHA-256 digests with the recorded originals before
   extraction. Keep those originals until the destination has been verified.
3. Extract or restore into a new working directory. Keep the archival copy
   separate from the files used for tests and experiments.
4. Create a fresh environment and configure the destination's data paths.
   A copied virtual environment is not a portable installation.
5. Validate the working copy. Ordinary baseline verification restores receipt
   bytes but may change modification times, so run it away from the originals.

Preserve historical manifests and absolute paths as provenance. Use a new
reproduction manifest when paths or runtime assumptions change instead of
rewriting a completed experiment's registration to fit the new machine.

## Before destructive operations

- verify `git status`
- create a branch or worktree
- freeze a manifest
- copy untracked evidence to artifacts
- do not delete negative or failed runs
