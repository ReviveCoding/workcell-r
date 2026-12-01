# Workcell-R v0.7 개선 구현 및 독립 실험 보고서

작성일: 2026-11-24, America/New_York. 실행 로그의 원시 시각은 UTC이며 일부 로그의 날짜는 2026-11-25이다.

## 1. 이번 작업의 결과와 판단

이전 분석에서 확인한 calibration 실패, 정보 압축, 관측 선택과 위험 모델의 불일치, 실행 계약의 회복 불가능 상태, 짧은 SLAM 진단 범위를 실제 코드와 새 실험으로 보완했다. 기존 v0.6의 코드·설정·결과는 변경하지 않았다.

이번 버전의 주요 성과는 다음과 같다.

- 5개 새 학습 run과 40,000개 독립 시험 에피소드에서 동일 label budget의 calibration 비교를 수행했다. 두 조건 동시 변화에서 A1T1의 손실은 ID-only 1.0317에서 known-source balanced 0.8190으로 감소했다. 이는 같은 새 시험 에피소드에서의 paired 비교다.
- 평균 예측 외에 직접 quantile 모델, one-sided lower bound, two-sided CQR interval을 구현했다. Fitted model, cross-fit heads, calibrator, calibration score, 시험 입력·출력을 저장했다.
- 지도 재최적화, 동일 capture의 재해석, 새 관측, 학습 위험, 학습 관측 선택을 하나의 합성 공간·시간·비용 계약으로 연결했다. 20,000개 새 시험 에피소드에서 항상 새 관측과 항상 보류보다 손실이 낮았다. 매번 캐시를 충분히 재계산하는 기준 대비 우월성은 확인되지 않았다.
- 공식 TUM fr1_xyz 실제 Kinect 시퀀스에서 RGB-D 영상 추적과 keyframe point accumulation을 실행했다. 792개 RGB-D 입력과 790개 GT 대응 위치를 평가했고 SE3 정렬 ATE RMSE는 0.054166 m였다.
- Immutable evidence ledger와 명시적 gap supersession, dependency별 fencing, 연속 3D 구간 최소 거리 검사를 구현했다. 20개 계약 테스트가 통과했다.

가장 중요한 미해결 결과도 함께 보존한다. 통합 정책의 전체 실행 중 실패율은 약 1.8~1.9%였지만, 일시 침범 상황에서 실행한 소수의 사례는 nominal 25/49, shifted source 32/78이 실패했다. 이는 각각 51.02%, 41.03%다. 전체 평균을 근거로 이 정책의 조건별 안전성을 주장할 수 없다. 이 상황 구분은 시험 정답 태그이며 정책 입력으로 제공하지 않았다.

이번 결과는 known-source calibration과 모듈 연결의 구현·평가 성과다. 원래 Prob-BBox/ABC 또는 PHT의 완전한 재현, 실제 영상 SLAM과 행동 판단의 완전 통합, 휴대폰·로봇 배포, 조건부 또는 반복 실행 안전 보장은 포함하지 않는다.

## 2. 유지한 설계와 변경한 부분

| 항목 | 유지한 부분 | 이번 변경 |
| --- | --- | --- |
| 관측 기록 | 원본 capture와 해석 분리 | 관측·가용·재계산 시각의 typed record와 검증 |
| 상태 분해 | 관측 오류, 이후 변화, 유지 중 하락 구분 | scalar, context, direct mean, quantile 비교 |
| 불확실성 | 점수와 행동 결과 구분 | source별 calibration, coverage, 조건별 실패 기록 |
| 관측 선택 | 캐시·새 관측·관측 생략 | 알려진 이진 모델에서 학습된 3D 위험·기대비용으로 확대 |
| 실행 승인 | watermark, generation, dependency | fresh evidence를 통한 명시적 gap 회복, dependency 범위 축소 |
| 유지 조건 | 실제 시작부터 유지 종료까지 평가 | 선형 3D 구간의 내부 최소 거리 계산 |
| SLAM 증거 | 기존 synthetic pose graph와 ICP 결과 보존 | 공식 실제 RGB-D 전체 입력 추적과 독립 GT 평가 |
| 재현성 | seed, 원시 예측, source hash | 최종 모델·calibrator·학습 보조 모델과 calibration score 저장 |

기존 v0.6과 v0.7은 시험 seed와 일부 실험 구조가 다르다. 두 버전의 절대 점수 차이를 그대로 개선율로 계산하지 않는다. 개선 판단은 동일한 새 시험 집합에서 비교한 모델·calibration·정책의 paired 차이에 근거한다.

## 3. 위험 예측 실험의 설계

5개 run은 101, 131, 167, 191, 223이다. 각 run은 ID 학습 12,000개, ID-only calibration 4,000개, source-balanced calibration 4,000개, 네 조건별 시험 2,000개를 사용했다. 전체는 학습 60,000개, calibration 두 방식 각각 20,000개, 독립 시험 40,000개로 총 140,000개 parent episode다. 여러 모델이나 calibration 방식이 공유하는 시험 에피소드는 중복 계산하지 않는다.

