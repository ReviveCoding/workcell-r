# 검토 전 최초 저장안

이 파일은 수정 전 문구를 보존한 자료다. 원시 실험 수치는 최종 결과와 같지만, 일부 비교와 해석 표현은 검토 과정에서 수정됐다. 최종 판단에는 Workcell_R_v09_Development_Report_KO_2026-11-26.md를 사용한다. 변경 전후와 근거는 review/Report_Review_Changes_KO.md에 있다.

# Workcell-R v0.9 구현·실험·개선 판단 보고서

작성일: 2026-11-26. 저장된 실행 결과와 검증 기록에 근거한다.

## 1. 이번에 완료한 일과 판단의 기준

v0.8을 보존한 상태에서 공동 지도 오차를 고려한 위치·속도 집합, 연속시간 감독과 적응 분할, 대기·저속 접근·제한된 재시도, 유한한 장비 모델 집합, 계산 시간과 watchdog, HGB·GP 구성 선택을 구현했다. 응답 내용과 대기 효과, 장비 열화, 환경 요인을 분리한 진단도 실행했다. 실제 영상에서는 공식 ORB-SLAM3를 빌드해 TUM RGB-D 두 장면을 처리했다.

완료의 기준은 구현 여부와 관측된 성능을 나누어 판단하는 것이다. 위험 기준을 통과했어도 완료율과 비용 기준을 통과하지 못하면 활성 정책을 채택하지 않는다. 모든 요청을 보류한 결과를 정상 작업 수행이나 활성 정책의 위험 인증으로 세지 않는다.

이번 자료는 세 축으로 구분한다. 첫째는 계산 시간을 예약한 합성 제어 모형, 둘째는 공유 호스트의 실측 지연에 반응하는 모형 watchdog, 셋째는 실제 영상 SLAM이다. 실제 로봇, 휴대폰, 객체 검출과 작업 성공의 전체 통합 실험은 아직 아니다.

| Run | 인증 전 고정 기준선 | 위험 조건만 통과 | 위험·완료·비용 모두 통과 | 등록된 최종 선택 |
| --- | --- | --- | --- | --- |
| 1103 | wait_slow | 없음 | 없음 | always_defer |
| 1151 | wait_slow | 없음 | 없음 | always_defer |
| 1201 | wait_slow | 없음 | 없음 | always_defer |

세 run 모두 활성 후보가 전체 채택 조건을 통과하지 못했다. 등록 규칙에 따라 최종 정책은 항상 보류다. 따라서 이번 버전에서 유용한 활성 정책의 배포 조건을 달성했다고 결론내릴 수 없다. 아래의 후보별 성능 향상은 연구 결과이며, 등록된 최종 정책의 작업 수행 성능과 구분한다.

## 2. 데이터 분리와 평가 단위

| 단계 | run당 parent | 전체 parent | 목적 |
| --- | --- | --- | --- |
| 학습 | 200 | 600 | 제어 구성별 비용 예측 |
| 비용 상한 보정 | 120 | 360 | GP의 공동 비용 상한 진단 |
| 정책 순서·기준선 선택 | 200 | 600 | 인증 이전 고정 |
| 정책 인증 | 2000 | 6000 | 위험·완료·비용 조건 |
| nominal 최종 평가 | 400 | 1200 | 알려진 조건 |
| joint_shift 최종 평가 | 400 | 1200 | 알려진 변화 |
| out_of_bounds stress | 200 | 600 | 선언 밖 조건 |

주 연구는 10,560개 고유 parent를 사용했다. 최종 평가는 3,000개 parent에서 12개 정책을 비교한 36,000행이다. 한 parent의 모든 정책은 같은 외생 환경을 공유한다. 정책 행, 감독 결정과 SLAM 프레임을 서로 독립인 에피소드로 세지 않는다.

학습·보정·선택·인증의 알려진 domain은 parent마다 Bernoulli(0.5)로 추출한다. 평가용 두 알려진 domain은 각각 고정 수량을 생성한다. 세 모델 run을 합친 평균은 이 세 고정 모델에 관한 기술 통계이며, 미래에 다시 학습한 모델 전체의 성능 분포에 관한 보장은 아니다.

개발 smoke에는 별도 namespace와 parent를 사용했다. 최종 namespace는 [20261126, 902]다. 이전 namespace의 통합 smoke와 그 당시 소스 snapshot은 그대로 남겼고, 최종 10,560개 parent와의 겹침이 0임을 기록했다. 최종 평가를 본 뒤 소스, 비용, 임계값, 필수 그룹 또는 후보 순서를 바꾸지 않았다. 고정 순서는 내부 기록과 hash로 확인하며 외부 시각 인증으로 주장하지 않는다.

별도 원인 진단은 860개 물리 parent에서 7,760개 treatment 행을 만들었다. 이 중 20개는 같은 과거에서 미래만 달라지는 구성된 쌍으로, 주 연구의 IID 모집단과 다르다. 실측 시간 연구의 120개 parent는 주 연구의 첫 run에서 사전 지정한 부분집합이므로 새로운 120개 독립 평가 표본에 더하지 않는다. 근거: protocol.json, development_separation.json, verification.json, diagnostic_report_data.json.

## 3. 의미 있게 변경한 구현

### 3.1 공동 지도 오차와 움직임 집합

합성 관측을 y_i = p_i + M_i w + e_i로 표현한다. M_i는 선언된 선형 지도 영향계수, w는 공통 지도 edge 오차, e_i는 관측별 잔여 오차다. 두 관측의 차이를 계산할 때 공통 오차를 독립으로 중복 합산하지 않고 (M_j − M_i)w를 사용한다. 실제 지도 오차 정답을 정책 입력으로 사용하지 않는다.

관측 간격 d에 대해 속도 중심은 (y_j − y_i)/d이고, 속도 오차 반경은 epsilon_relative/d + A d/2다. 여러 과거 위치 구와 이 속도·가속도 구를 함께 이용해 가능한 미래 위치를 제한한다. 합성 node 영향계수가 없는 외부 관측에는 공통 지도 오차 상쇄 혜택을 임의로 주지 않는다. 실제 SLAM에 같은 수식을 적용하려면 별도의 정당화된 공동 오차 모형이 필요하다.

### 3.2 연속시간 검사의 근거와 이전 분석의 보완

구간 중점 m에서 계산한 하한을 d_lower(m), 로봇 속도 상한을 R, 장애물 속도 상한을 V라 두면 실제 허용 경로의 거리는 d(t) ≥ d_lower(m) − (R + V)|t − m|를 만족한다. 로봇 가속도가 바뀌는 시점도 구간 경계에 넣는다. 승인에 부족한 구간만 더 나누고, 자식 구간에서는 부모의 유효한 하한을 유지한다.

