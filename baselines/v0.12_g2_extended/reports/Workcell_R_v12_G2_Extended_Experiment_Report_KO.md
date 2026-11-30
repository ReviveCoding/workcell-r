# Workcell-R v0.12 G2 확장 실험 결과

작성일: 2026-11-27

## 1. 최종 판정

원래 설계의 600-parent G2 feasibility gate를 완료했다. Global physical envelope인 obstacle 4 m/s·16 m/s², 네 actuator 모델, 전체 sensor inflation을 유지한 기준 정책과 확장 후보 정책은 known 400개에서 모두 완료 0건이었다. 따라서 G2는 정식으로 생산성 gate를 통과하지 못했다.

별도의 counterfactual qualification에서는 operational motion 2.5 m/s·8 m/s², fast actuator `(0.04 s, 8 m/s²)`, 빠른 판단·감시를 함께 적용하면 known 400개에서 18~19% 완료가 나타났다. 이는 어떤 종류의 독립 qualification이 필요한지 보여주는 진단이지만, 실제 측정 근거가 없는 상태에서는 release evidence가 아니다.

Global envelope를 유지한 staging, commit precheck, 더 짧은 monitor, 최대 4 m/s backup, 저지연 외부 센서, coordinate-wise box support, 단순 operational/fault transition proxy는 모두 known development set에서 완료 0건이었다. 현재 병목은 selector가 아니라 physical support와 complete-backup feasibility다.

## 2. 실행 범위

| 실험군 | 독립 parent·비교 규모 | 목적 |
|---|---:|---|
| 정식 global G2 | 600 parent × 2 정책 | 원래 feasibility gate 완결 |
| 2⁴ qualification factorial | known 40 parent × 16 조합 | motion·actuator·sensor·timing 기여 분해 |
| 정식 qualification counterfactual | 600 parent × 2 조합 | 유망 qualification 조합 확장 확인 |
| Global control search | 60 parent × 9 정책 | staging·commit·event·backup 후보 |
| Sensing·geometry | 60 parent × 5 조건 | 외부 센서·방향별 support proxy |
| Dual-envelope proxy | 60 parent × 5 grace | operational→fault transition 가정 |
| Backup capability sweep | known 20 parent × 30 조건 | backup speed·timing·actuator 조합 |

같은 parent에 여러 정책을 적용한 행은 독립 환경 수로 중복 계산하지 않았다. 모든 추가 실험은 development 또는 counterfactual 성격이며, 정식 release 근거는 global G2의 결과다.

## 3. 정식 global G2 결과

| Domain | 정책 | N | 시작 | 완료 | 실패 | 안전중단 | 완료율 |
|---|---|---:|---:|---:|---:|---:|---:|
| joint_shift | F0_global_reference | 200 | 200 | 0 | 0 | 200 | 0.00% |
| joint_shift | FEXP_expanded_library | 200 | 200 | 0 | 0 | 200 | 0.00% |
| nominal | F0_global_reference | 200 | 200 | 0 | 0 | 200 | 0.00% |
| nominal | FEXP_expanded_library | 200 | 200 | 0 | 0 | 200 | 0.00% |
| out_of_bounds | F0_global_reference | 200 | 200 | 8 | 0 | 192 | 4.00% |
| out_of_bounds | FEXP_expanded_library | 200 | 200 | 10 | 0 | 190 | 5.00% |

Known 400개에서 두 정책 모두 0/400 완료였다. 0/400의 양측 exact 95% 상한은 약 0.92%다. 이는 완료 확률이 정확히 0이라는 증명이 아니라, 현재 후보·supervisor 조합에서 5% 개발 gate를 지지하지 못한다는 강한 근거다.

Out-of-bounds에서는 기준 8/200, 확장 후보 10/200이 완료됐지만, 더 극단적인 움직임이 장애물을 더 빨리 작업 구역 밖으로 이동시킬 수 있기 때문에 이를 강건성 개선으로 해석하지 않는다.

## 4. Qualification factorial

요인 정의: `M`은 operational motion 2.5 m/s·8 m/s², `A`는 fast actuator `(0.04 s, 8 m/s²)`, `S`는 sensor inflation 절반, `T`는 planning 5 ms·monitor 50 ms다.