Balanced calibration은 네 source에서 각각 1,000개를 사용한다. ID-only와 총 label budget이 같고 같은 fitted predictor를 공유한다. Balanced 방식은 앞서 shift로 정의했던 조건의 label을 사용한 적응이다. 보지 못한 환경에 대한 OOD 보장으로 해석할 수 없다.

원래 합성 생성기를 수정하지 않았고, 학습·calibration·시험 seed 50개가 서로 다르다. Auxiliary head의 3-fold cross-fitting은 parent episode 단위로 이루어진다. 같은 episode의 세 capture를 다른 fold로 분산하지 않는다. 실행 임계값 0.01, 0.05, 0.10과 headline 0.05는 새 시험 전에 고정했다.

비교한 확률 모델은 A1T1, SameAuxDirectRisk, DecomposedMeanMargin, DirectMeanMargin, QuantileLowerScore다. 마지막 세 모델은 각각 component 평균을 합친 scalar, minimum margin의 직접 평균 예측, 직접 lower quantile 예측에서 실패 확률을 보정한다. SameAux는 원시·보정·시간 특징과 같은 보조 예측을 마지막 classifier까지 유지한다.

모든 모델이 같은 prediction-time 원천 정보에 접근한다. 최종 표현 차원과 목적함수는 다르므로 이 비교를 모든 계산량·용량까지 완전히 동일한 비교라고 부르지 않는다. 원래 A/T factorial interaction을 새로 시험한 연구도 아니다.

성공은 실행 후 시작·유지 조건이 충족된 경우이고, 실패는 실행했는데 조건이 위반된 경우다. 보류까지 포함한 전체 분모의 손실은 20×실패 비율 + 보류 비율이다. 항상 보류하는 손실은 1이다. 확률 5%는 비용비에서 나온 운용점이며 보장값이 아니다.

## 4. 같은 label budget의 calibration 개선 결과

두 조건 동시 변화의 결과는 다음과 같다.

| 모델 | ID-cal Brier | Balanced Brier | ID-cal 손실 | Balanced 손실 |
| --- | --- | --- | --- | --- |
| A1T1 | 0.108569 | 0.099811 | 1.0317 | 0.8190 |
| SameAuxDirectRisk | 0.105793 | 0.098311 | 0.9175 | 0.8212 |
| DecomposedMeanMargin | 0.102251 | 0.096244 | 0.9620 | 0.8116 |
| DirectMeanMargin | 0.101694 | 0.096002 | 0.9449 | 0.8188 |
| QuantileLowerScore | 0.104548 | 0.101223 | 0.8513 | 0.7894 |

Balanced−ID의 paired 손실 차이와 95% bootstrap 구간이다. 음수이면 balanced 방식의 손실이 낮다.

| 모델 | 손실 차이 | 95% 구간 | 개선 run |
| --- | --- | --- | --- |
| A1T1 | -0.2127 | [-0.300202, -0.128595] | 5/5 |
| SameAuxDirectRisk | -0.0963 | [-0.168505, -0.035100] | 5/5 |
| DecomposedMeanMargin | -0.1504 | [-0.217205, -0.099600] | 5/5 |
| DirectMeanMargin | -0.1261 | [-0.212605, -0.045898] | 4/5 |
| QuantileLowerScore | -0.0619 | [-0.155505, 0.006500] | 3/5 |

A1T1은 5/5 run에서 개선됐고, SameAux 및 Decomposed도 5/5 run에서 같은 방향이었다. 하지만 모든 환경에 단조롭게 좋아지는 것은 아니다. ID에서 SameAux의 손실은 0.5528에서 0.5887로 증가했다. 차이 +0.0359의 구간은 [+0.012597, +0.061002]이며 5/5 run에서 악화했다. Source 비중과 운용 비용을 바꾸면 완료·보류의 적정 균형도 달라진다.

이 결과에 따른 설계 결정은 calibration 데이터의 출처와 적용 범위를 모델과 함께 저장하는 것이다. 지금 관측되는 환경을 사후 test label로 알아내거나, 가장 좋은 시험 임계값을 선택하지 않았다. 이번 구조에서는 사용 가능한 별도 source label을 명시적으로 활용했다.

### 모델 구조의 승자는 확정하지 않았다

Balanced calibration의 both-shift에서 SameAux−A1T1 손실 차이는 +0.0022, 구간은 [−0.039805, +0.039705]다. Decomposed−SameAux는 −0.0096, 구간은 [−0.046102, +0.029005]다. DirectMean−SameAux의 Brier 차이는 −0.002309이고 구간은 [−0.004198, −0.000585]이지만, 손실 차이 구간은 0을 포함한다.

이전 pilot의 scalar 분해 열세를 일반적인 불가능성으로 해석하지 않는다. 새 seed와 source calibration에서는 그 손실 열세가 재현되지 않았다. 동시에 scalar 분해가 최종 승자라는 결론도 성립하지 않는다. 정보 압축, context, 목적함수, calibration의 영향이 함께 존재한다.

