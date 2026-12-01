# Workcell-R

## Resume Brief

Evidence cutoff: 30 November 2026

## A. Project Overview

Workcell-R is a robotics research platform for planning and supervising approach, dwell, and return tasks from delayed and uncertain visual observations. It combines set-based state estimation, motion planning, execution permits, learned observation and policy selection, and a C++ RGB-D pose pipeline. Developed components improve task completion in synthetic benchmarks, pose freshness in recorded RGB-D processing, and CPU execution efficiency.

Contribution scope: mathematical modeling, Python and C++ implementation, controlled experiments, numerical and timing verification, and reproducible software delivery.

## B. Representative Resume Bullets

Select, combine, or shorten these examples for the available resume space and the target position. Keep each method linked to its reported result, comparator, and evaluation population.

### B1. Task completion through integrated motion planning

Developed Workcell-R's motion planner to complete approach, dwell, and return tasks using causal forecasts, plan commitment, phase-specific speeds, and bounded reapproach, increasing completed tasks by 60.92% (87 to 140) versus a wait-and-reapproach controller on 1,200 paired synthetic episodes with a fixed actuator-response model.

Keywords: Motion planning; Causal state estimation; Trajectory planning; Runtime supervision; Paired evaluation.

### B2. Fresh pose delivery with complete input retention

Built an asynchronous RGB-D pose pipeline to keep localization outputs current using decoupled decoding and tracking with FIFO queues, raising valid-pose availability at 20 Hz checks with a 200 ms age limit from 64.27% to 94.31% (+30.04 percentage points) and reducing median per-run p95 publication age by 87.76% (404.24 to 49.47 ms) versus synchronous FIFO while retaining all 7,026 inputs per configuration across 12 paired replays on two TUM RGB-D scenes.

Keywords: C++; ORB-SLAM3; Asynchronous processing; Queue scheduling; Timestamp auditing; RGB-D replay.

## C. Resume Bullet Options

### C1. Compiled numerical kernels

Optimized controller computation to accelerate trajectory decisions using serial Numba compilation of geometric dual updates and forecast-utility kernels, reducing warm p95 wall time by 33.61% (216.54 to 143.77 ms) versus prepared Python arithmetic while matching every decision, path, and fallback across 311 paired decisions from 12 held-out synthetic episodes.

Keywords: Python; Numba; llvmlite; Numerical optimization; Latency profiling; Output equivalence.

### C2. Prepared state calculations

Implemented immutable state snapshots to avoid repeated observation and geometry calculations using contiguous NumPy arrays and snapshot-scoped query reuse, reducing p95 decision time by 48.09% (878.19 to 455.89 ms) versus the reference evaluator with zero release, path, or ranking mismatches across 309 paired decisions from 12 synthetic episodes.

Keywords: NumPy; Vectorization; State estimation; Memoization; Immutable data; Performance benchmarking.

### C3. Reuse of geometric rejection calculations

Implemented shared-prefix rejection reuse to avoid redundant trajectory verification using memoized geometric denials, reducing p95 decision time by 17.57% (540.65 to 445.67 ms) versus prepared arithmetic while preserving trace and path outcomes and reusing 1,578 rejection results across 307 decisions from 12 synthetic episodes.

Keywords: Memoization; Geometric constraints; Trajectory verification; Cache invalidation; Computational reuse.

### C4. Independent deadline monitoring

Built an independent software watchdog to issue fallback signals during long planning calls using a separate process and an absolute monotonic deadline, reducing p95 signal-emission lateness after a 20 ms deadline by 88.05% (122.26 to 14.61 ms) versus waiting for planning to return, with all 12 signals issued across 12 synthetic planning jobs.

Keywords: Multiprocessing; Watchdog design; Monotonic clocks; Deadline monitoring; Fallback signaling; Latency measurement.

### C5. Frame provenance through map resets

Repaired the ORB-SLAM3 RGB-D publication path to preserve frame provenance across map resets using request-bound capture identities, immutable snapshots, and explicit pose invalidation, passing a 577-input regression replay and all 60 registered replays with packet and clock audits on two TUM RGB-D scenes.

Keywords: C++ debugging; ORB-SLAM3; Map lifecycle; Data provenance; Immutable snapshots; Regression testing.

### C6. Reproducible visual localization evaluation

Designed a map-aware RGB-D benchmark to measure pose freshness, input retention, and trajectory error using capture matching, clock alignment, per-map trajectory alignment, and blackout injection, passing 60 raw-run audits across two TUM scenes, three blackout durations, five processing configurations, and two repetitions.

