# Frozen baseline facts

Baseline ID: `v0.12-g2-extended`

## Formal global G2

Physical assumptions:

- obstacle speed <= 4 m/s
- obstacle acceleration <= 16 m/s^2
- actuator catalog:
  - 0.04 s delay, 8 m/s^2 retreat deceleration
  - 0.10 s delay, 8 m/s^2 retreat deceleration
  - 0.04 s delay, 4 m/s^2 retreat deceleration
  - 0.10 s delay, 4 m/s^2 retreat deceleration
- full sensor inflation
- task deadline 5 s
- full dwell and home return preserved
- clearance 0.4 m
- required margin 0.005 m

Results:

| Policy | Nominal | Joint shift | Known total | Out-of-bounds |
|---|---:|---:|---:|---:|
| F0 global reference | 0/200 | 0/200 | 0/400 | 8/200 completed |
| FEXP expanded library | 0/200 | 0/200 | 0/400 | 10/200 completed |

The formal G2 productivity gate failed.

## Development qualification counterfactual

These results use different physical assumptions and are not release evidence.

- M: operational obstacle envelope 2.5 m/s and 8 m/s^2
- A: fast actuator 0.04 s and 8 m/s^2
- S: half additional sensor inflation
- T: planning 5 ms and monitor interval 50 ms

| Arm | Known completed | Known rate | Out-of-bounds failures |
|---|---:|---:|---:|
| MA-T | 72/400 | 18.0% | 24/200 |
| MAST | 76/400 | 19.0% | 24/200 |

## Development findings

- M and A together were the dominant feasibility factors.
- T added completion after M+A was active.
- S added little incremental value in the tested setting.
- Staging, precommit, event monitoring, faster backup, synthetic overhead sensing, coordinate-wise box support, and the tested dual-envelope proxy did not produce known completion under the unchanged global envelope.
- F1/F2 selector work remains blocked because the formal global candidate set has no known completion path.

## Not part of the baseline

- original PHT-LSTM integration with actuator measurements
- actual ABC detector integration
- actual 3D object support from synchronized camera, depth, and SLAM
- native v0.12 SLAM execution
- Android or iPhone execution
- physical robot or hardware-in-the-loop execution
- production deployment or safety certification
