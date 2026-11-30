# Workcell-R v0.12.2 research prerelease

Date: 2026-11-30.

This maintenance release improves repository setup and restoration on another
computer. Scientific source, physical configurations, frozen results and
experiment receipts retain their v0.12.1 bytes. No new experiment or performance
claim is introduced.

## Changes

- Replaced obsolete remote and branch setup instructions with the current
  private repository, main branch and immutable release tags.
- Clarified the distinction between a source checkout, a Python wheel, selected
  release evidence and the complete preserved research checkpoint.
- Added manifest-based transfer verification, offline installation from a
  complete hashed dependency lock, fresh environment creation and preservation
  of the original research refs.
- Added exact repository trust settings for external filesystems that do not
  record ownership, without changing global Git configuration.
- Added a separate native restoration path and explicit Linux prerequisites.
- Updated the English and Korean entry points, package description and backup
  guidance while retaining historical source documents.

## Artifacts and validation

The GitHub source archive contains the maintained source checkout and transfer
tools. The original research history, full raw checkpoint, image inputs and
platform dependencies belong to the separate private transfer kit. They are not
included in a GitHub source archive or in the Python wheel.

GitHub Actions verifies Windows and Linux with Python 3.13.14. Distribution
validation and transfer restoration have their own logs and receipts; historical
experiment receipts remain unchanged. The published release validation asset
records the checks completed for this tag.

The Windows transfer kit targets x64 and uses Python 3.13.14. Native restoration
requires a compatible Linux operating system and CPU. Preserved ORB-SLAM3 and
g2o libraries were built with `-march=native`; another CPU may require a fresh
build from the preserved sources with suitable architecture flags. Relocation
was checked on the original host, not on different hardware. A loader check or successful
restoration does not establish hardware timing equivalence or physical
qualification.

See [portable workspace instructions](PORTABLE_WORKSPACE_KO.md),
[distribution provenance](DISTRIBUTION.md), and the
[v0.12.1 research results](RELEASE_NOTES_v0.12.1.md).