Keywords: SLAM evaluation; TUM RGB-D; Absolute trajectory error; Relative pose error; Fault injection; Data validation.

### C7. Execution permits and complete fallback supervision

Developed an execution supervisor to evaluate task and retreat trajectories from delayed observations using set-based reachable-state bounds, continuous-time distance certificates, and expiring PermitLease contracts, checking complete fallback paths for four modeled actuator delay and deceleration combinations in synthetic approach, dwell, and return tasks.

Keywords: Set-membership estimation; Reachability analysis; Convex duality; Continuous-time verification; Execution authorization; PermitLease.

### C8. Adaptive temporal verification

Implemented adaptive time-cell refinement to tighten continuous trajectory checks using speed-dependent subdivision of ambiguous intervals, increasing completed tasks by 67.31% (52 to 87; +1.94 percentage points) versus fixed-cell verification at the same inspection schedule on 1,800 paired synthetic task episodes.

Keywords: Adaptive discretization; Geometric verification; Distance lower bounds; Motion planning; Paired experiments.

### C9. Learning to select task policies

Trained a policy selector to reduce task-decision cost using histogram gradient boosting on paired loss and completion differences, reducing mean surrogate loss by 10.15% (1.182685 to 1.062700) versus a fixed wait-and-reapproach controller on 1,200 held-out synthetic task episodes.

Keywords: Histogram Gradient Boosting; Policy selection; Paired-difference regression; Cost-sensitive learning; Disjoint data splits.

### C10. Probability calibration across known shifts

Calibrated gradient-boosted failure-risk predictions to improve probability accuracy using source-balanced isotonic regression, reducing Brier score by 8.07% (0.10857 to 0.09981) versus training-distribution-only calibration with the same predictor and calibration-label budget on 10,000 synthetic test episodes with simultaneous observation and motion shifts.

Keywords: Isotonic regression; Probability calibration; Brier score; Distribution-shift evaluation; Controlled comparisons.

### C11. Observation acquisition by predicted value

Developed a learned observation policy to reduce sensing and decision cost using gradient-boosted value models for reuse, map-based reinterpretation, and fresh capture, with an explicit deferral option, reducing mean surrogate loss by 15.12% (1.09270 to 0.92744) versus always requesting a fresh capture on 10,000 nominal-condition synthetic test episodes.

Keywords: Value of information; Active sensing; Gradient boosting; Action-value regression; Causal feature access.

### C12. Actuator response prediction from causal history

Engineered actuator-history features to improve response prediction using availability-time filtering, exponentially weighted summaries, and standardized ridge regression, reducing command-to-braking-onset MAE by 45.42% (2.756 to 1.504 ms) and mean-deceleration MAE by 48.04% (0.148809 to 0.077328 m/s²) versus current-condition ridge regression on 128 commands from eight held-out synthetic devices.

Keywords: Time-series feature engineering; Ridge regression; Causal filtering; Actuator modeling; Grouped holdouts; MAE.

### C13. Independent metric recomputation

Built a metric-recomputation pipeline to verify evaluation reproducibility using stored NumPy predictions, CSV outcome ledgers, parent-level aggregation, and denominator checks, matching 1,528 preserved summary fields with a maximum absolute numerical difference of 2.22e-16 across synthetic risk-prediction, calibration, and spatial-observation experiments.

Keywords: NumPy; Data quality; Metric validation; Evaluation reproducibility; Aggregation logic; Numerical verification.

### C14. Cross-platform research validation

Engineered a cross-platform validation pipeline to keep research software reproducible using GitHub Actions, automated regression tests, dependency locks, and compiled-kernel checks, passing 239 research checks and 36 portability tests per platform on Windows and Ubuntu for the released Workcell-R package.

Keywords: GitHub Actions; CI/CD; pytest; Regression testing; Dependency management; Cross-platform validation.

### C15. Offline recovery of research environments

Built an offline research workspace to support checkpoint recovery using bundled Python and Git, pinned dependency wheels, and SHA-256 manifests, packaging a 5.89 GB archive and restoring the complete Windows environment from the kit directory at a new path on the original host while preserving 4,879 raw-evidence files.

Keywords: Offline environment restoration; Python packaging; Git bundles; SHA-256; Artifact integrity; Research reproducibility.

## D. Technical Skills and Applied Capabilities

The entries below describe technologies and methods implemented, executed, or validated in Workcell-R.

