### 초기 예측·보정

| ID·비교 | 표본·지표 | 기준→후보 | 절대 차이·상대 변화 | 변동성·제한과 근거 |
|---|---|---|---|---|
| Q01 v0.6 관측·운동 동시 변화 | 5 fits, 20,000 parents; Brier | 0.119154→0.105004 | -0.014150 score; -11.88% | Brier CI는 raw p, scorecard는 clipping. 같은 감독·계산 예산의 순수 구조 비교는 아님. 저장된 95% CI [-0.020615, -0.009041]. [H06], [A01] |
| Q02 v0.6 관측·운동 동시 변화 | 5 fits, 20,000 parents; 평균 손실 | 0.934600→0.843650 | -0.090950 loss; -9.73% | Brier CI는 raw p, scorecard는 clipping. 같은 감독·계산 예산의 순수 구조 비교는 아님. 저장된 95% CI [-0.15936, -0.0323]. [H06], [A01] |
| Q03 v0.6 관측·운동 동시 변화 | 5 fits, 20,000 parents; 유지 성공률 | 37.4150%→40.1450% (7483→8029) | +2.7300pp; +7.30% | 실패/전체 325→258. ID 조건의 성공률은 0.84pp 낮아져 모든 조건의 성공 개선은 아님. [H06], [A01] |
| Q04 v0.6 관측·운동 동시 변화, 동일 보조정보 대조 | 5 fits, 20,000 parents; 평균 손실 | 0.863500→0.950950 | +0.087450 loss; +10.13% | 비용 악화. 평균 분해 구조의 우월성 근거 부족. 저장된 95% CI [0.0518, 0.1222]. [H06], [A01] |
| Q05 v0.7 관측·운동 동시 변화 | 5 fits, 10,000 parents; 평균 손실 | 1.031700→0.819000 | -0.212700 loss; -20.62% | 같은 predictor·label budget. 성공 4,300→3,539, 실패 243→91. 비용 감소와 완료 감소의 절충. 저장된 95% CI [-0.300202, -0.128595]. [H07], [A01] |
| Q06 v0.7 관측·운동 동시 변화 | 5 fits, 10,000 parents; Brier | 0.108569→0.099811 | -0.008759 score; -8.07% | 미관측 OOD 보장이 아닌 알려진 source 라벨을 쓴 적응. [H07], [A01] |
| Q07 v0.7 공간·관측 선택 nominal | 5 fits, 10,000 parents; 평균 손실 | 1.092700→0.927440 | -0.165260 loss; -15.12% | CI 단위 loss, run→map world→parent의 원 계층 bootstrap. 항상 재해석과의 비용 차이 CI는 0 포함. fresh보다 성공률이 낮음. 저장된 95% CI [-0.220629, -0.109591]. [H07], [A01] |
| Q08 v0.7 공간·관측 선택 joint_shift | 5 fits, 10,000 parents; 평균 손실 | 1.062900→0.907495 | -0.155405 loss; -14.62% | CI 단위 loss, run→map world→parent의 원 계층 bootstrap. 항상 재해석과의 비용 차이 CI는 0 포함. fresh보다 성공률이 낮음. 저장된 95% CI [-0.226904, -0.09582]. [H07], [A01] |

### 합성 작업 제어

| ID·비교 | 표본·지표 | 기준→후보 | 절대 차이·상대 변화 | 변동성·제한과 근거 |
|---|---|---|---|---|
| Q09 v0.8 위험 시점 기반 검사 | 6,000 known parents; 완료율 | 5.4500%→5.5667% (327→334) | +0.1167pp; +2.14% | 327→334, +7건. 이 적응 정책은 당시 risk-only 인증을 통과하지 못함. [H08], [A04] |
| Q10 v0.8 관측·검사 선택 비용 | 6,000 known parents; 평균 손실 | 1.392464→0.969849 | -0.422616 loss; -30.35% | 완료 279→334, 실패 모두0/6,000. 단일 backup과 과거 운동 조건에 한정. [H08], [A04] |
| Q11 v0.9 고정→적응 시간 셀 분할 | 2,400 known parents; 완료율 | 3.1250%→4.5000% (75→108) | +1.3750pp; +44.00% | paired gain33/loss0. 3 fits. 같은 부모 내 비교. Monitor 주기 변경과 구분. [H09], [A03] |
| Q12 v0.9 운동 예측 기반 대기 | 2,400 known parents; 완료율 | 4.5000%→6.6250% (108→159) | +2.1250pp; +47.22% | gain57/loss6. 평균 손실 1.145226→1.178178로 증가. [H09], [A03] |
| Q13 v0.9 제한된 재접근 | 2,400 known parents; 완료율 | 6.0833%→7.4583% (146→179) | +1.3750pp; +22.60% | gain33/loss0. 평균 손실 1.182027→1.179745. [H09], [A03] |
| Q14 v0.10 속도별 시간 셀 적응 분할 | 1,800 known parents; 완료율 | 2.8889%→4.8333% (52→87) | +1.9444pp; +67.31% | CI 단위 pp, fixed run×domain paired bootstrap. gain35/loss0. 3 fits. 현재 전체 조건으로 소급 불가. 저장된 95% CI [1.3333, 2.6111]. [H10], [A02] |
| Q15 v0.10 새 schedule의 음성 결과 | 1,800 known parents; 완료율 | 7.8333%→5.6111% (141→101) | -2.2222pp; -28.37% | CI 단위 pp, fixed run×domain paired bootstrap. 완료 감소. gain5/loss45. 저장된 95% CI [-3.0, -1.5]. [H10], [A02] |
| Q16 v0.11 통합 계획의 완료 | 1,200 known parents; 완료율 | 7.2500%→11.6667% (87→140) | +4.4167pp; +60.92% | CI 단위 pp. gain62/loss9. 비용은 증가하고 joint gate 실패. 저장된 95% CI [3.1646, 5.75]. [H11], [A02], [A03] |
| Q17 v0.11 통합 계획의 비용 | 1,200 known parents; 평균 손실 | 1.182685→1.231430 | +0.048745 loss; +4.12% | 완료 증가와 함께 비용도 증가. 기준 대비 이득을 한 지표로 합치지 않음. 저장된 95% CI [0.036451, 0.060082]. [H11], [A02], [A03] |
| Q18 v0.11 paired 선택 비용 | 1,200 known parents; 평균 손실 | 1.182685→1.062700 | -0.119985 loss; -10.15% | 완료87→94지만 차이95% CI [−0.41875,+1.7500]pp. 완료 superiority 미확인. 저장된 95% CI [-0.1303671, -0.1095757]. [H11], [A02], [A03] |

