# Workcell-R

Workcell-R measures how quickly a robot can use a fresh pose estimate and how motion uncertainty, actuator response and computation deadlines affect task completion. The pose study replays TUM RGB-D recordings through native ORB-SLAM3. Controller timing and task completion come from separate simulations.

- Across 12 paired TUM RGB-D replay conditions, asynchronous FIFO increased fresh, valid pose availability from 64.27% to 94.31%.
- On 12 held-out synthetic scenarios, CPU optimization reduced controller p95 time by 33.61% and preserved all 311 paired decisions. At 143.77 ms, p95 still exceeded the 20 ms budget.

Both reference policies completed 0 of 400 tasks in the frozen global simulation. [Study conditions and results](#current-evidence)

The repository contains controller implementations, registered experiment
protocols, frozen benchmark results, numerical kernels, and verification
receipts. Physical assumptions, task outcomes, and computation measurements
are reported separately.

## Technical reports

The [report index](docs/reports/README.md) provides the English comprehensive technical report and resume brief, with their supporting references and publication checksums.

- [Comprehensive Technical Report](docs/reports/Workcell_R_Comprehensive_Technical_Report_EN.pdf): 82 pages covering the problem, methods, implementation, experiments, results, and reproducibility.
- [Resume Brief](docs/reports/Workcell_R_Resume_Brief_EN.pdf): 8 pages of verified contributions, resume bullet options, keywords, and applied technical skills.
- [Editable and supporting files](docs/reports/README.md): Markdown, Word, figures, evidence indexes, and release downloads.

Both reports use the preserved evidence cutoff of November 30, 2026 and the v0.12.2 scientific source baseline.

## Current evidence

| Study | Recorded result | Scope |
|---|---|---|
| [Native RGB-D replay](docs/NATIVE_CONTINUATION_20261130.md) | All 60 corrected runs completed and passed raw audits | Two TUM scenes, three blackout conditions, five queue/decode configurations, two repetitions |
| [Pose freshness](docs/NATIVE_CONTINUATION_RESULTS_20261130.json) | Async FIFO increased mean fresh-valid availability from 64.27% to 94.31%; median run-level publication-age p95 fell from 404.24 ms to 49.47 ms | Twelve paired conditions per configuration; both FIFO variants retained all 7,026 inputs |
| [Controller computation](experiments/CONTINUATION_TIMING.md) | p95 fell from 216.54 ms to 143.77 ms, a 33.61% reduction; all 311 paired decisions matched | Twelve held-out synthetic scenarios; warm CPU execution |
| [Global task completion](docs/BASELINE_FACTS.md) | Frozen benchmark: 0/400 for both reference policies | Full declared motion and actuator envelope, complete dwell and home return |
| [Control continuation](docs/CONTINUATION_CONTROL_20261130.md) | Both candidates completed 0/16 known pilot tasks, with 16 safe aborts each | Paired synthetic scenarios; formal advancement remained closed |

Fresh-valid availability measures whether a valid online pose has capture age
at most 200 ms on a 50 ms decision grid. It does not establish physical
task-frame readiness. Repeated runs, policy rows, frames, and decisions are not
additional independent environments.

The 20 ms computation requirement remains unmet: 230/311 optimized decisions
exceeded it. Physical actuator timing, external task-frame registration, and
complete ORB-SLAM3 producer qualification remain open requirements. Selector
development remains gated on demonstrated global feasibility.

The recorded integrated checkpoint passed 230 tests and 9 subtests, frozen
baseline verification, and environment preflight. This historical validation
is distinct from checks run on the distribution release. See the
[results](docs/CONTINUATION_20261130_RESULTS.md),
[review](docs/CONTINUATION_20261130_REVIEW.md), and
[v0.12.1 release notes](docs/RELEASE_NOTES_v0.12.1.md).

## Structure

| Component | Responsibility |
|---|---|
| [State and evidence](src/workcell_r_v12/state_bounds.py) | Build motion and observation support from information available at the decision time; retain capture, map, frame, and validity metadata |
| [Planning](src/workcell_r_v12/priority_control.py) | Rank executable task paths using causal forecasts; preserve full dwell and home return |
| [Motion supervisor](src/workcell_r_v12/supervisor.py) | Check the declared actuator catalog, continuous clearance, permission expiry, and complete fallback paths |
| [Native replay](docs/NATIVE_CONTINUATION_20261130.md) | Evaluate RGB-D decoding, publication identity, freshness, map changes, and pose accuracy |
| [Experiments and audits](experiments/) | Register sources and samples, retain outcomes, and independently check saved evidence |

Forecasts and statistical estimates may guide planning. Reducing the physical
support used to authorize motion requires separate qualification evidence.

The global benchmark retains obstacle speed 4 m/s, acceleration 16 m/s², all
four declared delay/deceleration models, full sensor inflation, 0.4 m clearance
plus 0.005 m margin, full dwell, and return to rest at home within 5 s.
The separate MA-T and MAST development results, 18% and 19% completion, change
physical and timing assumptions and each retain 24/200 out-of-bounds failures.
Their scope is documented in [baseline facts](docs/BASELINE_FACTS.md) and
[claim boundaries](docs/CLAIM_BOUNDARIES.md).

## Quick start

[Getting started in Korean](START_HERE_KO.md) ·
[Releases](https://github.com/ReviveCoding/workcell-r/releases) ·
[Moving to another computer (Korean)](docs/PORTABLE_WORKSPACE_KO.md)

Run these commands from the repository root in a new virtual environment.
The package accepts Python 3.12 and 3.13; current CI and the Windows transfer
kit use Python 3.13.14. Git must be available for preflight checks.
This is a source-checkout workflow: the root command, experiment protocols,
and frozen baseline files are needed alongside the Python packages. A wheel
alone does not contain the complete research workspace.

```bash
git clone https://github.com/ReviveCoding/workcell-r.git
cd workcell-r
```

The repository is private. Authenticate with an account that has access before
cloning. The transfer kit supports local restoration without GitHub access.

### Windows PowerShell

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe workcell.py preflight
.\.venv\Scripts\python.exe workcell.py test
.\.venv\Scripts\python.exe workcell.py verify-baseline
```

### Linux or WSL

```bash
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python workcell.py preflight
python workcell.py test
python workcell.py verify-baseline
```

The optional compiled timing path requires the versions in
`requirements-kernels.txt`. Use the environment's Python executable; on Windows
that is `.\.venv\Scripts\python.exe` if the environment is not activated.

```bash
python -m pip install -r requirements-kernels.txt
python -m pytest -q src/workcell_r_v12/tests/test_continuation_kernels.py
```

Baseline verification checks the packaged frozen results. It does not rerun
the experiments. Preserve an archival copy separately; the normal verifier
restores receipt bytes but can change their filesystem modification times.
The [recovery guide](docs/CONTINUATION_20261130_RECOVERY.md) describes validation
on a separate copy when original timestamps must remain intact.

## Data and reproduction

This source distribution includes source, frozen baseline results, reports, and
selected experiment receipts. A separate release evidence export contains the
selected raw continuation files listed in its manifest. Full original archives,
RGB-D images, native executables, vocabulary, and external runtime dependencies
remain external. Native replay requires a compatible Linux C++ build environment,
the pinned ORB-SLAM3 dependencies, and the documented TUM inputs. See
[distribution contents and provenance](docs/DISTRIBUTION.md).

For another computer, use the separate
[portable workspace](docs/PORTABLE_WORKSPACE_KO.md). It preserves the original
packages, registered source history, raw checkpoint and image inputs, and
provides a fresh offline Windows environment. Native Linux restoration has
separate operating-system prerequisites. Source package READMEs under `src/`
are historical records; the current overview and results index take precedence
for the status of the integrated project.

Original registered source histories and complete evidence archives are
preserved in the existing local research checkpoint. Historical commit IDs and
machine paths in reports refer to that checkpoint; those commits are not
promised as downloadable objects in this distribution. Reproducing a historical
study requires its registered source and matching inputs. Distribution changes
include documentation and environment validation and do not replace that source
identity or create new experimental evidence.

For a new experiment, freeze its source and protocol, use disjoint samples and
a fresh output directory, then audit the saved results. Start with
[CONTRIBUTING.md](CONTRIBUTING.md), the [results index](docs/RESULTS_INDEX.md),
and the [research plan](docs/NEXT_RESEARCH_PLAN.md).