| Category | Skill or Technology | Application in the Project |
|---|---|---|
| Programming Languages and Libraries | Python | Implemented simulation, causal state estimation, motion planning, execution supervision, experiment analysis, and environment-restoration command-line tools. |
| Programming Languages and Libraries | C++ | Implemented native queue and pose-publication helpers and preserved capture identity across tracker resets and frame replacement. |
| Programming Languages and Libraries | Bash and PowerShell | Created offline Linux restoration scripts, Windows bootstrap scripts, and workspace launchers with portable runtime paths. |
| Programming Languages and Libraries | NumPy and SciPy | Used NumPy and SciPy for array-based state calculations, linear algebra, sampling, quantiles, root finding, statistical bounds, and numerical optimization. |
| Programming Languages and Libraries | pandas and joblib | Loaded typed result tables, joined episode-level outcomes, and serialized fitted models with integrity hashes. |
| Programming Languages and Libraries | scikit-learn | Built gradient-boosting, Gaussian-process, ridge-regression, feature-scaling, isotonic-calibration, and grouped cross-fitting pipelines. |
| Programming Languages and Libraries | Numba and llvmlite | Compiled project-defined geometric dual-update and forecast-utility kernels for serial CPU execution. |
| Programming Languages and Libraries | OpenCV and ORB-SLAM3 integration | Used ORB features, depth, and PnP-RANSAC for reference visual odometry; integrated the external ORB-SLAM3 tracker. |
| Machine Learning and Algorithms | Histogram gradient boosting | Trained risk classifiers and regressors for action cost, task completion, observation value, and paired policy outcomes. |
| Machine Learning and Algorithms | Gaussian process regression | Modeled cost and completion with Matérn and white-noise kernels; used posterior uncertainty in ranking and residual normalization. |
| Machine Learning and Algorithms | Ridge regression and causal time-series features | Predicted actuator delay and mean deceleration from completed stops, exponentially weighted summaries, trends, and operating conditions. |
| Machine Learning and Algorithms | Discrete-time survival analysis | Constructed first-event and censoring labels, fitted hazard models, and used cumulative event probabilities to schedule monitoring. |
| Machine Learning and Algorithms | Episode-grouped cross-fitting | Generated auxiliary predictions with three-fold cross-fitting while keeping all observations from each episode in the same fold. |
| Machine Learning and Algorithms | Cost-sensitive policy selection and value of information | Learned policy and observation values and selected actions using expected gain, acquisition latency, freshness, and deadlines. |
| Data Processing and Data Quality | Data contracts and measurement validation | Validated dimensions, finite values, units, chronology, capture identities, physical bounds, and raw-record digests. |
| Data Processing and Data Quality | Causal snapshots and sensor provenance | Used only arrived observations, retained original capture age after reinterpretation, and tracked map epochs and pose-validity status. |
| Data Processing and Data Quality | Grouped data splitting and leakage prevention | Separated fitting, selection, calibration, and test episodes; held out actuator devices and sessions using reproducible random seeds. |
| Data Processing and Data Quality | Typed joins, label audits, and denominator validation | Preserved integer identifiers, validated paired joins, and recomputed costs, coverage populations, and episode, policy, and repetition counts. |
| Data Processing and Data Quality | Data provenance and SHA-256 integrity | Hashed source, fitted models, raw inputs, result artifacts, and archive members and retained exact evidence inventories. |
| Evaluation and Experimental Design | Paired experiments, ablations, and stress testing | Compared algorithms and system variants on shared episodes or matched replay conditions, including controlled shifts and injected disturbances. |
| Evaluation and Experimental Design | Frozen protocols and held-out evaluation | Locked seeds, source revisions, fitted models, candidates, evaluation criteria, and test populations before result analysis. |
| Evaluation and Experimental Design | Independent trajectory and task evaluation | Scored continuous clearance and checked executed trajectories, uninterrupted dwell, task deadlines, and stationary return to the home position. |
| Evaluation and Experimental Design | SLAM accuracy, freshness, and recovery benchmarking | Measured absolute trajectory error, relative pose error, map-specific alignment, publication age, fresh-valid availability, input retention, and recovery time. |
| Evaluation and Experimental Design | Latency distributions and output-equivalence benchmarking | Measured p50, p95, p99, and maximum latency; separated compilation from steady state and compared paired decision and trajectory outputs. |
| Statistics, Calibration and Optimization | Isotonic probability calibration | Fitted isotonic risk calibrators on disjoint data and evaluated probability accuracy using Brier scores and calibration summaries. |
| Statistics, Calibration and Optimization | Quantile regression and conformalized quantile regression | Estimated lower and upper margins, resolved quantile crossing, and applied finite-sample corrections to one-sided and two-sided bounds. |
| Statistics, Calibration and Optimization | Source-balanced calibration and split conformal bounds | Compared fixed-label-budget source balancing and implemented selected-cost residual bounds, Gaussian-process residual normalization, and joint policy envelopes. |
| Statistics, Calibration and Optimization | Paired and hierarchical bootstrap | Resampled paired episode outcomes and model runs, with run and domain strata retained in fixed-fit analyses. |
| Statistics, Calibration and Optimization | Exact binomial bounds and multiple-testing control | Applied Clopper-Pearson bounds, binomial tests, intersection-union tests, and Bonferroni allocation to predefined evaluation families. |
| Statistics, Calibration and Optimization | Paired noninferiority, superiority, and empirical Bernstein bounds | Evaluated paired completion and bounded task costs using predefined support ranges and finite-sample uncertainty bounds. |
| Statistics, Calibration and Optimization | Convex optimization and Lagrangian duality | Implemented distance lower bounds for intersections of balls and slabs using nonnegative dual multipliers and coordinate updates. |
| Statistics, Calibration and Optimization | Numerical feasibility analysis and differential validation | Validated geometric bounds using feasible witnesses, thin-set cases, analytic reference solutions, and independent numerical optimization. |
| Statistics, Calibration and Optimization | Sparse nonlinear least squares and rigid registration | Implemented SE(2) pose-graph residuals and analytic Jacobians and used SE(3) Kabsch/SVD alignment with separate fitting and validation landmarks. |
| Systems and Performance Engineering | Profiling and immutable snapshot caching | Prepared contiguous read-only arrays and bounded state-query caches to reuse observation, velocity, and geometric calculations. |
| Systems and Performance Engineering | Serial CPU kernel optimization | Accelerated repeated geometric and forecast arithmetic with fast-math disabled and verified decision, path, fallback, and margin equivalence. |
| Systems and Performance Engineering | Multiprocessing and deadline watchdogs | Implemented independent-process arm/cancel signaling with monotonic deadlines and measured software fallback-signal emission timing. |
| Systems and Performance Engineering | Producer-consumer queues and concurrency control | Used bounded queues, mutexes, condition variables, and lock-protected publication snapshots for asynchronous RGB-D processing. |
| Systems and Performance Engineering | Event-time and software-clock modeling | Tracked capture, observation availability, reinterpretation, computation, replay service, and modeled actuator-response times as distinct quantities. |
| Software Engineering, Testing and Reliability | pytest and unittest | Developed regression and invariant tests for numerical bounds, causal contracts, complete task trajectories, native audits, and restoration defenses. |
| Software Engineering, Testing and Reliability | Differential testing and crash regression | Compared reference and compiled implementations on identical inputs and verified the native map-reset publication repair with replay evidence. |
| Software Engineering, Testing and Reliability | Baseline integrity and isolated validation | Checked baseline hashes and evaluation records and ran validation in isolated workspace copies with source and Git-state verification. |
| Software Engineering, Testing and Reliability | Archive safety and integrity validation | Validated extraction paths, links, destination separation, long-path handling, exact hashed membership, and corruption detection. |
| Tools, Infrastructure and Environments | Git, worktrees, and bundle restoration | Maintained isolated worktrees and frozen revisions and restored repository references and auxiliary worktree histories from Git bundles. |
| Tools, Infrastructure and Environments | GitHub Actions and release engineering | Configured Windows and Ubuntu CI, verified release commits and tags, and published checksum-verified packages and validation artifacts. |
| Tools, Infrastructure and Environments | Python packaging and offline dependencies | Used setuptools, pip, virtual environments, pinned requirements, dependency wheels, and hashed offline locks to rebuild execution environments. |
| Tools, Infrastructure and Environments | CMake, GNU toolchains, Linux, and WSL | Built the native tracker and wrapper and reconstructed Linux execution environments using local packages and runtime libraries. |
| Tools, Infrastructure and Environments | Cross-platform research packaging | Bundled Python and Git runtimes, preserved source and raw evidence in ZIP/tar archives, and verified restoration at a new workspace path. |
| Robotics and Motion Control | Set-membership estimation and reachability analysis | Constructed position and velocity supports from delayed observations and motion bounds, including shared-map error cancellation and directional constraints. |
| Robotics and Motion Control | Continuous-time collision checking | Bounded clearance over time intervals using midpoint distance, robot and obstacle speed bounds, and adaptive subdivision. |
| Robotics and Motion Control | Kinodynamic trajectory generation | Generated triangular and trapezoidal motion profiles with bounded acceleration, continuous state, braking, task dwell, and stopped return. |
| Robotics and Motion Control | Runtime assurance with complete backup trajectories | Checked candidate motion and complete retreat-to-home trajectories under every declared actuator-response model before granting execution authorization. |
| Robotics and Motion Control | PermitLease execution authorization | Bound expiring execution permits to the motion plan, physical envelope, map, frame, and clock epochs, time interval, and actuator evidence; revalidated before release. |
| Robotics and Motion Control | Causal replanning and finite-candidate feasibility analysis | Ranked causal forecast candidates, preserved executed motion during brake/hold/resume replanning, and analyzed task feasibility within candidate families. |
| Robotics and Motion Control | Support-function geometry and actuator-response contracts | Implemented Minkowski-sum occupancy bounds, causal health forecasts, and checks against declared actuator-response envelopes. |
| Robotics and Motion Control | RGB-D visual odometry and task-frame registration | Connected estimated pose streams to observation-time and map-epoch checks and implemented rigid registration into task coordinates. |

