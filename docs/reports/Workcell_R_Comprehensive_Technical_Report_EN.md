# Workcell-R

## Design and Evaluation of Task Execution Supervision Under Observation Uncertainty, Time Delay, and Actuator Response

Comprehensive Technical Report

| Document information | Details |
|---|---|
| Technical cutoff date | November 30, 2026, America/New_York |
| Document version | 1.0, English edition |
| Baseline release | v0.12.2, research prerelease |
| Released source | `92991b9f044c79bc12691cf5df63274d834cdb90` |
| Review scope | Preserved documents, code, data, and results from v0.6 onward; current registered studies; release and recovery records |
| Types of evidence | Original experiment records, recomputation from stored results, code review, original papers, and official documentation |

### Abstract

For tasks guided by visual information, accuracy at the time of observation is insufficient to establish execution feasibility. Object motion after capture, map updates, result delivery delay, planning time, and actuator response all affect the execution interval. Workcell-R is a research software system that separates these effects into information contracts and physical and timing contracts, and studies execution from entry into a task location through the required uninterrupted task duration and a stopped return to home. Its implementation includes risk prediction using observation correction and temporal features, set-based state estimation, continuous-time distance lower bounds, execution permits that cover a complete retreat, finite-candidate planning, and observation selection. For real RGB-D recordings, it modifies the ORB-SLAM3 result publication path to preserve input and map identity, and evaluates freshness and input retention under synchronous and asynchronous processing.

In preserved synthetic experiments under an earlier set of conditions, integrated planning increased completed episodes from 87 to 140 among 1,200 evaluation cases, while increasing mean surrogate cost. In the real RGB-D comparison, synchronous FIFO and asynchronous FIFO each processed all 7,026 inputs. The fresh and valid pose delivery rate increased from 64.27% to 94.31%, and the median of run-level p95 delivery ages decreased from 404.24 ms to 49.47 ms. Across 311 paired decisions from 12 separately held-out synthetic cases, optimization preserved decision results and reduced p95 decision time from 216.54 ms to 143.77 ms. However, neither the baseline nor the extended policy completed any of the 400 known-condition evaluation cases under the current, strengthened global physical conditions. Computation also continued to exceed the 20 ms requirement after optimization. Physical actuator measurements and validation of the complete physical closed loop have not been performed. This report analyzes the verified improvements, failures under changed conditions, and the remaining gap between accurate information and authorization of the complete execution interval. [H11], [E02], [E04], [E05]

### Executive Summary

The current evidence for Workcell-R follows three experimental tracks: prediction, planning, and supervision in a synthetic task environment; pose and map result delivery from real RGB-D recordings; and the computational cost of fixed decision inputs together with recovery of the research package. Each track has implementation and evaluation evidence. Validation connecting all three tracks to task completion on physical equipment is still absent. [E01], [E03], [E04], [E05], [E06], [E07]

The principal developments are state construction using only information that has arrived, `PermitLease` objects bound to paths and evidence, a supervisor that checks both the next supervision opportunity and a complete retreat under a bounded physical model, planning mechanisms that preserve task opportunities, and consistency checks for native input identity and map state. Computation reuse and serial compilation processed the same decisions faster. The evaluation framework preserves failed runs and registered source versions, making the scope of each improvement traceable. [C01], [C02], [C03], [C04], [C05], [C06], [C07]

The achievements and remaining requirements are summarized below.

| Objective | Evidence obtained | Current assessment |
|---|---|---|
| Separate observation error from temporal change | Early feature and correction comparisons, comparisons using identical auxiliary information, and query-delay comparisons | Improvements under some conditions; general superiority of a particular predictive structure remains unestablished |
| Supervise physical execution while preserving task completion | Continuous-interval checks, complete retreat, plan commitment, phase-specific speed, and reapproach | Completion increased under earlier conditions; productivity under the current global conditions remains insufficient |
| Deliver consistent and fresh poses | Map-initialization defect repair and 60 comparison runs using the repaired executable | The defect repair and processing-configuration improvements are supported |
| Meet actual computation deadlines | Lower computation cost with decision equivalence, plus independent software monitoring | The 20 ms requirement remains unmet; physical delivery and braking have not been measured |
| Preserve traceable results and support recovery | Registrations, raw records, independent arithmetic checks, release records, and restoration to another path on the original host | Preserved results are verifiable; full reproduction on another machine has not been performed |

This report does not count unfinished work as an achievement. It distinguishes retrospective path searches using future information, development diagnostics with modified physical assumptions, and actual online control. Project code and original experimental materials were not modified during report preparation. No new training, control experiments, native replays, or performance measurements were conducted. [A01], [A02], [A03], [A04], [A05], [A06], [A07], [A08], [A09], [E02], [E03]

### Reading Guide

Chapters 1-3 define the problem, requirements, and research contributions. Chapters 4-7 explain the data, mathematical model, architecture, and implementation. Chapter 8 establishes the experimental and statistical rules needed to interpret the results, and Chapter 9 reports improvements and negative results by experimental track. Chapter 10 discusses applicability and bottlenecks; Chapter 11 covers reproducibility; Chapter 12 presents future work; and Chapter 13 answers the original objectives.

In source identifiers, E denotes current research and execution records, H historical reports, C core implementations, A review and recomputation ledgers, and W external original papers or official materials. The source catalog and appendices connect these materials to their locations, versions, and hashes. The full text of the two original conversations and complete records for v0.1-v0.5 were unavailable. Goals or experiments that might have appeared there have not been inferred.

<!-- TOC_START -->

### Contents