이전 분석에서 경계한 쟁점의 요지는 외부 집합까지의 거리 함수가 기존 Lipschitz 상수를 가진다고 바로 가정할 수 없다는 것이었다. 그 주의는 유지한다. 현재 구현은 실제 허용 경로의 거리에 속도 상한을 적용하므로, 외부 집합 거리 함수의 시간 미분을 같은 값으로 제한할 필요가 없다. 이 구분으로 현재 중점 하한 방식의 논리를 보완했다. 부동소수점의 형식적 수치 증명은 아니며 독립 다항식 기하 계산으로 교차검증한다.

### 3.3 실제로 선택되는 행동

대기는 보호된 home에서 수행한다. 저속은 각 접근 시도를 시작하기 전에 선택하며, 이동 중 임의 감속이나 작업 지점 정지를 새로 구현한 것은 아니다. 퇴피 뒤 home에 돌아온 경우에만 한 번 재시도한다. 재시도는 전체 dwell을 다시 시작하고 요청 시점에서 5초인 마감은 늘리지 않는다.

현재 속도 중심으로 하강 중간, 작업 도착, dwell 중간·종료의 감독 가능성을 예상해 대기나 속도를 제안한다. 예측된 미래 관측은 효용 계산 안에서만 쓰며 실제 관측 증거나 안전 허가 입력으로 넣지 않는다. 실제 진행과 시작은 도착한 관측에 의한 감독기를 다시 통과해야 한다.

### 3.4 장비 모델과 계산 시간

강건 장비 후보는 (지연, 퇴피 가속도)의 네 쌍, (0.04, 8), (0.10, 8), (0.04, 4), (0.10, 4)를 모두 검사한다. 단위는 초와 m/s²다. 최대 지연·최소 가속도 한 경로가 모든 시점의 최악이라고 가정하지 않는다. 각 퇴피 중 모형 쌍이 고정된 유한 집합에 관한 검사이며, 연속 parameter interval이나 임의의 중간 전환 전체를 보장하지 않는다.

선택기와 각 감독 결정에 각각 20 ms를 예약했다. 검사 시작 시각 t에 도착한 입력만 읽고 결과는 t+B에 사용할 수 있다. 다음 검사가 t+B+I에 시작해 거부·시간 초과가 나면 t+2B+I에 퇴피 명령이 나오므로, 현재 허가는 해당 지연과 이후 전체 backup 경로까지 포함해야 한다. 5초 이후에 실제 퇴피가 끝나는 가정 밖 사례는 잘라내지 않고 명시적 경로 연장으로 기록한다.

근거: controller.py, state_bounds.py, control_design.md, audit_v09.py. 예측 안전 필터와 반응·제동 시간을 포함한 분리 감독은 외부 방법론 근거 [1], [2]와 연결되지만, 해당 논문의 모든 가정이나 산업 인증을 재현한 결과는 아니다.

## 4. 최종 평가에서 각 후보의 실제 성능

표의 시작·실패·완료·중단·보류는 개수다. 실패 조건부 비율의 분모는 시작 수다. 정상 완료는 전체 접근·작업·복귀를 마감 안에 완료하고 실제 침범이 없는 경우다. 재시도 후 완료한 사례의 과거 aborted 기록을 최종 안전중단으로 중복 계산하지 않는다.

### nominal: 정책당 1,200개 parent

| 정책 | 시작 | 실패 | 완료 | 안전중단 | 보류 | 시작 조건부 실패율 | 평균 비용 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| timed_speed | 1200 | 0 | 46 | 1154 | 0 | 0.00% | 1.0934 |
| joint_fixed | 1200 | 0 | 46 | 1154 | 0 | 0.00% | 1.1501 |
| joint_independent_map | 1200 | 0 | 60 | 1140 | 0 | 0.00% | 1.1433 |
| joint_adaptive | 1200 | 0 | 60 | 1140 | 0 | 0.00% | 1.1433 |
| wait_distance | 1193 | 0 | 60 | 1133 | 7 | 0.00% | 1.1500 |
| wait_forecast | 346 | 0 | 70 | 276 | 854 | 0.00% | 1.1814 |
| wait_slow | 377 | 0 | 65 | 312 | 823 | 0.00% | 1.1853 |
| wait_retry | 377 | 0 | 74 | 303 | 823 | 0.00% | 1.1869 |
| robust_wait_retry | 79 | 0 | 0 | 79 | 1121 | 0.00% | 1.2210 |
| learned_hgb | 122 | 0 | 55 | 67 | 1078 | 0.00% | 0.9885 |
| learned_gp | 101 | 0 | 35 | 66 | 1099 | 0.00% | 0.9961 |
| always_defer | 0 | 0 | 0 | 0 | 1200 | 정의되지 않음 | 1.0000 |

### joint_shift: 정책당 1,200개 parent

| 정책 | 시작 | 실패 | 완료 | 안전중단 | 보류 | 시작 조건부 실패율 | 평균 비용 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| timed_speed | 1200 | 0 | 29 | 1171 | 0 | 0.00% | 1.1068 |
| joint_fixed | 1200 | 0 | 29 | 1171 | 0 | 0.00% | 1.1578 |
| joint_independent_map | 1200 | 0 | 48 | 1152 | 0 | 0.00% | 1.1472 |
| joint_adaptive | 1200 | 0 | 48 | 1152 | 0 | 0.00% | 1.1472 |
| wait_distance | 1187 | 0 | 48 | 1139 | 13 | 0.00% | 1.1556 |
| wait_forecast | 430 | 0 | 89 | 341 | 770 | 0.00% | 1.1750 |
| wait_slow | 459 | 0 | 81 | 378 | 741 | 0.00% | 1.1787 |
| wait_retry | 459 | 0 | 105 | 354 | 741 | 0.00% | 1.1726 |
| robust_wait_retry | 108 | 0 | 1 | 107 | 1092 | 0.00% | 1.2220 |
| learned_hgb | 109 | 0 | 50 | 59 | 1091 | 0.00% | 0.9900 |
| learned_gp | 49 | 0 | 10 | 39 | 1151 | 0.00% | 1.0034 |
| always_defer | 0 | 0 | 0 | 0 | 1200 | 정의되지 않음 | 1.0000 |

### out_of_bounds: 정책당 600개 parent