### 보조 예측 fixture

| ID·비교 | 표본·지표 | 기준→후보 | 절대 차이·상대 변화 | 변동성·제한과 근거 |
|---|---|---|---|---|
| Q19 인과적 건강 이력 특징 | 8 synthetic devices,16 sessions,128 test commands; 명령→제동 시작 MAE | 2.756 ms→1.504 ms | -1.251702 ms; -45.42% | 합성 fixture. 원 PHT-LSTM 아님. joint session coverage 0.875→0.8125, physical authorizations0. [E10] |
| Q20 인과적 건강 이력 특징 | 8 synthetic devices,16 sessions,128 test commands; 평균 감속 MAE | 0.148809→0.077328 | -0.071481 m/s²; -48.04% | 합성 fixture. 원 PHT-LSTM 아님. joint session coverage 0.875→0.8125, physical authorizations0. [E10] |

### Native RGB-D

| ID·비교 | 표본·지표 | 기준→후보 | 절대 차이·상대 변화 | 변동성·제한과 근거 |
|---|---|---|---|---|
| Q21 동기 FIFO→비동기 FIFO | 2 scenes,12 paired runs,4,800 decisions/arm; Fresh-valid | 64.2708%→94.3125% (3085→4527) | +30.0417pp; +46.74% | freshness 10/12개 조건 개선,2개 동률. 양쪽 모두7,026입력 유지,6,662 valid. 정식 유의성검정 아님. [E04] |
| Q22 동기 FIFO→비동기 FIFO | 12 paired runs; each run p95의 중앙값; Publication age | 404.240 ms→49.472 ms | -354.768092 ms; -87.76% | 12/12 조건 개선. shared host. tracker 연산·localization accuracy 가속으로 해석하지 않음. [E04] |
| Q23 동기 latest→비동기 FIFO | 7,026 inputs/arm; Valid input coverage | 89.0976%→94.8192% (6260→6662) | +5.7216pp; +6.42% | drop392→0,valid6,260→6,662. fresh-valid는94.4375→94.3125%로0.125pp 낮음. [E04] |
| Q24 비동기 latest→fresh-gap | 4,800 decisions/arm; Fresh-valid | 94.5208%→94.6042% (4537→4541) | +0.0833pp; +0.09% | 순증4 decisions,drop5→20. 보편적 최적 정책 근거 부족. [E04] |

### 계산·시간

| ID·비교 | 표본·지표 | 기준→후보 | 절대 차이·상대 변화 | 변동성·제한과 근거 |
|---|---|---|---|---|
| Q25 Prepared→serial compiled arithmetic | 12 held-out parents,311 paired decisions; Warm controller p50 | 149.498 ms→92.596 ms | -56.902100 ms; -38.06% | 모든 paired decision/path/fallback 일치,최대 margin 차이0m. warmup0.824923s 별도. CI 미제공. [E05] |
| Q26 Prepared→serial compiled arithmetic | 12 held-out parents,311 paired decisions; Warm controller p95 | 216.536 ms→143.768 ms | -72.768950 ms; -33.61% | 모든 paired decision/path/fallback 일치,최대 margin 차이0m. warmup0.824923s 별도. CI 미제공. [E05] |
| Q27 Prepared→serial compiled arithmetic | 12 held-out parents,311 paired decisions; Warm controller p99 | 252.823 ms→165.697 ms | -87.126100 ms; -34.46% | 모든 paired decision/path/fallback 일치,최대 margin 차이0m. warmup0.824923s 별도. CI 미제공. [E05] |
| Q28 Prepared→serial compiled arithmetic | 311 paired decisions,12 parents; 20ms 초과 비율 | 80.3859%→73.9550% (250→230) | -6.4309pp; -8.00% | 최적화 후에도230/311초과. hard real-time 미충족. [E05] |
| Q29 Sensor→software dispatch | 12 paired calls; p95 | 98.263 ms→65.041 ms | -33.221800 ms; -33.81% | 양쪽12/12호출이20ms초과,정시 modeled permit0/12. physical receipt/brake 미포함. [E05] |