- [1. Problem Definition and Motivation](#chapter-1)
- [2. Purpose, Objectives, and Requirements](#chapter-2)
- [3. Related Work and Principal Contributions](#chapter-3)
- [4. Data, Generators, Splits, and Quality](#chapter-4)
- [5. Methods, Mathematical Models, and Design Choices](#chapter-5)
- [6. Overall Architecture, Interfaces, and Execution Flow](#chapter-6)
- [7. Implementation, Execution Environments, and Technical Choices](#chapter-7)
- [8. Experimental Design, Evaluation Metrics, and Statistical Validity](#chapter-8)
- [9. Results and Analysis](#chapter-9)
- [10. Interpretation, levels of validation, and limitations](#chapter-10)
- [11. Reproducibility, registration, raw-data provenance, distribution, and restoration](#chapter-11)
- [12. Future Improvements and Extensions](#chapter-12)
- [13. Conclusions](#chapter-13)
- [References and Supporting Evidence](#references)
- [Appendices A-D](#appendix-a)

<!-- TOC_END -->

### List of Figures and Tables

Figure 1. Information and authorization flow through the system  
Figure 2. Paired parent-episode completion under earlier synthetic conditions  
Figure 3. Pose freshness and input retention across native processing configurations  
Figure 4. Computation time with preserved decision results

- Table 1.2-1. Project scope
- Table 2.2-1. Model contract under the current global conditions
- Table 3.2-1. Reused, modified, and directly developed elements
- Table 4.3-1. Synthetic Generator with Approach, Dwell, and Return
- Table 4.5-1. Splits and Preserved Evidence
- Table 5.2-1. Motion model and completion conditions
- Table 6.2-1. Principal contracts and the scope of evidence binding
- Table 6.3-1. Authorization timing and revalidation immediately before release
- Table 7.1-1. Boundaries between project and external implementations
- Table 7.4-1. Four timing measurement scopes
- Table 7.5-1. Execution environments, source locking, and portability
- Table 8.2-1. Metric Definitions and Denominators
- Table 8.4-1. Research Acceptance Criteria
- Table 9.5-1. Overall results and the significance of input retention
- Table 9.6-1. Faster computation with deadlines still unmet
- Table 9.6-2. Supporting evidence from four earlier computational studies
- Table 10.2-1. Bottlenecks under the current full conditions
- Table 10.4-1. Current assessment against the requirements
- Table 11-1. Published release and research registration history
- Table 11-2. Full portable kit and Windows restoration
- Table 12.6-1. Issues resolvable through evidence retrieval
- Table 12.6-2. Issues requiring further experiments or implementation
- Table R-1. Original project sources and review ledgers
- Table A-1. A. Early prediction and calibration
- Table A-2. A. Synthetic task control
- Table A-3. A. Auxiliary prediction fixture
- Table A-4. A. Native RGB-D
- Table A-5. A. Computation and timing
- Table B-1. Appendix B. Implementation and raw evidence traceability
- Table C-1. C.1. Detailed design and data supplements

### Terminology and Notation

| Term or symbol | Definition |
|---|---|
| Workcell-R | A system for studying task execution by connecting observation, motion, actuator, and timing conditions |
| Parent episode | The unit of policy comparison sharing an input trajectory, observations, and task requirements; distinct from individual policy rows |
| Support or state set | The set of states possible under the declared error and physical assumptions; distinct from a probabilistic confidence interval |
| Supervisor | The component that checks an execution trajectory and its retreat using evidence that has actually arrived |
| Fallback | The braking and retreat trajectory applied when task authorization cannot be renewed |
| PermitLease | An execution authorization object bound to a path, physical bounds, coordinate and clock epochs, and validity interval |
| Epoch | An identifier for the validity generation of map, coordinate, or clock evidence, preventing results from different generations from being mixed |
| Home, dwell | The reference return position and the uninterrupted task duration required at the task location |
| Native, RGB-D | The processing path through the original C++ executable, and paired color and depth image inputs |
| HGB, GP, CQR | Histogram Gradient Boosting, Gaussian Process, Conformalized Quantile Regression |
| ATE, RPE, RMSE | Absolute Trajectory Error, Relative Pose Error, Root Mean Squared Error |
| CI, pp | Confidence interval and percentage points; CI in this context is distinct from continuous integration in CI/CD |
| \(c_i,a_i,t\) | Observation capture time, availability time, and current decision time |
| \(V,A\) | Bounds on obstacle speed and acceleration magnitude, in m/s and m/s² |
| \(B,I,\delta\) | Reserved computation time, interval until the next inspection, and actuator delay, in s |
| \(a_b,R,m_{req}\) | Braking deceleration magnitude, separation distance, and additional authorization margin |
| \(o_i,r_i,t_{mid},h_{cell}\) | Center and radius of a state ball, and midpoint and half-width of a time cell |
| \(C,F,L\) | Completion indicator, failure indicator, and experimental surrogate cost |

<a id="chapter-1"></a>

# 1. Problem Definition and Motivation
## 1.1 Accuracy at Capture and Validity at Execution

A vision-guided robot does not act at the instant an image is captured. Sensor acquisition, data transmission, pose and map estimation, planning, command delivery, and actuator response intervene. If an obstacle moves or map coordinates change during this interval, an accurate estimate at capture does not imply a safe state at execution. More detailed reinterpretation of the same captured data may reduce spatial error, but it does not create an observation at a new time. This distinction directly affects the choice between reinterpretation, a new capture, waiting, entry, and interruption with retreat. [H06], [H07], [D12]

Workcell-R considers the complete task. In the current implementation, the robot leaves home, moves to the task location, performs the task for the required duration, and returns to home at rest before a deadline. Checking only the near future of the current path is insufficient. If the next decision is late or authorization is not renewed, a retreat that is physically continuous with the motion already executed must remain feasible through completion. Task success therefore differs from low predicted risk, a positive distance margin at one instant, or permission to depart. [C02], [C03], [E03]

Application to a physical robot requires evidence about clocks, coordinate frames, data provenance, and braking capability, in addition to observation position error. For example, if a new input identifier and a pose from the previous map are published as a single result after map initialization, the result cannot be applied to task coordinates even if the pose values appear plausible. Similarly, if the execution model reserves 20 ms for computation but actual planning takes substantially longer, the physical system cannot be assumed to meet the retreat timing verified in the model. [E04], [E05], [C06]

## 1.2 Project Scope

Workcell-R is currently a research software system. The synthetic task environment uses a simplified robot-center trajectory, bounded obstacle motion, bounded sensor error, and a finite set of actuator delay and deceleration combinations. The available evidence does not validate full articulated dynamics, diverse human 3D shapes and behaviors, contact tasks, or multi-robot collaboration. Real RGB-D recordings are used in a separate pose-delivery experiment. A physical closed loop connecting object detection through actuator execution has not yet been assembled and validated. [E02], [E04], [E08]

The evaluation therefore comprises three related but separate tracks.

Table 1.2-1. Project scope

| Track | Inputs | Outputs and evaluation targets |
|---|---|---|
| Synthetic task control | Timestamped observations; obstacle trajectory, sensor, and actuator models | Completion, failure, deferral, safe interruption, authorization and retreat trajectories, and surrogate cost |
| Pose delivery from real recordings | TUM RGB-D recordings, capture associations, and ORB-SLAM3 | Input retention, fresh pose delivery, map transitions and identity, and within-map pose error |
| Computation and reproducibility infrastructure | Fixed decision inputs, code, environments, and preserved packages | Decision time and equivalence, software watchdog behavior, and file and environment recovery |

Completion rate in the first track, pose freshness in the second, and reduced computation in the third are not aggregated into a single field-productivity metric. The missing connections and assumptions must be validated separately before these improvements can be attributed to the performance of a complete physical system. [E03], [E04], [E05], [E06], [E07]

## 1.3 Evolution of the Research Questions

Early work investigated whether observation-correction features and motion features normalized by actual elapsed time improve prediction of failure over a future interval. A1T1 names the model that combines these two feature groups. Comparing direct risk classification with a model that combines component-wise mean predictions, using identical auxiliary predictions, separated the benefit of additional information from the effect of the decomposition itself. [H06]

The next stage connected 3D geometry, a synthetic pose graph, and observation reuse, reinterpretation, and recapture. Even when mean surrogate cost and mean execution failure rate appeared favorable, failures could concentrate in transient-intrusion conditions. The research consequently expanded from prediction-based departure decisions to supervision that includes physical response during execution and a complete retreat. [H07], [H08]

Subsequent mechanisms for waiting, reapproach, commitment to a departure plan, and phase-specific speed recovered completion under earlier conditions. However, the evaluated policies did not achieve completion in known-condition cases under the current global conditions, which strengthen obstacle motion bounds, sensor margins, actuator combinations, and permit validity windows. Recent work examines why an accurate current state, a task opportunity identified in hindsight, and a fully authorizable execution interval are different. This progression reflects changes in the difficulty and assumptions of the problem, rather than a simple trend in which the early improvements disappeared. [H09], [H10], [H11], [D12], [E02], [E03]

<a id="chapter-2"></a>

# 2. Purpose, Objectives, and Requirements
## 2.1 Research and Development Purpose

The project aims to select and execute tasks that can be completed under the available information and physical conditions, while reducing unnecessary starts, interruptions, repeated search, and observation cost. It separates performance planning from execution authority. A learned model or mean motion forecast may identify promising candidates, but actual execution authorization is rechecked against arrived observations and declared physical bounds. [D12], [C02], [C03], [C04]

This purpose leads to four verification questions: whether observation representations and calibration improve prediction and selection; whether supervision and planning complete the entire task; whether a pose producer delivers consistent information on time; and whether computation and actuation meet the authorized timing contract in practice. No single metric substitutes for all four questions. The metrics in Chapter 8 and requirement assessments in Chapter 10 follow this distinction.

## 2.2 Model Contract Under the Current Global Conditions

The fixed conditions of the current baseline evaluation are listed below. Here, global conditions refer to the common synthetic model declared by the project. The term does not mean that all real-world uncertainty has been included. [E02]

Table 2.2-1. Model contract under the current global conditions

| Item | Fixed condition | Meaning and scope |
|---|---|---|
| Obstacle motion | \(V=4\) m/s, \(A=16\) m/s² | Bounds on the magnitudes of center motion |
| Height range | Center height \(z\in[-0.08,0.08]\) m | A simplified, approximately planar obstacle model |
| Actuator combinations | \((\delta,a_b)\): (0.04 s, 8 m/s²), (0.10 s, 8 m/s²), (0.04 s, 4 m/s²), (0.10 s, 4 m/s²) | Retreat is checked for all four combinations; this does not automatically cover every combination in a continuous range |
| Separation distance | \(R=0.4\) m | Required separation between synthetic centers |
| Additional authorization margin | \(m_{req}=0.005\) m | Approval margin beyond the separation distance; separate from numerical roundoff safeguards |
| Additional sensor margin | \(\sqrt3(0.025+0.01)\approx0.06062\) m | Additional error radius in the current model |
| Complete task | Required uninterrupted dwell, home height of 0.9 m, and a stopped return within 5 s | Successful approach or a planned dwell does not constitute completion |
| Model timing | Reserved computation \(B=0.02\) s and default inspection interval \(I=0.1\) s | Actual wall-clock timing is evaluated separately |
| Permit reuse | Validation of the path, physical bounds, epochs, validity interval, and approval evidence | A permit cannot be reused unchanged after relevant evidence changes or expires |

The baseline supervisor freezes information at decision start \(t\), applies the result at \(t+B\), and models the next decision as starting at \(t+B+I\). If renewal fails, the fallback is issued at \(t+2B+I\). Physical actuator response begins after the additional delay \(\delta\). This structure does not imply that arbitrary extra dispatch jitter has been validated. Sections 5.6 and 6.3 explain the relationship between retreat checks and the permit clock. Section 9.6 evaluates whether measured computation meets this contract. [C02], [E05]

## 2.3 Success Criteria and Development Progression Criteria

An episode is complete only if the required task duration is actually achieved, the robot reaches home at rest before the deadline, and there is no separation violation anywhere in the episode. Planned task duration, the existence of a departure candidate, a single authorization, and a safe interruption do not replace this definition. [C02], [E03]

The formal task-feasibility evaluation under the current global conditions had development progression criteria of at least 30 observed completions among all 600 cases and at least 20 among the 400 known-condition cases. These criteria were intended to establish whether sufficient task opportunities existed to justify subsequent learned-selector research. They are neither a statistical lower bound of 5% on population completion nor a physical safety certification. Both policies achieved 0/400 completions in known-condition cases, so the criteria were not met. [D12], [E02]

The statistical approval rules also differ across historical studies. v0.8 primarily examined an upper bound on risk within the executed population. v0.9 jointly examined risk, completion superiority, and cost. v0.10-v0.11 added a completion-rate lower bound, completion non-inferiority relative to the baseline, and absolute and relative cost criteria alongside risk. Observing a performance improvement under a particular condition is separate from passing the combined approval rules. Sections 8.4 and 9 apply the criteria associated with each version. [H08], [H09], [H10], [H11], [C04]

## 2.4 Objectives Beyond the Current Scope

Narrower response bounds based on physical actuator measurements, integration of 3D object occupancy with task coordinates, generalization to other devices and scenes, and new selectors for task opportunities and query value are future research directions. Some integration interfaces and validation functions are implemented, but physical performance of the complete functionality has not been established. The plans in Chapter 12 are proposals derived from current bottlenecks. They are not retroactively presented as registered historical objectives or achieved results. [E08], [C05], [C06]

<a id="chapter-3"></a>

# 3. Related Work and Principal Contributions
## 3.1 Relationship to Existing Methods

### Visual Estimation and Public Evaluation

ORB-SLAM3 is an external SLAM system providing visual and visual-inertial estimation and multi-map management. Workcell-R does not introduce a new implementation of that estimator. Its direct modifications concern RGB-D input processing, preservation of capture identity, publication of map state and pose, queues, and timing instrumentation. The earlier project-specific ORB-depth-PnP visual odometry is a separate implementation and experiment, and its results are not pooled with those of native ORB-SLAM3. [W01], [C06], [H07]

The TUM RGB-D benchmark provides real color and depth recordings, separate ground truth, and a basis for pose-error evaluation. This project jointly evaluates online result freshness and input retention on short clips from two of its scenes. The experiment is neither a ranking on the full benchmark nor a direct reproduction of the original paper's results. The latest evaluation aligns individual map segments, so claims about coordinate consistency over an entire scene require separate interpretation. [W02], [E04]

### Execution Supervision and Planning With Dynamic Constraints

Simplex-style runtime supervision separates a controller that pursues performance from a verifiable safety controller. Predictive safety filters constrain proposed inputs according to future constraints and recoverability. Workcell-R is related to these architectures but does not implement or inherit every model, optimization formulation, or theorem from those papers. It evaluates its own implementation combining continuous-distance checks, complete retreats for a finite catalog of actuator combinations, and evidence validity intervals in its task model. [W03], [W04], [C02]

Kinodynamic Safe Interval Path Planning is related work on safe-interval search that accounts for velocity changes and acceleration and deceleration. The current Workcell-R planner generates and ranks finite candidates for departure times, speeds, and reapproaches. It should not be interpreted as a search that exactly enumerates safe intervals or as an implementation with completeness or optimality guarantees. [W05], [C03]

### Risk, Uncertainty, and Health Information

Quantitative robustness in temporal logic measures the margin to a constraint in addition to its satisfaction status. The early Workcell-R margin decomposition uses related concepts to distinguish observation error, pre-start change, and deterioration during task execution. Novelty is not claimed for the underlying concept. Conformal predictive monitoring and conformal prediction provide prior work on calibration and the validity conditions of prediction intervals. The project implementation includes calibration for a fixed selected population and limited quantile comparisons. It does not prove new conditional guarantees under arbitrary state changes, selection changes, or distribution shifts. [W06], [W07], [W08], [C04]

PHT is an LSTM-based remaining-useful-life method that learns a physical health timestep. Probability-Based Bounding Box is prior work on object localization using detection candidates and confidence. Workcell-R shares their interest in health history and geometry correction. Its current synthetic regressions, adapters, and directional-support integration do not constitute a rerun of the original LSTM, real detector NMS candidates, or all original paper datasets. Performance and verification status from the separate ABC manuscript are also kept distinct from Workcell-R's own experiments. [W09], [W10], [C05]

## 3.2 Reused, Modified, and Directly Developed Elements

Table 3.2-1. Reused, modified, and directly developed elements

| Component | Existing technology used | Direct Workcell-R development | Verification evidence |
|---|---|---|---|
| Risk and cost learning | HGB, GP, isotonic regression, and conformal ranks | Features, auxiliary supervision, cross-fitting, paired targets, and selection contracts | Recomputation from stored prediction and evaluation rows; condition-specific comparisons |
| State and geometry | Set-based estimation, weak duality, and numerical optimization | Propagation of time and shared map error, intersection-distance lower bounds, and numerical safeguards | Code, analytic fixtures, and preserved decision comparisons |
| Execution supervision | Existing separation between performance planning and supervision | Complete retreat, binding of lease timing and evidence, and invalidation | Synthetic trajectory, timing, and epoch checks |
| Task planning | Finite-candidate search and surrogate ranking | Plan commitment, phase-specific speed, bounded reapproach, and braking, waiting, and resumption | Paired parent-episode comparisons and failure analysis |
| Real recordings | ORB-SLAM3, OpenCV, and TUM RGB-D | Input and map publication repairs, asynchronous queues, clocks, and evaluation | Regression checks and 60 runs using the repaired executable |
| Computation optimization | NumPy and Numba/LLVM-based compilation | Reuse of snapshots and rejection calculations, followed by rechecking with the original evaluator | The latest serial kernel uses 311 paired decisions; separate preparation and rejection-reuse studies evaluate equivalence and timing on 309 and 307 decisions |
| Evidence and release | Git, automated checks, archives, and hashes | Registrations, immutable raw records, independent recomputation, and restoration procedures | Registration verification, CI/CD, and recovery records from the original host |

Implementation evidence is linked through [A06]; data and experiment evidence through [A01], [A02], [A03], [A04], and [A05]; and native and timing evidence through [E04], [E05], [E06], and [E07]. External library functionality is not presented as a project-developed algorithm. The scope of directly implemented integration and verification logic is recorded explicitly.

## 3.3 Contribution Types and Distinctions

The first contribution is a system contract that separates observation accuracy from evidence validity. It distinguishes reinterpretation of the same capture, a new capture, a map transition, and result availability, and manages execution authorization by binding these to a path, physical bounds, and clocks. This contribution is primarily the design and implementation of information and control interfaces. It is not a new SLAM estimator. [C01], [C02], [C06]

The second contribution is an evaluation that distinguishes partial safety observations from complete task execution. Low pre-start predicted risk, authorization at the first check, a path found using future truth, and authorization of a complete retreat using arrived information are examined in separate experiments. This evidence explains the gap between an exact current state and robust task completion, and the disappearance of completion for the evaluated policies in known-condition cases after strengthening the physical conditions. [A05], [E02], [E03], [E09], [E11]

The third contribution is a set of measured system improvements: fresher results while retaining all real-image inputs, and faster computation while preserving decision results. The scope of these improvements distinguishes input dropping from reduced processing delay, within-map accuracy from qualification in physical task coordinates, and software monitoring from physical braking. [E04], [E05], [E06]

These contributions are supported as system implementations, evaluation methods, and experimental findings that separate relevant conditions. A claim of general superiority over prior work would require direct comparison using the same data, resources, and criteria. This report does not claim unperformed reproductions of external baselines or a new mathematical safety theorem.

<a id="chapter-4"></a>

# 4. Data, Generators, Splits, and Quality
## 4.1 Data Families and Independent Samples

The control evidence for Workcell-R is not a cumulative performance table built on a single fixed dataset. The initial work used a scalar model to predict failure over an action's holding interval. The problem was subsequently extended to a synthetic control environment with spatial observations, map revisions, approach, dwell, return, and executed retreats. The actuator studies use a separate family of synthetic device and session data. Pose outputs obtained from real RGB-D data form another data family. Because the generated states, meanings of ground truth, and independent units differ, their sample counts or mean losses are not pooled into a measure of overall system performance. [H06], [H07], [H08], [H09], [H10], [H11], [E10]

The basic sample in the synthetic control studies is a parent episode. Each parent jointly specifies the obstacle's true path, map error, sensor observations, and required task dwell duration. The policies being compared share the same parents. Policy differences are therefore paired outcomes in the same environment; multiplying the number of parents by the number of policies does not increase the number of independent environments. For example, the 30,600 rows in the final v0.11 data result from applying 17 policies to 1,800 parents. Inspection times, observation packets, nominal paths, and retreat paths within those records are also dependent data sharing the same parent. [A02]

This distinction becomes more important in the subsequent diagnostics. Checking retreats under four actuator models for a single permit produces four paths, but does not amount to observing four different scenes. Extracting the first, middle, and last rejected plans from one parent produces three cases that share the same past and obstacle-generation conditions. Wherever possible, denominators in the text identify the number of parents first and report policy rows, inspections, and paths separately. In the actuator data, the device is the higher-level unit, with sessions and commands nested beneath it. [A05], [E03], [E10]

Parent identifiers were preserved as exact integers or strings. Later data contain values larger than 2^53, so conversion to ordinary double-precision floating-point numbers can cause distinct identifiers to become equal. The raw-data recount read identifiers as strings to pair policies and also checked the distribution, situation type, and stored obstacle-path hash. This is a data-integrity check that establishes whether the comparison uses the same samples. It is not a test of the external validity of the synthetic generator's distribution for real workcells. [A02], [A03], [A09]

## 4.2 Early Risk-Prediction and Spatial-Observation Data

The early risk-prediction data contain three past observations, intervals between observations, elapsed time up to the decision, action holding duration, observation quality, candidate support, and known motion context. The physical state is a scalar margin trajectory linearly interpolated between knots spaced 0.2 seconds apart. The label indicates whether the margin becomes negative at any time between actual action start and the end of the holding interval. Evaluating the start, end, and internal knots gives the minimum of this declared function. The margin here is in normalized units, not the meter-based separation distance used in the later 3-dimensional control model. [H06]

For each training run, v0.6 used 12,000 training parents, 4,000 probability-calibration parents, and 4,000 parents for each of four test conditions. Across five training runs, the test sample contains 80,000 parents, with a denominator of 20,000 for each condition-specific comparison. The seven models share these test data, so the records are not counted as 560,000 independent tests. The three observations from the same episode always remain in the same cross-validation fold. Auxiliary predictions were generated by parent-level 3-fold cross-fitting, using outputs from an auxiliary model that had not seen that parent's targets. Probability-calibration data were used for isotonic calibration and kept separate from the final test. [H06], [A01]

The v0.7 risk study generated new training, calibration, and test data with the same generator. Each training run used 12,000 training parents, 4,000 calibration parents from the training distribution only, 4,000 calibration parents balanced across four known sources, and 2,000 test parents per condition. The five runs contain 140,000 parents in total, including 40,000 final-test parents. The two calibration methods share the same fitted predictor and the same budget of 4,000 labels. Balanced calibration is an adaptation experiment using separately obtained labels from shifted sources; it is distinct from an experiment on generalization to sources that have never been observed. [H07], [A01]

A separate v0.7 spatial study used piecewise-linear paths of a 3-dimensional point and a radius of 0.4 m around a fixed reference point. Each training run allocated 6,000 parents to risk training, 2,000 to calibration, 4,000 to observation-value training, and 2,000 to each of two test conditions. Of the 80,000 parents in total, 20,000 are test parents. The three counterfactual responses, reusing an existing observation, reinterpreting the same capture, and obtaining a fresh capture, belong to one parent. This study separately trained risk and value models for spatial features; it did not directly apply the early scalar predictor to spatial coordinates. [H07]

Each split in the spatial study uses 12 map-noise worlds. A synthetic planar pose graph with 61 poses is optimized in each world, and existing captures are reprojected using loop constraints available before the decision. Parents in the same world share map error. The 12 worlds apply different noise to the same circular camera path; they are not 12 independent real scenes. Correct loop correspondences are provided by the generator. These results therefore do not include errors from image-based feature detection or loop detection. [H07], [A01]

## 4.3 Synthetic Generator with Approach, Dwell, and Return

The common environment from v0.8 onward constructs continuous-time robot and obstacle paths. The parent seed is split into random streams for paths, maps, query observations, and passive observations, allowing policies to be compared under the same exogenous inputs. The obstacle path is defined from −2.5 to 5 seconds by 151 knots at 0.05-second intervals and piecewise-constant acceleration. This model preserves position and velocity continuity, but does not implement arbitrary human articulated motion or contact dynamics. [C02], [A04], [A05]

Table 4.3-1. Synthetic Generator with Approach, Dwell, and Return

| Generated element | Conditions in the stored data | Scope |
|---|---|---|
| Obstacle situation | Stationary, drift, temporary intrusion, recovery | Comparison of four synthetic situations, not a classification of all real situations |
| Spatial motion | Radial motion at a fixed azimuth, height −0.06~0.06 m | More restricted than general 3-dimensional nonrigid motion |
| Nominal distribution | Speed bound 2 m/s, acceleration bound 6 m/s² | The generator's nominal conditions |
| Known shifted distribution | Speed bound 2.5 m/s, acceleration bound 8 m/s² | A separate known condition with changed observation and motion conditions |
| Out-of-bounds distribution | Speed bound 4 m/s, acceleration bound 16 m/s², increased sensor noise | Interpreted together with the declared scope of the relevant experiment |
| Map | Anchored 9-node translation WLS, 8 odometry constraints and 1 loop constraint | Not a substitute for rotation or scale errors, or for the full image-SLAM system |
| Task | Required dwell 0.2~1.0 seconds, home height 0.9 m, deadline 5 seconds | Success requires both dwell at the work plane and return to a stopped state at home |

Sensor centers are generated by adding map error, view- and quality-dependent bias, and bounded noise to the true obstacle position. Auxiliary observation cues partially correct the bias. Map-error bounds are calculated from weighted-least-squares influence coefficients and the declared noise support. The validity of the observation support is therefore conditional on the generator's bounded-error assumptions. The ability to calculate true positions in synthetic data does not establish that real sensor errors satisfy the same bounds. [C01], [A05]

Observations have separate capture and availability times. Reuse of existing data has 0 seconds of additional delay, reinterpretation of the same data has 0.08 seconds, and fresh capture has a 0.5-second schedule, with execution dispatch delay added separately. Fresh data are captured at 0.4 seconds and become available at 0.5 seconds. Passive observations are generated every 0.05 seconds over 0~5 seconds; latency is 0.04~0.08 seconds in the nominal distribution and 0.06~0.12 seconds in the shifted and out-of-bounds distributions. The decision-maker may use only packets that have arrived by that time. These are declared model delays, not measured camera, communication, or SLAM delays. [A05], [C02]

“Known conditions” refers to the evaluation population combining the nominal and known shifted distributions. “Out-of-bounds” is the name used in the original experiment. Expanding a later controller's motion envelope to 4 m/s·16 m/s² does not automatically make the sensor and actuator assumptions valid for those data. The text distinguishes the generating distribution, the support declared by the controller, and the physical model used for outcome scoring. Adding out-of-bounds completions to normal-operation completions without this distinction changes the advancement criterion and the interpretation of safety. [E02], [E10]

## 4.4 Features, Targets, and the Boundary of Information Leakage

The later generator has 55 observation features. They include observation and auxiliary-cue coordinates, quality and view, observation intervals, capture age, dwell requirement, map-revision magnitude, query type, error radius, corrected coordinates, observation-derived velocity, and linear forecasts. The true situation type, intrusion onset, actual map error, and future path are not part of the online feature specification. The generator uses these latent variables for targets and evaluation, while the controller executes on inputs with the targets removed. [A05], [C03], [C04]

Latent error variables appear in the implementation that calculates map-revision magnitude. However, the common true value cancels in the difference between the new and previous map errors, leaving the observable map-revision displacement. Variable names alone therefore do not justify classifying this calculation as ground-truth leakage. Conversely, the causality of actual start time and dispatch delay depends on the synthetic timing schedule being predetermined. There is no evidence that future delays on a real device are known with the same accuracy. [A05]

Policy selection in v0.9~v0.11 uses pre-query features. In v0.8, a pre-query value model first chooses an observation action, and risk and hazard timing are evaluated from that observation's features after the selected observation arrives. Storing post-query arrays for several queries in the same file is a representation for counterfactual evaluation. It does not itself mean that a policy was given future observations from an unselected query during execution. The call paths in the preserved source and parent-level reproduction of selections distinguish the storage format from the information actually used. [A04], [A05]

The use of auxiliary targets during training is evaluated separately. Auxiliary models predicting observation error or future deterioration may be trained on simulator ground truth, but the auxiliary ground truth of a final-test parent may not be supplied as an input. Cross-fitting and separation of training, calibration, selection, and test reduce this risk. Nevertheless, comparing models with different auxiliary targets and numbers of training heads is not a pure architectural comparison under equal supervision and computation budgets. This is why a direct classifier receiving the same auxiliary predictions was included. [H06], [H07]

Diagnostics supplied with the exact current state and hindsight searches using the realized future deliberately use more information than an online policy. Their results are used to analyze information limitations and bottlenecks in permission conditions. They are not counted as the completion rate of a deployable policy, learner generalization performance, or performance obtained using actual observations alone. [E03], [A05], [A11]

## 4.5 Splits and Preserved Evidence

Table 4.5-1. Splits and Preserved Evidence

| Study | Training / selection or value / calibration / certification parents per training run | Final known / out-of-bounds parents | Direct checks of the available records |
|---|---|---:|---|
| v0.8, 5 runs | 1,800 / 600 / 800 / 2,400 | 6,000 / 1,500 | 35,500 parents overall, 0 overlapping IDs across 35 splits, 8/8 registered source files matched |
| v0.9, 3 runs | 200 / 200 / 120 / 2,000 | 2,400 / 600 | 36,000 final-outcome rows recounted. Rechecking the complete original splits and source remains incomplete |
| v0.10, 3 runs | 320 / 240 / 320 / 2,000 | 1,800 / 600 | 11,040 parents overall, 0 overlapping IDs between splits, 32/32 registered source files matched |
| v0.11, 3 runs | 160 / 120 / 160 / 800+800 | 1,200 / 600 | 7,920 parents overall, 0 overlaps including the certification extension, 55/55 registered source files matched |

Training, selection, calibration, and certification counts in this table are per training run; final-test and total-split counts combine the runs. The v0.9 split design is documented in its final report, and the final-test CSV was directly recounted from the later original package obtained for this review. The complete original split of 10,560 parents and its registered source were not reverified to the same extent. For v0.10 and v0.11, no overlapping IDs were found between the complete parent sets available for the two studies. This is a collision check of the inspected sets, not an exhaustive comparison of every past project experiment. [H09], [A02], [A03], [A04]

v0.11 extended the certification data from an initial 800 parents per run to 1,600 in total. Under the original risk criterion, even with no failures, each of the eight distribution-by-situation cross-groups required at least 121 starts, and 8×121 exceeds 800. The extension addressing this structural sample shortfall was registered before the result files were generated. Final acceptance was assessed on the combined 1,600 parents, with the initial 800-parent results classified as diagnostic. The IDs in the two available rosters did not overlap. Internal source, roster, and timing records are available; they are not described as externally signed preregistration. [H11], [A02], [A03]

## 4.6 Label, Cost, and Numerical Quality, and Remaining Gaps

The preserved results were recounted across 67,500 rows for v0.8, 36,000 for v0.9, 28,800 for v0.10, and 30,600 for v0.11. No discrepancies were found between final outcomes, completion and failure labels, and the stored cost formula. The v0.8 nominal-path training labels were also checked separately against continuous minimum margins. Failure labels for the nominal path and failures in closed-loop executions that actually apply a retreat are different variables. For the same parent, a nominal path may fail while a controller's intervention produces a safe abort in the executed trajectory. [A02], [A03], [A04]

The early-prediction recount checked finite probabilities, labels, execution, success, failure, deferral, and loss. Comparing 204 pooled risk rows and 20 spatial rows, totaling 1,528 fields, under the original scorecard definitions gave a maximum difference of approximately 2.22×10⁻¹⁶ and 0 discrepancies beyond tolerance. v0.6 clips probabilities to [10⁻⁶, 1−10⁻⁶] before calculating Brier scores, whereas its original bootstrap uses raw probabilities. Without distinguishing these definitions, differences of up to approximately 7.2×10⁻⁹ could be mistaken for data errors. The recount ledger preserves both the original scorecard Brier and raw Brier values. v0.7 Brier scores use raw probabilities. [A01]

This agreement supports internal consistency of the result files. It does not establish that every label is correct in real scenes or that all implementations have been independently formally verified. The early v0.6 study did not save fitted model weights, so preserved predictions can be recounted, but rerunning the same model requires retraining. v0.7 saved fitted models, auxiliary models, and calibration states. Some historical representative traces preserve only robot paths; missing future obstacle coordinates cannot be plotted as if they were recorded data. Actual actuator measurements and 3-dimensional error support for real objects have not been obtained. [H06], [H07], [A09], [E10]

<a id="chapter-5"></a>

# 5. Methods, Mathematical Models, and Design Choices
## 5.1 From Risk Prediction at Observation Time to Supervision over the Execution Interval

The initial problem in Workcell-R was to determine whether an observation acquired at capture time remained valid while an action began and continued. Transmission and computation delays change the state at action onset, and an obstacle entering during the task can consume the margin available at the start. Separating observation error, change before action onset, and change during execution is the common principle behind the initial risk prediction models and the later distinction among capture, arrival, and release clocks. [H06], [H07], [C01]

Let the latent safety margin be \(m(u)\), the capture time \(c\), the action start time \(s\), the holding duration \(h_{task}\), and the observation \(\widehat m(c)\). The minimum margin during the task can be decomposed by the following identity.

\[
\min_{u\in[s,s+h_{task}]}m(u)
=\widehat m(c)+e_c+\Delta_{c\to s}-D_{s,h_{task}},
\]

\[
e_c=m(c)-\widehat m(c),\qquad
\Delta_{c\to s}=m(s)-m(c),\qquad
D_{s,h_{task}}=m(s)-\min_{u\in[s,s+h_{task}]}m(u).
\]

The first term is the captured observation, the second corrects observation error, the third represents change before action onset, and the last represents the decline during the holding interval. Substituting the definitions cancels the intermediate terms, so the identity itself requires no probabilistic assumptions. It does not, however, imply that a learner that separately estimates and adds the conditional means of these terms is superior to direct risk classification. Means may inadequately represent tail events and dependencies among variables, and the individual estimation errors also combine. The initial comparisons included direct failure classification, direct regression of the minimum margin, composition of component means, and direct classification using the same auxiliary predictions as inputs. [H06], [H07]

A1T1 combines observation residual correction with motion features normalized by timestamp intervals. It used comparisons between feature groups and parent-level 3-fold cross-fitting, with histogram gradient boosting for the final prediction. Even when the raw inputs are identical, the auxiliary targets and number of heads can differ. The execution threshold \(\widehat p_{fail}\le0.05\) is an operating point derived from a failure loss of 20 and a deferral loss of 1, not a guarantee on the actual failure probability. [H06], [A01]

The subsequent model checks trajectories against all futures consistent with the actual observations and declared motion envelope. Predictions identify task opportunities, while movement authorization is determined by a separate state set and a check of the complete backup trajectory. Favorable productivity predictions do not justify making the physical error envelope or braking capability more favorable. [C01], [C02], [C03]

## 5.2 Motion Model and Completion Conditions

In the current synthetic workcell, the robot tool and obstacle are represented by 3D center trajectories. The main task consists of descending vertically from a protected home position to the work plane, performing the entire required dwell, and returning to rest at home. Clearance is the distance between the two centers minus the aggregate protective radius \(R\). The model does not directly compute full articulated links, collision meshes, contact, friction, elasticity, or torque limits. [C02], [A06]

Trajectories are stored with piecewise constant acceleration. If position, velocity, and acceleration at the start of an interval \(t_k\) are \(p_k,v_k,a_k\), respectively, then

\[
p(t_k+u)=p_k+v_ku+\tfrac12a_ku^2,\qquad
v(t_k+u)=v_k+a_ku
\]

holds. `PiecewiseTrajectory` checks increasing knots, array dimensions, finite values, and continuity of position and velocity at junctions. Acceleration may change at a junction, so jerk is not constrained. For travel through distance \(d\) from rest, acceleration magnitude \(a\) and speed limit \(v_{max}\) determine the peak speed as \(\min(v_{max},\sqrt{a\lvert d\rvert})\). Triangular velocity profiles without a constant-speed interval, or trapezoidal profiles with one, are connected without instantaneous velocity changes at departure or arrival. [C02]

The general `ControllerConfig` defaults use smaller obstacle motion bounds and a single actuator model. The default class configuration must therefore be distinguished from the registered global experiment. [E02], [C02], [A06]

Table 5.2-1. Motion model and completion conditions

| Item | Value in the global comparison | Meaning |
|---|---|---|
| Obstacle speed and acceleration \((V,A)\) | \((4\,\mathrm{m/s},16\,\mathrm{m/s^2})\) | Bounds on possible motion after observation |
| Height slab, protective radius, and additional margin | \(s_z=0.08\,\mathrm m, R=0.4\,\mathrm m, m_{req}=0.005\,\mathrm m\) | Obstacle center height and authorization criteria |
| Reserved computation time and inspection interval | \(B=0.02\,\mathrm s, I=0.1\,\mathrm s\) | Contract for the simulated control clock |
| Home position and task end time | \(z_H=0.9\,\mathrm m, T=5\,\mathrm s\) | Complete return and termination conditions |
| Delay and backup acceleration catalog | \((0.04,8),(0.10,8),(0.04,4),(0.10,4)\) | Four models in s and \(\mathrm{m/s^2}\), respectively |

The observation radius includes additional sensor support of \(\sqrt3(0.025+0.01)\,\mathrm m\). The backup trajectory preserves the existing trajectory during actuator delay and begins finite braking and return from the position and velocity at application time. If it overshoots home, it stops and then returns; authorization is rejected if the trajectory cannot fit within the horizon. The plan preserves the full dwell and deadline, while execution records and the verifier establish actual completion. [C02], [C03], [E03]

## 5.3 Causal Observations and Position–Velocity Support Sets

An observation \((c_i,a_i,y_i,\epsilon_i)\) consists of capture time, availability time, observed center, and position error radius. At decision time \(t\), only observations satisfying \(c_i\le a_i\le t\) are used. A packet that has not arrived is not a current input, even if capture has finished. A reinterpretation of the same capture is updated according to arrival time but does not reset its capture age. If the arrived status of the latest capture is invalid, an older valid observation is not used to revive the current state. [C01]

Assuming that the actual obstacle position lies within \(B(y_i,\epsilon_i)\) at capture time and that its speed does not exceed \(V\), its position at a future time \(u\ge t\) is contained in the following ball:

\[
\mathcal B_i(u)=B\bigl(y_i,\epsilon_i+V(u-c_i)\bigr)
\]

Adding the displacement bound expands the set associated with an old observation, while a new observation can reduce the set. The radius is declared bounded-error support, not the standard deviation of a probability distribution. An external condition is therefore required: the radius must actually contain the measured error. [C01]

Two observations separated by a sufficiently large time difference \(\Delta=c_n-c_o\) are used to construct a velocity ball.

\[
\widehat v=\frac{y_n-y_o}{\Delta},\qquad
\rho_v=\frac{\epsilon_{rel}}{\Delta}+\frac{A\Delta}{2}.
\]

The first term bounds error in the observation difference; the second bounds the difference between interval-average velocity and velocity at the latest capture time. The latter coefficient follows from integrating the acceleration bound over the interval. Very short differences greatly amplify position error into velocity error, so this implementation does not use observation pairs separated by less than 0.075 s in this path. For \(\tau=u-c_n\) after the latest capture, the additional position ball propagates as follows:

\[
\mathcal V_j(u)=B\bigl(y_n+\tau\widehat v_j,
\epsilon_n+\rho_{v,j}\tau+\tfrac12A\tau^2\bigr)
\]

Intersecting position balls from multiple observations, velocity-based balls, and the height slab gives the following set:

\[
\mathcal S(u)=\bigcap_i\mathcal B_i(u)\cap\bigcap_j\mathcal V_j(u)
\cap\{x:\lvert x_z\rvert\le s_z\}
\]

If each set contains the true state, their intersection also contains it. This representation is nevertheless a computationally tractable outer approximation, not an exact enumeration of all possible continuous position and velocity trajectories. It is not interpreted as a complete joint posterior or a Bayesian state estimator. [C01], [A06]

Checks on the minimum possible displacement between observations and contradictions among velocity balls are necessary consistency conditions. Passing them does not establish that the complete intersection exists or that the physical assumptions are true. If the error and motion assumptions hold, the actual state is a common witness, but `valid=True` alone does not establish those external assumptions. [C01]

## 5.4 Shared-Error Cancellation and Directional State Coupling

Always adding the errors of two position observations independently can produce an excessively wide velocity envelope. In the synthetic map model, the two observations share the effects of the same map-edge errors. With observation-specific influence coefficients \(h_{i,e}\), edge coordinate error bounds \(b_e\), and remaining independent radii \(r_i\), the relative position error is bounded as follows:

\[
\epsilon_{rel}=r_i+r_j+\sqrt3\sum_e\lvert h_{j,e}-h_{i,e}\rvert b_e
\]

Common error cancels in the difference, leaving only differences in influence. The factor \(\sqrt3\) converts bounds on three coordinates into a Euclidean radius. For external observations without this shared structure, the sum of the two full radii is used. This benefit is conditional on the linear influence relationship defined by the synthetic generator; the same cancellation is not automatically applied to general SLAM output. [C01]

The subsequent control path projects observations onto 16 horizontal directions to make greater use of the relationship between current position and velocity. Strips defined by past positions, a shared current velocity, and the acceleration bound are intersected with difference-based velocity intervals to obtain directional lower bounds on position and velocity. Let the velocity lower bound in direction \(d\) be \(v_d\), and let the propagation duration be \(\tau\). Displacement under maximum deceleration toward the opposite-direction speed cap is bounded as follows:

\[
\tau_a=\min\{\tau,\max(0,(v_d+V)/A)\},\qquad
\Delta x_{min}=v_d\tau_a-\tfrac12A\tau_a^2-V(\tau-\tau_a)
\]

The distance lower bound obtained from these directional separating planes and the slab is combined with the existing ball bound by taking their maximum. This uses the already declared position–velocity relationship in finitely many directions rather than adding a new probabilistic assumption that excludes possible true states. [C03], [A06]

Finite-direction projection is easy to connect to the existing interface but does not exploit all information between directions. Stronger joint support remains a possible research direction, while the current implementation already makes partial use of position–velocity relationships. [C01], [C03], [D12]

## 5.5 Strengthening a Distance Lower Bound over the Same Support Set

Authorization requires the minimum distance between the robot position and the set of possible obstacle positions. The distance to a single point inside that set is generally an upper bound on the minimum distance and cannot serve as a lower bound for safety authorization. Conversely, the distance to a larger set containing the true set is a lower bound. The basic computation uses the simple geometry of individual balls and the slab; optional tightening uses a dual certificate for the same intersection. [C01]

For ball center \(o_i\), radius \(r_i\), and robot position \(p\), the distance to one ball is \(\max(0,\|p-o_i\|-r_i)\). Combining its horizontal projection with the slab yields the following separate lower bound:

\[
\sqrt{\max(0,\|p_{xy}-o_{i,xy}\|-r_i)^2+
\max(0,\lvert p_z\rvert-s_z)^2}
\]

Because the true state satisfies every constraint, the maximum of valid lower bounds is also valid. This computation is fast but does not exploit the complete shape of the intersection. When several balls overlap in a narrow lens, a bound that considers each ball separately may be weak. [C01]

Optional tightening addresses the following squared-distance problem.

\[
\min_x\|x-p\|^2\quad\text{s.t.}\quad
\|x-o_i\|^2\le r_i^2,\quad x_z\le s_z,\quad -x_z\le s_z.
\]

Multiplying the constraints by nonnegative multipliers \(\lambda_i,\mu_+,\mu_-\), adding them to the objective, and expanding the Lagrangian gives the following quadratic coefficient and linear term in \(x\):

\[
q=1+\sum_i\lambda_i>0,\qquad
b=p+\sum_i\lambda_io_i-\tfrac12(\mu_+-\mu_-)e_z
\]

Here, \(e_z\) is the vertical unit vector. Completing the square over unconstrained \(x\) gives the minimum at \(x=b/q\), so the dual function is:

\[
g=\|p\|^2+\sum_i\lambda_i(\|o_i\|^2-r_i^2)
-s_z(\mu_++\mu_-)-\frac{\|b\|^2}{q}
\]

By weak duality, \(g\) is a lower bound on the original squared distance for every nonnegative choice of multipliers. Failure to find optimal multipliers does not reverse the bound. The iteration count can therefore be limited to trade computational budget against bound strength. This process does not narrow the physical support set itself. [C01], [A06]

The implementation selects queries whose basic bounds fall below the threshold in a stable order and tightens at most 32 points. It uses 4 coordinate sweeps by default and a multiplier cap of \(10^8\). The final value is recomputed by the original evaluator. If \(g_{safe}\) denotes the dual value after subtracting the numerical allowance, the maximum of the existing bound and \(\sqrt{\max(0,g_{safe})}\) is used. These limits reduce computation but can miss safe trajectories that further tightening might certify. An exact optimum or search completeness is not claimed. [C01], [C07]

Existence of the intersection is checked separately. A witness obtained by iterative projection is checked again against the strict interior conditions of every ball and the slab. Search failure is not proof of an empty set. If sufficient conditions, such as separation between a pair of balls or between a ball and the slab, establish emptiness, the query is rejected. If existence is unconfirmed, the existing bound is retained without additional dual tightening. This can forgo gains for thin intersections, but an empty set is not used as authorization evidence. [C01]

The final arithmetic uses `np.longdouble` and an allowance proportional to the magnitudes of its terms. Denoting the terms that form the dual by \(q_p,q_i,q_s,q_b\), the value is conservatively reduced as follows:

\[
g_{safe}=g-512\epsilon_{64}
\left(1+|q_p|+\sum_i|q_i|+|q_s|+|q_b|\right)
\]

Here, \(\epsilon_{64}\) is binary64 machine epsilon. This safeguard is not directed rounding or a formal proof of all floating-point operations. The actual precision of `longdouble` can also vary by platform. Weak duality in real arithmetic, implementation safeguards against roundoff, and errors observed in preserved tests are different levels of verification. [C01], [A06]

## 5.6 Continuous-Time Lower Bounds and Complete Backup Checks

Confirming that no collision occurs at finitely many times does not guarantee the intervals between them. Workcell-R subtracts the maximum relative displacement that can reduce separation within a cell from the distance lower bound at its midpoint. For a cell \([l,r]\), let \(t_{mid}=(l+r)/2\) and \(h_{cell}=(r-l)/2\). If every acceleration knot of the trajectory is included among the boundaries, robot velocity is affine within the interval, so the maximum of its norm can be bounded by its values at the two endpoints. Denote this bound by \(\overline V_r\). [C02]

The obstacle speed bound at the midpoint is the smaller of the global bound \(V\) and the bound propagated from observed velocity balls. Applying the midpoint value alone to the entire cell would omit the effect of acceleration, so it is expanded to the following bound:

\[
\overline V_{o,cell}=\min\{V,\overline V_o(t_{mid})+Ah_{cell}\}
\]

If \(d_{lb}(p,u)\) is the distance lower bound to the support set at time \(u\), then

\[
L_{cell}=d_{lb}(p_r(t_{mid}),t_{mid})
-(\overline V_r+\overline V_{o,cell})h_{cell}-R
\]

is a continuous clearance lower bound. The argument is that, when the actual obstacle position and motion satisfy the support, speed, and acceleration conditions used, the reduction in distance from the midpoint toward either endpoint cannot exceed the relative displacement above. [C02], [A06]

Starting from a coarse grid and the trajectory knots, only intervals with \(L_{cell}<m_{req}\) are bisected, for a limited number of rounds. Each child receives the maximum of its parent's previous bound and the newly computed bound. A valid bound on the parent interval remains valid on its children, so subdivision does not weaken the previous guarantee. The general settings use a coarse step of 0.025 s, a fine criterion of 0.005 s, and at most 3 refinement rounds. The fine criterion is neither a guarantee on total numerical error nor unlimited refinement. Adaptive subdivision of time cells is also distinct from changing the supervisor's inspection interval. [C02], [C03]

The guard checks more than a short nominal prefix. For every catalog model, it checks the complete backup trajectory, including the prefix through the latest command time at which the next inspection result can still be awaited, motion during actuator delay, finite braking and return, and rest at home. Authorization requires the specified margin in every cell for every model. Early rejection is allowed as soon as one model fails, but the margin recorded in that case belongs to the decisive model and may differ from the minimum over the complete catalog. [C02], [C03]

Checking the four catalog models does not automatically guarantee arbitrary delay–deceleration combinations between them. A continuous actuator region requires separate physical evidence and comparison conditions. [C05]

## 5.7 Planning for Opportunities and Replanning during Execution

The planner combines finite departure times, descent speeds, and return speeds, and ranks them using mean trajectories and predicted future supervisory margins. Phase-specific speeds separately control exposure at the work plane and rapid return, but enlarge the candidate space and computational cost. Movement authorization comes from the guard using actual observations. [C03]

A representative ranking cost, whose terms are activated according to the configuration, has the following form:

\[
J=4\max(0,0.05-\widehat m_{nom})
+4\max(0,0.005-\widehat m_{monitor})
+0.05(T_{finish}-t)
\]

The first two terms penalize insufficient predicted margin, and the last penalizes delayed completion. The coefficients are design settings, not constants derived from physical laws. Predicted margins are computed from mean trajectories and hypothetical future histories. Sharing units with the actual guard margin does not make them equivalent evidence. [C03]

The future supervisory utility examines the midpoint of descent, arrival at the work plane, and the midpoint and end of dwell. It retains the age, error, and velocity radius of current observations while moving only their centers according to a causal forecast, anticipating future observations of similar quality. It does not read actual future packets in advance. Candidates are sorted using a fixed tie-breaking order of cost, finish time, descent speed, and waiting time, then checked again against the support from observations that have actually arrived. A shortlist of 12 limits subsequent guard candidates; it does not mean that all forecast computation before shortlisting is limited to 12 evaluations. [C03], [A06]

Retaining departure plans and retrying from home stabilize the search for opportunities. A retry requires a new capture and an improvement in opportunity; even if a previous attempt stopped after part of the dwell, the next attempt must perform the entire dwell again. [C03], [H10], [H11]

The subsequent brake, hold, and resume controller preserves the already executed prefix through the new release time and connects the new trajectory from that position and velocity. Braking applies finite acceleration for \(|v_z|/a\), followed by a 0.36 s hold at rest and renewed movement toward the work plane. Connections are rejected if the stopping distance is insufficient or braking would cross the work plane. Once dwell has begun, continuous dwell and return are preserved. Candidates are ranked at 25 forecast times, but authorization must come from the supervisor using the complete catalog. This is a finite search using the first feasible brake-and-hold profile, not a solver for all optimal-control solutions. [C03], [E03]

Negative feasibility results also require distinct scopes. Blocking in the registered abstraction that projects horizontal gap and velocity, failure of a finite candidate search, and an admissible collision counterexample for a selected trajectory are different forms of evidence. They do not establish impossibility for every controller. Better current observations and faster computation are useful, but do not by themselves remove the problem of a selected trajectory that can actually collide within the same physical envelope. [E09], [E03]

## 5.8 Policy Selection, Cost Calibration, and Active Queries

Choosing which policy to execute is a statistical problem distinct from a physical distance lower bound. The preserved absolute-cost selector predicts each policy's cost and completion using HGB or GP. The GP uses standardized features and fixed Matérn and WhiteKernel settings, adding an uncertainty penalty to the mean cost. Its posterior standard deviation describes uncertainty in the regression surrogate, not obstacle position error or actuator braking support. It is therefore not substituted directly into a physical radius. [C04], [A06]

The paired selector learns differences between a baseline policy and a candidate on the same parent. Regression outputs for the four terminal states are clipped to \([0,1]\) and normalized to sum to 1. The resulting \(\widehat p\) is used to construct cost as follows:

\[
\widehat L=\widehat p^\top(0,1,1.1,20)
+0.005\widehat N_{obs}+0.001\widehat N_{guard}
\]

The order is completion, deferral, safe abort, and failure. Normalization makes the outcome predictions consistent with the cost accounting; it is not proof of probability calibration. A separate path directly predicts cost and completion differences relative to the baseline. When the two predictions are combined, the larger cost difference and smaller completion difference are used to constrain overrides conservatively. The learned override rule is separate from a test of actual completion noninferiority. [C04]

Selected-cost calibration first freezes the policy and threshold, then uses separate calibration parents. The paired path uses additive residuals of the selected cost; the GP path uses residuals divided by \(\max(\mathrm{sd},0.05)\). If the number of calibration samples for which the frozen policy selects a non-defer action is \(n\), the rank for target coverage \(1-\alpha\) is:

\[
k=\lceil(n+1)(1-\alpha)\rceil
\]

If the rank exceeds the sample size, the upper bound remains uninformative. Interpretation is conditional on exchangeability between calibration cases and future cases from the same selected population. The total number of calibration parents differs from the number of non-defer samples. Coverage is not extended to the group that actually starts moving, individual states, distribution shifts, or physical safety. [C04]

To ensure that the policy is not changed after calibration, `policy_fingerprint` checks the fitted prediction state and frozen settings. `_prediction_state` extracts information required for prediction, including HGB trees and bin mappers, and GP posteriors and kernels. Relevant scalers and selection settings are included in the digest. Serialization differences irrelevant to prediction, such as post-training RNG state or structure padding, are excluded, so the purpose differs from a byte hash of a pickle file. The fingerprint checks whether the policy is the same; it does not establish the representativeness of training data or the calibration assumptions themselves. [C04], [A06]

Active querying compares the benefit of new information with acquisition cost and opportunities lost while waiting for a response. Net benefit is expected loss under reuse minus expected loss after querying and acquisition cost. A query is not issued for a response arriving after the last departure time that permits completion of the full task, for identical content, or for content no newer than the passive stream. Expected loss must incorporate the effect of waiting. If no independent value model is available, the absence of evidence is recorded and the system returns to reuse. Query approval does not replace movement authorization. [C04], [H11]

Research acceptance combining risk, minimum completion, paired noninferiority, and bounded cost is also distinct from the supervisor's physical checks. These are statistical criteria conditional on independent parents, fixed policies and groups, a specified population, and an error budget. The existence of a design for a subsequent selector under the current global conditions must be distinguished from execution and certification of that selector. [C04], [D12], [E08]

## 5.9 Health Prediction, Physical Actuator Evidence, and Shape Support

Equipment state can improve predictions of delay and braking performance, but a predicted mean cannot serve as a physical lower bound. The implemented health features use past stopping measurements already completed and available within the same session, current load, temperature, speed, and usage, and values, EWMAs, and temporal slopes from up to the six most recent measurements. The delay target runs from command issuance to brake onset; the deceleration target is average deceleration over the stopping interval. An average does not guarantee the instantaneous minimum deceleration throughout the backup trajectory. [C05]

`HealthUtilitySurrogate` is an adapter that calls an external predictor. It does not reproduce the original PHT study's LSTM and RUL estimation in this workcell. The single-decision bridge applies health predictions only to a copied forecast configuration and passes the original physical catalog to the actual guard. Reduced health-prediction regression error, changes in candidate order, and expanded physical authorization are therefore different claims. [C05], [E10], [W09]

Changing the physical catalog requires an external `PhysicalActuatorAttestation` and `TrustRegistry`. The attestation binds the equipment, operating region, measured dataset digest, procedure, response law, and validity period, and must agree with evidence bound to the current command and session. Statistical estimates alone yield `STATISTICAL_ONLY`. Unapproved, expired, or out-of-scope evidence causes a return to the global catalog. No path issues a trust pin solely from training or successful parsing. [C05]

Let the maximum delay be \(\delta_{max}\) and the minimum braking deceleration be \(a_{b,min}\). Additional conditions apply when the continuous region \(0\le\delta\le\delta_{max}\), \(a_b\ge a_{b,min}\) is represented by the boundary \((\delta_{max},a_{b,min})\). The application window must lie within the horizon in an interval of constant, nonpositive vertical velocity. There must be no lateral motion, the starting height must not exceed home, and the speed must lie in the approved operating region. For command time \(t_{cmd}\), the boundary model's minimum height

\[
z_{min}=z(t_{cmd}+\delta_{max})
-\frac{v_z(t_{cmd}+\delta_{max})^2}{2a_{b,min}}
\]

must lie above the slab, and \((z_{min}+z_H)/2\) must exceed the protected height \(s_z+R+m_{req}\). Under these restrictions, trajectories with earlier application and stronger deceleration are compared with the boundary trajectory. External evidence must cover the complete fixed-parameter law for braking, ascent, and braking at home. The same check does not authorize arbitrary time-varying deceleration or multi-axis motion. [C05], [E10]

The shape path likewise separates statistical residuals from physical support. Calibration of 3D residuals uses a fixed nonsingular matrix \(L_{cal}\) to construct the joint score \(\|L_{cal}^{-1}(y_i-\widehat y_i)\|_2\). This does not multiply independent probabilities along three axes, but the resulting quantile still provides marginal coverage under exchangeability. It does not replace independent physical shape evidence. [C05]

`DirectionalOccupancy` is represented as the Minkowski sum of an oriented box, a residual ellipsoid, a depth segment, and an isotropic error ball. Excluding the center, its support in direction \(n\) is computed from box directions \(q_j\) and half-extents \(e_j\), depth direction \(d_{axis}\) and half-length \(d\), isotropic radius \(r_{iso}\), and residual shape \(L_{occ}\) supplied by external physical evidence as follows:

\[
h_{occ}(n,u)=\sum_j e_j|n^\top q_j|+\|L_{occ}^\top n\|_2
+d|n^\top d_{axis}|+\|n\|\{r_{iso}+V(u-c)\}
\]

The distance lower bound uses separating planes in the query direction and the six coordinate-axis directions; it is not an exact Euclidean distance solver for a box or ellipsoid. Task-frame transformation error is represented by an additional radius accounting for translation support and rotation support affecting the center and the entire extent. [C05]

The current general supervisor's `apply_geometry_support` returns the original radius on every path. Directional tightening is applied only in a separate single-decision bridge. It requires the obstacle-center role, zero extent, an external same-center binding matching the current base-state fingerprint, frame, map, and model identity, and a common interior witness. The maximum of lower bounds for the same center is then used. Physical integration of the original ABC detector and correction model, or radius reduction in the general guard, is not already active. [C05], [A06], [W10]

<a id="chapter-6"></a>

# 6. Overall Architecture, Interfaces, and Execution Flow
## 6.1 Separating Prediction from Authorization

The architecture separates observation interpretation, generation of candidates for productivity, and movement authorization. Changing a prediction model does not automatically change the physical contract, and better prediction alone does not restore completion when the guard rejects every candidate. [C01], [C02], [C03], [E03]

![System-wide information and authorization flow](assets/figure_01_architecture.png)

Figure 1. The architecture proceeds from observations through state bounds and performance planning to supervision, authorization, and execution. Connections from real imagery to objects and the physical task frame are shown as dashed lines because they have not yet been verified. Simulator truth is used only for post-hoc evaluation of execution outcomes. [C01], [C02], [C03], [C04], [C05], [C06]


Solid lines denote implemented synthetic execution or recording paths; dashed lines denote physical connections that are not yet complete. Synthetic truth does not enter execution decisions and is connected to post-hoc scoring. Training may use counterfactual outcomes or truth as targets, but execution inputs are restricted to observations that have currently arrived, past measurements already completed, and frozen predictors and settings. [C01], [C02], [C03], [C04], [C05], [C06], [A06]

## 6.2 Principal Contracts and the Scope of Evidence Binding

Table 6.2-1. Principal contracts and the scope of evidence binding

| Interface | Principal inputs and outputs | Scope of checks |
|---|---|---|
| Observation → state construction | Capture, arrival, center, radius, and validity → position and velocity support | Causal arrival, latest invalid status, and necessary consistency |
| Plan → supervisor | Candidate trajectory, current state, and physical configuration → rejection or lease | Catalog backup trajectories, clearance and horizon, timing and evidence contracts |
| Lease → release | Trajectory and envelope hashes, epoch, deadlines, and expiry | Current validity, identity, and consistency of physical evidence |
| Specialty → prediction and guard | Health hint or external support | Separation of performance prediction from physical authorization |
| Native → task frame | Pose, map, capture, and producer evidence | Separate qualification, anchor, and pose support required |

`EvidenceContext` conveys the state, map/frame/clock epochs, envelope, evidence expiry, and actuator-related context. `PermitLease` preserves the plan hash, physical envelope hash, epochs, release, next-inspection and fallback times, evidence expiry, number of models checked, actuator decision, and binding information. It does not, however, place a separate hash of every raw observation payload or input array in the lease itself. The lease is therefore not described as a “certificate bound to every input byte.” The base-state fingerprint in the specific shape bridge is a separate requirement of that external binding. [C02], [C05], [A06]

Hash, epoch, and validity checks are software conditions that prevent mixing trajectories, physical envelopes, coordinates, and clocks. Actual sensor error bounds and precise host invocation times are separate external contracts. [C02]

## 6.3 Authorization Timing and Revalidation Immediately before Release

Computation start \(t\), reserved computation time \(B\), and inspection interval \(I\) define distinct times. The current general guard accepts dispatch jitter of 0, and its contract follows this sequence. [C02]

Table 6.3-1. Authorization timing and revalidation immediately before release

| Event | Modeled time |
|---|---|
| Freeze current evidence and start computation | \(t\) |
| Release the result and authorize application of the new trajectory | \(t+B\) |
| Start the next inspection | \(t+B+I\) |
| Issue the fallback command if the next inspection fails | \(t+2B+I\) |
| Actuator applies the command | \(t+2B+I+\delta\) |

If the existing lease covered only the start of the next inspection, there would be an authorization gap while that inspection was being computed. The fallback command time therefore includes the next computation budget \(B\). The application delay \(\delta\) after the command and the finite backup maneuver are also checked. This is a contract for a specified fallback issue time, not a check of every backup trajectory at arbitrary issue times. [C02], [C03]

`evaluate_with_guard` checks the physical values in the configuration and envelope, state bounds, epochs and expiry, plan hash, and timing settings. `dispatch_jitter != 0`, or a mismatch in the monitor interval or compute budget, is rejected as `GUARD_TIMING_MISMATCH`. A general computation that conservatively absorbs positive jitter has not been implemented. This also does not mean that actual delivery delay has been measured as 0. [C02]

Immediately before release, observations that have arrived by the reserved release time are read again. `permit_is_current` checks state validity, the time window, epochs, trajectory and envelope, and the identity, expiry, and revocation of actuator evidence. This step does not resolve the complete geometry problem for every new observation within the same valid epoch. It also checks that the renewed lease's release time meets the previous lease's fallback time; if renewal fails, the previously verified fallback time is used. [C02], [C03]

The general `EvidenceContext` expiry check requires validity through the latest fallback application time by default; `evidence_required_until` can require a longer period. Actuator attestation separately requires validity through the configured horizon to cover the entire possible backup trajectory. These checks do not have identical scopes. The supervisor also does not independently determine whether the actual full task dwell and completion have occurred. That responsibility is distributed among plan generation, execution state, and the final verifier. [C02], [C05], [E03]

## 6.4 Execution State Transitions and Post-Hoc Evaluation

Execution proceeds through waiting in a protected state, an authorized prefix, and connection of a new suffix or use of the existing backup trajectory. Replanning preserves position and velocity through release time. This differs from hindsight that selects a retrospectively safe trajectory and changes past execution. [C03]

In the brake, hold, and resume path, `committed=True` includes both task authorization and brake-and-hold authorization. The wrapper's `full_dwell` is the dwell length in the last nominal plan, and `terminal_home` is that plan's position at \(t=5\). If a safe abort occurs, part of the plan's future segment is not executed. These fields are therefore not used as proxies for actual arrival at the work plane or task completion. Their definitions are also distinguished from the earlier study's aggregate field `task_commits`. [C03], [E03], [A06]

Completion additionally requires absence of fallback, a finish within the deadline, the required continuous dwell, and rest at home. The independent verifier also reads the stored trajectories and executed prefixes, lease continuity, and check records for the four models. Limited semantics of individual output fields do not by themselves imply an incorrect final outcome. The strength of the completion judgment depends on what the separate checks establish. [E03]

Post-hoc truth scoring uses the relative position of two piecewise quadratic trajectories. Its squared norm is a polynomial of degree 4, so the real roots of its derivative and the interval boundaries are evaluated as candidates for the continuous minimum distance. The first strict intrusion is computed by interval root finding; boundary contact alone is not labeled a failure. The guard lower bound, forecast margin, and post-hoc actual synthetic clearance have different roles. Some evaluation paths extend the backup trajectory beyond the horizon, but this is scoring intended to avoid overlooking a failure, not an extension of the task deadline or authorization conditions. [C02], [C03], [A06]

## 6.5 The Boundary between Native Pose and Task Observations

The real RGB-D path uses upstream ORB-SLAM3. Workcell-R adds file association and arrival clocks, decoding and tracking queues, policies and instrumentation, immutable publication, auditing, and task-frame contracts. It is not described as a system that newly implements the entire tracker optimizer. The queue does not select decoded frames that have not yet arrived. It provides FIFO, latest, and freshness policies with capture-gap tradeoffs. When freshness and a small gap cannot both be satisfied, it chooses freshness and records the unavoidable gap. [C06], [E04], [W01]

The publication modification copies pose and map metadata together under Tracking's existing source Map lock. It preserves input capture identity before frame replacement and uses a lazy accessor to avoid reading uninitialized identity from the replacement frame. Replacement, identity mismatch, or source-map mismatch is published as an invalid pose. Passing this specific fix and its regression checks does not establish concurrency correctness for every reset, merge, and map-writer path. Exact binary and patch identity, a writer-lock audit, and concurrent reset stress are separate producer qualification requirements. [C06], [E04], [A07]

`TaskFrameGate` does not restore the task frame merely because a fresh OK pose is available. A map identity or revision change, stale or invalid tracking, missing atomicity evidence, or binding expiry revokes the connection and requires a new independent physical anchor consistent with the current epoch. Ground-truth alignment used to evaluate accuracy cannot be an input to online binding. [C06]

External anchor registration uses a metric SE(3) Kabsch fit without scale fitting. It selects a limited set of triple hypotheses from at most 64 fitting anchors, ranks them by inliers and residuals, and refits with the selected inliers. Separate validation is not used to refit the transform. Residuals diagnose fit quality; physical translation and rotation bounds are supplied as external support. [C06], [A06]

Attaching registration support to the output does not establish the total error of the SLAM pose itself. The implementation retains `total_task_pose_error_bound_m=None` and `physical_control_support_complete=False`. Result freshness, within-map accuracy, producer qualification, an independent task frame, object-center and shape support, and final control authorization are distinct stages. An improvement in native replay does not establish physical closed-loop readiness. [C06], [E04]

<a id="chapter-7"></a>

# 7. Implementation, Execution Environments, and Technical Choices
## 7.1 Boundaries between Project and External Implementations

Python code handles the synthetic generator, state outer approximations, geometric lower bounds, planning, supervision and policy selection, result aggregation, and verification. Piecewise motion and complete backup trajectories, cell refinement, lease contracts, causal information access, paired selection, and evidence binding are implemented directly in the repository. NumPy and SciPy provide arrays, linear algebra, optimization, polynomial roots, and statistical functions; scikit-learn provides HGB, GP, scaling, and isotonic regression. The internal algorithms of these learners are not claimed as new implementations. [C01], [C02], [C03], [C04], [C05], [A06]

Table 7.1-1. Boundaries between project and external implementations

| Component | Directly implemented elements | External implementation or input |
|---|---|---|
| State and geometry | Causal contracts, shared error, dual evaluation, witnesses, and allowances | NumPy numerical operations |
| Control and verification | Candidates, complete backup trajectories, leases, and continuous clearance scoring | SciPy and NumPy numerical functions |
| Statistical selection | Connections among targets, losses, splits, overrides, fingerprints, and calibration | scikit-learn and SciPy |
| Arithmetic acceleration | Separation of safety and utility kernels, and output-equivalence comparisons | Numba and llvmlite |
| Real imagery | Queues, clocks, publication changes, audits, and frame contracts | ORB-SLAM3 and upstream dependencies |
| Health and shape integration | Causal features, adapters, physical evidence, and separation of roles | External models and measured support required |

Weak duality, displacement-based lower bounds, order-statistic calibration, and binomial tests are established mathematical foundations. The repository's implementation contribution is to combine them into contracts for observations, timing, and complete backup trajectories, and to evaluate failure, replanning, and delay. Claims of priority or general superiority over prior work require separate comparisons. [C01], [C02], [C03], [C04], [C07]

## 7.2 State Preparation and Cache Scope

Reconstructing the same observation arrays and velocity balls for every candidate and time accumulates Python object-access costs and repeated arithmetic. `Prepared` converts a single arrived snapshot into contiguous arrays and retains up to 32 entries each for support-set queries over time and distance queries. Arrays are read-only, and caches do not carry over beyond the snapshot. This is not a cache that unconditionally reuses old authorization after inputs change. [C07]

The earlier `StateBuilder` cache reuses immutable packets and observation-pair computations within a rollout. It rechecks the latest invalid status and distinguishes revisions by packet object identity. The lifetimes and keys differ between the two layers, so it is not accurate to say that “all caches are limited to 32 entries.” Reuse of arithmetic for equivalent prefixes already rejected is also evaluated separately. [C01], [C07], [E06]

An entry limit is not a byte limit, and reductions in actual RSS, peak memory, or energy have not been compared. Cache benefits depend on the structure of repeated queries, and earlier comparisons did not show consistent acceleration. Separate preparation and reuse experiments are not linked into a cumulative improvement rate. [H10], [E06]

## 7.3 Serial Arithmetic Kernels and Result Preservation

The optional Numba path compiles the dual coordinate update and forecast-utility arithmetic for serial execution. It changes repeated arithmetic while preserving candidate generation, tie ordering, and shortlist, hysteresis, and guard rules. It uses `fastmath=False`, `cache=False`, and `nogil=True`, without the parallel option. GPU acceleration and throughput comparisons using multiple kernel threads are outside this experiment's scope. [C07], [E05]

Authorization computations preserve the original certificate evaluator. Even if the compiled path obtains the dual multipliers, the original `_dual_squared` recomputes the final value, retaining witness checks, empty-set checks, and numerical allowances. This separates fast arithmetic from authorization evidence so that optimization does not weaken the physical envelope or margin requirement. Forecast utility has no authorization authority but can change candidate order, so that path is also subject to paired output comparisons. [C01], [C07]

A functional fallback returns to the Python reference when Numba is unavailable. Successful package import therefore does not establish that the compiled path was used. Performance and restoration validation warm up both kernels with a small fixed fixture and check actual nopython signatures. Compilation cost is recorded separately from ordinary repeated calls. A distribution excluding cold startup is not directly interpreted as the response time of a newly started process. [C07], [E05], [E07]

The final held-out timing comparison ran the same parents and decisions through two source-locked paths and compared decisions, trajectories, fallback, catalog, and margins. The 311 decisions are repeated calls within multiple parents, not 311 independent environments. Agreement in the sample is not proof of global equivalence for all inputs. The timing reference path is also different from a measurement of the entire brake, hold, and resume controller. Its acceleration result is not relabeled as the latest controller's end-to-end runtime. [E05], [C07]

## 7.4 Four Timing Measurement Scopes

Actions on a simulated clock, actual CPU completion, software dispatch, and physical actuation have different measurement boundaries. The implementation contains the following four paths. [C02], [C07], [E05]

Table 7.4-1. Four timing measurement scopes

| Scope | What is observed or executed | What cannot be inferred directly |
|---|---|---|
| Reserved control clock | Records computation time but schedules actions using fixed \(B\) | Actual CPU completion within \(B\) |
| Simulated watchdog using elapsed time | Discards late results and applies simulated fallback | Actual OS dispatch at the deadline |
| Independent software watchdog | A separate process monitors the deadline and records a message | Physical bounds on actuator receipt, application, or braking |
| External physical timing intake | Checks supplied timestamps, identity, and raw hashes | Measurement authenticity, deterministic bounds, or physical authorization |

The reserved-clock and elapsed-time modes distinguish `released_at=t+B` from `result_available_at=t+elapsed`. The elapsed-time mode can place simulated fallback at \(B\) after synchronous computation has returned, so it is not equivalent to an independent interrupt at the actual deadline. Clock replay that reuses an already measured elapsed-time array checks whether trajectories and outcomes are reproduced under the same clock inputs. It is not a new CPU latency measurement or physical delivery test. [C02], [C07]

The independent watchdog uses a process created with spawn, a Pipe, and an absolute deadline based on `perf_counter_ns`. It is canceled if the computation-complete signal arrives before the deadline; otherwise, it records the fallback message time. Successfully producing a message after the deadline is distinguished from producing it on time. Positive lateness is not described as an on-time trigger, and the fallback message is distinct from an actual brake command issued by a robot driver. [C07], [E05]

Physical intake separates planning start, deadline, command issue, controller receipt, and brake onset, checking chronology on a common clock and raw-data hashes. For example, issue≤receipt≤brake must hold. The parser does not independently measure clock calibration or the authenticity of sensor provenance. With no input, it retains 0 measurements and null statistics; even when an input passes structural checks, `physical_authorizations=0`. Observing small delays in a finite sample is different from establishing a deterministic bound over the entire operating region. [C05], [C07], [E05]

## 7.5 Execution Environments, Source Locking, and Portability

Research execution environments are distinguished from maintenance-release environments. Earlier studies have not been retrained in the latest environment, and dependency pins alone do not guarantee identical numerical or timing properties on every OS and CPU. [H06], [E05], [E07]

Table 7.5-1. Execution environments, source locking, and portability

| Execution family | Confirmed environment and settings | Interpretation limits |
|---|---|---|
| Initial prediction studies | Python 3.12.14, NumPy 2.3.5, SciPy 1.17.0, scikit-learn 1.8.0, pandas 2.2.3 | No fixed CPU, power, and load records for every initial run |
| Latest Python timing and release | Python 3.13.14, NumPy 2.3.5, Numba 0.63.1, llvmlite 0.46.0 | Timing host: Windows 11 build 26300; the receipt has no CPU model |
| Native RGB-D build | Ubuntu 22.04, glibc 2.35, GNU 11.4.0, CMake 4.5.1, OpenCV 4.13.0, Eigen 3.4.0, Pangolin 0.9.6 | Other compiler versions in the installed inventory are distinguished from the compiler actually used |

Python and optional kernel dependencies are pinned in requirements and lock records. Native identifiers separately include the upstream commit, applied patch, wrapper, binary, and library hashes. ORB-SLAM3 and some subsidiary builds include `-march=native`, so rebuilding may be necessary on another CPU. The portable package preserves dependencies, source, and data, but does not guarantee a complete OS image or compatibility with every instruction set. [A06], [E04], [E07]

The source lock checks hashes of files within the registered scope. Older commands may correctly be rejected on an integrated HEAD that includes subsequent audit code, so the corresponding registered source and a new output location are used. Original sealed protocols and results are not overwritten; release, registration, post-hoc verifier, and local export identities are distinguished. [E03], [E05], [E07]

Restoration creates a new environment from the bundled runtime and pinned wheelhouse rather than copying the original `.venv`. Python and Git within the Windows workspace reduce dependence on the transfer disk. Installation and loader checks at another path on the original host do not establish full reproduction on another computer. The source wheel does not contain all raw imagery, research Git objects, and native environments. [E07]

## 7.6 Strength of Verification and Remaining Technical Limits

Analytic lens cases and independent numerical comparisons check the direction and error of geometric lower bounds. Empty and thin support cases, and future and invalid observation tests, check handling of contradictory evidence. Complete catalogs, executed prefixes, deadlines, dwell, and return checks examine task definitions and lease continuity, while kernel parity checks output agreement for the same input. [C01], [C02], [C07], [A06]

The preserved release CI passed 230 tests and 9 subtests, plus 36 portability tests, on each of Windows and Ubuntu. The JUnit total of 239 is 230+9, not a count of separate research experiments. Baseline and preflight checks likewise examine frozen results and environments; they do not establish the suitability of external sensors, communication, or actuators. This text was prepared from existing receipts and source without new execution. [E07]

Remaining causes of blockage include information loss in state outer approximations, finite search and refinement, actual admissible collisions, computational delay, epoch mismatches, and missing physical support or measurements. Faster computation or a stronger bound alone does not resolve every cause. [C01], [C02], [E03], [E05]

The distinction among implemented contracts, experiments performed, conditional mathematical arguments, and external measurements not yet available determines the scope of reuse. Productivity on known-condition cases under the current full conditions, actual 20ms timeliness, and a physical closed loop connecting objects, the task frame, and actuators require further evidence. [E02], [E03], [E04], [E05], [E07]

<a id="chapter-8"></a>

# 8. Experimental Design, Evaluation Metrics, and Statistical Validity
## 8.1 Research Questions and Units of Comparison

The experiments address four kinds of question. First, do observation correction, temporal features, and probability calibration improve prediction of risk over an action's holding interval? Second, can controllers that select observations, waiting, paths, and retries complete more tasks or reduce proxy cost on the same parents? Third, can the complete task and retreat be authorized together under stronger motion, actuator, and sensor conditions? Fourth, when authorization is blocked, does the bottleneck lie in state information, conservative approximations, physical capability, or execution timing? Each question requires different controls and gives its diagnostics a different evidential scope. [H06], [H07], [H08], [H09], [H10], [H11], [E02], [E03]

The early same-auxiliary-information control separates the effect of auxiliary targets from that of the mean-composition architecture. Delay-matched controls in the observation studies separate the effect of new information from that of waiting. Fixed versus adaptive temporal-cell subdivision changes the approximation of continuous lower bounds while keeping the inspection interval unchanged. Later integrated planning changes plan retention, speed, waiting, and reapproach together, so its completion gain is not attributed to the independent main effect of any one component. Pairing policies on the same parents reduces environmental differences but does not automatically decompose the contributions of multiple changes. [H06], [H10], [H11], [A03]

Development experiments that alter evaluation conditions are distinguished from improvements under the current full conditions. Lowering motion bounds, retaining only a fast actuator, reducing observation error, or shortening the reserved computation time may create more opportunities for authorization. Such results measure sensitivity to those physical and timing conditions. They are not gains obtained solely by changing online control while preserving the original conditions. Hindsight search also tests for the existence of an opportunity, whereas counterexample search tests for the existence of a future that defeats universal authorization of a particular plan. Neither is placed in the same category as policy completion rate. [E02], [E03], [E09]

## 8.2 Metric Definitions and Denominators

In the early risk-learning studies, the Brier score is the mean squared difference between the failure label y and predicted probability p. Lower values indicate better overall probability prediction but do not directly bound risk in the executed population or failure in a particular situation. The early studies define success over the action interval as satisfaction of the selected action's start and holding conditions. Completion in the later control studies means finishing the full dwell at the work plane and returning to a stopped state at home before the deadline. These definitions are not merged under a single “success rate.” [H06], [H07], [C02]

Table 8.2-1. Metric Definitions and Denominators

| Metric | Definition and unit | Interpretation limits |
|---|---|---|
| Completion rate | Completed parents / parents in the evaluation population | Safe aborts and partial dwell are not added to completions |
| Overall failure rate | Parents with a separation violation / all parents | The denominator includes parents that did not start |
| Failure rate conditional on starting | Parents with a violation / parents that started | Policies select different populations. Undefined with 0 starts |
| Safe-abort rate | Parents that aborted and returned without a violation / all parents | A separate outcome from task completion |
| Minimum realized margin | Minimum distance between the two centers during continuous execution−0.4 m | Distinguishes the authorization lower bound, forecast margin, and realized-trajectory evaluation |
| Prediction-interval coverage | Samples whose target is contained / samples in the evaluation population | The aggregation level, such as source, selection, or session, is also reported |
| Proxy cost | Sum of terminal loss and observation, inspection, and query terms | A dimensionless research objective, not measured time, energy, or monetary cost |

A separation violation in the later control studies is the event minₜ‖pᵣ(t)−pₒ(t)‖−0.4<0 on the realized synthetic trajectories. The additional authorization margin of 0.005 m is a separate criterion. A realized margin of 0.003 m satisfies the 0.4 m separation distance but may fall short of the required 5 mm authorization margin. A negative counterexample margin is a stronger violation than merely lacking the additional margin. The stored collision label denotes a distance violation in this point model; it is not a measurement of contact between actual bodies. [C02], [E03]

The v0.9~v0.11 proxy cost is terminal loss+0.005×observation references used+0.001×guard checks. Terminal loss is 0 for completion, 1 for deferral, 1.1 for safe abort, and 20 for failure. v0.8 and separate observation diagnostics add query costs. The cost of an observation already acquired does not disappear if the policy later defers. A lower-cost policy may be better at deferring, while a policy with more completions may use more waiting, observations, and inspections. Reporting both completion and cost makes these tradeoffs visible. [H08], [H09], [H10], [H11], [A02], [A03], [A04]

Intermediate fields in the current continuation-control data were read separately from final outcomes. The full dwell duration of the plan and its planned position at 5 seconds are stored, but that suffix is not executed if a retreat intervenes. An indicator that a plan was authorized covers brake-and-hold paths as well as task paths. Realized completion verification checks the executed prefix, work-plane dwell, home return, and whether a retreat occurred. A positive planned dwell, a plan ending at home, or the existence of a hold permit therefore does not by itself establish actual task completion. [E03], [A11]

## 8.3 Separation of Training, Selection, Calibration, Certification, and Test

Separate data are used to train policies, select candidates or weights, calibrate errors for fixed predictions and policies, test research acceptance conditions, and report final performance. Post-selection cost calibration targets an already fixed non-defer selection population and does not change the policy itself. A policy fingerprint incorporating the fitted prediction state and fixed settings checks whether the policy remains the same before and after calibration. A file hash checks file identity, whereas this fingerprint checks prediction-state identity. These forms of evidence serve different purposes. [C04], [A02], [A03]

Calibration coverage applies only to the population for which that calibration is defined. Calibrating the non-defer population selected by a fixed policy does not establish the same coverage for the population that actually starts, individual inputs, arbitrary distribution shifts, or repeated execution. Early source-balanced calibration also uses stratified data with a fixed count from each source. Good coverage over the full mixture can coexist with shortfalls within individual sources, and the use of labels from known shifts is part of the result's scope. [H07], [H10], [H11]

The final test is read after freezing the policy selected during development. In contrast, post-hoc condition-specific analyses, path counterexamples, and causal diagnostics that reuse previously executed parents are identified as such. The pilot under the current full conditions did not meet the known-condition completion criterion, so the reserved formal evaluation was not executed. An unexecuted evaluation is not recorded as having 0 failures, and a single out-of-bounds success is not added to the known results to claim that the advancement criterion passed. [E03], [A05]

## 8.4 Research Acceptance Criteria

Acceptance in v0.8 addressed risk only. Within each training run, an error budget of 0.01 was divided across 120 comparisons comprising 8 fixed candidates and 15 groups; the union bound over five runs was 0.05. The exact one-sided Clopper-Pearson upper bound on failure risk, using started parents as the denominator in each group, had to be no greater than 0.05. The error probability per comparison was approximately 0.0000833333. The stated minimum of 30 starts was not sufficient to pass: even with 0 failures, 184 starts were needed to meet the 5% risk upper bound at this level. Across the five certification records, the two closed-loop policies that always reinterpreted or always acquired a fresh capture were the policies that passed. [H08], [A04]

From v0.9 onward, risk, service, and cost were required jointly. All required null hypotheses for a policy had to be rejected, forming an intersection-union test; the policy's joint p-value was the maximum of the component p-values. Bonferroni allocation was retained across candidate policies and training runs. Independence between groups is not required, but this result does not provide simultaneous confidence coverage for every displayed individual upper bound. The controlled event is erroneous policy acceptance. [H09], [C04]

Table 8.4-1. Research Acceptance Criteria

| Version | Candidate count×training runs | Test level per policy | Starts per group required to meet the 5% risk upper bound with 0 failures |
|---|---:|---:|---:|
| v0.9 | 4×3 | 0.05/12 | 107 |
| v0.10 | 5×3 | 0.05/15 | 112 |
| v0.11 | 8×3 | 0.05/24 | 121 |

The v0.9 completion-superiority test compares parents completed only by the candidate with those completed only by the reference. An exact binomial test evaluates the null hypothesis that, among parents with discordant outcomes, the candidate's win probability is no greater than 1/2. v0.10·v0.11 use a service floor requiring the one-sided completion-rate lower bound to exceed 0.05, together with paired noninferiority requiring the completion deficit relative to the reference to be less than 0.01. For noninferiority, the lower bound on gain probability is subtracted from the upper bound on loss probability, allocating half of the error budget to each internal bound. [C04], [A03]

The cost criteria jointly require an upper bound on mean loss<1 and an upper bound on the mean loss difference from the reference<0. The predeclared loss range is [0,21], and the range of paired differences is [−21,21]. A narrower range observed in the sample is not substituted after the fact. Let x̄ be the sample mean, s² the unbiased sample variance, n the sample size, [a,b] the declared range, and \(\delta_{\mathrm{stat}}\) the statistical test's error probability. For n≥2, the empirical Bernstein upper bound used is given below. This statistical error budget is distinguished from the symbol for actuator delay. [C04], [A03]

\[
U=\min\!\left(b,\ \bar x+\sqrt{\frac{2s^2\log(2/\delta_{\mathrm{stat}})}{n}}+\frac{7(b-a)\log(2/\delta_{\mathrm{stat}})}{3(n-1)}\right).
\]

Under these criteria, a high test completion rate or 0 observed failures alone does not authorize a policy. The v0.11 integrated planner passed risk, completion floor, and noninferiority in all three training runs, but did not pass the two cost components. Joint acceptance across the full set of candidates and runs was 0/24. v0.9·v0.10 also did not obtain a policy satisfying all requirements simultaneously. Positive performance comparisons and failure of acceptance are not contradictory; they answer different questions. The 5% risk criterion here is a research design value, not an acceptable-risk level for industrial equipment or a regulatory certification criterion. [H09], [H10], [H11], [A03]

The productivity advancement criteria for the current full conditions are different. The formal benchmark study required at least 20 completions among 400 known-condition parents and at least 30 among all 600 parents. The latest continuation-control pilot first required at least one completion under known conditions. These are observed productivity criteria for advancing to another experiment, not probabilistic risk bounds or physical safety certification. Criteria from different periods are not substituted retroactively. [E02], [E03]

## 8.5 Paired Differences and Confidence Intervals

Completion differences report both the count g completed only by the candidate and the count l completed only by the reference. The net difference over n parents is (g−l)/n. Reporting only the net gain can hide newly lost completions. Cost comparisons likewise subtract the reference loss from the candidate loss for the same parent. Absolute differences in rates are reported in percentage points (pp), while relative changes from the reference value are reported in %. For example, an increase from 7.25% to 11.6667% is approximately 4.4167 pp and a relative increase of approximately 60.92%. [A02], [A03]

The stored 95% intervals in the early learning studies use 2,000 hierarchical bootstrap replicates, resampling training runs and then paired parents within each run. The v0.7 spatial study resamples runs, map-noise worlds, and parents in that order to preserve dependence from shared map error. The early idealized observation-selection experiment, which involved no learning, used 4,000 paired bootstrap replicates stratified by simulation seed. These are exploratory intervals without multiple-comparison adjustment; five training runs do not substitute for variability across diverse real scenes and devices. [H06], [H07]

The completion and cost comparison intervals cited here for v0.10·v0.11 are stored results from the original analyses. Each study keeps its three fitted training results fixed, preserves the test count within each run×domain stratum, and jointly resamples policy outcomes from the same parent. It uses the 2.5·97.5 percentiles of 2,000 bootstrap replicates. The runs themselves are not resampled and the models are not retrained. The intervals therefore do not cover all variability from new training, candidate selection throughout development, or multiple comparisons. The raw-data recount checked the stored intervals and arithmetic without rerunning this bootstrap. [H10], [H11], [A03]

With 0 observed failures, a bootstrap failure-rate interval may degenerate to 0. This is not evidence of 0 population risk. Among the latest 16 known-condition parents, neither the reference nor the candidate completed a task, so all paired completion outcomes are ties. Using hundreds of hold permits or 1,412 retreat checks as the denominator for estimating a small failure probability would ignore dependence within parents. Intervals for independent Bernoulli samples are also not attached to the deliberately selected 48 plans and their four actuator paths. [E03], [A05]

## 8.6 Registration, Invalidation, and Limits to Validity

Experiment records freeze the source, configuration, parent roster, runner, aggregator, and verifier wherever available, and check consistency before and after execution. When later maintenance changes the runner, the registered source used by the original study is distinguished from the current distribution source. Matching source hashes makes the computation traceable, but does not guarantee external generalization or independent reproduction. Records and restoration checks on the original host, and reruns by external researchers, are separate forms of evidence. [A02], [E03], [E08]

An early attempt at the full-episode actuator study was excluded from performance evidence because its runner changed during execution. Another attempt omitted runner, analyzer, and verifier pins and had an empty verification log, so it cannot be used as a registered acceptance evaluation. Both records were retained as failure and debugging evidence rather than deleted. A subsequent study bound the necessary source and rosters and evaluated the full episode. This invalidation is limited to the eligibility of those attempts; it does not invalidate all historical control studies whose raw records agree. [E10], [E12]

Some early observation-query diagnostics also omitted a runner source pin. Subsequent trajectory comparisons and reproduction strengthen confidence in the computation, but do not retroactively turn the original experiment into a fully preregistered trial. Early viability outputs are likewise separated from the frozen study conducted after the verifier correction. The reported numbers were assessed at distinct levels: recountability, registration eligibility, independent verification, and external applicability. [A03], [E09], [E12]

The main external limitations are synthetic motion and observation models, limited numbers of independent maps and devices, fixed timing schedules, and the absence of measurements for real actuators and physical task frames. Selection bias from repeatedly comparing candidates during development also remains. Case analysis narrows possible causes, but is not equivalent to an experiment independently intervening on the proposed cause. Within this scope, positive findings in the next chapter are interpreted as comparisons under the same conditions, and negative findings as results for the tested policies, abstractions, and plan sets. [A05], [E08]

<a id="chapter-9"></a>

# 9. Results and Analysis
## 9.1 Early Risk Prediction, Calibration, and Observation Selection

### 9.1.1 Gains from Observation and Temporal Features, and Limits of Mean Composition

For the 20,000 v0.6 parents with simultaneous shifts in observation and motion conditions, the predictor combining observation-correction and temporal features achieved lower Brier scores and proxy loss than direct risk classification. Brier decreased from 0.1191536 to 0.1050035, approximately 11.88%, and mean loss decreased from 0.93460 to 0.84365, approximately 9.73%. The original paired 95% intervals were [−0.020615, −0.009041] for the Brier difference and [−0.15936, −0.03230] for the loss difference. The computational distinction is retained: Brier point estimates use the original scorecard's clipping definition, while the intervals bootstrap raw probabilities. This small difference in numerical definition does not change the direction of the results. These findings correspond to Q01·Q02 in the quantitative ledger. [H06], [A01]

In the same comparison, successes over the action interval increased from 7,483 to 8,029 and failures decreased from 325 to 258. The difference in success rate over the action interval across all 20,000 parents was +2.730 pp. Actual execution counts were 7,808 and 8,287, respectively, so the overall failure rate and the failure rate conditional on execution have different values. Under this condition, observation-correction and temporal features allowed more actions while reducing failures. However, success rate in the nominal distribution decreased by 0.84 pp, so the results do not support increased productivity under every condition. The comparison also includes differences in auxiliary supervision and training heads; it cannot be restricted to the causal effect of model architecture alone. [H06], [A01]

The conclusion changes when comparing a direct classifier receiving the same auxiliary information with a predictor that composes component means. Under the same simultaneous observation and motion shift, mean loss was 0.86350 for the direct classifier and 0.95095 for mean composition. The original interval for the composed model's loss increase of 0.08745 was [+0.05180, +0.12220]. Decomposing observation error, change before action start, and deterioration during the action is a valid problem representation, but combining only the component means may fail to preserve enough tail and correlation information. This result does not support superiority of the mean-composition architecture studied. It does not prove that every probabilistic decomposition or joint trajectory model is inferior. Q04 concerns this simultaneous-shift condition, not all four test conditions combined. [H06], [A01]

With the new v0.7 test and source calibration, several intervals for loss differences between model architectures included 0. The loss difference of mean composition relative to the same-auxiliary-information direct model was −0.0096, with an interval of [−0.046102, +0.029005]. The earlier disadvantage did not recur in every reevaluation, but no new winner was established either. The observation is that features, objectives, calibration sources, and test data jointly affect the outcome. [H07]

### 9.1.2 Source Calibration with the Same Label Budget

v0.7 fixed the predictor and compared only the sources of calibration data. Among 10,000 parents with simultaneous observation and motion shifts, mean loss decreased from 1.0317 with training-distribution-only calibration to 0.8190 with balanced calibration across known sources. The relative decrease was approximately 20.62%, and the original 95% interval for the difference was [−0.300202, −0.128595]. Brier also decreased from 0.1085694 to 0.0998108, approximately 8.07%. Both methods use the same predictor and the same number of calibration labels, so the comparison changes the composition of calibration data rather than the total label budget. [H07], [A01]

This cost reduction was accompanied by more conservative execution. Successes over the action interval decreased from 4,300 to 3,539, and failures decreased from 243 to 91. Under an objective assigning loss 20 to failure and 1 to deferral, reducing failures has a larger effect than losing successes. Q05·Q06 therefore describe improvements in probability prediction and proxy cost, not in maximizing completion. Because labels from shifted sources were used, the findings are also not interpreted as a risk guarantee for unseen distributions. [H07], [A01]

Even after calibration, overall averages differed from risk in the selected population. In the simultaneous-shift diagnostic for the model using the same auxiliary information, the predicted-probability group 1~5% contained 79 failures among 1,434 parents, an observed failure rate of 5.509%, while its mean prediction was 2.492%. In the 5~10% group, the prediction of 6.661% was also below the observed 11.466%. An overall selected-population failure rate below the operating threshold does not establish good calibration in every risk band. The records do not indicate that the threshold was reselected after inspecting this post-hoc table. [H07], [A01]

Interval prediction showed the same issue. The source-balanced 95% one-sided lower bound achieved coverage of 95.2775% in the balanced mixture but 92.01% under simultaneous shift. The 90% two-sided interval likewise differed between mixture coverage of 89.9600% and simultaneous-shift coverage of 85.50%. Meeting an average mixture target does not substitute for guarantees within individual sources, selected populations, or repeated actions. Using the one-sided lower bound as an execution rule also reduced success rate along with loss. The key distinction is that an interval's nominal coverage is not an upper bound on the failure rate of executed actions. [H07], [A01]

### 9.1.3 Cost Benefits of Observation Selection and Remaining Failures

In the spatial observation study, adaptive selection had lower proxy cost than always acquiring a fresh capture. Mean loss over 10,000 nominal-condition parents decreased from 1.092700 to 0.927440, approximately 15.12%; over 10,000 shifted-condition parents, it decreased from 1.062900 to 0.907495, approximately 14.62%. The original 95% intervals were [−0.220629, −0.109591] and [−0.226904, −0.095820], respectively, in loss units. These intervals come from a bootstrap preserving the run→map-noise-world→parent dependence structure. The cost benefits in Q07·Q08 are supported by comparisons of observation policies under the same conditions. [H07], [A01]

However, the interval for the cost difference from a policy that always reinterprets the same data included 0. Adaptive selection also had a lower success rate than always acquiring a fresh capture. The results therefore do not establish an observation strategy superior to every comparator, or that reducing fresh captures has no productivity cost. The experiment demonstrates the limited utility of observation selection in reducing loss under the declared query-delay, cost, and risk model. [H07], [A01]

Substantial temporary-intrusion failures remained behind the averages. Among the adaptive policy's temporary-intrusion starts, 25 of 49 failed under nominal conditions, and 32 of 78 failed under shifted conditions. Failure rates conditional on starting were 51.020% and 41.026%, respectively. Because most intrusion cases were deferred, the risk can appear small when only the overall denominator is considered. Always acquiring a fresh capture also produced 47 failures in 117 starts and 46 in 149 starts for the same situations. A single new observation did not resolve the risk of future intrusion. [H07], [A01]

Some observation histories were difficult to distinguish between a future intrusion and a stationary situation. This observation connects feature sufficiency, calibration within the selected population, and observability of future events to the subsequent physical-control problem. It was not, however, an intervention experiment establishing this single cause for every failure. Nor were the results obtained by removing risky cases or changing the policy using ground-truth situation tags from the test. [H07]

## 9.2 Historical Control and Selection Performance under Restricted Conditions

### 9.2.1 Effects of Introducing Retreat and the Loss of Productivity

v0.8 demonstrates the difference between warnings and executed intervention. Among 6,000 known-condition parents, the open-loop, start-check, and warning-only policies each recorded 1,680 completions and 5 failures. A policy adding a simple closed-loop retreat to risk prediction had 0 failures, but its completions also fell to 4. This directly shows that the existence of a safe-abort function does not automatically create productive task control. A policy that aborts many executions can provide inadequate task service even with a low overall failure rate. [H08], [A04]

Changing an observation-value-based closed-loop policy to hazard-timed inspection increased completions from 327 to 334, a gain of 7. Completion rate changed from 5.45% to 5.5667%, and mean loss decreased from 0.9709795 to 0.9698485. The direction was positive, but the magnitude was small. Relative to the closed-loop policy that always acquired a fresh capture, completions changed 279→334 and mean loss changed 1.3924643→0.9698485, a decrease of approximately 30.35%. Both policies had 0/6,000 failures under known conditions. [H08], [A04]

This comparison has two limitations. The always-reinterpret closed-loop policy achieved 337 completions, more than the adaptive policy's 334, and the adaptive policy was not among the two policies that passed the risk-only certification used at the time. Among 1,500 out-of-bounds parents, the hazard-timed adaptive policy also had 46 failures. Q09·Q10 therefore describe observed completion and loss improvements relative to specific comparators, not full risk certification or performance under the current stronger conditions. [A04]

### 9.2.2 Continuous Lower Bounds, Waiting, and Reapproach

Among 2,400 known-condition parents in v0.9, adaptive temporal-cell subdivision increased completions from 75→108 relative to fixed subdivision. The difference was +1.375 pp, a relative increase of 44%. It gained 33 completions and lost 0 existing completions. Mean loss also decreased from 1.153949 to 1.145226. This result comes from refining the temporal subdivision used to calculate continuous lower bounds within a fixed monitoring interval; it is distinct from inspecting more frequently. [H09], [A03]

A policy that waited to depart based on motion forecasts completed more tasks, with completions changing 108→159. It gained 57 completions and lost 6 existing completions, while mean loss increased 1.145226→1.178178. Allowing bounded reapproach increased the slow-wait policy's 146 completions to 179. This comparison had gain 33 and loss 0, a relative increase of approximately 22.60%. Mean loss decreased slightly, 1.182027→1.179745. Q11~Q13 are supported by executed outcomes on the same parents, but they do not show consistent improvement in which waiting and observation costs also always decrease. [H09], [A03]

Lower cost from learned selection is also distinct from the policy with the most completions. On the same v0.9 data, HGB selection improved on GP selection, with completions 45→105 and mean loss 0.999779→0.989274, but remained below the bounded-reapproach policy's 179 completions. Selecting better than another predictor and completing more tasks than an available fixed policy are different claims. On out-of-bounds data, conservative reapproach similarly reduced failures 37→1/600 while reducing completions 160→29. [H09], [A03]

### 9.2.3 New Planning Did Not Always Improve Performance

Among 1,800 known-condition parents in v0.10, speed-specific adaptive temporal-cell subdivision increased fixed subdivision's 52 completions to 87. It gained 35 completions and lost 0, for an absolute difference of +1.9444 pp and a relative increase of approximately 67.31%. The original 95% interval for the completion difference was [+1.3333, +2.6111] pp. Mean loss also decreased 1.103046→1.085080. This is an improvement in the continuous lower-bound calculation under the same inspection interval and reserved computation conditions. The recorded inspections for a representative path are consistent with this interpretation. [H10], [A02], [A09]

However, a new planner that reordered departure times and speeds did not outperform the stronger existing wait-and-reapproach reference. On the same 1,800 parents, the existing method achieved 141 completions and the new planner achieved 101. With gain 5 and loss 45, the completion difference of −2.2222 pp had an original interval of [−3.0000, −1.5000] pp. Choosing different references and collecting only favorable comparisons would conceal this loss. Retaining both the temporal-subdivision result in Q14 and the new-planner failure in Q15 explains the motivation for later integrated planning. [H10], [A02]

Among 600 out-of-bounds parents, an expanded conservative candidate set achieved completions 45→83 and failures 3→0 relative to the previous conservative method. This compares that candidate set, with its expanded declared scope, on those generated data; it did not establish new completions under known conditions. It cannot be interpreted as demonstrated control of risk under arbitrary distribution shifts. [H10], [A02]

### 9.2.4 Completion Gains from Integrated Planning and Cost Reduction from Selection

In v0.11, the integrated planner combining plan retention, phase-specific speed, waiting, and reapproach completed 140 of 1,200 known-condition parents. The existing wait-and-reapproach method, reevaluated on the same parents, completed 87. Completion rate changed 7.25%→11.6667%, a difference of +4.4167 pp and a relative increase of approximately 60.92%. There were gain 62 and loss 9, and the original 95% interval was [+3.1646, +5.7500] pp. Comparing only with the earlier departure planner gives 61→140, but including the stronger reference with 87 completions better constrains the magnitude of the achievement. [H11], [A02], [A03]

The completion gain came with higher cost. Relative to the same strong reference, mean loss increased 1.182685→1.231430, approximately 4.12%, with a difference interval of [+0.036451, +0.060082]. The integrated planner completed more tasks on the same parents but did not also reduce this proxy cost. Q16 and Q17 record a productivity–cost tradeoff, rather than repeating one improvement in different units. [H11], [A03]

In contrast, a selector trained on loss differences between candidates for the same parent reduced mean loss from 1.182685 to 1.062700 relative to the existing reference, approximately 10.15%. The difference interval was [−0.1303671, −0.1095757]. Completions changed 87→94, a net gain of 7, but this included gain 27 and loss 20, and the completion-difference interval [−0.41875, +1.7500] pp included 0. Q18 therefore supports cost reduction conditional on the fixed fitted results and test set, while completion superiority remains unconfirmed. Mean loss itself also remained above the always-defer value of 1. [H11], [A03]

The integrated planner's 140 completions and the selector's lower cost are not combined into a claim that one policy achieved both. In research acceptance, the integrated planner passed risk, service, and noninferiority, but the cost requirements remained unmet and joint acceptance failed. Productivity and conservatism also traded off among 600 out-of-bounds parents. The existing method had 152 completions and 43 failures, and integrated planning had 185 completions and 35 failures; a more conservative integrated configuration had 99 completions and 2 failures, while a configuration covering a wider scope had 16 completions and 0 failures. This demonstrates the cost of expanding the support set, not simultaneous improvement under every condition. [H11], [A02], [A03]

### 9.2.5 Separating Fresh Observation Content from Waiting Alone

The v0.10 observation diagnostic stored 480 rows for 60 parents, 2 policies, and 4 displayed conditions. Two cost representations of delay-matched reuse share the same execution, so there are 360 distinct physical executions. Across 120 pairs of fresh capture and the control hiding its content, outcome, minimum margin, start and end times, and major execution summaries were identical. This means that an effect of new information on completion was not established in this comparison; it does not mean that delay or acquisition cost was absent. [A03]

The v0.11 diagnostic compared trajectory hashes as well as outcomes across 60 parents, 3 policies, and 4 conditions, totaling 720 rows. For the integrated planner, changing immediate reuse to delayed passive observation changed 54 of the 60 trajectories and reduced completions by 5. Adding one fresh capture's content after the same delay changed 2 trajectories and increased completions by 1. Applying an additional map revision did not further change trajectories, completions, or failures in this sample. [A03]

The only completion gain was an out-of-bounds drift case; among 40 known-condition parents, the fresh packet produced no completion gain. The fresh-acquisition charge of 0.3 must be added to the case's execution-loss change 1.238→0.474 to obtain the full query cost. The net gain of one is therefore not generalized into observation value under known conditions. This is a technical diagnostic with some execution-source pins missing, and comparison of stored trajectories does not retroactively change its original registration eligibility. [A03], [A09]

![Figure 2](assets/figure_02_control.png)

Figure 2. Same-parent comparisons in historical synthetic experiments. Each panel has a separate experimental setting and sample; the panels do not form a cross-version performance trend. No new confidence intervals were calculated. [A02], [A03]

## 9.3 Productivity and Viability Diagnostics under the Current Full Conditions

### 9.3.1 Formal Results under the Stronger Conditions

The current full conditions bound obstacle speed at 4 m/s and acceleration at 16 m/s². The actuator catalog includes four command-delay and retreat-deceleration combinations: (0.04 seconds, 8 m/s²), (0.10 seconds, 8 m/s²), (0.04 seconds, 4 m/s²), and (0.10 seconds, 4 m/s²). Full additional observation-error inflation, the 0.4 m separation distance and 0.005 m authorization margin, complete dwell and home return, and the 5-second deadline were retained. The main evaluation reserves 20 ms for computation and uses a 100 ms inspection interval. These changes are central when comparing the results with historical restricted conditions. [E02]

The formal evaluation's 600 parents comprise 200 nominal, 200 known-shifted, and 200 out-of-bounds cases, producing 1,200 rows for two controllers. Among the 400 known-condition parents, both the reference controller and the controller with an expanded candidate library had 0 completions. Out-of-bounds completions were 8/200 and 10/200, respectively. The criteria of at least 20 known-condition completions and at least 30 overall completions were not met. This is a productivity failure of the two policies evaluated, not a claim that no completion path exists for any possible control policy. [E02], [A02]

Subsequent searches did not change this outcome. On 40 known-condition parents, nine control policies, five additional sensing and geometry conditions, and five dual-motion-envelope conditions each produced 0 completions. On a separate set of 20 known-condition parents, the 30 retreat variants investigated also produced 0 completions. Coordinate-wise box support increased the lower bound in 5 of 40 paired decisions, with a maximum increase of approximately 5.78244 mm, but created no new permits. A tighter approximation and a feasible complete task are distinct outcomes. [E02], [A02], [A05]

### 9.3.2 Sensitivity Revealed by Changed Conditions

A separate development experiment lowered the motion envelope to 2.5 m/s·8 m/s² and restricted the actuator to the single fast combination (0.04 seconds, 8 m/s²). With reserved computation changed to 5 ms and the inspection interval to 50 ms, the configuration recorded 72 completions among 400 known-condition parents, or 18%. Further halving the additional sensor-error inflation produced 76 completions, or 19%. Both configurations had 24 failures among 200 out-of-bounds parents. The 18~19% results are development findings under changed physical and timing conditions; they cannot be presented as online-control improvements under the current full conditions. [E02]

The net gain of 4 from the sensor change comprises gain 6 and loss 2. In the earlier 16-condition factorial experiment on 40 parents, changing the motion and actuator conditions produced 4 completions, and adding the timing change produced 9. In that same small sample, adding the sensor change left the timing-inclusive configuration at 9 completions. These data support the importance of the motion–actuator combination and timing conditions within the range studied. They do not provide precise population main-effect estimates or establish that all sensor improvements are ineffective. [E02], [A02]

A diagnostic reevaluating only the first rejection point makes the distinction clearer. For the reference controller on the same 400 known-condition parents, first-inspection permits were 0 under the full conditions, but 72 with only motion changed, 122 with only the actuator changed, and 34 with only timing changed. Changing motion and actuator together gave 235 permits, and adding timing gave 400. Individual changes to sensor, geometry, or map conditions created no new permits in this diagnostic. Passing the first inspection in 400/400 cases and completing the full task in 72/400 cases are different events, not merely metrics with different denominators. A task must also satisfy dwell, retreat, and return requirements after entry. [E11]

### 9.3.3 Exact Current State and Hindsight Information

The registered viability study evaluated a restricted abstraction on 24 known-condition parents, retaining an outer state approximation obtained from a single snapshot while committing to the full task. It classified 24/24 as infeasible within that abstraction. Three computational resolutions reuse the same 24 parents and do not constitute 72 independent samples. The 614 recorded checks comprise 588 mandatory-return crossings, 2 stale-state cases, and 24 deadline cases. The result is limited to the registered single-snapshot, radial outer-approximation, full-task-commitment abstraction. [E09], [A05]

The fact that an outer set at each time contains a dangerous position does not establish that one obstacle can follow a physically feasible path connecting all those positions. A temporally correlated path satisfying common speed and acceleration constraints must also exist. This study is therefore not a universal impossibility proof covering every information update, phase-specific control policy, or staging location. Distinguishing failure of the restricted abstraction from impossibility throughout the physical world motivated the subsequent counterexample verification. [E09], [E03]

In a separate pilot with 24 parents, four observation-based configurations made 0 task-path commitments, while a configuration supplied with exact current position and velocity made 10. However, final completions were 0 in every configuration. The observation is that exact current state can open opportunities to start while full authorization remains constrained by future change and slow or weak retreats. Supplying exact current state is neither a measurement of actual sensor performance nor a successful online policy. [A05], [A11]

Hindsight search using the realized futures of the same 24 parents found a nominal full path for all 24 and a choice satisfying all checked fixed retreat branches for 23. It examined 576 path profiles and 2,914 retreat branches. These are opportunities available with advance knowledge of the single recorded future. They do not show that a policy using only observations available at decision time found that choice, or that the choice is safe in every future consistent with the same past. Treating 23/24 as an online completion rate changes the information conditions of the result. [A05], [A11]

### 9.3.4 Stalling of the Brake, Hold, and Resume Candidate

The latest candidate was designed to preserve the authorized prefix and retreat feasibility, reconsider decisions as observations arrive, and resume the task after braking and holding when appropriate. It used a separate small check of 3 parents and a pilot of 20 parents; the pilot comprised 8 nominal, 8 known-shifted, and 4 out-of-bounds parents. Reference and candidate completions under known conditions were both 0/16, with 0 violations in the realized executions. The candidate also had 0 task replans. It completed 1/4 out-of-bounds cases, but did not satisfy the advancement criterion requiring at least one known-condition completion, so the formal evaluation of 400 parents was not executed. [E03], [A05]

All 241 stored brake-and-hold permits under known conditions had a release height of approximately 0.53 m and an exactly 0 vertical velocity. Adding the obstacle slab's half-height of 0.08 m, the separation distance of 0.4 m, and the authorization margin of 0.005 m gives a protected height of 0.485 m. The hold position is 45 mm above it. Repeated permits at this state support the ability to wait at a protected height; they do not establish descent to the working depth and completion of the dwell. Interpreting permit counts as productivity would conceal this stalling. [E03], [A11]

There were no realized violations in the 1,412 retreat-path checks associated with the candidate's known-condition permits. Separate verification checked 46 reference and candidate trajectories across the 23 parents combining the small check and pilot, including executed prefixes, permits, and retreats. This supports internal consistency and safe aborts in the tested executions. The main physical model for known conditions has a 0.04-second delay and 8 m/s² deceleration; additional retreat checks cover all four models. Scoring uses a clock with 20 ms reserved for computation, so these results are not interpreted as hardware closed-loop safety evidence in which measured computation delays determine actual dispatch. [E03], [A11]

### 9.3.5 Physically Admissible Counterexamples to Rejected Plans

The subsequent counterexample diagnostic selected the first, middle, and last rejected fast task plans from each of 16 known-condition parents, checking 48 launch times. Each counterexample preserves the exact recorded past path and agrees with all observation packets available by decision time. The subsequent obstacle path also satisfies speed 4 m/s, acceleration 16 m/s², and the height-slab bound of 0.08 m. A common piecewise physical path was constructed and separately verified, rather than choosing dangerous points independently at each time. [E03], [A05]

For all 48 plans, at least one of the four actuator models violated the 0.4 m separation distance. Of 192 paths in total, 165 violated it. The fast model violated separation in 21/48 cases; the long-delay model, weak-deceleration model, and model combining both conditions each did so in 48/48. Negative minimum margins ranged from −0.4 m to −0.000804518 m. These are violations of the declared 0.4 m separation distance, not merely shortfalls in the additional 5 mm authorization margin. Contact between actual human and robot bodies was not measured in these data. [E03]

The 0 violations in realized executions are consistent with these counterexamples. The former evaluate conservative paths that were actually authorized and executed against the recorded future. The latter evaluate rejected task plans against another future consistent with the same past. The existence of a favorable path found in hindsight likewise does not authorize it for every admissible future. Taken together, the three results prevent attributing the current failure solely to excessive conservatism; the investigated plans do have futures that block authorization. [E03], [E09], [A11]

The counterexample claim is specific to the selected 48 plans. The ratio 165/192 is not used to estimate the environment's collision probability, nor is the finding extended to all untested feedback policies, task paths, or staging positions. The established boundary is that the evaluated policies have 0 known-condition completions, and the sampled rejected plans admit dynamically consistent futures with separation violations. [E03], [E08]

## 9.4 Actuator Qualification and Representative Execution Cases

### 9.4.1 Improved History-Based Prediction and Separate Physical Authority

The actuator-prediction fixture comprises 40 synthetic devices, 80 sessions, and 640 commands. Training uses 12 devices, 24 sessions, and 192 commands; calibration uses 20 devices, 40 sessions, and 320 commands; and testing uses 8 devices, 16 sessions, and 128 commands. Devices and sessions are separated, and calibration residuals use the maximum over commands for each device. The 95% one-sided calibration rank is 20/20. The 128 commands therefore do not represent verification on 128 independent real devices. [E10]

The generating equations make delay and deceleration depend on load, temperature, command order, and device bias. For example, delay contains positive terms for load and command order, while deceleration contains decreasing terms for load, command order, and temperature. A ridge model using only current operating conditions is compared with a ridge model that also uses previously completed and arrived measurement history. This tests the value of causally available history features, but does not reproduce the actual PHT-LSTM or original health-timestep model. [E10], [C05]

For test commands, command→brake-onset delay MAE decreased 2.755632→1.503929 ms, approximately 45.42%. Mean-deceleration MAE decreased 0.148809→0.077328 m/s², approximately 48.04%. Q19·Q20 support improved point prediction in this synthetic fixture. However, session coverage jointly containing both delay and deceleration decreased 0.875→0.8125, or 14→13 of 16 sessions. Lower point-prediction error and higher joint coverage of calibrated upper and lower bounds are distinct properties. [E10]

The deceleration target is mean deceleration over the complete stop. It is not a minimum deceleration lower bound valid at every instant of retreat. Narrowing a real device's response envelope using statistical predictions alone would overlook this difference. The implementation allows predictions to inform ranking, but physical authorization requires independent evidence for the device, operating region, and complete response law. The counts of real devices, actual measurement sessions, and issued physical authorizations are all 0. Interface implementation and synthetic prediction evaluation are complete, while actual actuator qualification remains unmeasured. [E10], [C05]

### 9.4.2 First-Inspection Permission versus the Complete Task

In first-inspection replay on 400 frozen known-condition parents, mock evidence assuming a fast actuator produced 122 permits for the reference controller and 126 for the expanded controller. Partial capability bounds produced 44 and 49, respectively. Statistical-only evidence and evidence that was expired, identity-mismatched, or out of support reverted to the full actuator catalog. This checks the software's differing treatment of qualified and unqualified evidence; it does not establish the capability of a real device. Results before and after hardening the same fixture are not combined as separate independent replications. [E10]

The registered full-episode study used 909 distinct parents: 9 for a small check, 180 for the pilot, 600 for development evaluation, and 120 for equivalence checks. Development evaluation applied two policies and three actuator conditions to 600 parents, producing 3,600 rows. Among the 400 known-condition parents, all six combinations had 0 completions, 0 work-plane arrivals, and 0 realized full dwells. In each condition, the reference controller had 400 starts and 400 safe aborts; the expanded controller had 399 starts, 399 safe aborts, and 1 deferral. Although the fast-actuator assumption partially relieved the first-inspection bottleneck, the full task was still not completed. [E10], [A11]

Equivalence checks using invalid evidence matched the full-catalog reference in outcome and realized trajectory for all 960 comparisons across 120 parents. This is positive evidence for the fallback contract. In out-of-bounds cases, however, the fast-capability assumption increased completions from 5→14/200 for the reference controller and 6→19/200 for the expanded controller, while the actual model had a 0.10-second delay and 4 m/s² deceleration, outside the assumed capability. Issued permits breached their capability bounds 1,209 and 1,324 times, respectively. These are permit-event counts, not parent-level failure counts; 0 scored separation failures does not make them safe qualification gains. Failure of the known-condition advancement criterion prevented the subsequent confirmation evaluation from running. [E10], [A11]

### 9.4.3 Cases Verified in the Stored Paths

Representative cases were selected from preserved rows and traces; they are not a sample for estimating frequency or typicality. The identifiers below are keys linking the cases to raw records. For historical traces without future obstacle truth, only recorded robot paths, lower bounds, and outcomes were used. [A09]

v0.10 parent `1451083218520255294` illustrates the effect of adaptive temporal-cell subdivision. The two policies shared the obstacle path, start time of approximately 0.119036 seconds, nominal speed of 0.8 m/s, and inspection interval of 0.1 seconds. At the inspection at 1.059036 seconds, fixed subdivision obtained a lower bound of 0.001632 m, failed to certify the required margin of 0.005 m, and retreated. Adaptive subdivision completed the task. Loss changed 1.154→0.174. The recorded comparison under matched conditions supports a difference in temporal approximation; it should not be explained as an effect of reading the sensor more frequently or shortening the monitoring interval. [H10], [A09]

For v0.11 parent `16080765969642149`, the existing wait-and-reapproach method safely aborted, while the integrated planner completed the task at approximately 4.684894 seconds after two attempts and one reapproach. Loss changed 1.388→0.472. Conversely, for parent `263338700860219544`, the existing method completed while the integrated planner safely aborted, increasing loss 0.529→1.331. The integrated configuration's 62 gains and 9 losses include actual cases in both directions. A single successful trace does not establish that every change in the integrated configuration independently helped. [A09]

Known-condition parent `10831468134267967551` illustrates the current candidate's stalling at the protected height. It received 19 hold permits but made 0 task replans, and its actual minimum height was approximately 0.53 m. It issued a retreat command at 3.213900 seconds and ended in a safe abort. The stored nominal plan includes approximately 0.338305 seconds of full dwell and a home endpoint, but these belong to an unexecuted suffix. Counting them as actual dwell or completion would contradict the final outcome and realized path. [E03], [A09], [A11]

One rejected plan for the same parent was inspected at 0.793900 seconds, with a hypothetical release at 0.813900 seconds and fallback issue at 0.933900 seconds. In a counterexample preserving the exact past and 18 observations, the fast retreat had margin +0.181456 m, but a long delay gave −0.071257 m, weak deceleration gave −0.109326 m, and their combination gave −0.351443 m. Checking only the single fastest retreat would miss these violations. This is a concrete reason why the rejected plan cannot be authorized under the same observations, not a failure of the path actually executed. [E03], [A09]

Out-of-bounds parent `7112528103557005780` is a separate case that the candidate actually completed. It performed a dwell of 0.508681 seconds and finished the task at 4.244006 seconds, with an actual minimum margin of approximately 0.548614 m. It had 8 hold permits and 10 task replans. Unlike an aborted case with positive planned fields only, this row supports realized completion. It cannot, however, be counted as a known-condition success or used as evidence that the out-of-support sensor issue was resolved. [E03], [A09], [A11]

## 9.5 Native RGB-D producer and result delivery performance

### 9.5.1 An accurate pose and a pose available in time are different requirements

A visual localization system estimates the camera's position and orientation from the scene it captures. Together, position and orientation form a pose. To use a pose, a task supervisor needs to know more than its coordinate error: which image produced it, when that image was captured, when processing finished, and which map coordinate frame it belongs to. Even an accurate pose from an old image may be inadequate for assessing the current relationship between an obstacle and the robot. Publishing coordinates from an earlier map as though they belonged to a newly initialized map creates an identity problem.

The native study in Workcell-R examines this boundary between estimation and result delivery. It uses a pinned upstream version of ORB-SLAM3 and adds RGB-D input handling, queues, capture identity preservation, immutable publication, clock and map audits, and retrospective evaluation around it. This work is also distinct from the earlier in-house ORB-depth-PnP visual odometry implementation. The measured contribution is therefore the system's ability to deliver an existing estimator's results consistently and promptly, rather than superior accuracy from a new SLAM estimator. [E04], [A07], [C06]

### 9.5.2 Publication defect immediately after map creation and its correction

The original comparison completed 25 runs before stopping on the 26th, `fr2_desk_fault2000ms_sync_fifo_r0`. It returned code −6 and reported `producer capture mismatch` immediately after creating a new map. This check does not simply indicate a long delay. It means that the capture identity of the result being published does not match the identity of the input image. [E04]

The cause was the order in which identity was read again from the current frame object when tracking finished. The exit callback of `Tracking::Track` originally read the frame ID and capture time from `mCurrentFrame` while retaining the source map's update lock. On the affected path, however, `CreateMapInAtlas` replaces `mCurrentFrame` with a default `Frame` object before returning. The default constructor in the pinned upstream version does not initialize those identity fields. Reading identity from the final object merely because tracking had finished could therefore read values that no longer belonged to the input, or values that had not been initialized. [E04], [A07]

The correction preserves the frame ID and capture time when the request enters. At exit, it checks whether the frame has been replaced and uses a lazy accessor that avoids reading identity from the replacement object. The reset path retains the original request identity but emits a publication with `pose_valid=false`. That packet preserves the source map information under which tracking began, without attaching an old pose to the new map and presenting it as valid. The existing capture mismatch check remains enabled. The implementation also checks monotonically increasing publication sequence numbers, frame agreement for valid poses, the current source map, and map lock conditions. [E04], [C06]

This behavior also differs from repeatedly publishing the last valid pose when information is insufficient. An invalid packet explicitly exposes the loss of map and frame consistency for the new input. A consumer can distinguish the existence of an earlier valid pose from an invalid result for the current request. The recorded `frame_replaced`, `frame_identity_matches`, map ID, map revision, and source-map-current status support the same distinction during retrospective inspection. [E04], [C06]

After the correction, the original crash condition was replayed as a separate regression. Using the same 577-row association, it processed all 577 inputs, produced 485 valid online poses, recorded 1 frame replacement and 1 map transition, and exited with return code 0. All subsequent comparisons were rerun with the corrected binary. The earlier 25 successful runs and the regression result were excluded from the statistics of the new 60-run matrix. Pooling observations from different binaries into the same condition would make it difficult to separate the correction's effect from the queue policy's effect. [E04]

The 10 focused Python checks covered separate-map evaluation, exclusion of RPE across map boundaries, reappearance of map IDs, the end of the recovery observation window, an empty common-capture set, non-finite metrics and input retention, and timestamp, sequence, pose, and reset mismatches. The C++ publication fixture checked avoidance of access after frame replacement, scope exit order, and concurrent reads of immutable copies. The initial Release execution of the queue fixture established only successful execution because `NDEBUG` disabled its assertions. The queue checks passed when recompiled with `-UNDEBUG` after the matrix, and this validation change did not alter the replay binary or the 60-run data. These checks support the reproduced defect's correction and the helper contracts, but do not establish concurrency qualification for every ORB map writer. [E04]

### 9.5.3 Inputs, processing configurations, and experimental units

The inputs were the TUM RGB-D sequences `fr1_xyz` and `fr2_desk`. RGB and depth timestamps were associated to construct 20-second clips. The selected input counts were 594 and 577 pairs per run, respectively. These association counts differ from the total numbers of stored source images; the input denominator for each policy is the actual registered association. Camera calibration was checked against the TUM settings in the pinned upstream version. Ground truth was read only for retrospective evaluation and was not supplied to tracking. [E04], [A07]

The comparison varies synchronous processing, in which image decoding and tracking share one execution flow, asynchronous processing, in which separate flows overlap them, and the queue policy that selects prepared inputs. FIFO retains input order. Latest discards some queued inputs to move to more recent ones. Fresh-gap is a separate scheduling policy that considers freshness and capture spacing. The five configurations are synchronous FIFO, synchronous latest, asynchronous FIFO, asynchronous latest, and asynchronous fresh-gap. The decoded queue capacity was fixed at 3. This is a bound on the queue of already decoded inputs. It does not mean that the total backlog of inputs that have arrived according to sensor time but have not entered tracking must be at most 3. [E04], [A07]

Blackouts lasting 0, 0.5, and 2 seconds began at the clip's 10-second point. The implementation replaces RGB and depth with zero images of the same dimensions while retaining capture timestamps and input IDs. It therefore models loss of image content, which is different from missing sensor frames or an interrupted network transmission. Each scene, blackout, and configuration was run twice, with the order reversed for the second repetition. The full matrix comprises 2 scenes × 3 blackout conditions × 5 configurations × 2 repetitions, for 60 runs, with one native process running at a time. [E04], [A07], [C06]

Each configuration contributes 12 runs, 7,026 input pairs, and 4,800 evaluation instants. Frames and repeated runs are dependent observations; there are two independent scenes. Alternating the execution order and restricting threads do not guarantee identical host load. The short overlaps with a single-worker control diagnostic and verification, together with Linux load before and after runs, are recorded. The results should therefore be interpreted as repeated measurements on the development host. [E04]

### 9.5.4 Clock and freshness definitions

The experiment requires at least three timestamps. Capture time is the time of the scene represented by the RGB image. Release time is when both associated RGB and depth inputs become available, using the later of their timestamps. Available time is when tracking and publication have finished and the result can be provided. Elapsed times are aligned to the capture origin to avoid directly subtracting clocks with different origins. These events and input IDs are preserved in packets and CSV records. [A07], [C06]

Publication age is available time minus capture time. It includes queue waiting, decoding, tracking, and snapshot publication, so it differs from the computation time of the tracker function. It does not encompass initial binary and vocabulary loading, final log serialization, actual network delivery, or the application of robot commands. Each run's age p95 is calculated over all processed publications, including invalid ones. The policy summary is the median of the 12 run p95 values. This also differs from calculating one p95 after pooling every frame. [A07], [C06]

Fresh-valid models the instants at which results are consumed. At 400 instants spaced 50 ms apart, from 0 to 19.95 seconds, the evaluator selects the most recent publication that has arrived. It counts 1 if tracking is OK, `pose_valid=true`, and age at that instant is at most 200 ms. If a newer invalid publication exists, it does not fall back to an older valid pose and count success. Let the evaluation time be \(t_k=0.05k\), the selected publication be \(\ell(k)\), and its capture time be \(c_{\ell(k)}\). The value \(v_k\) is 1 if that publication exists and has tracking OK and a valid pose, and 0 otherwise. [A07], [C06]

\[
\widehat q_{fresh}=\frac{1}{400}\sum_{k=0}^{399}
\mathbf{1}\{v_k=1,\quad t_k-c_{\ell(k)}\le0.2\}.
\]

Fresh-valid of 100% therefore means that the conditions held at the prescribed 20 Hz evaluation instants. It does not guarantee continuous availability between those instants, physical coordinate accuracy, or permission to execute a task. Input retention is measured separately as processed/input, and valid pose coverage as valid/input. Distinguishing processed inputs on which tracking failed from inputs dropped altogether reveals what was sacrificed to obtain freshness. [E04], [A07]

### 9.5.5 Overall results and the significance of input retention

Table 9.5-1 reports the five configurations. The fresh-valid denominator is 4,800 evaluation instants per configuration, while processed and valid inputs each use 7,026 pairs as the denominator. ATE is the within-map aligned error explained below. The age and ATE medians are each taken over 12 run-level metrics. All 60 executions of the corrected binary and all 60 raw audits passed. [E04], [A07]

Table 9.5-1. Overall results and the significance of input retention

| Configuration | Fresh-valid /4,800 | Fraction | Processed inputs /7,026 | Valid poses /7,026 | Median age p95, ms | Median within-map ATE, mm |
|---|---:|---:|---:|---:|---:|---:|
| Synchronous FIFO | 3,085 | 64.2708% | 7,026 | 6,662 | 404.240 | 11.1184 |
| Synchronous latest | 4,533 | 94.4375% | 6,634 | 6,260 | 68.125 | 11.2883 |
| Asynchronous FIFO | 4,527 | 94.3125% | 7,026 | 6,662 | 49.472 | 11.0403 |
| Asynchronous latest | 4,537 | 94.5208% | 7,021 | 6,649 | 49.404 | 11.1108 |
| Asynchronous fresh-gap | 4,541 | 94.6042% | 7,006 | 6,656 | 48.355 | 11.1171 |

The clearest comparison is between the two FIFO configurations. Asynchronous FIFO retained the same 7,026 inputs and 6,662 valid poses as synchronous FIFO while increasing fresh-valid by 30.0417 pp. The median of run-level age p95 fell from 404.240 ms to 49.472 ms, a reduction of 87.7618%. Across the 12 matched pairs, age p95 was lower in every pair; freshness was higher in 10 pairs and equal in 2. This is an improvement in result freshness without changing to an input-dropping policy. Since the number of completed inputs is unchanged, these numbers alone do not establish a separate increase in tracker throughput per second. [E04], [A07]

Synchronous latest also achieved high freshness but dropped 392 inputs. It produced 402 fewer valid poses than asynchronous FIFO. Asynchronous FIFO's valid/input coverage was 94.8192%, exceeding synchronous latest's 89.0976% by 5.7216 pp. Its fresh-valid fraction, however, was 0.1250 pp lower: 94.3125% versus 94.4375%. This comparison shows the tradeoff between freshness and input retention. Dropping old inputs can be beneficial for some intended uses, but in this study overlapping processing achieved nearly the same sampled freshness while retaining more inputs and valid poses. [A07]

The difference between asynchronous latest and fresh-gap is small. Fresh-gap's fresh-valid gain is 0.0833 pp, corresponding to 4/4,800 evaluation instants. Latest dropped 5 inputs and fresh-gap dropped 20. This difference and the available repetitions do not establish fresh-gap as a universally superior policy. Across all 60 runs, 35,130 input pairs yielded 34,713 processed pairs, 417 dropped pairs, and 32,889 valid poses. Reporting only a favorable freshness fraction would hide this retention cost. [E04], [A07]

A specific case clarifies the source of improvement. In `fr1_xyz`, no-fault, repeat 0, both FIFO configurations processed all 594 inputs into valid poses. Fresh-valid changed from 154/400 to 399/400, and age p95 from 1,256.558 ms to 54.562 ms. Tracking p50, however, was similar at 21.471 ms and 21.681 ms. The p95 delay from release to the start of decoding fell from 1,223.832 ms to 1.590 ms. In this case, reduced queue waiting and overlap between decoding and tracking contributed more to the difference than faster tracker arithmetic. This is an explanation of one run pair, not an independent estimate of the effect across all conditions. [A07]

![Figure 3](assets/figure_03_native.png)

Figure 3. Pose delivery and input retention by native processing configuration. Fresh-valid uses 4,800 evaluation instants as its denominator; retained uses 7,026 image inputs. The right panel first calculates publication age p95 for each run and then takes the median across 12 runs. [E04]

### 9.5.6 Interpreting within-map accuracy and recovery

When SLAM creates a new map, its coordinate origin and orientation can change. Aligning two disconnected maps to ground truth with one rigid transformation mixes error within maps with discontinuity between maps. The latest evaluation applies a separate unit-scale SE(3) alignment to each continuously observed map segment. It aligns rotation and translation without freely rescaling the trajectory, then calculates ATE as the RMSE of position residuals. RPE measures relative translation and rotation error for pose pairs approximately 1 second apart within the same segment; pairs crossing map boundaries are excluded. A 20 ms tolerance is used for GT association and selection of the 1-second endpoint. [A07], [C06]

A run's aggregate ATE is not a simple average of segment RMSE values. The squared segment RMSE values are weighted by their actual GT correspondence counts and summed; dividing by the total correspondence count and taking the square root gives the run-level value. RPE is aggregated similarly using the number of valid pairs. Table 9.5-1 reports the median of those 12 run-level values. Independent alignment of each map can conceal inter-map translation and rotation drift, so a small ATE does not establish preservation of one global task frame. Across each policy's 12 runs, there were 2 map transitions and 14 segments; across all five policies, there were 10 transitions and 70 segments. [E04], [A07]

Selection effects from dropped inputs were also examined. Accuracy was compared again on the intersection of capture indices for which all five policies produced valid poses in the same scene, blackout, and repeat. This is stricter than an intersection between only two candidates, but it can exclude the hardest intervals missed by any one policy. On these common captures, asynchronous FIFO had lower ATE than synchronous FIFO in 6 runs and higher ATE in 6 runs. This is why the small difference between overall ATE medians of 11.1184 mm and 11.0403 mm is not used as a headline accuracy improvement. It is also invalid to calculate an accuracy improvement percentage from the difference between earlier global-alignment errors and the latest per-map errors. [A07]

Recovery after a blackout is a separate event. First fresh recovery is the delay until a valid pose captured after the blackout ends first arrives within the clip with age at most 200 ms. Sustained recovery is the beginning of an interval in which 11 consecutive evaluation instants, spaced 50 ms apart, satisfy the conditions and span at least 0.5 seconds. Recovery occurring only after the clip ends is treated as unobserved. Tracking OK, a relocalization log, creation of a new map, restoration of an earlier map, and recovery of the task frame are different events. [A07], [C06]

In `fr2_desk`, 2-second blackout, synchronous FIFO repeat 0, input 368 recorded a frame replacement while retaining its original request identity and publishing an invalid pose. The next input, 369, was valid in map 1, revision 0. The first fresh pose arrived 1.091698 seconds after the blackout ended. This interval shows identity preservation and invalidation operating on an actual reset path. Resumed tracking in a new map does not by itself establish recovery of the previous physical task frame. [A07]

### 9.5.7 Remaining confounding and the scope of supported claims

No-fault synchronous FIFO had freshness of 47.625% and a median age p95 of 1,659.225 ms. With a 0.5-second blackout, the corresponding values were 79.375% and 231.038 ms. This reversal, in which an observation fault is associated with less delay, does not support a claim that blackouts are beneficial. Zero images also change compression, decoding, and feature-processing costs, while host load and execution order remain variables. The current experiment does not completely separate loss of visual information from changes in computational load. The paired policy comparison remains informative, but it does not justify a single performance law as a function of fault duration. [A07]

Readiness for physical tasks was not measured. Independent physical anchors, pose and transform error support, and producer qualification covering all map writers are absent, so `physical_task_ready_fraction` is null. Null is different from a 100% failure rate or a 0% success rate. It indicates that the required evidence was unavailable and the performance was not evaluated. The supported conclusions are correction of the publication defect, audits of identity, clocks, and input retention across 60 replays, and improved freshness from asynchronous FIFO while retaining inputs in the two scenes. [E04], [C06]

## 9.6 Computational optimization, an independent watchdog, and real-time qualification

### 9.6.1 Computational optimization with prior checks of result preservation

The task supervisor repeatedly evaluates candidate paths and fallback paths. Repeated computation of input snapshots, reachable sets, distance lower bounds, and candidate forecasts can delay the decision itself. Omitting part of the catalog or using a looser lower bound to save computation, however, changes the decision rule. Workcell-R's computational study focuses on reducing repeated arithmetic while retaining the physical envelope, actuator catalog, guard algorithm, and source clock. Unlike native RGB-D processing in the preceding section, `native_serial` here denotes a comparison arm that compiles Python control arithmetic into serial CPU code. [E05], [C07]

The reference implementation, `Prepared`, prepares arrays and repeated queries for the arrived snapshot. The improved implementation, `PreparedNative`, uses the same two caches but compiles dual coordinate updates and sample-based monitor utility arithmetic with Numba. Each cache is limited to 32 entries, and its instance belongs to one arrived snapshot. Values and distances are read-only, and an earlier permission is not carried into a new snapshot. A high forecast utility alone does not grant permission. Candidate order, the shortlist, tie order, and hysteresis are preserved, and the final certificate is checked through the original evaluation path. [E05], [C07]

The roles of the numerical checks are also preserved. Feasibility witnesses, empty-set checks, and the long-double dual certificate evaluator are unchanged, as are multiplier nonnegativity, iteration limits, and caps. Neither `fastmath` nor parallel execution is used. This choice does not remove all floating-point error, but it reduces the risk of faster arithmetic silently changing permission conditions and supports comparison of the same decisions. A bound on cache entry counts cannot be interpreted as a bound on memory bytes; reductions in RSS or power consumption, and GPU throughput, were not measured. [E05], [C07]

### 9.6.2 Registration and measurement boundaries

Functional equivalence was first checked on 105 paired decisions from four parents. Timing from those data was not pooled into the final qualification assessment. A separate held-out set in namespace 1832 comprised 6 nominal and 6 joint-shift parents, for 12 parents in total. Reference and improved execution order alternated by parent. Final registration v2 was frozen before evaluating the held-out inputs. Its difference from v1 was the source-lock representation that normalizes checkout CRLF and CR line endings to LF; numerical, control, and input code did not change. [E05]

The final measurements ran from 2026-11-30 14:45:27.4609085 to 14:46:35.8946177 UTC, without overlap from other native replays or heavy build and control experiments. They used one worker, with an independent observer process added only during the watchdog measurements. The recorded environment was Windows 11 build 26300, Python 3.13.14, NumPy 2.3.5, Numba 0.63.1, and llvmlite 0.46.0. This receipt does not include the CPU model, so a model listed in an earlier separate timing study is not transferred into this run's confirmed metadata. [E05], [E06]

Controller time is the wall time of each decision call. A separate fresh sensor-to-dispatch call measures preparation of a new snapshot, candidate ranking, the full actuator-catalog check, and the software dispatch decision. Here, sensor input is synthetic; actual camera reception and robot communication are excluded. JIT warmup of 0.825 seconds was recorded separately and excluded from the warm latency samples. Python process startup and module import are also outside this measurement boundary. The comparison therefore concerns steady-state computation, not response time from power-on. [E05]

Each implementation produced 311 decisions across the 12 parents. Repeated observations within a parent are not counted as 311 independent environments. All release, path, fallback, and terminal outcomes agreed between implementations. The largest observed guard-margin difference was 0.0 m, within the tolerance of 1e-10 m. The separate fresh calls also compared candidate order, utility, and full-catalog outcomes. [E05]

### 9.6.3 Faster computation with deadlines still unmet

Table 9.6-1. Faster computation with deadlines still unmet

| Metric | Prepared reference | Serial compiled arithmetic | Measurement unit |
|---|---:|---:|---|
| Controller p50 | 149.498 ms | 92.596 ms | 311 decisions per implementation |
| Controller p95 | 216.536 ms | 143.768 ms | 311 decisions per implementation |
| Controller p99 | 252.823 ms | 165.697 ms | 311 decisions per implementation |
| Controller calls exceeding 20 ms | 250/311 | 230/311 | Includes repeated observations within parents |
| Fresh sensor-to-dispatch p50 | 58.593 ms | 44.170 ms | 12 calls per implementation |
| Fresh sensor-to-dispatch p95 | 98.263 ms | 65.041 ms | 12 calls per implementation |
| Fresh sensor-to-dispatch p99 | 111.428 ms | 76.292 ms | 12 calls per implementation |
| Fresh calls exceeding 20 ms | 12/12 | 12/12 | Software computation boundary |
| Timely modeled permission | 0/12 | 0/12 | Separate from actual actuator authorization |

Controller p95 decreased by 33.61%, and fresh sensor-to-dispatch p95 by 33.81%. The ratios of reference to improved time were 1.506 and 1.511, respectively. The reduction in arithmetic cost while preserving decisions is clear, but even after optimization, 230/311 controller calls and 12/12 fresh calls exceeded 20 ms. A lower p95 and compliance with a particular deadline are separate findings. The maximum in a finite sample is also not a worst-case execution-time bound for every future run. [E05]

Control outcomes showed no productivity improvement. Both implementations recorded 12 starts, 0 task completions, 0 scored failures, 12 safe aborts, and 0 deferrals across 12 parents. Each implementation produced 299 modeled permissions, while permissions based on an incomplete catalog, reads of future information, and releases with invalid or changed epochs were all 0. Faster computation added no completion opportunities in this sample because the original candidates and physical contract remained the same. [E05]

![Figure 4](assets/figure_04_timing.png)

Figure 4. Descriptive statistics of warm controller time for 311 decisions from 12 held-out parents. The same decisions were processed faster, but the 20 ms criterion was not met. The figure does not replace the raw distribution or provide new confidence intervals. [E05]

### 9.6.4 Behavior and limitations of the independent software watchdog

Synchronous monitoring cannot detect a missed deadline until a slow planner returns. The independent watchdog uses a separate process to wait for the deadline and generate a fallback signal if the planner's completion notification is late. This prevents monitoring from stopping along with a stalled or lengthy planner. The observer nevertheless depends on ordinary operating-system scheduling and interprocess communication, so a signal exactly at the deadline is not guaranteed. [E05], [C07]

The recorded watchdog issued fallback signals for 12/12 actual slow planning calls and 6/6 calls with an imposed 45 ms delay, with no missed signals. All 6 fast 3 ms calls were canceled. For actual planning calls, signal lateness had a median of 5.083 ms, p95 of 10.428 ms, and maximum of 11.737 ms. Under the imposed delay, p95 lateness was 12.615 ms. Lateness is measured from the previously specified deadline, not from the start of the call. Thus, 10.428 ms cannot be used as a measure of total response time or delivery within 20 ms. [E05]

No physical commands were sent in this experiment. Time from command issue to device receipt, time from receipt to brake onset, and total dispatch latency are null. The counts of independent physical trials and physical authorizations are 0. The implemented intake checks a common clock, calibration, raw hashes, trial identity, and temporal ordering. A well-formed record alone, however, does not establish the trustworthiness of a physical measurement or the actuator's physical limits. The final decision is `TIMING_NOT_PHYSICALLY_QUALIFIED`; the model's 20 ms reservation and physical guard contract remain unchanged. [E05]

### 9.6.5 Supporting evidence from four earlier computational studies

Before the latest serial compilation study, the project also examined snapshot preparation, reuse of a shared rejection prefix, independent software monitoring, and batch computation. The following four comparisons are historical development results verified by reading preserved summaries, receipts, and raw JSON. Their input namespaces, reference implementations, and measurement boundaries differ. Their reduction percentages therefore cannot be compounded with the latest result into a single overall speedup. [E06]

Table 9.6-2. Supporting evidence from four earlier computational studies

| Separate study | Comparison sample and metric | Preserved result | Scope of the finding |
|---|---|---|---|
| Snapshot arithmetic preparation | 12 parents; p95 of 309 decisions per implementation | 878.190→455.888 ms, a 48.09% reduction | 0 release/path/ranking mismatches. Calls exceeding 20 ms changed from 286→276/309 |
| Rejection prefix reuse | 12 parents; p95 of 307 decisions per implementation | baseline 1054.00425, prepared 540.6465, prefix 445.67251 ms | 57.72% overall reduction, and 17.57% relative to prepared. All three implementations exceeded 20 ms in 294/307 decisions |
| Independent deadline observer | 12 planning jobs; p95 lateness after a 20 ms deadline | Synchronous wait for completion 122.259→observer 14.609 ms, an 88.05% reduction | 12/12 planners exceeded the deadline. Comparison of software signals |
| Separate batch computation optimization | Batch wall time for 24 confirmation parents and 2 workers | 19.201201→18.065442 s, a 5.915% reduction | 1 execution of each batch. No confidence interval from repeated samples; timing qualification failed |

The snapshot and prefix studies calculate p95 by pooling 309 and 307 decisions, respectively. Each has 12 independent parents. Prefix reuse reuses a geometry denial already obtained on the same prefix shared by all backup models; 1,578 reuses were recorded. Trace and path mismatches were 0, with a margin comparison tolerance of 1e-10. These data support the potential to reduce repeated arithmetic, but most calls still exceeded 20 ms, so the results do not establish timely execution qualification. [E06]

The earlier observer's 122.259 ms is the lateness of synchronous waiting based on planner completion times for the same jobs; 14.609 ms is the lateness of the independent process signal. This was not a comparison of two ways of operating a real robot. Directly comparing it with the latest observer's 10.428 ms to claim an additional improvement is also inappropriate because the inputs and execution conditions differ. Both results show that a fallback signal can be generated independently of a late planner return, while also showing that the signal remains subject to host delay. [E05], [E06]

The batch study used 66 non-overlapping parents: smoke 6, pilot 12, development 24, and confirmation 24. The normalized behavior digests of all four variants were identical. These digests compare outcomes, traces, guard verdicts, and related fields after excluding execution-time fields; they do not imply identical timing. Confirmation batch time includes startup of two subprocesses, imports, episode generation and execution, and JSON collection, but excludes source archive extraction. At the same stage, the variant optimizing only the guard took 17.044557 seconds, faster than the combined variant's 18.065442 seconds. The results therefore also do not establish that the combined optimization is always best. [E06]

Together, these records describe ways to reduce computation and the boundary of real-time qualification. Decision equivalence checks whether changing the computation preserves existing results; wall time measures how long actual calls take. Deadline checks determine whether a specified limit is exceeded, while physical qualification requires separate evidence of device receipt, braking, and the complete fallback. Keeping these four questions separate preserves both the observed speedup and the finding that timely execution remains unqualified. [E05], [E06]

<a id="chapter-10"></a>

# 10. Interpretation, levels of validation, and limitations
## 10.1 Scope of the demonstrated improvements

The demonstrated results fall into four categories. Early correction and temporal features, together with source-specific calibration, improved risk scores and surrogate costs under some conditions. In earlier synthetic control studies, adaptive temporal subdivision, plan retention, and staged speeds recovered task completions. For actual RGB-D processing, asynchronous execution improved result freshness while retaining inputs. In computation, arithmetic reuse and serial compilation reduced latency while preserving the original decisions. These findings have different comparators and evaluation conditions. [H06], [H07], [H08], [H09], [H10], [H11], [E04], [E05], [E06]

Task completion and cost need not move in the same direction. Integrated planning can perform more tasks while increasing observation, inspection, or interruption costs. A conservative selector can lower average loss by performing fewer tasks. Cost reduction is therefore not relabeled as increased productivity. Similarly, a lower risk does not establish a useful controller if it almost never starts. These tradeoffs become visible only when completion, failure, deferral, safe abort, and cost in the results chapter are considered together. [H07], [H08], [H11]

## 10.2 Bottlenecks under the current full conditions

The observation of 0 completions on known cases under the current full conditions applies to the evaluated policies and sample. A finite candidate search has neither excluded every possible path nor proved that every controller would find the task impossible. For selected rejected candidates, however, there are concrete counterexamples: a future consistent with observations, history, and motion bounds can violate the required separation along a particular fallback path. It is therefore also incorrect to attribute the current bottleneck solely to conservative numerical lower bounds. [E02], [E03], [E09]

Different causes call for different improvements.

Table 10.2-1. Bottlenecks under the current full conditions

| Type of cause | Observational or implementation evidence | What an improvement must address |
|---|---|---|
| Information lost through outer approximations of state | Multiple balls and slabs do not preserve every position and velocity correlation | Joint support that preserves validity, and stronger lower bounds |
| Omissions in finite candidate search | Departure, speed, and fallback candidates and the computational budget are limited | Expanded or redesigned candidate generation and path structures |
| Admissible physical violations | Admissible violation witnesses for the fallback of selected rejected candidates | The path, departure state, fallback destination, or justified physical capability |
| Short permission and task windows | Motion during computation, the next inspection interval, and actuator delay must be included | Joint design of the inspection schedule and complete fallback |
| Delayed actual computation | Many decisions still exceed 20 ms after optimization | Lower cost for the full serial computation and deadline management |
| Missing physical evidence | No measurements of actual actuators, objects, or the task frame | External measurement, qualification, and integrated validation |

Tasks became possible in development diagnostics that simultaneously relaxed motion, actuator, and timing conditions. This observation indicates that their combination matters. Changing assumptions without measuring the equipment's capabilities or operating domain, however, does not establish an improvement on the current benchmark. More permissions at the first inspection likewise do not guarantee subsequent dwell and return. [E02], [E10], [E11]

## 10.3 Current information, retrospective opportunities, and robust permission

A current-state oracle evaluates the case in which the present state is known exactly. Retrospective search uses the future trajectory that actually occurred to find tasks that would have been possible. Robust execution permission checks whether a specified path and fallback satisfy the conditions across possible futures consistent with the information already received and the physical envelope. These three experiments have different information and test different propositions. [A05]

Finding a task opportunity retrospectively is a useful diagnostic. It suggests that opportunities may exist which the current planner, observations, or state representation did not exploit. Recording a choice made with advance knowledge of the future as online performance, however, would introduce information leakage. Conversely, failure to robustly authorize some candidates does not imply that every task path would have failed in the realized future. [E03], [A05]

This distinction makes the goals of further research concrete. Evaluation must jointly examine which opportunities can be identified from information that actually arrives, whether both nominal motion and fallback remain valid while the decision is in force, and whether computation finishes within that interval. More accurate state prediction alone is not assumed to resolve all three conditions.

## 10.4 Current assessment against the requirements

Table 10.4-1. Current assessment against the requirements

| Requirement and recorded criterion | Validation method | Observed result and current status | Supported scope of the finding |
|---|---|---|---|
| Task feasibility under the current full conditions: known 20/400, overall 30/600 | Frozen paired rollout, full dwell, and return home at rest | Both policies achieved known 0/400; the advancement criterion was not met | Report the unsuccessful conditions and bottlenecks [E02] |
| Latest candidate advancement: known ≥ 1 | Separate pilot of 16 known cases | 0/16; formal evaluation not run | Implementation and pilot completed; productivity improvement unconfirmed [E03] |
| Consistency of synthetic complete fallback, lease, and prefix | Independent checks of raw paths, catalog, time, and epochs | Passed within the preserved scope; conditional on the physical and timing models | Software and model validation, not physical safety certification [E03] |
| v0.8 risk-only ≤ 5% | 8 candidates × 15 groups, with an error budget per fit; 184 starts required even with 0 failures | Only fixed reinterpretation and fresh passed in each of 5 fits; adaptive selection did not pass | Risk-only for the corresponding population, groups, and simulation [A04] |
| v0.9 risk, completion, and cost | Intersection test over fixed 4 candidates × 3 fits | Joint passes: 0/12 | Separate test-set improvements from acceptance results [A03] |
| v0.10 risk, service, noninferiority, and cost | 5 candidates × 3 fits; completion lower bound > .05 and degradation upper bound < .01 | Joint passes: 0/15 | Some metrics improved; the combined objective was not met [A02], [A03] |
| v0.11, the same combined criteria | 8 candidates × 3 fits, cert 1,600/fit | Joint passes: 0/24. Integrated passed risk, floor, and NI, but failed cost | Higher completion does not cancel failure of the cost gate [A03] |
| Native capture/map consistency | Corrected binary regression and 60 raw run audits | 60/60 completed and passed audit | Reproduced reset defect corrected; qualification of all writer paths remains outstanding [E04] |
| Native physical task frame | External anchors, registered support, and producer qualification | No physical anchor; task-ready metric is null | Implemented contract and blocked status [C06], [E04] |
| Actual computation within 20 ms | Held-out paired wall time and software dispatch | Exceeded in controller 230/311 and dispatch 12/12 | Observed acceleration; timely execution not achieved [E05] |
| Actual actuator response and complete response law | Independent equipment measurements, calibrated clocks, and attestation | 0 physical measurements and 0 physical authorizations | Only schema and fallback checks established [E10] |
| Software distribution and environment restoration | Exact-release CI, restoration at a new path, and hashes | Recorded Windows/Ubuntu checks passed | Distinct from reproducing the full experiments on another machine [E07] |

The validation states in this table represent different levels of evidence. Implemented means that an interface or algorithm exists. Experiment completed means that execution results exist for the specified inputs. Independent recounting uses separate evaluation code to check preserved results; it differs from external independent reproduction in which another institution or device repeats the work from the beginning. Validation for deployment in an actual environment requires the full connection across sensors, objects, clocks, and actuators. [A06], [E07]

In particular, stored fields such as `full_dwell` and `terminal_home` must be distinguished from actual completion. In the latest study of replanning during execution, these fields describe the last nominal plan's dwell and position at the horizon. They can therefore include segments never executed after an intermediate fallback. `committed=True` includes permission to brake and wait as well as to enter the task. Completion counts in this report follow the final episode outcome and independent completion verification. [E03], [A05]

## 10.5 Generalization and evaluation limitations

The synthetic environment generates observation error and motion separately and uses simple radial motion and map-error structures. These structures may favor the project's feature design. There is no evidence that they represent incorrect object associations, occlusion, object deformation, abnormal behavior, or complex 3D motion in actual sensors. Synthetic map optimization supplied with correct loop edges likewise does not measure real loop-detection performance. [H06], [H07], [A05]

Statistically, applying multiple policies and decisions to the same parent creates dependence. The hierarchical bootstrap in the early learning studies, the paired bootstrap within later fixed fitted results, research acceptance tests, and the latest small timing comparison address different scopes of uncertainty. Large frame or decision counts do not replace independent scenes or devices. Selection bias from choosing subsequent candidates after repeatedly observing development results also cannot be assumed to have been completely eliminated. [H06], [H07], [H08], [H09], [H10], [H11], [A03], [E04], [E05]

The native comparison is limited to two scenes, short clips, and two repetitions per condition. Per-map SE(3) alignment evaluates pose error within a map but partly hides coordinate discontinuities between maps. Restricting accuracy comparisons to captures valid in all five policies can exclude difficult intervals, so the comparison must be read alongside input retention and valid coverage. An image blackout differs from actual frame loss and can also affect decoding cost. [E04], [A07]

Physical and numerical guarantees are also conditional. The supervisor's lower bound is meaningful only if the actual state lies within the declared error, motion, and height bounds. Checking four actuator combinations does not automatically prove coverage of every continuous combination of delay and deceleration. A conservativeness argument in real arithmetic, floating-point safeguards, and unit tests provide different forms of evidence; a complete formal numerical proof is absent. [C01], [C02], [C05]

## 10.6 Reconciling records that appear to support different interpretations

Earlier completion rates and the current 0 completions can coexist because the models, policies, and samples differ. Current requirements are assessed under the frozen full conditions, while historical gains remain restricted to their original experimental conditions. For the same reason, earlier global alignment and the latest per-map ATE are not compared as an accuracy improvement percentage. [E02], [E04]

The small difference in recounting the early Brier scores came from probability clipping in the original scorecard versus raw probabilities in the original bootstrap. After preserving both definitions, the maximum numerical difference across 1,528 checked metric fields was approximately \(2.22\times10^{-16}\). This was neither a change in model effect nor a modification of the source data. [A01]

The research checkpoint in distribution documents is also distinguished from the latest maintenance release. Successful v0.12.2 publication and CI do not mean that every registered experiment was rerun at the latest HEAD. Where current official data terms differ from the terms recorded in an older paper, both the date and source are retained. [E07], [W02], [W11]

<a id="chapter-11"></a>

# 11. Reproducibility, registration, raw-data provenance, distribution, and restoration
## 11.1 What constitutes the same experiment?

Workcell-R distinguishes recounting source data, checking behavior from the same source code, and execution in another environment. The same CSV can yield the same fraction while latency changes with the CPU, operating system, or thread contention. Differences in execution time are also examined separately from differences in candidate selection and safety decisions. [E04], [E05], [E07]

Experimental provenance begins with code, settings, and inputs frozen before execution. The native study records ORB-SLAM3 commit `4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4`, the patch, wrapper, binary, protocol, associations, and calibration. The corrected binary's SHA-256 is `9bc91e31d628f7e6830303da18f297d3e3f39a460140d3aa00221e080b5a090c`. Linking execution records, raw outputs, evaluation, and verification of the source freeze distinguishes the 25 pre-crash runs from the 60 corrected runs and identifies the binary behind a results table. [E04], [A07]

An original byte hash compares the file itself; an LF-normalized source hash excludes line-ending differences. A behavior digest compares specified result fields and differs from the raw JSON hash. Review records produced by reserializing remote JSON are likewise distinguished from the original byte hash. An archive hash identifies the compressed file, while its internal manifest identifies the member files. [E05], [E06], [E07]

Failure history is preserved as well. The final success did not overwrite the native crash, limitations of the initial fixture, calls exceeding 20 ms, or restoration path and library problems. Where the scope of a record was reduced for distribution, the original and distributed hashes and the scope of omissions were recorded separately. [E04], [E05], [E07]

## 11.2 Published release and research registration history

The release published on 2026-11-30 is `v0.12.2` in the private repository `ReviveCoding/workcell-r`. It was published with `draft=false` and `prerelease=true`. Table 11-1 identifies the source and tag; release status is distinct from qualification of a physical product. [E07]

Table 11-1. Published release and research registration history

| Identity being recorded | Fixed value |
|---|---|
| Published source commit | `92991b9f044c79bc12691cf5df63274d834cdb90` |
| Annotated tag object | `5a50aee84b246c1b6817407ac0f32b2cd5ba5c19` |
| Original research checkpoint commit | `9dc4ba2ac5a8cff4788fda0fd302ca0b2bfc5263` |
| Source ZIP SHA-256 | `29e19e4c034815b015bc421c740d6e1222b5d4580f80e3d741e74c10f9d48c14` |
| Full portable ZIP SHA-256 | `c40d1e95e7e39d51bd8610a64bc5a96fd27d060dbfffe555b6f3fc5165a76072` |

`source/workcell-r.bundle` preserves the published source and tags; `source/workcell-research.bundle` preserves the original registrations and checkpoints. Original research commits are not treated as ancestors of the new publication main branch. The synthetic HEAD of the local review snapshot does not replace the actual published commit either; the source commit and manifest establish that identity. The original bundle preserved 22 canonical refs and 14 auxiliary roots, including HEAD and worktree HEADs, for 36 in total. Its bytes and mtime remained unchanged. [E07]

The source ZIP contains 509 files and 3,232,889 bytes, and all member hashes were verified. The 433 protected scientific code, configuration, and frozen research files match the original checkpoint. This maintenance release added no new SLAM experiment. The 56,677-byte validation ZIP contains selected validation JSON and CI records, not the complete original Git objects, raw logs, datasets, or native binaries. [E07], [A08]

## 11.3 Behavior verified by CI

Main and tag CI succeeded at the same commit. Each Python 3.13.14 environment on Windows and Ubuntu ran 230 research test cases with 9 subtests, plus 36 portability tests. The research JUnit count of 239 is 230+9 and is not counted twice. Errors, failures, and skips were 0. The 15 preflight checks and baseline verification of 28 checks and 31 files passed. Compiled kernels were also enabled. [E07]

CI checked functional consistency and dependencies. It did not rerun the native 60-run matrix or conduct physical trials. Passing on both operating systems is not interpreted as independent performance samples or a latency guarantee in another environment. [E07]

## 11.4 Full portable kit and Windows restoration

The full kit is at `E:\Project11\Workcell_R\portable\Workcell_R_20261130`, and its archive is `E:\Project11\Workcell_R\portable\Workcell_R_20261130_portable.zip`. The ZIP contains 5,890,473,923 bytes. Hashes matched for 24,736 kit files and 24,737 ZIP members including the manifest. The manifest SHA-256 is `21827d44136a870cec4c52a72ef634ba907291389225443cfaadd77ba402f8d6`. This ZIP is not a GitHub asset, so the source ZIP alone cannot restore the full environment. [E07]

Table 11-2. Full portable kit and Windows restoration

| Kit area | Preserved contents and purpose |
|---|---|
| `original/`, `checkpoint/` | Earlier packages and reports, source-data archives, failure records, and manifests |
| `source/` | Published source tree and the two types of Git bundle |
| `datasets/` | Source data for the two TUM RGB-D scenes used in the native study |
| `runtime/`, `wheels/` | Windows Python, Git, required DLLs, and wheels pinned by hash |
| `native/` | Linux workspace, dependency archive, and offline package cache |
| `provenance/` | Configuration, restoration, and integrity verification records |

Source-data verification matched the manifest, archive, and restored files at 4,879 files each. This confirms the specified preservation scope; it does not imply that every historical intermediate training state or external resource is included. [E07]

The Windows helper is run from within the kit. A short, new NTFS destination such as `D:\wc` reduces path-length problems. [E07]

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Restore-Workspace.ps1 -VerifyOnly
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Restore-Workspace.ps1 -Destination D:\wc -Research
```

The helper copies Python and Git runtimes to the destination after checking their hashes, then creates a virtual environment. Wheels are installed with `--require-hashes`, and MSVC DLLs are verified. `Use-Workspace.ps1` sets the process path and working location. Ownership handling is restricted to the repository; it neither changes global Git settings nor automatically pushes the original research history. The restored Windows runtime does not depend on the original kit path. [E07]

A complete Windows restoration using the final source passed at a new path on the same host. Original archives and frozen results were preserved. Independent reproduction on another computer was not performed. [E07]

## 11.5 Native restoration requirements and validation boundaries

The native helper requires compatible Ubuntu 22.04 Linux or WSL2 and does not provide an operating-system image. System libraries and build tools are required. Dependencies are constructed in a new prefix from 248 offline packages. CMake is configured in a new build directory, and the ORB and g2o builds using `-march=native` may require rebuilding for another CPU. [E07]

Full relocation verified 1,992 workspace entries. The counts of missing dynamic libraries and references to other project paths were both 0. The final helper assigns `0755` permissions to verified copies of micromamba and the replay binary if executable bits are lost during transfer. The focused regression for this correction passed, but the full relocation was not repeated with the final helper. No new native image replay was performed either. [E07]

If native image inputs point to the kit's `datasets/`, that location must be retained or a new path specified. This differs from the Windows runtime's independence from the kit. Hashes verify data identity; they do not guarantee CPU compatibility, latency, or physical stopping performance. The established reproducibility result is the connection between source data, code, and environment, together with restoration on the same host. [E07]

<a id="chapter-12"></a>

# 12. Future Improvements and Extensions
## 12.1 Basis for Prioritization

The priorities for subsequent research follow the bottlenecks that currently limit evidence for task completion, real-time operation, and physical deployment. P0 denotes work needed to resolve the central current questions. P1 extends the physical, integration, or methodological scope. P2 evaluates generalization and utility after sufficient candidate opportunities and measurements are available. These priorities are proposals in this report and do not amend historical preregistration conditions.

Verified improvements are reported in Chapter 9; directions that remain unverified are presented here. Expected effects are not converted into performance claims. New completion, risk-bound, and equipment-deadline targets must be defined separately in subsequent protocols.

## 12.2 Measuring Physical Response and End-to-End Timing

The most direct evidence gap is measurement from actual command issuance through delivery, application, braking onset, and stopping. Each event needs to be recorded on a common calibrated clock and linked to device identity, load, temperature, power state, and the complete speed trace. Accuracy in regressing mean delay or mean deceleration cannot establish a bound on the full response law. Validation must therefore include operating conditions outside the model and missing measurements. [E05], [E10], [C05]

With these measurements, the potential to replace globally broad actuator combinations with bounds specific to a device and operating region can be evaluated. The validity of narrower bounds must be established through external authorization evidence and independent device and session evaluation. Their benefit remains a hypothesis. Completion gains under synthetic mock authorization must not be reported as physical-equipment results.

Real-time behavior must be measured at each boundary: observation acquisition, state construction, candidate generation and ranking, supervision, revalidation immediately before release, software dispatch, and physical delivery. The next optimization effort should first profile costly components, then test whether reducing duplicate work, using incremental computation, and terminating within a deadline preserve semantics on a new holdout. The speedup from the current serial optimization does not establish that the 20 ms target will be met. [E05], [E06]

## 12.3 Control That Preserves Authorization Across the Complete Interval

Under unchanged current conditions, research is needed to jointly design the departure state, task trajectory, retreat destination, and next inspection time. Some rejected candidates admit actual separation violations, so improving only the lower bound for the same path may be insufficient. Possible directions include changing the resting state before task entry and the retreat trajectory, or constructing candidates that maintain a feasible recovery path during task execution. [E03], [E09]

On the information side, joint support that preserves correlations among position, velocity, geometry, and map error may reduce information lost through outer approximation. A tighter set must still contain the actual physical state. Evaluation should combine analytic cases, comparisons with separate optimization methods, numerical safeguards, counts of newly authorized paths, completions and violations, and time and memory cost. Whether a better lower bound increases completion must be tested as a separate hypothesis. [C01], [C02]

Mode supervision that distinguishes a narrow normal operating region from a broad fault region is another possible direction. It requires online-observable transition evidence, a maximum detection delay, and a complete retreat valid throughout the transition. This differs from lowering obstacle bounds without evidence. Boundary approaches, late detection, false positives, and missed detections should be evaluated as separate stress conditions.

## 12.4 Connecting Real Recordings to Physical Tasks

The native path should first broaden producer qualification by auditing reset, relocalization, map-merge, and concurrent-writer paths for the registered executable. Synchronized RGB, depth, and object detections can then be combined with an independent physical anchor, pose and coordinate transformations, and geometry support. Offline ground-truth alignment must not serve as online coordinate evidence. [C06], [E04]

Geometry correction should be evaluated using real detector candidates and residuals, 3D occupancy inclusion rates and volumes, unnecessary interruptions, and incorrect authorizations. Health prediction likewise requires comparison of the original PHT model with the current simple regression baseline under identical inputs and budgets. Both integrations must maintain the distinction between prediction performance and execution authority. Results reported in other papers must not be transferred to Workcell-R. [C05], [W09], [W10]

## 12.5 Selection, Observation, and Generalization

The evaluated policies under the current global conditions did not achieve task completion in known-condition cases. The utility of selectors predicting cost and completion, or of query-value models, can be evaluated meaningfully only after sufficient feasible candidates are available. The candidate set, information access, query delay, loss function, and model-selection procedure should be fixed, with training, selection, calibration, certification, and final evaluation separated. Retaining a response-wait-matched comparison distinguishes the benefit of new information from the effect of delay alone. [D12], [C04]

Scalability research begins by expanding independent scenes, devices, objects, and tasks. Differences between measured and synthetic distributions should be documented, with device, temporal, and environment holdouts, as well as noise, clock, and fault stress tests. Latency, peak memory, and throughput should also be measured against the numbers of inputs, candidates, observations, actuator combinations, and time cells. A bound on cache entries or timing on a single host does not establish this scalability.

## 12.6 Follow-up Work Tables

### Issues Resolvable Through Evidence Retrieval

Table 12.6-1. Issues resolvable through evidence retrieval

| Priority and item | Required verification | Affected scope |
|---|---|---|
| P0: original conversations and early history | Recover complete exports of the two conversations and the initial objectives and design records for v0.1-v0.5 | Motivation and lineage in Chapters 1-3; these records do not override current raw evidence |
| P0: v0.9 registration and splits | Directly compare protocol and source hashes with training, selection, calibration, and certification IDs in the original archive | Leakage and reproducibility scope in Chapters 4, 8, and 11 |
| P0: runtime environment information | Run-specific CPU, power mode, cores and threads, affinity, load, and memory records | Computation comparisons and portability in Chapters 7, 9.6, and 11 |
| P0: material access | Confirm the availability and permissions for the private repository, original data, and executables | External reproducibility in Chapter 11 and the appendices |
| P1: authorship, publication, and usage conditions | First-party code license, distribution notices, and exact version and status of the ABC manuscript | Document information and Chapters 3, 4, and 11 |
| P1: complete case inputs and early models | Original future-coordinate inputs absent from some robot traces, and availability of early fitted models | Case reconstruction and model reruns; missing information must not be filled by inference |

### Issues Requiring Further Experiments or Implementation

Table 12.6-2. Issues requiring further experiments or implementation

| Priority and direction | Prerequisites | Verification method and status of expected benefit |
|---|---|---|
| P0: physical response and delivery time | Common clock, identified devices and operating regions, and raw speed traces | Device and session holdouts and out-of-region conditions; the utility of a narrower envelope is unverified |
| P0: control opportunities across the complete interval | Joint path, departure, retreat, and inspection design under unchanged global conditions | New pilot followed by configuration freezing and formal evaluation; preserve dwell, deadline, and clearance |
| P0: computation deadlines | Profiling of all execution boundaries; semantics-preserving incremental work and duplicate-work reduction | New held-out parents, decision and margin equivalence, and full elapsed time; meeting 20 ms is unestablished |
| P1: mode-transition supervision | Online mode evidence, maximum detection delay, and complete retreat during transitions | Stress tests for boundaries, late detection, false positives, and misses; distinguish from arbitrary relaxation of physical bounds |
| P1: joint support and numerical lower bounds | Correlation structure, actual containment, and rounding justification | Analytic comparisons and measurements of new authorizations, completions, violations, computation, and memory |
| P1: full native qualification and object integration | All writer paths, independent anchor, and synchronized object and pose support | New scenes and fault conditions, atomicity and stale-result handling, occupancy inclusion, and physical closed-loop evaluation |
| P1: transfer of PHT and geometry correction | Original models, inputs, checkpoints, external materials, and equal-budget baselines | Device and detector evaluation that separates prediction from physical authorization evidence |
| P2: selection and query value | Sufficient feasible candidates; fixed loss, information access, and delay; separated stages | Joint evaluation of cost, completion, risk, and time, with response-wait controls |
| P2: generalization and scalability | More independent scenes, devices, objects, and tasks | Group and temporal holdouts, and latency, RSS, and throughput by input scale |
| P2: reproduction on another machine and external replication | A clean machine and original kit, source, and data, with native rebuilds where required | Distinguish functional checks, recomputation of preserved results, and reruns of registered experiments |

<a id="chapter-13"></a>

# 13. Conclusions
Workcell-R developed from a study of how to correct observations into a system investigating whether the resulting information is sufficient to authorize task entry, execution, and return. Its implementation separates capture, arrival, and interpretation times; validity epochs for maps and coordinates; possible physical state sets; complete retreat; and execution-permit timing. The project has established prediction, selection, and planning results under bounded synthetic conditions, improved freshness in real RGB-D processing, reduced computation with preserved decisions, and a traceable research infrastructure. [H06], [H07], [H08], [H09], [H10], [H11], [C01], [C02], [C03], [C04], [C05], [C06], [C07], [E04], [E05], [E06], [E07]

Of the original objectives, explicitly representing and testing the connection between observation, decision, and execution is supported by the implementation and preserved experiments. Planning that increases task completion was also effective under earlier conditions. However, productivity has not been established in the known-condition evaluation cases under the current global conditions, and actual decision computation does not meet the 20 ms requirement. Physical validation connecting real actuators, object geometry, and task coordinates remains outstanding. [E02], [E03], [E05], [E10]

A central research finding is that accurate information, the existence of a task opportunity in hindsight, and the ability to authorize a complete retreat using currently available evidence are different propositions. Keeping them separate makes it possible to investigate failure through state representation, trajectory structure, physical capability, authorization windows, and computation delay, rather than attributing every failure to prediction error. Further work should retain these distinctions and extend the current conditional results through physical measurement, planning and recovery over the complete execution interval, and evaluation across sufficiently independent environments.

<a id="references"></a>

# References and Supporting Evidence
Project documents and source code are cited with a distinction between the release tag and the registered source of each experiment. GitHub materials linked below require repository access. Relative paths inside the supporting ZIP are resolved from its extracted root. Original archives, datasets, and native dependencies are not included in the small report-support ZIP.

## Original Project Sources and Review Ledgers

Table R-1. Original project sources and review ledgers

| ID | Material and role | Exact original or included location |
|---|---|---|
| [E01] | Project overview and results index | `README.md`; `docs/RESULTS_INDEX.md` |
| [E02] | Frozen global benchmark and development counterfactual | `docs/BASELINE_FACTS.md`; `configs/frozen_v12_global_g2.json`; `baselines/v0.12_g2_extended/reports/Workcell_R_v12_G2_Extended_Experiment_Report_KO.md`; `baselines/v0.12_g2_extended/results/g2_feasibility_formal/feasibility_rows.csv` |
| [E03] | Causal control and admissible obstruction witnesses | `docs/CONTINUATION_CONTROL_20261130.md`; `experiments/receipts/continuation-control-1841-receipt.json`; `experiments/receipts/continuation-control-1841-independent.json`; `experiments/receipts/continuation-control-1841-obstruction-independent.json`; `experiments/receipts/continuation-control-1841-obstruction-attempts.json` |
| [E04] | Corrected native RGB-D matrix | `docs/NATIVE_CONTINUATION_20261130.md`; `docs/NATIVE_CONTINUATION_RESULTS_20261130.json` |
| [E05] | Held-out serial timing and software watchdog | `experiments/CONTINUATION_TIMING.md`; `experiments/receipts/continuation-timing-v2.json`; `experiments/registrations/continuation-timing-v2.json` |
| [E06] | Secondary prepared/prefix/watchdog/batch timing readback | `review/secondary_timing_readback.json` |
| [E07] | Published release and portability readback | `evidence/readback_published_release_receipt.json`; `evidence/readback_portability_validation.json`; `evidence/readback_portable_archive_receipt.json` |
| [E08] | Claim boundaries and current research plan | `docs/CLAIM_BOUNDARIES.md`; `docs/NEXT_RESEARCH_PLAN.md` |
| [E09] | Registered snapshot viability abstraction | `experiments/GLOBAL_VIABILITY_V2.md`; `experiments/receipts/global-viability-v2.json` |
| [E10] | Actuator fixture, integration and full-episode study | `experiments/ACTUATOR_FULL_EPISODE.md`; `experiments/receipts/actuator-qualification-hardening-v1.json`; `experiments/receipts/actuator-full-episode-integration-v1.json`; `experiments/receipts/actuator-full-episode-v2.json` |
| [E11] | Known-parent first-rejection attribution | `experiments/MARGIN_ATTRIBUTION.md`; `experiments/receipts/g2-known-margin-attribution-v1.json` |
| [E12] | Retained invalidated actuator attempts | `experiments/receipts/actuator-full-episode-b2b-pilot-invalidation.json`; `experiments/receipts/actuator-full-episode-study-v1-invalidation.json` |
| [H06] | Workcell_R_Initial_Results_KO.md | `evidence/library/Workcell_R_Initial_Results_KO.md` |
| [H07] | Workcell_R_v07_Improvement_Report_KO.md | `evidence/library/Workcell_R_v07_Improvement_Report_KO.md` |
| [H08] | Workcell_R_v08_Development_Report_KO.md | `evidence/library/Workcell_R_v08_Development_Report_KO.md` |
| [H09] | Workcell_R_v09_Development_Report_KO_2026-11-26.md | `evidence/library/Workcell_R_v09_Development_Report_KO_2026-11-26.md` |
| [H10] | Workcell_R_v10_Improvement_Verification_KO.md | `evidence/library/Workcell_R_v10_Improvement_Verification_KO.md` |
| [H11] | Workcell_R_v11_Development_Verification_KO.md | `evidence/library/Workcell_R_v11_Development_Verification_KO.md` |
| [D12] | Workcell_R_v12_Development_Design_KO.md | `evidence/library/Workcell_R_v12_Development_Design_KO.md` |
| [D13] | Workcell_R_v12_G0-G2_Execution_Report_KO.md | `evidence/library/Project/Workcell_R_v12_G0-G2_Execution_Report_KO.md` |
| [A01] | Early prediction/coverage/spatial recount | `review/early_evidence_recount.json` |
| [A02] | v0.10/v0.11 and frozen baseline raw row audit | `review/preserved_rows_audit.json` |
| [A03] | v0.9 final outcomes and historical queries/CI/certificates | `review/historical_supplement.json` |
| [A04] | v0.8 source/split/label/cost audit | `review/v08_preserved_audit.json` |
| [A05] | Control experiment registry and evidence | `review/experiment_evidence.json` |
| [A06] | Methods implementation evidence: 97 claims / 49 files | `review/methods_evidence.json` |
| [A07] | Native technical/source/metric review | `review/native_related_work.md` |
| [A09] | Illustrative preserved raw cases | `review/representative_cases.json` |
| [A11] | Secondary remote control and actuator readback | `review/remote_raw_readback.json` |
| [A08] | Inventory of 509 tracked source files | `evidence/source_inventory.json` |
| [C01] | Causal state bounds and geometry | `src/workcell_r_v12/state_bounds.py`; `src/workcell_r_v10/state_bounds.py`; `src/workcell_r_v12/geometry.py` |
| [C02] | Motion, continuous guard and permit contract | `src/workcell_r_v12/supervisor.py`; `src/workcell_r_v12/contracts.py`; `src/workcell_r_v08/physics.py`; `src/workcell_r_v08/runtime.py` |
| [C03] | Planner and causal continuation | `src/workcell_r_v12/planning.py`; `src/workcell_r_v12/controller.py`; `src/workcell_r_v12/priority_control.py`; `src/workcell_r_v12/continuation_control.py` |
| [C04] | Selection, query and research acceptance | `src/workcell_r_v12/selection.py`; `src/workcell_r_v12/querying.py`; `src/workcell_r_v10/certification.py`; `src/workcell_r_v09/certification_v09.py` |
| [C05] | Specialty and actuator/geometry contracts | `src/workcell_r_v12/specialty.py`; `src/workcell_r_v12/specialty_bridge.py`; `src/workcell_r_v12/actuator_qualification.py` |
| [C06] | Native pose and frame contracts | `src/workcell_r_v12/real_slam/publication.py`; `src/workcell_r_v12/real_slam/registration.py`; `src/workcell_r_v10/real_slam/contracts.py`; `src/workcell_r_v12/real_slam/native_study.py`; `src/workcell_r_v12/real_slam/native_audit.py`; `src/workcell_r_v09/real_slam/benchmark.py` |
| [C07] | Compiled arithmetic and timing observers | `experiments/continuation_kernels.py`; `experiments/priority_kernels.py`; `experiments/run_continuation_timing.py`; `experiments/test_priority_timing.py` |

Detailed original and archive-member hashes are recorded in `evidence/source_catalog.json` and the individual audit JSON files. Preserved remote receipts were reserialized from the JSON read back from the source and are not claimed to have the same byte hashes as the original files.

## Original Papers and Official Sources

[W01] Carlos Campos, Richard Elvira, Juan J. Gómez Rodríguez, José M. M. Montiel, Juan D. Tardós. ORB-SLAM3: An Accurate Open-Source Library for Visual, Visual-Inertial and Multi-Map SLAM. 2021. DOI: 10.1109/TRO.2021.3075644.

[W02] Jürgen Sturm, Nikolas Engelhard, Felix Endres, Wolfram Burgard, Daniel Cremers. A Benchmark for the Evaluation of RGB-D SLAM Systems. 2012.

[W03] Kim Peter Wabersich, Melanie N. Zeilinger. A predictive safety filter for learning-based control of constrained nonlinear dynamical systems. 2021. DOI: 10.1016/j.automatica.2021.109597.

[W04] Stanley Bak, Ashley Greer, Sayan Mitra. Hybrid Cyberphysical System Verification with Simplex Using Discrete Abstractions. 2010. DOI: 10.1109/RTAS.2010.27.

[W05] Zain Alabedeen Ali, Konstantin Yakovlev. Safe Interval Path Planning with Kinodynamic Constraints. 2023. DOI: 10.1609/aaai.v37i10.26453.

[W06] Alexandre Donzé, Oded Maler. Robust Satisfaction of Temporal Logic over Real-Valued Signals. 2010. DOI: 10.1007/978-3-642-15297-9_9.

[W07] Francesca Cairoli, Tom Kuipers, Luca Bortolussi, Nicola Paoletti. Conformal quantitative predictive monitoring of stochastic systems with conditional validity. 2025. DOI: 10.1016/j.nahs.2025.101606.

[W08] Anastasios N. Angelopoulos, Stephen Bates. A Gentle Introduction to Conformal Prediction and Distribution-Free Uncertainty Quantification. 2021. arXiv v6, 2022-12-07.

[W09] Jinwoo Bae, Zhimin Xi. Learning of physical health timestep using the LSTM network for remaining useful life estimation. 2022. DOI: 10.1016/j.ress.2022.108717.

[W10] Jinwoo Bae, Zhimin Xi. Probability-Based Bounding Box with Confident Object Localization for Autonomous Navigation. 2024. DOI: 10.1115/DETC2024-143485.

[W11] Computer Vision Group, Technical University of Munich. RGB-D SLAM Dataset and Benchmark. Current official page, accessed 2026-11-30.

[W12] UZ-SLAMLab. ORB-SLAM3 official repository and README. Current official page, accessed 2026-11-30.

[W13] OpenCV project. License. Current official page, accessed 2026-11-30.

The current official TUM dataset page specifies CC BY 4.0 for the data and BSD-2-Clause for accompanying source code. The 2012 paper records CC BY 3.0 at that time. ORB-SLAM3 uses GPLv3. For the OpenCV 4.13.0 version used here, the Apache 2 notice applicable to versions 4.5.0 and later was confirmed. This does not mean that review of all transitive-dependency notices in the actual package is complete. The distribution license for Workcell-R itself and the status of the ABC manuscript remain follow-up items. [W02], [W11], [W12], [W13]

## Reference Links

[E01]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/README.md
[E02]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/docs/BASELINE_FACTS.md
[E03]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/docs/CONTINUATION_CONTROL_20261130.md
[E04]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/docs/NATIVE_CONTINUATION_20261130.md
[E05]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/experiments/CONTINUATION_TIMING.md
[E06]: review/secondary_timing_readback.json
[E07]: https://github.com/ReviveCoding/workcell-r/releases/tag/v0.12.2
[E08]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/docs/CLAIM_BOUNDARIES.md
[E09]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/experiments/GLOBAL_VIABILITY_V2.md
[E10]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/experiments/ACTUATOR_FULL_EPISODE.md
[E11]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/experiments/MARGIN_ATTRIBUTION.md
[E12]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/experiments/receipts/actuator-full-episode-b2b-pilot-invalidation.json
[H06]: evidence/library/Workcell_R_Initial_Results_KO.md
[H07]: evidence/library/Workcell_R_v07_Improvement_Report_KO.md
[H08]: evidence/library/Workcell_R_v08_Development_Report_KO.md
[H09]: evidence/library/Workcell_R_v09_Development_Report_KO_2026-11-26.md
[H10]: evidence/library/Workcell_R_v10_Improvement_Verification_KO.md
[H11]: evidence/library/Workcell_R_v11_Development_Verification_KO.md
[D12]: evidence/library/Workcell_R_v12_Development_Design_KO.md
[D13]: evidence/library/Project/Workcell_R_v12_G0-G2_Execution_Report_KO.md
[A01]: review/early_evidence_recount.json
[A02]: review/preserved_rows_audit.json
[A03]: review/historical_supplement.json
[A04]: review/v08_preserved_audit.json
[A05]: review/experiment_evidence.json
[A06]: review/methods_evidence.json
[A07]: review/native_related_work.md
[A09]: review/representative_cases.json
[A11]: review/remote_raw_readback.json
[A08]: evidence/source_inventory.json
[C01]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/src/workcell_r_v12/state_bounds.py
[C02]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/src/workcell_r_v12/supervisor.py
[C03]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/src/workcell_r_v12/planning.py
[C04]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/src/workcell_r_v12/selection.py
[C05]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/src/workcell_r_v12/specialty.py
[C06]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/src/workcell_r_v12/real_slam/publication.py
[C07]: https://github.com/ReviveCoding/workcell-r/blob/v0.12.2/experiments/continuation_kernels.py
[W01]: https://arxiv.org/html/2007.11898v2
[W02]: https://cvg.cit.tum.de/_media/spezial/bib/sturm12iros.pdf
[W03]: https://arxiv.org/html/1812.05506v4
[W04]: https://mitras.ece.illinois.edu/research/2010/rtas_2010_simplex.pdf
[W05]: https://arxiv.org/abs/2302.00776
[W06]: https://www-verimag.imag.fr/~maler/Papers/sensiform.pdf
[W07]: https://kclpure.kcl.ac.uk/ws/files/339661157/1-s2.0-S1751570X25000329-main.pdf
[W09]: https://www.researchwithrutgers.org/en/publications/learning-of-physical-health-timestep-using-the-lstm-network-for-r/
[W10]: https://www.researchwithrutgers.org/en/publications/probability-based-bounding-box-with-confident-object-localization/
[W11]: https://cvg.cit.tum.de/data/datasets/rgbd-dataset
[W12]: https://github.com/UZ-SLAMLab/ORB_SLAM3
[W13]: https://opencv.org/license/
[W08]: https://arxiv.org/abs/2107.07511

<a id="appendix-a"></a>

# Appendix A. Quantitative Claims and Comparison Conditions
This ledger preserves the baseline value, candidate value, absolute difference, and relative change for 29 principal comparisons. The main text interprets these values; the table is a reference for accurate reuse. Relative change is 100×(candidate−baseline)/baseline. Absolute differences between rates are expressed in pp; the corresponding differences in the stored JSON use proportions on [0,1]. Only existing 95% intervals are reproduced. No new bootstrap was performed. In particular, the early v0.6 Brier point estimate and bootstrap use different clipping definitions.

## A. Early Prediction and Calibration

Table A-1. A. Early prediction and calibration

| ID and comparison | Sample and metric | Baseline → candidate | Absolute difference and relative change | Variability, scope, and evidence |
|---|---|---|---|---|
| Q01 v0.6 joint observation and motion shift | 5 fits, 20,000 parents; Brier | 0.119154→0.105004 | -0.014150 score; -11.88% | Brier CI uses raw p; the scorecard uses clipping. This is not an isolated architecture comparison with equal supervision and computation budgets. Preserved 95% CI [-0.020615, -0.009041]. [H06], [A01] |
| Q02 v0.6 joint observation and motion shift | 5 fits, 20,000 parents; mean loss | 0.934600→0.843650 | -0.090950 loss; -9.73% | Brier CI uses raw p; the scorecard uses clipping. This is not an isolated architecture comparison with equal supervision and computation budgets. Preserved 95% CI [-0.15936, -0.0323]. [H06], [A01] |
| Q03 v0.6 joint observation and motion shift | 5 fits, 20,000 parents; success rate over the action interval | 37.4150%→40.1450% (7483→8029) | +2.7300pp; +7.30% | Failures over all parents: 325→258. The ID-condition success rate decreases by 0.84pp, so success does not improve in every condition. [H06], [A01] |
| Q04 v0.6 joint observation and motion shift, with identical auxiliary information | 5 fits, 20,000 parents; mean loss | 0.863500→0.950950 | +0.087450 loss; +10.13% | Cost worsens. Evidence is insufficient to establish superiority of mean decomposition. Preserved 95% CI [0.0518, 0.1222]. [H06], [A01] |
| Q05 v0.7 joint observation and motion shift | 5 fits, 10,000 parents; mean loss | 1.031700→0.819000 | -0.212700 loss; -20.62% | Same predictor and label budget. Successes: 4,300→3,539; failures: 243→91. Lower cost trades off against lower completion. Preserved 95% CI [-0.300202, -0.128595]. [H07], [A01] |
| Q06 v0.7 joint observation and motion shift | 5 fits, 10,000 parents; Brier | 0.108569→0.099811 | -0.008759 score; -8.07% | Adaptation uses labels from a known source; this does not establish a guarantee for unseen OOD conditions. [H07], [A01] |
| Q07 v0.7 spatial and observation selection, nominal | 5 fits, 10,000 parents; mean loss | 1.092700→0.927440 | -0.165260 loss; -15.12% | CI is in loss units and uses the original run→map-world→parent hierarchical bootstrap. The cost-difference CI against always reinterpreting includes 0. Success is lower than fresh. Preserved 95% CI [-0.220629, -0.109591]. [H07], [A01] |
| Q08 v0.7 spatial and observation selection, joint_shift | 5 fits, 10,000 parents; mean loss | 1.062900→0.907495 | -0.155405 loss; -14.62% | CI is in loss units and uses the original run→map-world→parent hierarchical bootstrap. The cost-difference CI against always reinterpreting includes 0. Success is lower than fresh. Preserved 95% CI [-0.226904, -0.09582]. [H07], [A01] |

## A. Synthetic Task Control

Table A-2. A. Synthetic task control

| ID and comparison | Sample and metric | Baseline → candidate | Absolute difference and relative change | Variability, scope, and evidence |
|---|---|---|---|---|
| Q09 v0.8 risk-timed inspection | 6,000 known parents; completion rate | 5.4500%→5.5667% (327→334) | +0.1167pp; +2.14% | 327→334, an increase of 7 cases. This adaptive policy did not pass the risk-only certification used at the time. [H08], [A04] |
| Q10 v0.8 observation and inspection selection cost | 6,000 known parents; mean loss | 1.392464→0.969849 | -0.422616 loss; -30.35% | Completions: 279→334; failures: 0/6,000 in both arms. Limited to a single backup and the earlier motion conditions. [H08], [A04] |
| Q11 v0.9 fixed→adaptive time-cell partitioning | 2,400 known parents; completion rate | 3.1250%→4.5000% (75→108) | +1.3750pp; +44.00% | Paired gains: 33; losses: 0. 3 fits. Comparisons are within the same parents. Distinct from changing the monitor period. [H09], [A03] |
| Q12 v0.9 motion-forecast-based waiting | 2,400 known parents; completion rate | 4.5000%→6.6250% (108→159) | +2.1250pp; +47.22% | Gains: 57; losses: 6. Mean loss increases from 1.145226→1.178178. [H09], [A03] |
| Q13 v0.9 bounded reapproach | 2,400 known parents; completion rate | 6.0833%→7.4583% (146→179) | +1.3750pp; +22.60% | Gains: 33; losses: 0. Mean loss: 1.182027→1.179745. [H09], [A03] |
| Q14 v0.10 speed-aware adaptive time-cell partitioning | 1,800 known parents; completion rate | 2.8889%→4.8333% (52→87) | +1.9444pp; +67.31% | CI is in pp and uses a fixed run×domain paired bootstrap. Gains: 35; losses: 0. 3 fits. This does not apply retroactively to the current global conditions. Preserved 95% CI [1.3333, 2.6111]. [H10], [A02] |
| Q15 v0.10 negative result for the new schedule | 1,800 known parents; completion rate | 7.8333%→5.6111% (141→101) | -2.2222pp; -28.37% | CI is in pp and uses a fixed run×domain paired bootstrap. Completion decreases. Gains: 5; losses: 45. Preserved 95% CI [-3.0, -1.5]. [H10], [A02] |
| Q16 v0.11 integrated planning: completion | 1,200 known parents; completion rate | 7.2500%→11.6667% (87→140) | +4.4167pp; +60.92% | CI is in pp. Gains: 62; losses: 9. Cost increases and the joint gate fails. Preserved 95% CI [3.1646, 5.75]. [H11], [A02], [A03] |
| Q17 v0.11 integrated planning: cost | 1,200 known parents; mean loss | 1.182685→1.231430 | +0.048745 loss; +4.12% | Cost increases alongside completion. The two changes are not combined into a single baseline-relative benefit. Preserved 95% CI [0.036451, 0.060082]. [H11], [A02], [A03] |
| Q18 v0.11 paired-selector cost | 1,200 known parents; mean loss | 1.182685→1.062700 | -0.119985 loss; -10.15% | Completions increase from 87→94, but the 95% CI for the difference is [−0.41875,+1.7500]pp. Completion superiority is unestablished. Preserved 95% CI [-0.1303671, -0.1095757]. [H11], [A02], [A03] |

## A. Auxiliary Prediction Fixture

Table A-3. A. Auxiliary prediction fixture

| ID and comparison | Sample and metric | Baseline → candidate | Absolute difference and relative change | Variability, scope, and evidence |
|---|---|---|---|---|
| Q19 causal health-history features | 8 synthetic devices,16 sessions,128 test commands; command-to-braking-onset MAE | 2.756 ms→1.504 ms | -1.251702 ms; -45.42% | Synthetic fixture, not the original PHT-LSTM. Joint session coverage: 0.875→0.8125; physical authorizations: 0. [E10] |
| Q20 causal health-history features | 8 synthetic devices,16 sessions,128 test commands; mean-deceleration MAE | 0.148809→0.077328 | -0.071481 m/s²; -48.04% | Synthetic fixture, not the original PHT-LSTM. Joint session coverage: 0.875→0.8125; physical authorizations: 0. [E10] |

## A. Native RGB-D

Table A-4. A. Native RGB-D

| ID and comparison | Sample and metric | Baseline → candidate | Absolute difference and relative change | Variability, scope, and evidence |
|---|---|---|---|---|
| Q21 synchronous FIFO→asynchronous FIFO | 2 scenes,12 paired runs,4,800 decisions/arm; fresh-valid | 64.2708%→94.3125% (3085→4527) | +30.0417pp; +46.74% | Freshness improves in 10/12 conditions, with 2 ties. Both retain all 7,026 inputs and produce 6,662 valid results. This is not a formal significance test. [E04] |
| Q22 synchronous FIFO→asynchronous FIFO | 12 paired runs; median of each run's p95; publication age | 404.240 ms→49.472 ms | -354.768092 ms; -87.76% | Improvement in 12/12 conditions. Shared host. This is not interpreted as faster tracker computation or improved localization accuracy. [E04] |
| Q23 synchronous latest→asynchronous FIFO | 7,026 inputs/arm; valid input coverage | 89.0976%→94.8192% (6260→6662) | +5.7216pp; +6.42% | Dropped inputs: 392→0; valid results: 6,260→6,662. Fresh-valid decreases from 94.4375→94.3125%, a reduction of 0.125pp. [E04] |
| Q24 asynchronous latest→fresh-gap | 4,800 decisions/arm; fresh-valid | 94.5208%→94.6042% (4537→4541) | +0.0833pp; +0.09% | Net increase of 4 decisions; dropped inputs: 5→20. Evidence is insufficient to identify a universally optimal policy. [E04] |

## A. Computation and Timing

Table A-5. A. Computation and timing

| ID and comparison | Sample and metric | Baseline → candidate | Absolute difference and relative change | Variability, scope, and evidence |
|---|---|---|---|---|
| Q25 Prepared→serial compiled arithmetic | 12 held-out parents,311 paired decisions; warm controller p50 | 149.498 ms→92.596 ms | -56.902100 ms; -38.06% | All paired decisions, paths, and fallbacks match; maximum margin difference: 0m. Warmup of 0.824923s is separate. No CI is provided. [E05] |
| Q26 Prepared→serial compiled arithmetic | 12 held-out parents,311 paired decisions; warm controller p95 | 216.536 ms→143.768 ms | -72.768950 ms; -33.61% | All paired decisions, paths, and fallbacks match; maximum margin difference: 0m. Warmup of 0.824923s is separate. No CI is provided. [E05] |
| Q27 Prepared→serial compiled arithmetic | 12 held-out parents,311 paired decisions; warm controller p99 | 252.823 ms→165.697 ms | -87.126100 ms; -34.46% | All paired decisions, paths, and fallbacks match; maximum margin difference: 0m. Warmup of 0.824923s is separate. No CI is provided. [E05] |
| Q28 Prepared→serial compiled arithmetic | 311 paired decisions,12 parents; fraction exceeding 20ms | 80.3859%→73.9550% (250→230) | -6.4309pp; -8.00% | 230/311 decisions still exceed the limit after optimization. Hard real-time requirements are unmet. [E05] |
| Q29 sensor→software dispatch | 12 paired calls; p95 | 98.263 ms→65.041 ms | -33.221800 ms; -33.81% | All 12/12 calls in each arm exceed 20ms; timely modeled permits: 0/12. Physical receipt and braking are not included. [E05] |

# Appendix B. Implementation and Raw Evidence Traceability

This appendix connects the conceptual terms in the report to actual implementation identifiers. Functions, line ranges, original SHA values, and excerpt SHA values appear in the 97 entries of the included `review/methods_evidence.json`. The 27 control, data, and diagnostic studies are cataloged in `review/experiment_evidence.json`. 14 preserved raw cases are traceable through `review/representative_cases.json`. These identifiers do not replace the names of technical concepts. [A05], [A06], [A09]

Table B-1. Appendix B. Implementation and raw evidence traceability

| Claim group | Principal original evidence | Aggregation and verification link | Scope at report preparation |
|---|---|---|---|
| Early features, calibration, and cost | Preregistrations, NPZ predictions, and pooled CSVs in the original ZIPs | [A01]: 1,020 run-metric rows, 204 pooled risk rows, and 20 spatial rows | No model retraining; original bootstrap results retained |
| Historical control completion and cost | Locked test CSVs, protocols, and certificates for each version | [A02], [A03], [A04]: parent pairing, source pins, and recomputed labels and costs | Complete v0.9 splits were not reverified |
| State, guard, lease, and selection implementation | 49 core source files and 97 code-evidence entries | [A06]: symbols, line ranges, and raw and excerpt SHA values | Function existence is distinguished from a successful execution check |
| Failure and counterfactuals under current global conditions | Frozen rows, configuration, and verification | [E02], [A02], [A05] | Development results under changed conditions are not transferred to the main performance claim |
| Replanning during execution and collision witnesses | Registered commit, receipts, raw gzip, and separate arithmetic checks | [E03], [A09] | 48 selected candidates; conditional on the model clock |
| Native freshness and reset | Registered protocol, executable and patch hashes, raw CSVs, immutable packets, and evaluation | [E04], [A07] | Two scenes, shared host, and per-map gauge |
| Serial timing and watchdog | Registered v2, qualification summary, decision CSV, and readback | [E05] | Warm execution on 12 parents and 311 decisions; physical measurements: 0 |
| Release, relocation, and recovery | Published release receipt, portability validation, and portable archive receipt | [E07] and readback JSON | New path on the original host; no replay on another machine |

The detailed ledgers preserve the relationship between 509 files in the latest source tree and the released source. A registered experiment may use a different code version from the latest release, so reruns must first follow the source lock in the relevant protocol. The presence of code is distinct from validation of its functionality on a complete physical system. [A08], [E07]

# Appendix C. Additional Technical Evidence and Reproduction Procedures

## C.1 Detailed Design and Data Supplements

Table C-1. C.1. Detailed design and data supplements

| Included document | Preserved detail | Corresponding main text |
|---|---|---|
| `review/methods_architecture.md` | Equations and implementation conditions for state, geometry, lease, selection, adapter, qualification, and native interfaces | Chapters 5-7 |
| `review/data_experiments.md` | Detailed tables for generators, features, splits, seeds, source pins, costs, certification, and control studies | Chapters 4, 8, and 9 |
| `review/native_related_work.md` | Native clocks, queues, maps, denominators, executable hashes, and links to earlier studies and literature | Chapters 3, 9.5, and 11 |
| `review/secondary_timing_readback.json` | Raw readback, recomputation, and measurement boundaries for four earlier timing comparisons | Section 9.6 |

These documents are detailed technical review records prepared before the report and should be read using the terminology and conditions established in the main text. They are linked as supplements to support reuse of data-generation and verification evidence. They do not substitute for reporting the principal results or failures in the main text.

## C.2 Recomputation From Preserved Results

Run the following commands in a separate working copy containing the original ZIPs and a source checkout. ZIP filenames, original SHA values, and access links are recorded in `evidence/source_catalog.json`. Python and NumPy are required; the commands do not execute model pickles. They do not perform new training, simulation, native replay, or bootstrapping.

```text
python review/recount_early_evidence.py
python review/audit_preserved_rows.py
python review/audit_historical_supplement.py
python review/audit_v08_preserved.py
python review/build_claims_table.py
```

The recomputation scripts read the original ZIPs from `evidence/library/` in the preparation directory and update audit outputs in `review/`. Run them on a copy to preserve the distributed results and manifest. A separate v0.12.2 checkout can be specified through the `WORKCELL_SOURCE_ROOT` environment variable. These scripts serve a different purpose from the registered original-study executors. New study runs require the registered commits, environments, and external resources identified in Chapter 11.

## C.3 External Resources Required for Reproduction

The approximately 5.89 GB original portable package, five large historical ZIPs, TUM recordings, native dependencies, and original Git histories are not included in the report's small supporting package. Confirm their original locations, permissions, and hashes before use. A source ZIP alone does not supply all raw records or the native environment. The absence of the early v0.6 fitted weights, incomplete direct verification of all v0.9 splits, and lack of reproduction on another machine remain part of the reproducibility status. [E07], [H06], [A03]

# Appendix D. Document Review and Outstanding Verification

The report's technical scope, quantitative claims, denominators, units, improvement calculations, existing confidence intervals, and links among source, data, and result versions were checked. Notation distinguishes capture time from ball centers, and actuator delay from the statistical error budget. The report preserves the distinctions between planned fields and actual completion, an exact-current-state oracle and retrospective future information, and a software watchdog and physical braking.

Outstanding items include the complete original conversations and early development records, all v0.9 splits and registered source, some run-specific hardware information, first-party code usage conditions and ABC manuscript status, physical measurements, task-frame and complete producer qualification, and full reproduction on another machine. Section 12.6 distinguishes issues that can be resolved by retrieving materials from those requiring new experiments or implementation.

The manuscript before review and the correction record are preserved in the supporting package. Numerical checks, original-file integrity, and automated PDF text, font, and layout checks are recorded in `qa/report_qa.json` and `qa/pdf_qa.json`. No file preview was opened, as requested.