성분 간 상관관계가 있어도 같은 정보에 조건화한 평균은 합산할 수 있다. 문제는 평균만으로 실패 확률이 정해지지 않는다는 것이다. 분포 모델의 추가 가치는 같은 입력·supervision의 강한 직접 위험·quantile 모델보다 나은지로 검증해야 한다.

## 5. 개선 이후에도 남은 calibration과 coverage 문제

SameAux, both-shift, balanced calibration의 위험 구간별 사후 진단은 다음과 같다. 아래 포함 경계는 원시 예측에서 다시 계산했다.

| 집합 | 사례 수 | 실패 수 | 실제 실패율 | 평균 예측 위험 |
| --- | --- | --- | --- | --- |
| p≤0.01 | 2,314 | 19 | 0.821% | 0.137% |
| p≤0.05 | 3,748 | 98 | 2.615% | 1.038% |
| 0.01<p≤0.05 | 1,434 | 79 | 5.509% | 2.492% |
| 0.05<p≤0.10 | 532 | 61 | 11.466% | 6.661% |

전체 실행 집합의 실패율이 nominal threshold 아래에 있다는 사실과 확률이 정확히 보정됐다는 사실은 다르다. 1~5% 구간과 5~10% 구간은 여전히 위험을 과소평가한다. 이 표를 본 뒤 임계값을 다시 고르지 않았다.

### Quantile와 CQR

같은 SameAux context에서 margin의 0.05·0.95 quantile을 학습했다. One-sided lower bound의 alpha는 0.05, two-sided interval의 alpha는 0.10이다. Conformal correction은 ceil((n+1)(1−alpha))번째 order statistic이며 음의 correction으로 raw interval을 축소하지 않도록 했다. Quantile crossing은 두 예측을 정렬해 처리하고 발생률을 저장했다.

실제 coverage는 다음과 같다.

| Calibration | 방법 | ID | 관측 변화 | 움직임 변화 | 둘 다 변화 | 균등 mixture |
| --- | --- | --- | --- | --- | --- | --- |
| uncalibrated | RawQuantileLower05 | 92.76% | 87.58% | 86.67% | 82.81% | 87.4550% |
| id_only | CQRLower95 | 94.73% | 90.38% | 88.45% | 85.20% | 89.6900% |
| source_balanced | CQRLower95 | 98.32% | 96.93% | 93.85% | 92.01% | 95.2775% |
| uncalibrated | RawQuantileInterval90 | 85.62% | 83.68% | 76.25% | 75.59% | 80.2850% |
| id_only | CQRInterval90 | 89.52% | 87.16% | 79.79% | 78.93% | 83.8500% |
| source_balanced | CQRInterval90 | 95.06% | 93.04% | 86.24% | 85.50% | 89.9600% |

Balanced lower bound의 mixture coverage는 95.2775%지만 both-shift에서는 92.01%다. Balanced interval의 mixture coverage는 89.9600%지만 both-shift에서는 85.50%다. 전체 평균이 source별 부족을 가린다.

또한 source마다 수를 고정한 stratified calibration은 일반적인 iid mixture 표본과 동일하지 않다. 이 보고서는 실제 coverage를 보고하며 일반적인 conformal 정리를 근거로 임의의 domain·선택 집합·순차 실행의 안전을 주장하지 않는다.

두 조건 동시 변화의 실행 절충은 다음과 같다.

| 지표 | SameAux, p≤0.05 | CQR lower bound≥0 |
| --- | --- | --- |
| 전체 성공률 | 36.500% | 33.040% |
| 전체 실패율 | 0.980% | 0.570% |
| 실행 중 실패율 | 2.615% | 1.696% |
| 손실 | 0.8212 | 0.7779 |

CQRLower95−SameAux의 손실 차이는 −0.0433, 구간은 [−0.085105, −0.006293]이다. 성공률을 3.46%p 낮추면서 전체 실패를 0.41%p 낮춘 결과다. CQR의 95는 lower-bound marginal coverage의 목표이지 실행한 행동의 실패율을 직접 제어하는 수치가 아니다.

## 6. 공간·시간·관측을 연결한 통합 실험

### 하나의 물리 경로와 비용

5개 run은 301, 331, 367, 401, 431이다. Run당 risk training 6,000개, calibration 2,000개, value training 4,000개, nominal·shifted-source 시험 각각 2,000개다. 전체 80,000개 parent episode 중 독립 시험은 20,000개다. 세 관측 반응은 같은 에피소드의 반사실적 결과이며 독립 episode로 세지 않는다.

물리 상태는 3D 점의 구간별 선형 경로다. 고정 anchor의 반경 0.4 m 구면에 대한 최소 clearance로 시작과 유지 조건을 평가한다. 물리 상황은 정지, drift, 일시 침범, 회복의 네 가지다. Situation tag는 정답용이며 모델 입력이 아니다.

현재 decision은 마지막 capture 뒤 0.2~1.6초다. 세 관측 선택은 다음과 같다.

| 선택 | capture 의미 | 처리 지연 | 정규화 비용 |
| --- | --- | --- | --- |
| reuse | 기존 raw 위치를 유지 | 0초 | 0 |
| reinterpret | 같은 capture를 현재 지도 pose로 재투영 | 0.08초 | 0.05 |
| fresh | decision+0.40초에 새 capture, +0.50초에 사용 가능 | 0.50초 | 0.30 |