| 정책 | 시작 | 실패 | 완료 | 안전중단 | 보류 | 시작 조건부 실패율 | 평균 비용 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| timed_speed | 600 | 24 | 16 | 560 | 0 | 4.00% | 1.8608 |
| joint_fixed | 600 | 26 | 19 | 555 | 0 | 4.33% | 1.9713 |
| joint_independent_map | 600 | 35 | 29 | 536 | 0 | 5.83% | 2.2428 |
| joint_adaptive | 600 | 35 | 32 | 533 | 0 | 5.83% | 2.2394 |
| wait_distance | 600 | 34 | 32 | 534 | 0 | 5.67% | 2.2101 |
| wait_forecast | 384 | 37 | 144 | 203 | 216 | 9.64% | 2.2107 |
| wait_slow | 415 | 37 | 140 | 238 | 185 | 8.92% | 2.2189 |
| wait_retry | 415 | 37 | 160 | 218 | 185 | 8.92% | 2.1983 |
| robust_wait_retry | 236 | 1 | 29 | 206 | 364 | 0.42% | 1.2489 |
| learned_hgb | 69 | 16 | 27 | 26 | 531 | 23.19% | 1.4956 |
| learned_gp | 29 | 6 | 8 | 15 | 571 | 20.69% | 1.1884 |
| always_defer | 0 | 0 | 0 | 0 | 600 | 정의되지 않음 | 1.0000 |

정책 이름은 README의 구현 파일과 직접 대응한다. timed_speed는 계산 예약을 포함한 속도 경계 기준선이며 v0.8의 기존 표를 그대로 복사한 것이 아니다. 같은 v0.9 시간·경로·parent에서 짝지은 비교로 해석한다. v0.8과 v0.9 표의 차이 전체를 한 변경의 인과 효과로 계산하지 않는다.

평균 비용은 실패 20, 보류 1, 안전중단 1.10, 정상 완료 0에 관측당 0.005와 검사당 0.001을 합한 사전 고정 proxy다. 모든 주 정책의 query 비용은 0이다. 실제 에너지, 장비 생산 손실 또는 금액을 측정한 단위는 아니다. 비용 1인 항상 보류 기준선과 정상 완료율을 함께 확인해야 한다.

## 5. 쌍을 맞춘 개선과 손실

차이는 앞 정책에서 뒤 정책을 뺀 값이다. 완료 차이는 percentage point, 비용 차이는 원래 proxy 단위다. 구간은 고정된 세 모델 run 안에서 parent를 짝지어 재표집한 2,000회 bootstrap이며 다중비교 보정을 하지 않은 탐색적 구간이다. 모델 run 자체를 미래 모델 모집단처럼 재표집해 보장하지 않는다.

### nominal

| 짝지은 비교 | 완료 차이 pp [95% 구간] | 비용 차이 [95% 구간] | 얻은 / 잃은 완료 | 제거 / 새로 발생한 실패 |
| --- | --- | --- | --- | --- |
| joint_fixed − timed_speed | +0.00 [+0.00, +0.00] | +0.0567 [+0.0549, +0.0585] | 0 / 0 | 0 / 0 |
| joint_adaptive − joint_fixed | +1.17 [+0.58, +1.83] | -0.0069 [-0.0126, -0.0018] | 14 / 0 | 0 / 0 |
| joint_adaptive − joint_independent_map | +0.00 [+0.00, +0.00] | +0.0000 [+0.0000, +0.0000] | 0 / 0 | 0 / 0 |
| wait_distance − joint_adaptive | +0.00 [+0.00, +0.00] | +0.0067 [+0.0053, +0.0082] | 0 / 0 | 0 / 0 |
| wait_forecast − wait_distance | +0.83 [+0.17, +1.58] | +0.0314 [+0.0250, +0.0380] | 14 / 4 | 0 / 0 |
| wait_slow − wait_forecast | -0.42 [-0.83, -0.08] | +0.0040 [+0.0010, +0.0074] | 0 / 5 | 0 / 0 |
| wait_retry − wait_slow | +0.75 [+0.33, +1.25] | +0.0016 [-0.0024, +0.0049] | 9 / 0 | 0 / 0 |
| robust_wait_retry − wait_retry | -6.17 [-7.50, -4.83] | +0.0341 [+0.0218, +0.0472] | 0 / 74 | 0 / 0 |
| learned_hgb − wait_retry | -1.58 [-2.33, -0.92] | -0.1984 [-0.2056, -0.1905] | 0 / 19 | 0 / 0 |
| learned_gp − learned_hgb | -1.67 [-2.67, -0.75] | +0.0076 [+0.0005, +0.0147] | 6 / 26 | 0 / 0 |

### joint_shift

| 짝지은 비교 | 완료 차이 pp [95% 구간] | 비용 차이 [95% 구간] | 얻은 / 잃은 완료 | 제거 / 새로 발생한 실패 |
| --- | --- | --- | --- | --- |
| joint_fixed − timed_speed | +0.00 [+0.00, +0.00] | +0.0510 [+0.0495, +0.0525] | 0 / 0 | 0 / 0 |
| joint_adaptive − joint_fixed | +1.58 [+0.92, +2.33] | -0.0106 [-0.0172, -0.0045] | 19 / 0 | 0 / 0 |
| joint_adaptive − joint_independent_map | +0.00 [+0.00, +0.00] | +0.0000 [+0.0000, +0.0000] | 0 / 0 | 0 / 0 |
| wait_distance − joint_adaptive | +0.00 [+0.00, +0.00] | +0.0084 [+0.0069, +0.0099] | 0 / 0 | 0 / 0 |
| wait_forecast − wait_distance | +3.42 [+2.41, +4.50] | +0.0194 [+0.0097, +0.0280] | 43 / 2 | 0 / 0 |
| wait_slow − wait_forecast | -0.67 [-1.50, +0.17] | +0.0037 [-0.0032, +0.0106] | 9 / 17 | 0 / 0 |
| wait_retry − wait_slow | +2.00 [+1.25, +2.83] | -0.0061 [-0.0129, -0.0002] | 24 / 0 | 0 / 0 |
| robust_wait_retry − wait_retry | -8.67 [-10.33, -7.08] | +0.0494 [+0.0355, +0.0637] | 0 / 104 | 0 / 0 |
| learned_hgb − wait_retry | -4.58 [-5.83, -3.42] | -0.1826 [-0.1929, -0.1723] | 1 / 56 | 0 / 0 |
| learned_gp − learned_hgb | -3.33 [-4.50, -2.25] | +0.0134 [+0.0056, +0.0210] | 3 / 43 | 0 / 0 |

### out_of_bounds