| 조합 | N | 완료 | 완료율 | 실패 |
|---|---:|---:|---:|---:|
| MA-T | 40 | 9 | 22.50% | 0 |
| MAST | 40 | 9 | 22.50% | 0 |
| MAS- | 40 | 5 | 12.50% | 0 |
| MA-- | 40 | 4 | 10.00% | 0 |
| -AS- | 40 | 1 | 2.50% | 0 |
| ---- | 40 | 0 | 0.00% | 0 |
| ---T | 40 | 0 | 0.00% | 0 |
| --S- | 40 | 0 | 0.00% | 0 |
| --ST | 40 | 0 | 0.00% | 0 |
| -A-- | 40 | 0 | 0.00% | 0 |
| -A-T | 40 | 0 | 0.00% | 0 |
| -AST | 40 | 0 | 0.00% | 0 |
| M--- | 40 | 0 | 0.00% | 0 |
| M--T | 40 | 0 | 0.00% | 0 |
| M-S- | 40 | 0 | 0.00% | 0 |
| M-ST | 40 | 0 | 0.00% | 0 |

주요 해석:

- `M+A`가 동시에 없으면 completion은 거의 나타나지 않았다. 예외는 `-AS-`의 1/40뿐이었다.
- `M+A`만으로 4/40, sensor를 더하면 5/40이었다.
- timing을 더하면 `MA-T`와 `MAST` 모두 9/40이었다.
- 따라서 현재 합성 조건에서는 motion·actuator qualification이 핵심이고, timing이 추가 이득을 만들었다. Sensor 절반 축소는 timing까지 포함한 조건에서 추가 완료를 만들지 않았다.

## 5. 600-parent qualification counterfactual

| 조합 | Domain | N | 완료 | 실패 | 안전중단 | 완료율 |
|---|---|---:|---:|---:|---:|---:|
| MA-T | joint_shift | 200 | 37 | 0 | 163 | 18.50% |
| MA-T | nominal | 200 | 35 | 0 | 165 | 17.50% |
| MA-T | out_of_bounds | 200 | 89 | 24 | 87 | 44.50% |
| MAST | joint_shift | 200 | 38 | 0 | 162 | 19.00% |
| MAST | nominal | 200 | 38 | 0 | 162 | 19.00% |
| MAST | out_of_bounds | 200 | 89 | 24 | 87 | 44.50% |

- MA-T: known 72/400 = 18.00%, exact 95% CI 14.36%~22.12%.
- MAST: known 76/400 = 19.00%, exact 95% CI 15.27%~23.19%.
- MAST는 known에서 MA-T보다 순 4건 더 완료했다. 동일 parent의 discordant 결과는 MAST 획득 6건, 손실 2건이며 exact sign test p=0.289이다. Sensor 절반 축소의 추가 이득이 확정됐다고 보기 어렵다.
- Out-of-bounds에서는 두 정책 모두 24/200 실패했다. 해당 domain의 실제 actuator와 motion이 qualification 가정 밖이므로, known 성능을 범위 밖으로 확장할 수 없음을 보여준다.

## 6. Global envelope를 유지한 제어 후보

| 정책 | Known N | 시작 | 완료 | 실패 | 안전중단 |
|---|---:|---:|---:|---:|---:|
| direct_backup_2p4 | 40 | 40 | 0 | 0 | 40 |
| direct_event | 40 | 40 | 0 | 0 | 40 |
| direct_event_precommit | 40 | 0 | 0 | 0 | 0 |
| direct_global | 40 | 40 | 0 | 0 | 40 |
| direct_precommit | 40 | 0 | 0 | 0 | 0 |
| stage_0p60 | 40 | 34 | 0 | 0 | 34 |
| stage_0p60_event | 40 | 34 | 0 | 0 | 34 |
| stage_0p60_precommit | 40 | 34 | 0 | 0 | 34 |
| stage_0p75 | 40 | 34 | 0 | 0 | 34 |

Direct event monitoring, 현재 근거로 미래 monitor까지 선검사하는 precommit, 0.60/0.75 m staging, 2.4 m/s backup 모두 known completion 0/40이었다. Precommit은 위험한 시작을 차단했지만 완료 경로도 만들지 못했고, staging은 일부 parent에서 stage까지 진입했으나 작업 완료로 연결되지 않았다.

## 7. Sensor·geometry 결과

| 조건 | Known N | 시작 | 완료 | 실패 | 평균 참조 관측 |
|---|---:|---:|---:|---:|---:|
| box_plus_overhead | 40 | 40 | 0 | 0 | 86.17 |
| box_support | 40 | 40 | 0 | 0 | 49.53 |
| overhead_10mm | 40 | 40 | 0 | 0 | 120.15 |
| overhead_20mm | 40 | 40 | 0 | 0 | 86.17 |
| sphere_base | 40 | 40 | 0 | 0 | 49.53 |