실제 모형상의 시작은 decision + query delay + dispatch다. Dispatch 0.03~0.25초는 선택 전에 알려진 예약 지연으로 가정했다. 예측할 수 없는 실제 actuator queue 지연을 알고 있다는 주장은 하지 않는다. 유지 시간은 0.2~1.0초이며 모든 종료 시각은 4초의 생성 범위 안이다. 재계산은 원래 observed_at을 변경하지 않는다.

실패비용 20, 보류비용 1을 위험 모델과 query policy에 공통 적용했다. Query cost는 보류해도 이미 지불한 비용이다. 추가로 query 자체를 수행하지 않고 즉시 보류하는 비용 1의 선택지도 허용했다.

### 실제로 최적화한 synthetic pose graph를 입력에 연결

각 split은 12개 map noise world를 사용한다. 실제 SciPy 최적화로 61개 pose의 prefix graph를 푼다. Decision 전에 도착한 endpoint≤60 루프만 사용한다. Capture 노드의 old odometry pose와 revised pose를 이용해 같은 원본 3D 관측을 재투영한다. Fresh capture에는 현재 camera pose를 적용한다.

모든 node의 시각은 과거 세 capture 시각과 decision 시각에 단조롭게 연결했다. 나중에 도착할 pose나 loop를 과거 결정에 제공하지 않는다. 고정 fixture anchor는 첫 좌표계에 알려져 있으므로 object pose 오차가 상대 clearance에 영향을 준다. 두 대상이 완전히 같은 오차를 공유해 상쇄되는 문제와 구분된다.

Camera graph는 SE2 평면 pose이며 clearance 측정은 3D다. 올바른 loop 대응은 생성기에서 제공한다. 12개 world는 같은 원형 camera geometry에 다른 잡음을 넣은 것이고 12개의 다른 실제 장면이 아니다. 실제 영상 검출과 loop 검출은 이 통합 실험에 포함하지 않았다.

### 학습한 위험과 관측 가치

Risk classifier는 관측 history, 합성 candidate cue, 시간 특징, clearance 예측과 metadata를 사용한다. Nominal source에서 학습하고 calibration은 nominal·shifted source를 절반씩 사용한다. Value training도 별도의 두 source 데이터를 사용한다. 시험 episode와 map noise worlds는 분리했다.

각 query의 기대 손실을 예측하는 critic은 현재 cache와 현재 metadata만 받는다. 새 관측의 실제 결과는 query를 선택할 때 입력하지 않는다. Query 이후 위험에 따라 실행·보류한 결과를 별도 value training simulator의 반사실적 정답으로 학습한다. 이 완전한 counterfactual supervision은 실제 서비스 로그에서 자동으로 얻을 수 있는 정보가 아니다.

앞선 scalar risk study와 이 spatial classifier는 입력과 상태가 다르다. 같은 평가 원칙과 calibration 설계를 적용했지만 scalar fitted model을 그대로 3D에 꽂은 것은 아니다.

## 7. 통합 정책의 전체 결과

Nominal source, 10,000개 시험 에피소드:

| 정책 | 전체 성공 | 전체 실패 | 실행 중 실패 | 보류 | 관측비용 | 손실 |
| --- | --- | --- | --- | --- | --- | --- |
| 캐시 그대로 | 11.670% | 0.580% | 4.735% | 87.750% | 0.000000 | 0.993500 |
| 매번 캐시 재계산 | 17.080% | 0.310% | 1.783% | 82.610% | 0.050000 | 0.938100 |
| 매번 새 관측 | 32.700% | 0.630% | 1.890% | 66.670% | 0.300000 | 1.092700 |
| 학습 관측 선택 | 23.160% | 0.430% | 1.823% | 76.410% | 0.077340 | 0.927440 |
| 항상 보류 | 0.000% | 0.000% | 해당 없음 | 100.000% | 0.000000 | 1.000000 |

Shifted source, 10,000개 시험 에피소드:

| 정책 | 전체 성공 | 전체 실패 | 실행 중 실패 | 보류 | 관측비용 | 손실 |
| --- | --- | --- | --- | --- | --- | --- |
| 캐시 그대로 | 15.530% | 0.810% | 4.957% | 83.660% | 0.000000 | 0.998600 |
| 매번 캐시 재계산 | 22.640% | 0.650% | 2.791% | 76.710% | 0.050000 | 0.947100 |
| 매번 새 관측 | 36.250% | 0.660% | 1.788% | 63.090% | 0.300000 | 1.062900 |
| 학습 관측 선택 | 26.450% | 0.510% | 1.892% | 73.040% | 0.075095 | 0.907495 |
| 항상 보류 | 0.000% | 0.000% | 해당 없음 | 100.000% | 0.000000 | 1.000000 |

학습 관측 선택은 새 관측을 nominal 20.92%, shifted source 19.91%에서 선택했다. 캐시 재계산은 각각 29.16%, 30.73%다. 나머지는 캐시 그대로 사용하거나 query 없이 보류했다. 비용·지연은 측정된 기기 값이 아니라 사전 정의한 모형 값이다.