| 짝지은 비교 | 완료 차이 pp [95% 구간] | 비용 차이 [95% 구간] | 얻은 / 잃은 완료 | 제거 / 새로 발생한 실패 |
| --- | --- | --- | --- | --- |
| joint_fixed − timed_speed | +0.50 [+0.00, +1.00] | +0.1105 [+0.0447, +0.2063] | 3 / 0 | 0 / 2 |
| joint_adaptive − joint_fixed | +2.17 [+1.16, +3.50] | +0.2680 [+0.1061, +0.4645] | 13 / 0 | 0 / 9 |
| joint_adaptive − joint_independent_map | +0.50 [+0.00, +1.17] | -0.0035 [-0.0090, +0.0007] | 3 / 0 | 0 / 0 |
| wait_distance − joint_adaptive | +0.00 [+0.00, +0.00] | -0.0293 [-0.0925, +0.0027] | 0 / 0 | 1 / 0 |
| wait_forecast − wait_distance | +18.67 [+15.67, +22.00] | +0.0007 [-0.2477, +0.2513] | 114 / 2 | 7 / 10 |
| wait_slow − wait_forecast | -0.67 [-3.00, +1.67] | +0.0082 [-0.0755, +0.1007] | 23 / 27 | 1 / 1 |
| wait_retry − wait_slow | +3.33 [+2.00, +4.83] | -0.0207 [-0.0324, -0.0103] | 20 / 0 | 0 / 0 |
| robust_wait_retry − wait_retry | -21.83 [-25.33, -18.67] | -0.9494 [-1.3342, -0.5935] | 3 / 134 | 36 / 0 |
| learned_hgb − wait_retry | -22.17 [-25.33, -19.00] | -0.7027 [-1.0092, -0.4527] | 0 / 133 | 21 / 0 |
| learned_gp − learned_hgb | -3.17 [-4.83, -1.67] | -0.3072 [-0.5599, -0.0840] | 3 / 22 | 12 / 2 |

완료율이나 실패율의 순변화만으로 모든 사례가 개선됐다고 판단하지 않는다. 기존 실패가 사라지는 동시에 다른 parent에서 새 실패가 생길 수 있다. report_data.json에는 변화한 parent ID와 case별 전이도 남겼다. 가정 밖 실패의 abort 전후 분류는 재시도가 있으면 마지막으로 기록된 abort 시각에 대한 분류이며, 첫 개입의 정확한 원인을 모두 재구성한 것으로 해석하지 않는다.

## 6. 행동이 실제로 사용됐는가

| 조건 | 정책 | home 대기 요청 | 마지막 시도 저속 | 재시도 요청 | 재시도 뒤 완료 |
| --- | --- | --- | --- | --- | --- |
| nominal | wait_forecast | 1038 | 0 | 0 | 0 |
| nominal | wait_slow | 1030 | 73 | 0 | 0 |
| nominal | wait_retry | 1074 | 73 | 100 | 9 |
| nominal | robust_wait_retry | 1185 | 69 | 36 | 0 |
| nominal | learned_hgb | 41 | 1 | 12 | 5 |
| nominal | learned_gp | 24 | 1 | 7 | 3 |
| joint_shift | wait_forecast | 1087 | 0 | 0 | 0 |
| joint_shift | wait_slow | 1085 | 155 | 0 | 0 |
| joint_shift | wait_retry | 1121 | 134 | 119 | 24 |
| joint_shift | robust_wait_retry | 1195 | 64 | 20 | 0 |
| joint_shift | learned_hgb | 61 | 7 | 16 | 5 |
| joint_shift | learned_gp | 16 | 3 | 6 | 2 |
| out_of_bounds | wait_forecast | 543 | 0 | 0 | 0 |
| out_of_bounds | wait_slow | 506 | 230 | 0 | 0 |
| out_of_bounds | wait_retry | 509 | 213 | 45 | 20 |
| out_of_bounds | robust_wait_retry | 592 | 159 | 32 | 5 |
| out_of_bounds | learned_hgb | 32 | 10 | 2 | 0 |
| out_of_bounds | learned_gp | 6 | 4 | 0 | 0 |

저속 수는 scalar 결과에 보존된 마지막 시작 시도의 속도로 계산한다. 그 이전 모든 시도의 저속 사용 횟수라고 부르지 않는다. 전체 행동은 audit subset의 trace에서 더 자세히 확인할 수 있다. 효용 예측 때문에 선택지가 실제로 사용됐더라도 그 사실만으로 생산성 개선이나 안전을 입증하지는 않는다.

## 7. 원인 분리 실험에서 드러난 한계

### 7.1 응답 내용의 이득과 기다림의 이득

360개 parent에서 재해석 응답, fresh 응답, fresh와 재해석 내용을 각각 가리는 1,080개 동일 시각 대조를 수행했다. 모두 물리 경로와 최종 outcome이 같았다. 응답 비용과 지연은 유지했고, 기존 valid 관측과 공통 stream을 지우지 않았다. 따라서 현재 호환 감독기에서 추가 응답 내용의 행동상 이득을 입증하지 못했다.

가정 밖 120개에서는 즉시 reuse 완료 4개, fresh 완료 31개였다. 그러나 fresh와 같은 시간까지 무료로 기다린 reuse도 31개를 완료했다. 평균 비용은 즉시 reuse 1.89108, 무료 대기 1.67789, fresh 1.97789였다. fresh의 완료 증가를 새 이미지의 정보 이득으로 귀속할 수 없다. 기다리는 동안 달라진 실제 환경과 공통 stream 도착을 포함한 효과다. 두 정책의 실패 수가 각각 5개라도 동일한 5개는 아니며, 기존 실패 1개를 제거하고 다른 parent에서 실패 1개를 새로 만들었다.

공통 처리 stream의 [0,1) 구간을 제거한 별도 120개 실험에서는 내용 대조 360개 중 경로 차이가 2개 나왔지만 이는 동일한 parent 한 개에 관한 두 대조였다. 최종 outcome 차이는 0개였다. 처리 채널 장애 fixture에서도 행동상 가치가 충분히 입증되지 않았다. 실제 카메라 고장의 재현이나 일반적인 정보 무용성 정리는 아니다.

따라서 주 연구의 학습기는 query 종류 대신 전체 제어 구성을 선택한다. query 가치 주장을 살리려면 실제로 관측이 추가되는 경로, 객체 등장·가림, 좌표 변환 변경과 판단 결과를 연결한 새 실험이 필요하다. 이번 결과를 유리하게 만들기 위해 공통 stream을 사후 삭제하지 않았다.

### 7.2 장비 반응 지연과 제동 약화