Coordinate-wise box support는 동일한 초기 guard 40건을 모두 승인했고, sphere 대비 margin 증가는 중앙값 0.000 mm, 최대 5.782 mm였다. 그러나 전체 rollout completion은 0건이었다.

10~20 mm synthetic overhead sensor는 참조 관측 수를 크게 늘렸지만 completion은 0건이었다. 현재 bottleneck은 단순 위치 관측 정밀도만으로 해결되지 않는다.

## 8. Dual envelope proxy와 backup capability

| Operational→fault grace | Known N | 시작 | 완료 | 실패 |
|---:|---:|---:|---:|---:|
| 0.00 s | 40 | 0 | 0 | 0 |
| 0.05 s | 40 | 0 | 0 | 0 |
| 0.10 s | 40 | 0 | 0 | 0 |
| 0.20 s | 40 | 0 | 0 | 0 |
| 0.40 s | 40 | 0 | 0 | 0 |

0~0.40초 grace의 단순 dual-envelope proxy는 완료를 만들지 못했다. 이 구현은 transition 이후 outer support를 보수적으로 팽창시키는 합성 proxy이므로, 이 결과만으로 이중 envelope 개념 전체가 불가능하다고 판단할 수는 없다. 실제 transition detector와 zone contract가 필요하다.

Backup capability sweep에서는 1.6~4.0 m/s backup, 25~100 ms monitor, 전체 catalog 또는 fast actuator를 조합한 30개 조건 모두 known 0/20이었다. Global motion envelope를 유지한 상태에서는 빠른 retreat 하나만으로 bottleneck이 해결되지 않았다.

## 9. 현재 성능 병목의 구조

결과를 종합하면 다음 구조가 가장 잘 지지된다.

1. Global 4/16 envelope를 모든 정상 상황에 적용하면, candidate를 늘리고 control timing을 줄여도 complete-backup proof가 유지되지 않는다.
2. Operational motion과 fast actuator qualification을 함께 적용해야 completion이 안정적으로 나타난다.
3. Timing 개선은 qualification 조합의 완료율을 추가로 높인다.
4. Sensor support 축소, 추가 관측, box geometry, staging, faster backup은 단독으로 completion을 만들지 못했다.
5. 따라서 다음 breakthrough는 selector가 아니라 실제 qualification evidence 또는 global envelope에서도 완료 가능한 완전히 다른 trajectory·workcell contract다.

## 10. 다음 단계 결정

| 우선순위 | 다음 작업 | 이번 실험이 제공한 근거 |
|---:|---|---|
| 1 | 실제 actuator delay·deceleration qualification | A가 M과 함께 completion의 필수 축으로 나타남 |
| 2 | 실제 operational motion·access-zone contract | M 없이 안정적 completion이 거의 없음 |
| 3 | 실제 end-to-end latency 상한 축소 | T가 M+A 조합의 완료 4/40→9/40을 만듦 |
| 4 | 실제 3D ABC/SLAM support 검증 | synthetic S의 추가 이득은 작았으므로 실제 데이터에서 재평가 필요 |
| 5 | qualification 이후 formal release 연구 | known completion은 확보됐지만 OOD assumption breach에서 실패가 남음 |
| 보류 | F1/F2 selector 학습 | global candidate set의 known completion이 0이므로 아직 학습할 완료 경로가 없음 |

## 11. 검증과 한계

- 기존 v0.12 테스트: 84 passed, 9 subtests passed.
- 확장 결과 검증: 28개 check와 31개 산출물 hash 기록, 상태 PASS.
- Global 정식 G2와 qualification counterfactual은 서로 다른 물리 가정을 사용하므로 한 성능표로 합쳐 release 결론을 내리지 않는다.
- Staging, dual envelope, overhead sensor, box support는 합성 development 구현이다. 실제 로봇·센서·SLAM qualification이 아니다.
- 원 PHT LSTM과 실제 ABC detector는 이번 실행에 포함되지 않았다.
- 실제 native SLAM v0.12와 모바일 실행은 이번 범위 밖이다.

## 12. 결과 파일

- `workcell_r_v12/results/g2_feasibility_formal/`
- `workcell_r_v12/results/g2_qualification_factorial/`
- `workcell_r_v12/results/g2_formal_qualified/`
- `workcell_r_v12/results/g2_control_search/`
- `workcell_r_v12/results/g2_sensing_geometry/`
- `workcell_r_v12/results/g2_dual_envelope/`
- `workcell_r_v12/results/g2_backup_capability_sweep/`
- `workcell_r_v12/results/g2_box_guard_diagnostic/`
- `workcell_r_v12/results/g2_extended_verification.json`