학습 정책은 항상 새 관측보다 nominal에서 성공률이 9.54%p, shifted source에서 9.80%p 낮다. 손실 개선을 성공률 증가로 표현하지 않는다. 캐시 재계산과 비교하면 성공률은 각각 6.08%p, 3.81%p 높지만 위험·비용도 함께 변한다.

같은 episode의 정책 차이에 대한 paired 구간이다. 5개 run, 각 run의 map world, 각 world의 parent episode 순으로 재표집해 공유 map 오차를 유지했다. 2,000회이며 다중 비교를 보정하지 않은 탐색적 구간이다.

| 조건 | 비교: 학습 관측 선택 − 기준 | 손실 차이 | 95% 구간 |
| --- | --- | --- | --- |
| nominal | reuse | -0.066060 | [-0.124022, -0.014463] |
| nominal | reinterpret | -0.010660 | [-0.056765, 0.043425] |
| nominal | fresh | -0.165260 | [-0.220629, -0.109591] |
| nominal | always_defer | -0.072560 | [-0.116789, -0.025876] |
| joint_shift | reuse | -0.091105 | [-0.174645, -0.020933] |
| joint_shift | reinterpret | -0.039605 | [-0.101497, 0.014531] |
| joint_shift | fresh | -0.155405 | [-0.226904, -0.095820] |
| joint_shift | always_defer | -0.092505 | [-0.133478, -0.046413] |

항상 새 관측·항상 보류·캐시 그대로 기준보다 낮은 손실을 보였다. 매번 캐시를 재계산하는 강한 기준과의 차이는 두 source 모두 구간이 0을 포함한다. 따라서 관측 선택이 그 기준을 확실하게 능가했다고 결론 내리지 않는다.

## 8. 일시 침범에서 드러난 중요한 실패

전체 평균만으로 해석하지 않도록 같은 사전 정의 물리 상황별 결과를 보존했다.

| 조건 | 물리 상황 | 전체 수 | 실행 수 | 실패 수 | 실행 중 실패율 |
| --- | --- | --- | --- | --- | --- |
| joint_shift | drift | 2457 | 434 | 8 | 1.843% |
| joint_shift | recovery | 2531 | 1850 | 6 | 0.324% |
| joint_shift | stationary | 2456 | 334 | 5 | 1.497% |
| joint_shift | temporary_intrusion | 2556 | 78 | 32 | 41.026% |
| nominal | drift | 2453 | 401 | 7 | 1.746% |
| nominal | recovery | 2567 | 1586 | 5 | 0.315% |
| nominal | stationary | 2456 | 323 | 6 | 1.858% |
| nominal | temporary_intrusion | 2524 | 49 | 25 | 51.020% |

일시 침범에서는 대부분 보류하지만, 실행한 소수 사례의 실패율은 매우 높다. Nominal 49회 중 25회, shifted source 78회 중 32회다. 전체 위험이 낮아 보이는 것은 회복과 다른 상황의 많은 성공·보류가 합쳐진 결과이기도 하다.

독립 감사에서 이 실행 집합의 평균 예측 위험은 각각 3.32156%, 2.96490%로 확인됐다. 두 source 모두 5개 run 각각에서 실제 실패가 반복됐다. 항상 fresh를 사용하는 기준도 같은 상황에서 nominal 47/117, shifted source 46/149가 실패했다. 새 관측 한 번만으로 미래의 침범 위험이 해결됐다고 볼 수 없다.

이 문제는 보정 평균이나 비용 하나로 숨길 수 없다. 아직 나타나지 않은 침범의 onset과 크기가 직접 관측되지 않고, 일부 history가 정지 상태와 구별되기 어려운 설정이 들어 있다. 이것이 실패 전체의 인과적 설명이라는 뜻은 아니다. Data coverage, feature sufficiency, score calibration, 선택 집합에서의 위험을 나눠 추가로 확인해야 한다.

시험의 상황 정답 태그로 침범 case를 삭제하거나 선택을 바꾸지 않았다. 이 태그를 이용한 사후 규칙은 실제 policy가 갖지 못한 정보를 쓰는 것이기 때문이다. 현재 시험은 이 상태로 고정한다.

다음 개선의 우선순위는 침범을 관측할 수 있는 정보와 실행 중 대응이다. 관측 가능한 접근 속도, 외부 작업 이벤트, 진행 중 센서 갱신, stop latency, 남은 hold 시간의 재평가를 같은 clock에 연결해야 한다. 근거 없는 velocity bound로 안전을 증명하거나, latent case를 아는 oracle을 실제 정책처럼 사용하는 방식은 피한다. 이 입력과 모니터가 추가되기 전에는 본 결과를 작업 안전 승인 근거로 쓰지 않는다.

## 9. 공식 실제 RGB-D 전체 입력 평가