같은 240개 joint_shift parent에서 실제 지연 0.04/0.10초와 퇴피 가속도 8/4 m/s²를 교차시켰다. 명목 접근 계획은 그대로 두었다. 이전 선언을 유지했을 때 각 요인의 단독 변경에서는 관측 실패가 0개였고, 두 변화가 함께 있는 0.10초·4 m/s²에서 5개 실패가 발생했다.

정확한 실제 쌍을 감독기에 선언하면 이 5개 실패는 없어졌지만 기존 완료 9개도 모두 사라졌다. 평균 비용은 1.49545에서 1.12600으로 낮아졌지만 항상 보류의 1보다 높았다. 이는 실패 기전의 명시적인 개입 실험이다. 실제 PHT가 건강 상태를 추정했다는 증거가 아니며, 정확한 값의 oracle 선언과 주 연구의 유한 장비 집합을 구분한다.

### 7.3 환경 요인을 하나씩 바꾼 실험

120개 parent에서 속도, 가속도, 센서 잡음, 지연 및 선언한 복합 조건을 비교했다. 센서 잡음만 두 배로 키운 처리에서 실제 관측 오차가 선언 반경을 넘은 감사 사례는 0개였다. 따라서 이 결과를 센서 경계 위반의 재현이라고 부르지 않는다. 가속도만 키운 처리에서는 30개 parent가 8 m/s²를 넘었지만 이 호환 감독기의 물리 보장은 속도 경계를 사용하므로, 그 변화가 곧 해당 감독기의 가정 위반이라고 단정하지 않는다.

호환 reuse에서 환경 복합 변화만으로는 실패 0개였고 장비 변화까지 합치면 7개였다. fresh에서는 환경 복합 변화에 실패 1개, 장비까지 합치면 5개였다. 수치가 보여주는 것은 이 표본에서의 상호작용이며 하나의 요인이 항상 필요하거나 충분하다는 정리가 아니다.

### 7.4 같은 과거에서 다른 미래

stationary 원본과 미래 침범 branch 20쌍을 만들었다. 0.7초 이전에 도착한 세 query bank의 관측과 입력 특징은 bitwise로 같았고, branch 이후 무개입 nominal 경로의 침범 결과는 달랐다. 이는 과거 정보만으로 구별할 수 없는 미래가 존재한다는 구성적 진단이다. 이후 센서를 갱신하고 퇴피할 가능성까지 막힌다는 뜻은 아니다. 실제 감독 정책의 기록된 실패는 0개였으며 생산성을 포기한 경우를 함께 남겼다.

근거: results/locked_diagnostics의 원시 행과 pairing checks, results/diagnostic_analysis_v09/diagnostic_report_data.json. 이 진단은 v0.8 호환 고정 감독기를 사용하므로 v0.9 공동 상태 감독기의 최종 성능에 그대로 대입하지 않는다.

## 8. 사용자 specialty와 연결한 부분의 평가

| 연구 방향 | 이번 구현 | 결과의 판단 범위 | 아직 구현하지 않은 부분 |
| --- | --- | --- | --- |
| ABC·관측 보정 | 보정 cue와 잔여 오차, 공동 지도 오차 분리, 내용 차단 대조 | 추가 응답의 행동 가치를 직접 시험했으나 기본 대조의 물리 차이는 0 | 실제 detector 후보·NMS·edge별 ABC 재현 |
| PHT·물리 건강과 시간 | 명령 지연·제동 교차 실험, 네 장비 모형, watchdog | 실제 건강 상태가 제약을 바꿔야 할 이유를 진단 | 센서 기반 건강 상태 추정, PHT LSTM, online 유효 경계 학습 |
| GP·불확실성 의사결정 | 구성별 GP 비용 평균·표준편차, 독립 비용 상한 보정 | HGB 대조, 보류 포함 비교와 held-out coverage | 원래 GP-MILP의 완전 재현, 다중 작업 resource scheduling |
| SLAM과 시공간 정합 | 실제 ORB-SLAM3, online/final 분리, map 사건과 가용 시각 | 실제 영상 처리와 큐·재지역화 결과를 측정 | 실제 객체·작업장 좌표·액추에이터의 전체 실시간 결합 |

GP는 같은 55개 pre-query 관측 특징으로 네 제어 구성의 비용을 예측한다. 선택 점수는 평균 + 0.25×표준편차이며 항상 보류 비용 1과 비교한다. HGB는 예측 평균으로 같은 구성을 비교한다. GP의 표준편차는 물리 안전 오차가 아니며 주 감독기의 경계를 줄이는 데 쓰지 않는다. 별도 120개 보정 parent에서 네 구성의 비용을 함께 덮도록 만든 목표 90% 상한은 진단용이다. 이 상한을 썼다고 선택된 부분집합의 실패 위험이나 조건부 coverage가 자동 보장되지 않는다.

| Run | 조건 | 비용 벡터 수 | 네 구성 공동 coverage | GP 활성 선택 수 | 선택 비용 coverage |
| --- | --- | --- | --- | --- | --- |
| 1103 | nominal | 400 | 90.25% | 51 | 54.90% |
| 1103 | joint_shift | 400 | 93.75% | 21 | 42.86% |
| 1103 | out_of_bounds | 200 | 82.00% | 7 | 71.43% |
| 1151 | nominal | 400 | 92.00% | 28 | 46.43% |
| 1151 | joint_shift | 400 | 90.75% | 19 | 15.79% |
| 1151 | out_of_bounds | 200 | 82.50% | 10 | 40.00% |
| 1201 | nominal | 400 | 93.00% | 31 | 32.26% |
| 1201 | joint_shift | 400 | 92.50% | 13 | 30.77% |
| 1201 | out_of_bounds | 200 | 80.50% | 12 | 33.33% |

원래 논문의 모델을 이름만 붙여 채택하지 않았다. ABC는 후보와 정답이, PHT는 상태·부하·반응 이력이, GP-MILP는 실제로 결합할 작업·자원 제약이 필요하다. 이번 구현은 그 연결을 시험할 수 있는 데이터 계약과 대조 실험을 만들고, GP 구성 선택의 추가 효용은 위의 같은 parent 비교와 최종 채택 조건으로 판단한다. 성과를 이력서나 연구 소개에 옮길 때도 원래 방법 전체를 재현했다고 쓰지 않는다.

## 9. 인증 방법과 탈락 이유