## E. Resume Skills Summary

Languages and libraries: Python, C++, Bash, PowerShell; NumPy, SciPy, pandas, scikit-learn, joblib, Numba, llvmlite, OpenCV.

Learning and uncertainty: Histogram gradient boosting, Gaussian processes, ridge regression, survival analysis, isotonic calibration, quantile regression, split conformal prediction, cost-sensitive policy selection, value of information.

Robotics and control: ORB-SLAM3 integration, RGB-D visual odometry, set-membership estimation, reachability analysis, kinodynamic planning, continuous-time collision checking, runtime assurance, SE(2) pose-graph optimization, SE(3) registration.

Statistics and evaluation: Grouped cross-fitting and holdouts, paired experiments and ablations, bootstrap confidence intervals, exact binomial bounds, noninferiority tests, multiple-testing control, ATE/RPE evaluation, p95 latency benchmarking.

Optimization and systems: Convex duality, coordinate updates, sparse nonlinear least squares, immutable snapshot caching, CPU JIT compilation, producer-consumer queues, multiprocessing watchdogs, output-equivalence testing.

Data and delivery: Causal feature engineering, data contracts, leakage prevention, provenance auditing, SHA-256, pytest, unittest, Git, GitHub Actions, CMake, Python packaging, offline environment restoration, Windows, Ubuntu, Linux, WSL.