공식 TUM RGB-D의 fr1_xyz 전체 archive를 받았다. Archive 크기는 448,204,271 bytes, 확인한 SHA256은 a0236d97b8c30cd93b653656d2b6c293ff7c982a4130ef2a1a8beecdb124ef98이다. Publisher 서명이나 게시 checksum이라고 주장하지 않고 실제 받은 byte identity로 기록한다.

실제 Kinect의 RGB 798개와 depth 798개 중 strict 20ms 이내 one-to-one association이 가능한 792쌍을 모두 사용했다. Frame subsampling은 하지 않았다. ORB 특징, depth backprojection, PnP RANSAC, pose 누적으로 camera trajectory를 추정하고 keyframe 점을 누적했다. Calibration, depth 단위와 좌표계는 공식 형식을 따른다.

GT pose 숫자는 추정 궤적과 tracking log를 저장한 뒤 처음 읽었다. 추정 실패 시 마지막 pose를 유지하고 해당 행도 주평가에 남기는 규칙을 사전에 정했다. 이번에는 791개 tracking update가 모두 통과했다.

| 방법 | ATE SE3, m | 첫 자세 고정 RMSE, m | 1초 RPE 위치, m | 1초 RPE 회전, ° |
| --- | --- | --- | --- | --- |
| rgbd_orb_pnp_vo | 0.054166 | 0.117531 | 0.042646 | 2.346465 |
| identity_no_motion | 0.186227 | 0.235771 | 0.274084 | 10.611347 |
| hold_last_every_30th_vo_pose | 0.166589 | 0.194380 | 0.256234 | 12.239993 |

ATE는 모든 대응 위치를 한 번 rigid SE3 정합하고 scale은 1로 유지한 값이다. First-pose 고정 오차도 별도로 계산했다. 1초 RPE는 대응 timestamp의 상대 변환 오차이고 단위는 m와 degree다. m/s, degree/s로 바꾸어 보고하지 않는다. 공식 스크립트를 그대로 실행했다는 주장 대신, source에 정의한 독립 평가 프로토콜을 공개했다.

Identity는 정적 카메라 기준이다. Hold-last-every-30th는 이미 계산된 VO pose를 드물게 갱신하는 시간적 대조군이며, 독립적인 저비용 tracker나 실제 연산 절약 비교가 아니다. 강한 공개 SLAM 시스템과의 경쟁 성능을 입증하지 않는다.

### 분모와 시각

- RGB-D association: 792/798, 99.2481%.
- GT 대응 pose: 790/792. 빠진 두 행의 GT 최근접 차이는 40.815ms, 34.436ms로 사전 20ms 제한을 넘었다.
- 1초 RPE 시작 792개는 후속 후보 없음 1개, 시간 허용차 밖 31개, GT endpoint 없음 4개, 평가 756개로 나뉜다.
- 실제 estimated timestamp 간격은 0.995507~1.004983초, 대응 GT 간격은 0.989800~1.010100초다.
- 전체 RGB span은 26.572059초, GT span은 30.089600초다. GT가 RGB보다 먼저 시작하므로 차이가 생기며 임의 crop이 아니다.
- Keyframe 27개, 누적 점 24,248개. 영상 IO·추적·point accumulation의 단회 CPU 시간은 62.907175초, 평균 12.58998 fps다. 기기 내 실시간 성능으로 해석하지 않는다.

Loop closure, bundle adjustment, IMU, semantic object, 실제 행동 판단은 연결하지 않았다. 이번 구현 범위는 RGB-D visual odometry와 진단용 mapping이다. 앞선 synthetic graph backend와 합쳐 full visual SLAM의 성과로 부르지 않는다. 한 개의 쉬운 debugging sequence의 결과다.

## 10. 실행 계약과 연속 기하의 개선

Observation은 evidence ID, capture ID, observed_at, available_at, covered dependencies를 가진다. EvidenceView는 같은 observation과 map revision, recomputed_at을 연결한다. 같은 capture ID에 다른 관측 시각을 붙이는 시도도 거부한다.

Dropped/rejected 입력은 원장에서 지우지 않는다. 이후 실제로 새로 찍은 별도 capture가 관련 의존성을 포함하고, 실패한 입력이 terminal 상태가 된 뒤 촬영됐다는 조건을 만족할 때 명시적으로 gap을 대체할 수 있다. 오래된 claim이나 permit이 자동으로 수리되지는 않는다. 관측이 아닌 실패한 map/calibration update는 단순 fresh capture로 대체할 수 없다.

Claim별 dependency를 사용하므로 관련 없는 갱신이 모든 행동을 무조건 무효화하지 않는다. 관련 입력은 수신 시점에 먼저 기존 permit을 무효화하고, 처리 완료까지 기다린다. Unknown scope는 보수적으로 전체에 영향을 준다. TRUE, FALSE, UNKNOWN을 구분하고, 실행 직전에 generation, dependency revision, start·finish deadline을 다시 검사한다.

연속 기하는 선형 이동점과 고정 sphere의 closest point를 해석적으로 구한다. 양 끝이 안전하지만 중간에 구면을 통과하는 반례를 포함했다. 수치적으로 매우 작은 양의 이동 길이도 임의 clamp로 stationary 처리하지 않는다. 이 검사는 선언된 선형 경로와 고정 sphere에 관한 것이며 실제 경로 사이를 자동 보장하지 않는다.