전체, 두 domain, 네 case와 여덟 domain×case의 15개 필수 그룹을 유지했다. 전체 세 run의 오류 확률 0.05를 run과 네 후보에 배분하여 후보별 검정 수준은 0.00416667다. 실패 0개라도 그룹당 시작 표본이 최소 107개 있어야 5% 위험 조건을 통과할 수 있다. 5%는 이번 연구의 판단 기준이며 산업 장비의 허용 위험 기준이나 규제 인증 수치가 아니다.

한 후보는 모든 위험 그룹, 기준선 대비 완료 우월성, 평균 비용 1 미만, 기준선 대비 평균 비용 우월성을 동시에 만족해야 한다. 위험은 선택 조건부 exact binomial, 완료는 짝지은 discordant outcome의 exact test, 비용은 사전 support [0,21]에 대한 empirical Bernstein 상한을 사용했다. 비용 차이 support는 [−21,21]이다. 표본의 실제 최소·최대값으로 support를 좁히지 않았다. 지원 범위는 최대 104개 capture, 64개 결정, terminal loss 20에서 비용이 20.584 이하라는 등록된 한계로 정당화하고 모든 행에서 검사한다.

Intersection-union 검정에서는 필수 조건을 모두 통과해야 한다. 한 참인 귀무가설이 있을 때 모든 조건의 통과 사건은 그 참인 가설을 잘못 기각하는 사건에 포함되므로 그룹 간 독립성을 요구하거나 그룹 수를 다시 Bonferroni 분모에 넣을 필요가 없다. 후보 사이에는 Bonferroni를 유지한다. 이 논리는 잘못된 정책 채택의 통제이며, 표에 보이는 모든 개별 수치 상한을 동시에 덮는 신뢰구간 주장과는 다르다. 근거 [3]~[5].

| Run | 후보 | 위험 통과 | 효용 통과 | 통과하지 못한 조건 | 미통과 위험 그룹 수 |
| --- | --- | --- | --- | --- | --- |
| 1103 | wait_retry | 아니오 | 아니오 | risk_all_groups, mean_cost_below_limit, paired_cost_superiority | 5 |
| 1103 | robust_wait_retry | 아니오 | 아니오 | risk_all_groups, completion_superiority, mean_cost_below_limit, paired_cost_superiority | 14 |
| 1103 | learned_hgb | 아니오 | 아니오 | risk_all_groups, completion_superiority, mean_cost_below_limit, paired_cost_superiority | 12 |
| 1103 | learned_gp | 아니오 | 아니오 | risk_all_groups, completion_superiority, mean_cost_below_limit, paired_cost_superiority | 13 |
| 1151 | wait_retry | 아니오 | 아니오 | risk_all_groups, mean_cost_below_limit, paired_cost_superiority | 5 |
| 1151 | robust_wait_retry | 아니오 | 아니오 | risk_all_groups, completion_superiority, mean_cost_below_limit, paired_cost_superiority | 14 |
| 1151 | learned_hgb | 아니오 | 아니오 | risk_all_groups, completion_superiority, mean_cost_below_limit, paired_cost_superiority | 14 |
| 1151 | learned_gp | 아니오 | 아니오 | risk_all_groups, completion_superiority, mean_cost_below_limit, paired_cost_superiority | 14 |
| 1201 | wait_retry | 아니오 | 아니오 | risk_all_groups, mean_cost_below_limit, paired_cost_superiority | 5 |
| 1201 | robust_wait_retry | 아니오 | 아니오 | risk_all_groups, completion_superiority, mean_cost_below_limit, paired_cost_superiority | 14 |
| 1201 | learned_hgb | 아니오 | 아니오 | risk_all_groups, completion_superiority, mean_cost_below_limit, paired_cost_superiority | 11 |
| 1201 | learned_gp | 아니오 | 아니오 | risk_all_groups, completion_superiority, mean_cost_below_limit, paired_cost_superiority | 14 |

그룹별 정확한 실행 수·상한·p값과 비용 상한은 run별 certificate.json 및 report_data.json에 있다. 실행 0개 그룹은 조건부 위험을 0으로 넣지 않고 p=1, 상한=1로 남긴다. 표본 평균이 좋지만 상한이 기준을 넘는 경우와 관측 평균 자체가 기준을 이기지 못한 경우도 분리했다. 인증을 통과시키기 위해 사후 그룹 삭제나 추가 표본 선택을 하지 않았다.

## 10. 계산 예산과 실제 지연 연구

최종 주 평가에서 실제로 계측한 기본 제어 결정은 285,602개다. 결정 시간 중앙값 1.898 ms, 95백분위 22.611 ms, 최댓값 216.233 ms였고 20 ms를 넘은 결정은 22,121개다. 이 분포는 원시 결정별 시간을 모아 계산했다. 에피소드별 백분위의 평균을 전체 백분위로 보고하지 않았다.

주 평가에서는 측정 초과가 정책의 행동을 바꾸지 않으므로 고정된 IID 합성 모형에 관한 검정을 할 수 있다. 이 조건부 성능이 실측 계산 지연을 자동으로 만족했다는 뜻은 아니다. 학습 정책의 주 실험 제어 시간은 선택한 기본 구성의 저장된 시간으로 투영한 값이며 학습 정책 전체를 별도로 실행한 시간과 구분한다.

별도 실측 시간 연구는 첫 run의 각 domain에서 첫 40개 parent를 outcome을 읽기 전에 고정하고, 다섯 정책의 600개 결과를 실행했다. 20 ms 초과 시 모형 watchdog이 정해진 시각에 퇴피 명령을 내리고 늦은 계산 결과를 폐기한다. 선택기 자체의 초과는 보류로 처리한다. 해당 시간 배열을 다시 주입한 물리 결과 재생을 모든 실제 제어 실행에 대해 확인했다. watchdog 자체가 독립적으로 제때 동작한다는 가정은 실제 하드웨어에서 측정하지 않았다.

실측 시간 연구의 정책·조건별 상세 전이는 results/measured_runtime/paired_summary.csv, 지연은 timing_summary.json, 재생 일치는 replay_checks.json에 있다. 아래 표는 저장된 필드를 직접 제시한다.

