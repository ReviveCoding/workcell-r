# Recovery and backup rules

The active Git repository is not the archive.

## Archive policy

- Keep the original frozen ZIP under the project `archives` directory.
- Never overwrite a frozen baseline archive.
- Create a new dated archive for a new release candidate.
- Store source manifest, result manifest, test log, and verification receipt together.

## Recovery priority

1. Git remote or another verified Git copy
2. frozen release archive
3. experiment artifacts with manifests
4. scratch output, which may be regenerated

## Before destructive operations

- verify `git status`
- create a branch or worktree
- freeze a manifest
- copy untracked evidence to artifacts
- do not delete negative or failed runs