계약 테스트 20개와 300개 randomized geometry case를 통과했다. 통합 실험에서는 선택 후 정상 support 경로에서 관측 시각 7,632회, 실제 시작 claim 763회, 독립 geometry 구현 3,000회를 추가로 대조했다. 관측 나이 오차 최대값은 0이고 geometry 차이 최대값은 8.049e-16 m였다.

통합 결과의 gate 점검은 정상 원장 경로이며 분산 race 성능 실험이 아니다. Pending update·late arrival·supersession·deadline 반례는 별도 계약 테스트에서 확인했다. 미수신 물리 변화, 누락된 dependency, 실제 actuator 전송, 동작 이후의 hold monitoring은 남아 있다. 현재 gate는 확률 예측의 정확성 자체를 증명하지 않는다.

## 11. Specialty와 기술 증거의 현재 위치

| 축 | 이번 실제 증거 | 남은 작업 |
| --- | --- | --- |
| 데이터 보정 | 기존 residual head 보존, context·scalar·quantile 비교 | 실제 NMS 후보와 edge별 ABC 보정 |
| PHT·시간 정보 | 시간 간격·관측 나이·실제 시작·유지 시간 연결 | 물리 상태 timestep과 loading history 학습 |
| Calibration | 같은 budget의 source adaptation, source별 위험·coverage | 관측 가능한 위험 집합과 순차 선택의 검증 |
| 최적화 | 위험에 따른 실행 결정, 학습 기대비용으로 query 선택 | 다중 작업·자원·마감 제약이 있는 경우의 GP·MILP |
| 3D geometry | 좌표 변환, 재투영, 연속 점·sphere clearance | 실제 객체 shape와 robot swept-volume |
| 영상 추적 | ORB-depth-PnP, full-input trajectory, keyframe points | loop 검출·전역 최적화·IMU·강한 공개 baseline |
| 실행 시스템 | immutable records, gap supersession, dependency fencing | 분산 저장·clock·실제 actuator·hold monitor |
| 실험 엔지니어링 | fitted artifacts, calibration outputs, frozen protocol, paired audit | 더 많은 독립 장면·센서·사용자·기기 |
| 모바일·저수준 구현 | 이번에는 측정하지 않음 | Android/iOS, C++ runtime, 전력·발열·지연 |

Prob-BBox/ABC의 후보 정보와 PHT의 물리적 시간 표현은 앞으로 실제 센서·작업 데이터에 맞춰 이식할 핵심 기여 후보다. 이번 synthetic cue와 유한차분을 원래 방법의 재현으로 부르지 않는다. 원래 논문의 성과를 이 프로젝트의 성과에 합산하지 않는다.

Temporal robustness의 quantile 예측과 conformal 보정 자체는 기존 연구에 존재한다. 이 프로젝트의 연구 질문은 관측 오류와 물리 변화의 분리가 cache·fresh 선택과 실행 유지 판단에 어떤 추가 가치를 주는가에 둔다. 이번 결과는 그 질문을 시험할 수 있는 연결된 simulator와 반례를 제공한다. 새 이론이나 최종 알고리즘 우월성을 입증한 단계는 아니다.

## 12. 통계와 검증 범위

Risk 실험의 bootstrap은 독립 run과 parent episode를, 통합 실험은 run·map world·parent를 순서대로 재표집한다. 같은 시험 사례의 모델·정책 차이를 유지한다. 5개 run은 광범위한 실제 장면 다양성을 대신하지 않는다. 보고한 구간은 다중 비교를 보정하지 않은 pointwise 탐색적 구간이다.

Test를 본 뒤 모델·threshold·quantile·query 비용을 고르지 않았다. Source-balanced 설계는 이전 분석에서 드러난 calibration 문제를 해결하기 위한 별도 새 실험이다. 통합 source-balanced 설계 역시 자체 locked test 전에 정했다. 개발 smoke seed는 99071이고 locked 결과에 포함하지 않는다.

Risk 검증에서는 모델·calibrator 재로드, raw input만으로의 재추론, future label mutation 불변성, parent cross-fit, outcome 분할과 손실 항등식을 확인했다. Conformal order statistic은 별도로 재계산했다. RGB-D에서는 다른 정합 계산과 상대 회전·이동 계산으로 ATE·RPE를 재검산했고 ATE 차이는 3.469e-17 m였다.

학습 runtime은 모델별 online inference latency가 아니다. Risk fitting 합계 23.77초와 run 단계 합계 35.92초에는 서로 다른 작업이 포함된다. 전체 pipeline의 실시간 성능을 주장하지 않는다.

## 13. 다음 실험의 우선순위