| domain | policy | conditional_failed | completion_difference | loss_difference |
| --- | --- | --- | --- | --- |
| nominal | joint_adaptive | 0 | 0.0000 | -0.0044 |
| nominal | wait_retry | 0 | 0.0000 | -0.0004 |
| nominal | robust_wait_retry | 0 | 0.0000 | 0.0008 |
| nominal | learned_hgb | 0 | 0.0000 | 0.0000 |
| nominal | learned_gp | 0 | 0.0000 | 0.0000 |
| joint_shift | joint_adaptive | 0 | 0.0000 | 0.0000 |
| joint_shift | wait_retry | 0 | 0.0000 | -0.0000 |
| joint_shift | robust_wait_retry | 0 | 0.0250 | -0.0316 |
| joint_shift | learned_hgb | 0 | 0.0000 | 0.0000 |
| joint_shift | learned_gp | 0 | 0.0000 | 0.0000 |
| out_of_bounds | joint_adaptive | 2 | 0.0000 | 0.0000 |
| out_of_bounds | wait_retry | 3 | -0.0250 | 0.0238 |
| out_of_bounds | robust_wait_retry | 0 | 0.1000 | -0.0897 |
| out_of_bounds | learned_hgb | 3 | 0.0000 | -0.0000 |
| out_of_bounds | learned_gp | 1 | 0.0000 | 0.0000 |

공유 호스트 부하는 에피소드 간 독립이 아니며 다른 실험의 실행 시기에도 달라진다. 이 자료에 주 연구의 IID 인증을 적용하지 않는다. 다른 시점의 실측 watchdog 결과가 더 좋아 보이더라도 계산 지연이 성능을 개선한다는 일반 인과 결론은 낼 수 없다. 동일 기록의 exact replay와 새로운 호스트 측정을 구분한다.

## 11. 실제 영상 SLAM 결과

공식 ORB-SLAM3 commit 4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4를 빌드했다. 공식 TUM1/TUM2 설정으로 fr1_xyz와 fr2_desk를 FIFO와 latest 도착 프레임 처리, 각 두 번씩 총 8회 실행했다. RGB와 depth의 늦은 촬영 시각 이후에만 입력을 노출했고 실제 decode, TrackRGBD, map snapshot 완료 뒤의 available_at을 기록했다. 미래 영상을 미리 읽거나 기존 포즈 로그를 사후로 줄인 실험이 아니다. 근거 [6], [7].

| 영상 | 큐 | 반복 | 처리 / 입력 | online ATE mm | final ATE mm | 유효·200 ms 이내 결정 | 공개 age p95 ms |
| --- | --- | --- | --- | --- | --- | --- | --- |
| fr1_xyz | fifo | 0 | 792 / 792 | 10.713 | 10.569 | 98.31% | 129.1 |
| fr1_xyz | latest | 0 | 768 / 792 | 10.262 | 10.347 | 99.62% | 57.7 |
| fr2_desk | fifo | 0 | 2893 / 2893 | 35.104 | 18.890 | 0.66% | 12677.6 |
| fr2_desk | latest | 0 | 2342 / 2893 | 35.655 | 17.462 | 97.12% | 87.1 |
| fr1_xyz | fifo | 1 | 792 / 792 | 10.593 | 10.771 | 5.08% | 4593.9 |
| fr1_xyz | latest | 1 | 583 / 792 | 10.654 | 10.594 | 96.99% | 82.4 |
| fr2_desk | fifo | 1 | 2893 / 2893 | 33.135 | 20.375 | 1.87% | 29939.1 |
| fr2_desk | latest | 1 | 2036 / 2893 | 41.934 | 19.083 | 92.92% | 122.7 |

신선도 비율의 분모는 센서 재생 구간의 20 Hz 결정 격자다. cold-start vocabulary 로딩과 초기화는 별도 기록했고 이 비율에 포함하지 않는다. fr2_desk FIFO의 200 ms 이내 valid 포즈 사용률은 두 반복에서 약 0.66%, 1.87%, latest에서는 97.12%, 92.92%였다. 그러나 fr1_xyz FIFO도 반복에 따라 98.31%에서 5.08%로 크게 달랐다. 병행 제어 실험과 공유 호스트 부하가 있으므로 보편적인 속도 배수나 폰 성능 보장으로 일반화하지 않는다.

ATE는 고정 scale=1의 SE(3) 정합 후 RMSE다. 최종 최적화 궤적과 당시 공개된 online 궤적을 분리했다. ATE만 TUM 저자의 참조 alignment 함수와 수치 대조했으며 최대 차이는 약 8.01×10⁻¹⁶ m였다. RPE는 TUM 수학적 정의를 자체 구현하며, 1초 뒤 최근접 추정 endpoint를 ±0.02초 범위에서 선택한 상대 오차다. GT도 0.02초 이내 후보의 greedy 일대일 매칭을 사용한다. 공식 TUM CLI의 모든 pair 선택 규칙과 동일하다고 주장하지 않는다. GT 대응 수, RPE pair 수와 회전 오차는 real_slam/Real_SLAM_Results_KO.md 및 각 metrics.json에 있다.

latest가 처리한 프레임 집합은 FIFO와 다르며 GT가 없는 구간도 있다. 처리하지 않은 프레임까지 tracking 성공으로 계산하지 않고, 작은 ATE 차이를 동일 시점의 정확도 우열 검정으로 해석하지 않는다. 최종 궤적의 사후 최적화 점수를 당시 온라인으로 공개됐던 포즈의 정확도로 소급 적용하지 않는다.

fr2_desk의 네 실행에서는 실제 CorrectLoop() 완료 로그가 각각 1회 있었다. RGB와 depth를 모두 0값으로 대체한 별도 장애 주입 실험에서, 0.5초 가림 한 번에서는 재지역화 성공 1회, 동일 map ID 유지, 영상 복원 뒤 유효 포즈 공개까지 1.122초가 관측됐다. 2초 가림 한 번에서는 재지역화가 실패하고 새 map ID가 생성됐으며 유효 포즈 공개까지 6.524초였다. 짧은 조건은 긴 조건의 실패 뒤 별도 선언한 탐색 실험이고 가림 시점도 다르다. 이를 0.5초의 보장 한계나 2초의 일반 실패 경계로 정하지 않는다.

map revision은 관측한 카운터 변화의 로컬 epoch다. TrackRGBD 전후 snapshot이 같아도 포즈·맵의 원자적 일관성이 증명되는 것은 아니다. 새 map ID의 생성 뒤 OK가 됐다는 이유로 기존 task 좌표에서 제어를 재개하면 안 된다. task frame 재정합, 객체 identity와 작업 상태 재검증이 추가로 필요하다. 이번 real SLAM 출력에는 정당화된 실제 객체 점유 오차와 액추에이터 측정이 없으므로 합성 제어와의 전체 물리 안전을 주장하지 않는다.

## 12. 개선 방향과 채택 조건