## F. Source References

[Workcell-R Comprehensive Technical Report, English edition](https://github.com/ReviveCoding/workcell-r/releases/download/v0.12.2/Workcell_R_Comprehensive_Technical_Report_EN.pdf) | [Report and evidence package](https://github.com/ReviveCoding/workcell-r/releases/download/v0.12.2/Workcell_R_Reports_EN.zip)

The identifiers below connect each resume example and the skills sections to the comprehensive report and its underlying records.

### S1. B1, C8, C9

Comprehensive Technical Report, Sections 9.2.3-9.2.4 and Appendix A, Q14, Q16, and Q18; preserved v0.10 and v0.11 test rows and paired summaries.

### S2. B2, C5, C6

Comprehensive Technical Report, Sections 9.5.2-9.5.6 and Table 9.5-1; repaired native replay matrix, regression record, raw-run audits, and map-specific trajectory evaluation.

### S3. C1

Comprehensive Technical Report, Sections 7.3 and 9.6.1-9.6.3, Table 9.6-1; held-out serial-kernel timing and paired output comparison.

### S4. C2, C3, C4

Comprehensive Technical Report, Section 9.6.5 and Table 9.6-2; separate snapshot-preparation, rejection-reuse, and software-deadline studies.

### S5. C7; methods and control skills

Comprehensive Technical Report, Chapters 5-7; causal state construction, geometric lower bounds, complete fallback evaluation, and PermitLease contracts.

### S6. C10, C11, C13

Comprehensive Technical Report, Sections 9.1.2-9.1.3 and Appendix A, Q06-Q08; original calibration and spatial-policy results plus summary-field recomputation.

### S7. C12

Comprehensive Technical Report, Section 9.4.1 and Appendix A, Q19-Q20; device-disjoint synthetic actuator fixture and causal history regressors.

### S8. C14, C15; software delivery skills

Comprehensive Technical Report, Sections 11.2-11.5; release CI, portable archive, and restoration records.

### S9. D, E

Comprehensive Technical Report, Chapters 4-8 and 11; implementation and experiment evidence for the languages, libraries, models, statistics, data handling, and infrastructure listed in the skills sections.