1. 일시 침범을 중심으로 예측 시점에 실제로 관측 가능한 정보가 무엇인지 고정한다. 새로운 event/sensor 입력, 계속되는 hold 관측, 반응·정지 지연을 포함하고 독립 새 시험을 만든다. 현재 시험의 정답 태그를 배포 규칙으로 사용하지 않는다.
2. Calibration의 적응 범위와 운영 source 비중을 명시한다. ID 성능 저하와 shift 이득을 함께 평가하고, 전체 mixture뿐 아니라 사전에 정한 관측 가능 slice의 위험을 확인한다. 보류 증가를 포함한 완료율·비용 제약을 함께 둔다.
3. 실제 detector 후보를 보존하고 ABC 계열 보정이 3D geometry와 행동 결과를 바꾸는지 검증한다. Expanded box의 객체 포함 경계와 실제 점유 shape를 구분한다.
4. 공식 RGB-D tracking을 강한 SLAM baseline 및 loop 검출·전역 최적화로 확대한다. Online 당시 pose와 final optimized pose를 분리해 캐시 재해석에 연결한다. 현재 synthetic graph의 loop 정답 제공을 대체해야 한다.
5. 실제 센서와 휴대폰에서 clock, sensor-to-decision, query latency, actual start, hold monitoring을 측정한다. Android와 iPhone은 확보 가능한 장치와 센서 재현성 기준으로 선택하고, 공식 SLAM benchmark의 존재만으로 특정 플랫폼을 선택하지 않는다.

이미 잘 작동하는 immutable capture, 관측 나이 보존, parent 단위 평가, 독립 GT, 강한 캐시 재계산 대조군은 유지한다. 다음 성과의 기준은 같은 허용 위험과 실제 지연·비용에서 더 많은 작업을 완료하거나 더 적은 새 관측을 사용하는지다.

## 14. 파일과 재현 안내

실험 source는 risk_models.py, risk_validation.py, integrated_replay.py, contracts.py, test_contracts.py, rgbd_sequence.py, download_benchmark.py다. Risk fitted artifacts와 calibration/test 배열은 results/risk_v07, 통합 모델·입력·예측·경로 audit는 results/integrated_v07, 실제 RGB-D 궤적·tracking log·평가 pair는 results/rgbd_v07에 있다.

기존 v0.6 패키지의 manifest 대상 파일도 별도 workcell_r_pilot 디렉터리로 보존했다. 새 코드가 재사용하는 기존 generator와 pose-graph backend의 source hash를 기록한다. 결과를 다시 계산할 때는 원본을 보존하고 README의 재현 절차를 따른다.

대형 공식 원본 archive와 설치한 vendor dependency, 개발 smoke output은 배포 ZIP에서 제외한다. 공식 URL, archive hash, downloader, dependency version을 제공한다. 최종 모델과 calibrator는 포함하며, 이들이 생성된 환경과 원시 결과를 함께 보존한다.

## 15. 근거 자료

### 프로젝트 내부 근거

- results/risk_v07/preregistration.json: source hash, split·seed, 모델·calibration·quantile 사전 설정.
- results/risk_v07/summary.csv 및 paired_comparisons.csv: 4개 source의 전체 지표와 paired 차이.
- results/risk_v07/calibration_bins_pooled.csv, interval_metrics_all.csv: 위험 구간과 coverage.
- results/risk_v07/audit_summary.json: 직렬화·누출·분모 검증.
- results/integrated_v07/protocol.json, pooled.csv, paired_comparisons.json: 공간·시간 계약과 정책 결과.
- results/integrated_v07/test_seed_301_nominal.npz 등 각 seed·source의 저장된 모델 입력, 선택, 확률, 정답, 손실.
- results/rgbd_v07/download_manifest.json, preregistration.json, scorecard.csv, audit.json: 실제 데이터 provenance와 독립 수치 감사.
- results/contracts_validation.json: 20개 실행 계약 검사와 수치 기하 검사.
- MANIFEST.json: 배포 파일의 byte 수와 SHA256.

### 외부 공식·학술 근거

1. [TUM RGB-D benchmark paper](https://cvg.cit.tum.de/_media/spezial/bib/sturm12iros.pdf)
2. [TUM RGB-D file formats](https://cvg.cit.tum.de/data/datasets/rgbd-dataset/file_formats)
3. [TUM official sequence index](https://webshare.cvg.cit.tum.de/g/rgbd/dataset/)
4. [Scikit-learn probability calibration](https://scikit-learn.org/stable/modules/calibration.html)
5. [Romano, Patterson, Candès, Conformalized Quantile Regression](https://arxiv.org/abs/1905.03222)
6. [Cairoli et al., Conformal quantitative predictive monitoring of stochastic systems with conditional validity](https://kclpure.kcl.ac.uk/ws/files/339661157/1-s2.0-S1751570X25000329-main.pdf)
7. [PHT original publication record](https://www.researchwithrutgers.org/en/publications/learning-of-physical-health-timestep-using-the-lstm-network-for-r/)
8. [Prob-BBox original publication record](https://www.researchwithrutgers.org/en/publications/probability-based-bounding-box-with-confident-object-localization/)

공식 출처는 데이터와 평가 정의, 기존 방법의 존재를 뒷받침한다. 이 프로젝트의 성능 숫자는 내부 실행 결과가 근거다. 모든 source의 가정이 이 프로젝트의 환경 변화·정책 선택에 자동으로 적용되는 것은 아니다.