| 우선순위 | 이번 결과로 정한 방향 | 다음 채택에 필요한 증거 |
| --- | --- | --- |
| 1 | 공동 상태와 행동 확장의 이득을 같은 parent 비교로 유지·평가 | 완료 증가와 비용 감소를 동시에 보여 주고 필수 위험 그룹의 실행 증거 확보 |
| 2 | 실제 반응 지연·제동·연산 시간 계약을 먼저 측정 | 등록한 parameter 집합에 실제 장비가 들어가는지, 독립 watchdog의 최악 지연이 유효한지 확인 |
| 3 | SLAM의 최신 프레임 처리와 포즈 가용 시각 보존 | 더 어려운 장면에서 frame 생략에 따른 추적 손실, 지도 reset 후 task frame 복구 시험 |
| 4 | ABC를 실제 detector 후보와 독립 3D 객체 정답에 연결 | 같은 시각·비용에서 correction 내용만 바꿨을 때 행동과 위험·완료 지표가 개선 |
| 5 | PHT를 반응·제동 parameter의 건강 상태 추정에 연결 | 부하·온도·노화 등 실제 이력과 보정 자료, 실패 시 보수적 fallback |
| 6 | GP는 HGB와 보류 기준선을 이기는 경우에 사용 | cost coverage, 실제 선택기 시간, 등록된 위험·완료·비용 조건 |
| 7 | MILP는 다중 작업·마감·자원이 생길 때 추가 | 단일 작업 정책보다 어떤 결합 제약을 해결하는지와 solver deadline·fallback 실증 |

iPhone과 Android의 선택은 현재 성능을 결정하는 검증 근거가 아니다. 공식 TUM 자료로 영상 SLAM의 정확도와 가용 시각을 평가하는 경로를 먼저 완성했다. 모바일 단계에서는 동일한 capture·available·map/identity 계약을 유지하고, 선택한 기기의 실제 센서 동기화·depth 제공·추정 시간·열 부하를 측정해야 한다. 이번 실험을 iPhone 또는 Android에서 실행했다고 쓰지 않는다.

## 13. 검증 범위와 보존

최종 통합 검증은 332,097개 항목, 실패 0개로 PASS였다. 수치 비교의 최대 기록 차이는 9.99e-15다. 이는 독립 물리 실험 수가 아니라 hash·일관성·통계·저장된 기하 계산의 검사 수다.

실제 SLAM 별도 검증은 46,931개 항목을 통과했다. 단위·행동 테스트 49개와 SLAM 테스트 13개도 통과했다. 기존 v0.8 manifest의 381개 파일과 원본 archive SHA256은 끝까지 일치했다. 원본 ZIP을 새 패키지에 그대로 포함한다.

독립 기하 감사의 등록 범위는 각 run·domain의 첫 3개 parent, 9개 물리 arm이다. 전체 243개 trajectory 감사이며 모든 36,000개 정책 행의 물리를 다른 구현으로 다시 계산한 것은 아니다. 모든 행에는 비용, 상태 분할, 선택 및 집계 일관성 검사를 적용했다. bootstrap 구간의 끝점은 다시 생성하지 않고 짝지은 평균과 구간 순서를 확인했다. 세부 검증의 수행·미수행 범위는 verification.json에 남겼다.

큰 외부 SLAM 원 영상·소스·빌드 산출물은 새 ZIP에 중복 넣지 않고 다운로드 주소, commit, 수신 archive hash, 수정 patch와 재현 명령을 제공한다. 저장된 실제 결과를 raw 영상 없이 재검증하는 portable 경로도 통과했다. 보고서, 소스, 원시 결과, 실패 ID, 모델, 프로토콜 및 파일 manifest를 함께 제공한다.

## 14. 근거와 재현 자료

내부 결과의 경로는 새 패키지의 workcell_r_v09 기준이다.

- results/locked_v09/protocol.json: 등록 설정, 소스 hash, 시간 모형과 분모.
- results/locked_v09/run_*/model_freeze.json, certificate.json, selection_freeze.json: 모델·기준선·순서·최종 선택.
- results/locked_v09/test_outcomes.csv, paired_comparisons.csv, case_metrics.csv: 최종 결과와 짝지은 비교.
- results/analysis_v09/report_data.json: 행동 사용, 실패 전이, 비용 coverage, 실제 결정 시간, 탈락 이유.
- results/locked_diagnostics 및 results/diagnostic_analysis_v09: 원인 분리 결과와 불변 입력 검사.
- results/measured_runtime: 실측 지연 결과와 시간 배열을 주입한 재생.
- real_slam/results, real_slam/Real_SLAM_Results_KO.md: 실제 입력 처리, online/final 평가 및 가림 실험.
- results/locked_v09/verification.json, baseline_preservation_final.json, MANIFEST.json: 검증과 보존.
- README.md: 원본 복원, 검증, 새 출력 디렉터리에서 재현하는 명령.

외부 1차 자료는 방법과 데이터의 출처다. 이 프로젝트의 수치는 외부 논문에서 가져오지 않고 위 실행 기록에서 계산했다.

1. [A predictive safety filter for learning-based control](https://arxiv.org/abs/1812.05506): 제약과 불확실성을 포함한 입력 검사.
2. [Implementing Speed and Separation Monitoring in Collaborative Robot Workcells](https://www.nist.gov/publications/implementing-speed-and-separation-monitoring-collaborative-robot-workcells), [Performance Metrics of Speed and Separation Monitoring](https://www.nist.gov/publications/performance-metrics-speed-and-separation-monitoring-shared-workspaces): 반응·제동 및 안전과 생산성의 함께 평가.
3. [Learn then Test](https://arxiv.org/abs/2110.01052): 학습 후 고정 정책의 위험 검사와 선택 조건부 평가.
4. [Berger and Hsu, Bioequivalence Trials, Intersection-Union Tests and Equivalence Confidence Sets](https://doi.org/10.1214/ss/1032280304): 모든 필수 조건을 통과시키는 IUT의 오류 통제.
5. [Maurer and Pontil, Empirical Bernstein Bounds and Sample Variance Penalization](https://arxiv.org/abs/0907.3740), Theorem 4: 사전 bounded support와 표본 분산에 기반한 평균 상한.
6. [ORB-SLAM3 공식 소스](https://github.com/UZ-SLAMLab/ORB_SLAM3), [논문](https://arxiv.org/abs/2007.11898): 실제 실행한 SLAM 구현.
7. [TUM RGB-D 공식 데이터](https://cvg.cit.tum.de/data/datasets/rgbd-dataset), [평가 도구](https://cvg.cit.tum.de/data/datasets/rgbd-dataset/tools), [고정 ATE 참조 코드](https://github.com/UZ-SLAMLab/ORB_SLAM3/blob/4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4/evaluation/evaluate_ate_scale.py): 영상, 정답 및 평가 정의.
