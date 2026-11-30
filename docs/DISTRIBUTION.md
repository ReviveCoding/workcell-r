# Distribution and research provenance

Version 0.12.1 introduced the integrated research checkpoint as a standalone
source tree. Version 0.12.2 adds transfer tooling and setup documentation.
The original checkpoint remains the authority for historical
experiment sources, raw measurements, and their recorded hashes.

The source export begins from research commit
`9dc4ba2ac5a8cff4788fda0fd302ca0b2bfc5263`. Its historical Git branches remain in
the preserved local checkpoint. They are not embedded in this distribution's
Git history. See [distribution provenance](DISTRIBUTION_PROVENANCE.json) for the
original checkpoint digest and the exact metadata omission.

## Preserved research content

The source packages, frozen baseline artifacts, physical configurations,
experiment Python implementations, and pinned runtime requirements are
byte-identical to the integrated research checkpoint. Numerical results,
failed attempts, qualification decisions, and original recorded digests retain
their original meaning.

One historical receipt is a documented derivative. Its embedded environment
diagnostic stdout is omitted; every other JSON field is unchanged. Existing
log digests in that receipt still identify the original archived logs, not a
new log fabricated for this release. The historical worktree inventory is also
omitted because it describes development files outside the source distribution.

Project documentation, package metadata, contributor guidance, environment
checks, and the backup inventory have been revised for this distribution.
GitHub Actions checks the released source separately from the recorded research
validation. Passing these checks does not turn development measurements into
physical qualification evidence.

## Release artifacts

The release includes a source archive and a separate evidence export with
SHA-256 checksums. Each exported evidence file is verified against the preserved
raw checkpoint before packaging, and the export manifest records its original
relative path, byte size, and digest. The evidence export is an auditable subset;
its manifest defines exactly what is included.

Original TUM image datasets, the ORB vocabulary, third-party runtime libraries,
and the full historical source bundles are not part of these distribution
archives. Native replay requires the separately documented inputs and runtime.
Existing upstream license files and attribution are retained.

The separate private transfer kit contains the original packages, full research
bundles and raw checkpoint, TUM image inputs and platform-specific dependencies.
It is not a GitHub source or evidence-export asset. Its own manifest defines
its contents and verifies every file. See the
[portable workspace guide](PORTABLE_WORKSPACE_KO.md) for restoration and limits.

For historical restoration and experiment-specific source requirements, see
[checkpoint recovery](CONTINUATION_20261130_RECOVERY.md). Use a new output
directory for validation or reproduction and preserve the original evidence.
