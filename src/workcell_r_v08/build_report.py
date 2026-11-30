#!/usr/bin/env python3
"""Render the final evidence-backed text report, without opening a preview."""
from __future__ import annotations
import json
from pathlib import Path
import pandas as pd
import numpy as np
from experiment import CONFIG,ROOT

NAMES={
 'adaptive_open_risk':'기존 위험 판단', 'adaptive_start_risk':'시작 검사 추가',
 'adaptive_warning_risk':'경고만 추가','adaptive_closed_risk':'같은 판단 + 실제 퇴피',
 'reinterpret_closed':'항상 재해석 + 감독','fresh_closed':'항상 새 촬영 + 감독',
 'adaptive_closed_value':'물리 결과 기반 선택','adaptive_closed_hazard':'물리 결과 선택 + 시간 예측',
 'always_defer':'항상 시작 보류','registered_selection':'인증에서 선택한 정책'}

def pct(x):return '정의되지 않음' if pd.isna(x) else f'{100*x:.2f}%'
def num(x,d=4):return '없음' if pd.isna(x) else f'{x:.{d}f}'
def table(headers,rows):
    return '\n'.join(['| '+' | '.join(headers)+' |','|'+'|'.join('---' for _ in headers)+'|']+
                     ['| '+' | '.join(str(v).replace('|','/') for v in r)+' |' for r in rows])
def jread(p):return json.loads(Path(p).read_text())

def main():
    out=ROOT/'results/locked_v08'
    metrics=pd.read_csv(out/'pooled_metrics.csv')
    paired=pd.read_csv(out/'paired_comparisons.csv')
    cases=pd.read_csv(out/'case_metrics.csv')
    certificates=jread(out/'certificates_summary.json')
    preservation=jread(out/'preservation_audit.json')
    vo=jread(out/'real_vo_causal_adapter.json')
    verification=jread(out/'verification.json')
    if verification.get('status')!='PASS' or verification.get('complete') is not True:
        raise RuntimeError('A complete passing verification is required before writing the report.')
    protocol=jread(out/'protocol.json')
    frames=[];audits=[];env=[];cert_full=[];runs=[]
    for seed in CONFIG['seeds']:
        d=out/f'run_{seed}'
        runs.append(jread(d/'complete.json'))
        cert_full.append(jread(d/'policy_certificate.json'))
        audits.extend(jread(d/'independent_runtime_audit.json'))
        env.extend(jread(d/'environment_audits.json'))
        for domain in ['nominal','joint_shift','out_of_bounds']:
            frames.append(pd.read_csv(d/f'outcomes_{domain}.csv'))
    raw=pd.concat(frames,ignore_index=True)
    def row(domain,policy):return metrics[(metrics.domain==domain)&(metrics.policy==policy)].iloc[0]
    def contrast(domain,left,right,metric):return paired[(paired.domain==domain)&(paired.left==left)&(paired.right==right)&(paired.metric==metric)].iloc[0]
    def main_table(domain):
        rows=[]
        for p in CONFIG['policies']:
            r=row(domain,p)
            rows.append([NAMES[p],int(r.n_started),int(r.n_failed),pct(r.completed),pct(r.safe_abort),
                         pct(r.deferred),pct(r.failure_started),num(r.loss),num(r.observations_used,2)])
        return table(['정책','시작 수','실패 수','정상 완료','안전중단','시작 보류','시작한 작업의 실패율','평균 비용','추가 관측 사용'],rows)
    known=raw[raw.domain.isin(['nominal','joint_shift'])]
    known_closed=known[known.policy.isin(['adaptive_closed_risk','reinterpret_closed','fresh_closed','adaptive_closed_value','adaptive_closed_hazard'])]
    closed_failure=int(known_closed.failed.sum())
    open_fail=int(known[known.policy=='adaptive_open_risk'].failed.sum())
    cnom=row('nominal','adaptive_closed_value');cshift=row('joint_shift','adaptive_closed_value')
    cstress=row('out_of_bounds','adaptive_closed_value')
    selected_count=sum(c['selected'] is not None for c in certificates)
    productivity=[]
    for domain in ['nominal','joint_shift']:
        a=raw[(raw.domain==domain)&(raw.policy=='adaptive_open_risk')]
        b=raw[(raw.domain==domain)&(raw.policy=='adaptive_closed_risk')]
        productivity.append([domain,int(a.started.sum()),int(a.outcome.eq('completed').sum()),
                             int(a.failed.sum()),int(b.outcome.eq('completed').sum()),
                             int(b.outcome.eq('safe_abort').sum()),
                             int((b.outcome.eq('safe_abort')&~b.nominal_failed).sum())])
    stress_fail=raw[(raw.domain=='out_of_bounds')&(raw.policy=='adaptive_closed_value')&raw.failed]
    stress_open=raw[(raw.domain=='out_of_bounds')&(raw.policy=='adaptive_open_risk')]
    stress_join=stress_fail.merge(stress_open[['seed','parent','started']],on=['seed','parent'],
                                 suffixes=('','_open'),validate='one_to_one')
    assert len(stress_join)==len(stress_fail) and not stress_join.started_open.any()
    assert stress_fail.aborted.all() and stress_fail.nominal_failed.all()
    value_certs=[p for c in cert_full for p in c['policies'] if p['policy']=='adaptive_closed_value']
    zero_failure_required=int(np.ceil(np.log(cert_full[0]['per_comparison_delta'])/np.log(0.95)))
    lines=[
      '# Workcell-R v0.8 구현 및 초기 실험 보고서',
      '', '작성일: 2026-11-25. 모든 수치는 저장된 실행 결과와 검증 기록에서 계산했다.',
      '', '## 1. 결과와 현재 판단',
      '', '이번 개발의 제어 성능 수치는 CPU에서 실행한 합성 물리 환경의 결과다. 실제 영상 자료는 별도의 VO 가용성 검사에 사용했다.',
      '', '실제 실행 시점의 확인, 실행 중 도착한 관측에 의한 감독, 유한한 가속도와 제어 지연을 가진 퇴피, 최종 정책의 선택 조건부 위험 검증을 구현했다. 과거·현재·미래를 하나의 연속 경로로 만들었고, 실제 VO 로그의 가용 시각을 기존 실행 계약에 연결하는 별도 어댑터도 추가했다.',
      '', f'새 평가에는 알려진 두 조건 각 3,000개와 가정 밖 조건 1,500개, 총 7,500개 독립 parent가 사용되었다. 같은 parent에서 9개 정책을 비교한 67,500행은 67,500개의 독립 물리 실험을 의미하지 않는다. 알려진 조건에서 기존 위험 판단 arm의 실패는 {open_fail}건이었다. 실제 퇴피를 사용하는 다섯 arm의 기록된 실패를 합하면 {closed_failure}건이며, 이 합계 역시 공유 parent에 대한 정책별 결과 수다.',
      '', f'물리 결과 기반 선택 정책의 정상 완료율은 nominal {pct(cnom.completed)}, joint shift {pct(cshift.completed)}였다. 평균 비용은 각각 {num(cnom.loss)}, {num(cshift.loss)}였다. 낮은 실패율과 함께 정상 완료, 안전중단, 시작 보류를 확인해야 한다. 항상 시작을 보류하는 기준선의 비용은 1이다.',
      '', f'가정 밖 조건에서는 같은 정책이 {int(cstress.n_started)}개 작업을 시작해 {int(cstress.n_failed)}개에서 실패했다. 시작 조건부 실패율은 {pct(cstress.failure_started)}이고 전체 요청당 실패율은 {pct(cstress.failure_all)}다. 알려진 조건에서의 침범 감소가 임의의 새로운 조건으로 이어지지 않았으며, 이 부분은 해결되지 않은 실패다.',
      '', f'사전 등록한 5개 run 중 {selected_count}개에서 모든 필수 위험 검사를 통과한 활성 정책이 선택되었다. 선택은 등록된 활성 후보군 안에서 평균 비용을 비교한 것이며, 항상 보류보다 운영 가치가 높다는 추가 보장을 뜻하지 않는다.',
      '', 'v0.7의 고정 구 침범 실험과 v0.8의 접근·작업·복귀 실험은 물리 과제가 다르다. 따라서 v0.7 일시 침범 실패율 41~51%에서 이 버전의 특정 실패율로 개선되었다는 직접 비율 비교를 하지 않는다. 아래의 정책 비교는 동일한 v0.8 경로·초기 상태·센서 응답 안에서 수행했다.',
      '', '## 2. 보존한 부분과 구현한 변경',
      '', table(['영역','처리','근거'],[
       ['기존 실험','v0.6 및 v0.7 그대로 보존','manifest 크기·SHA256 재검사'],
       ['관측 시각','촬영·가용·재해석 시각 분리 유지','같은 capture 재해석 시 나이 유지'],
       ['물리 경로','하나의 연속 위치·속도 경로 사용','과거 관측과 t=0 경로의 불일치 제거'],
       ['시작 검사','다음 검사 및 지연 후 퇴피 가능성을 검사','현재 도착한 관측과 선언된 경계만 사용'],
       ['실행 중 대응','반복 검사와 실제 감속·퇴피','경고만 한 arm과 물리 대응 arm 분리'],
       ['위험 모델','query별 보정 및 독립 critic','모델 fit, 확률 보정, 가치 학습 분리'],
       ['시간 예측','검열을 반영한 최초 침범 hazard','초기 nominal 경로의 위험 시점으로 검사 간격 제안'],
       ['정책 검증','15개 그룹의 선택 조건부 위험 상한','domain×case 교차 그룹 포함'],
       ['실제 VO 연결','792개 pose의 인과적 lookup과 ledger 연결','새 영상 SLAM 또는 실제 제어 실험은 아님']]),
      '', '기존 파일 보존 검사에서 v0.7 manifest의 235개 항목과 v0.6 manifest의 78개 항목이 모두 일치했다. 두 manifest에는 중복 범위가 있으므로 이를 313개 고유 파일이라고 세지 않는다.',
      '', '## 3. 물리 환경과 감독기의 의미',
      '', '로봇은 z=0.9 m의 home에서 대기하다 작업 위치 z=0에 접근하고, 지정된 작업 시간을 유지한 뒤 home으로 복귀한다. 장애물은 수평 방향으로 움직이는 3D 점이며 z는 ±0.06 m 안에 있다. 실패는 두 물체의 거리에서 반경 0.4 m를 뺀 값이 어느 시점에서든 음수가 되는 경우다. 접촉만 있고 내부 침범이 없으면 기존 정의대로 실패가 아니다.',
      '', '정상 명령 속도는 0.8 m/s, 가능한 퇴피 속도는 1.6 m/s이며 알려진 조건의 가속도 한계는 8 m/s²다. 감독기의 선언된 장애물 속도 한계는 2.5 m/s, 수직 범위는 ±0.08 m, 명령 지연은 0.04초다. 센서 오차 반경은 실제 오차를 정답으로 넣어 계산하지 않는다. WLS의 절대 영향계수와 선언된 잡음 범위, 관측 가능한 quality/view에서 계산한다.',
      '', '감독기는 관측 위치 주변의 시간에 따라 확장되는 영역과 수직 범위를 이용한다. 수평 거리 하한과 수직 거리 하한을 결합해 기존의 단순한 두 거리의 최댓값보다 타이트한 하한을 만들었다. 구간 중간점 평가에는 속도에 따른 연속시간 보정을 적용한다. 최종 실제 실패 판정은 별도의 상대 위치 quartic 극값과 최초 진입 계산을 사용한다.',
      '', '새로운 관측이 늦게 도착하면 그 경과 시간 동안 가능한 이동 범위를 넓힌다. 정보가 부족해 승인을 유지할 수 없으면 제어 지연 동안 기존 움직임을 유지한 뒤 실제 현재 위치·속도에서 제동·퇴피한다. 중단 시각에서 평가를 잘라내지 않고 5초 평가 지평까지 실제 경로를 유지한다.',
      '', '시작 검사만 사용하는 arm은 다음 짧은 구간과 backup 가능성을 확인하는 ablation이다. 이후 반복 검사와 backup을 실행하지 않으므로 전체 작업에 대한 안전 보장으로 해석하지 않는다.',
      '', '이번 물리 환경은 home에서 안전하게 시작하도록 구성했다. 따라서 작업 영역에 이미 들어간 상태에서 시작 승인이 내려졌던 v0.7의 50개 실패를 같은 조건으로 재검증한 실험이 아니다. 시작 검사 arm의 추가 효과가 작거나 없을 수 있으며, 이 경우 그 결과를 그대로 보고한다. 위험한 실제 시작 상태에 대한 계약 검사는 행동 테스트와 별도 시나리오로 구분해야 한다.',
      '', '### 개발 중 확인한 보수성과 속도 결정',
      '', '독립 개발 smoke의 nominal 12개에서는 처음의 빠른 접근 계획에서 고정 감독 정책이 모두 안전중단했다. 기하 하한을 개선해도 이 12개를 정상 완료시키지는 못했다. 개발 fixture에서 관측 오차 0.08 m, 관측 지연 0.06초, 검사 간격 0.1초, dwell 0.5초를 유지했을 때 정상 접근 속도 1.6 m/s에서는 거리 2.2 m에서도 안전중단했지만, 0.8 m/s에서는 정상 완료했다. 1.8 m와 2.0 m에서는 느린 접근도 안전중단했다.',
      '', '같은 fixture의 시작 시각 0.15초에서 정상 작업 종료 시각은 2.175초에서 3.100초로 0.925초 늘어났다. 이 때문에 정상 명령과 비상 퇴피 능력을 분리한 0.8/1.6 m/s 계획을 최종 실험 전에 고정했다. 모든 최종 비교 arm은 동일한 정상 명령을 사용한다. 이 개발 결과는 최종 성능 표본에 포함하지 않았다.',
      '', '## 4. 학습·보정·인증·평가의 분리',
      '', table(['단계','run당 parent','전체 parent','용도'],[
       ['위험·시간 모델 학습',1800,9000,'nominal only'],
       ['확률 보정',800,4000,'알려진 두 source의 독립 혼합'],
       ['관측 가치 학습',600,3000,'별도 parent의 query별 counterfactual 비용'],
       ['정책 인증',2400,12000,'모델 고정 후 새 parent'],
       ['nominal test',600,3000,'선택 고정 후 생성'],
       ['joint shift test',600,3000,'선택 고정 후 생성'],
       ['가정 밖 stress',300,1500,'인증 밖 평가']]),
      '', '총 35,500개 parent를 사용했다. 각 parent의 경로, 지도 오차, 관측 잡음은 독립적인 난수 stream에서 생성된다. 보정·가치 학습·인증의 source는 parent마다 Bernoulli(0.5)로 추출한다. 여러 source를 고정 수량으로 섞고 이를 동일한 Bernoulli 모집단이라고 가정하는 방식을 피했다.',
      '', '위험 모델은 query 이후 특징 55개로 nominal 작업의 구간 실패를 예측하고 query별 isotonic 보정을 받는다. 보정 데이터는 학습 데이터와 분리되어 있다. 기존 위험 판단의 critic과 실제 감독·퇴피 결과를 대상으로 한 critic은 별도로 학습한다. 두 critic 모두 query 응답이 오기 전 특징만 입력받는다.',
      '', '시간 모델은 최초 침범 사건과 우측 검열을 이용한다. 초기 nominal 경로에서 예측한 CDF로 향후 0.5초 조건부 위험이 5% 이상이면 0.05초, 그렇지 않으면 0.2초의 검사 간격을 제안한다. 이 제안 자체가 안전 경계는 아니다. 물리 감독기가 해당 간격과 대응 지연을 함께 검사한다. 실행 중 새 관측은 감독기에 반영되며 hazard 모델을 실행 중 다시 fit하지 않는다.',
      '', '모델, critic 및 source를 고정한 후 정책 인증을 수행했고, 인증 결과의 hash와 선택을 저장한 뒤 test를 생성했다. test를 보고 임계값, 비용, 모델, 그룹을 조정하지 않았다.',
      '', '## 5. 알려진 조건의 전체 결과',
      '', '각 표의 분모는 3,000개 parent다. 추가 관측 사용은 감독기가 읽은 서로 다른 capture 수이며, 초기 모델 입력 세 장이나 센서가 촬영한 전체 프레임 수가 아니다.',
      '', '### Nominal', '', main_table('nominal'),
      '', '### Joint shift', '', main_table('joint_shift'),
      '', '비용은 query별 0 / 0.05 / 0.30, 실패 20, 시작 보류 1, 안전중단 1.10, 추가 감독 관측당 0.005, 검사당 0.001을 합한 실험용 값이다. 안전중단을 시작 보류보다 싸게 만들어 불필요한 시작·중단을 보상하지 않았다. 실제 에너지·장비 비용이나 측정된 전체 inference 비용을 뜻하지 않는다.',
      '', '## 6. 쌍을 맞춘 비교와 생산성',
    ]
    pair_rows=[]
    for domain in ['nominal','joint_shift']:
        for left,right,metric in [('adaptive_closed_risk','adaptive_open_risk','failed'),
                                  ('adaptive_warning_risk','adaptive_start_risk','failed'),
                                  ('adaptive_closed_value','reinterpret_closed','loss'),
                                  ('adaptive_closed_value','fresh_closed','loss'),
                                  ('adaptive_closed_hazard','adaptive_closed_value','loss'),
                                  ('adaptive_closed_hazard','adaptive_closed_value','completed')]:
            r=contrast(domain,left,right,metric)
            scale=100 if metric in ('failed','completed') else 1
            unit=' pp' if scale==100 else ''
            pair_rows.append([domain,NAMES[left]+' − '+NAMES[right],metric,
                              f'{scale*r.difference:+.4f}{unit}',
                              f'[{scale*r.ci95_low:+.4f}, {scale*r.ci95_high:+.4f}]{unit}'])
    lines.extend(['',table(['조건','차이: 앞 정책에서 뒤 정책을 뺌','지표','평균 차이','95% 구간'],pair_rows),
      '', '구간은 model run을 재표집한 뒤 그 안의 parent를 짝지어 재표집한 계층 bootstrap이다. 모델 run은 5개이며 이 비교 구간은 다중비교 보정을 하지 않은 탐색적 구간이다. 정책 인증의 동시 위험 상한과 다른 통계량이다.',
      '', '경고만 한 정책과 시작 검사 정책은 같은 nominal 경로를 유지한다. 경고 기록을 추가한 것만으로 침범을 없앴다고 세지 않는다. 같은 위험 판단에 물리 퇴피를 연결한 비교에서는 query, 시작 판단과 외생 장애물 경로를 맞췄다.',
      '', '물리 결과 기반 선택은 critic의 목적과 실행 허용 조건을 함께 바꾼다. 따라서 기존 위험 임계값 정책과의 차이를 critic 하나의 인과 효과로 해석하지 않는다. 항상 재해석·항상 새 촬영 감독 정책과는 같은 물리 감독 조건에서 비교한다.',
      '', '정상 완료가 적고 안전중단 또는 보류가 많다면 이는 해결되지 않은 생산성 문제다. 알려진 조건의 침범을 줄였다는 사실만으로 전체 운영 성능이 좋아졌다고 결론내리지 않는다. 모든 비용 비교에는 비용 1의 항상 보류 기준선을 함께 남겼다.',
      '', table(['조건','같은 시작 수','기존 판단 완료','기존 판단 실패','실제 퇴피 완료','실제 퇴피 안전중단','중단 중 원래 경로도 안전했던 수'],productivity),
      '', '원래 경로도 안전했던 수는 같은 parent와 query에서 물리 대응이 없는 nominal 경로의 전체 정답을 사용한 사후 counterfactual 진단이다. 이 정답은 실행 감독기에 전달되지 않는다. nominal의 실패 5건 감소와 함께 안전했던 경로 873건을 중단했고, joint shift에서는 원래 완료 가능했던 803건을 모두 중단했다. 이 비교는 물리 감독의 보수성을 보여 준다.',
      '', '시간 예측을 추가한 정책의 비용 차이에 대한 95% 구간은 세 조건에서 모두 0을 포함한다. nominal에서는 5개 run 중 2개, joint shift에서는 3개에서만 비용이 줄었다. 이번 결과로 hazard 추가의 안정적인 성능 향상을 입증하지 못했다.',
      '', '## 7. 일시 침범과 최종 정책 인증', ''])
    sl=[]
    for domain in ['nominal','joint_shift','out_of_bounds']:
        for pol in ['adaptive_open_risk','adaptive_closed_risk','reinterpret_closed','adaptive_closed_value','adaptive_closed_hazard']:
            r=cases[(cases.domain==domain)&(cases.policy==pol)&(cases['case']=='temporary_intrusion')].iloc[0]
            sl.append([domain,NAMES[pol],int(r.n),int(r.n_started),int(r.n_failed),pct(r.failure_started),pct(r.completed),pct(r.safe_abort)])
    lines.extend([table(['조건','정책','해당 parent','시작','실패','시작 조건부 실패율','정상 완료','안전중단'],sl),
      '', '인증은 전체, 두 domain, 네 case, domain×case 여덟 교차 그룹의 총 15개 그룹을 대상으로 한다. case는 평가자가 알고 있는 시나리오로, 모델이나 실행 감독기에 넣지 않았다.',
      '', '고정된 8개 활성 정책×15개 그룹의 120개 비교마다 exact one-sided Clopper–Pearson 상한과 binomial tail 검정을 계산한다. run당 오류 확률 0.01을 이 비교들에 Bonferroni로 배분하고, 5개 등록 run 전체의 오류 확률은 합계 0.05로 제한한다. 표본 설계와 동일한 미래 모집단이라는 가정 아래의 모집단 위험 검증이다.',
      '', '그룹별 실행이 0개이거나 30개 미만이면 인증하지 않는다. 30개를 넘더라도 조정된 위험 상한이 5%보다 높으면 탈락한다. 5%는 이 실험의 기준이며 실제 장비의 허용 위험 기준이 아니다.',
      '',table(['Run','통과한 활성 정책','인증에서 선택한 정책'],[
        [c['seed'],', '.join(NAMES[x] for x in c['certified']) or '없음',NAMES.get(c['selected'],'없음')] for c in certificates]),
      '', '실행이 거의 없는 정책은 전체 실패 수가 적어도 중요한 그룹의 위험을 충분히 검증하지 못할 수 있다. 반대로 모든 요청을 보류하는 정책은 시작 조건부 위험이 정의되지 않으므로 활성 정책 인증과 구분한다. 통과 후보가 없으면 미인증 후보를 자동으로 선택하지 않는다.',
      '', f'현재의 비교별 오류 배분에서는 관측 실패가 0건이어도 그룹당 최소 {zero_failure_required}개의 실행이 있어야 위험 상한 5%를 통과할 수 있다. 설정의 최소 실행 수 30개는 충분조건이 아니다. 물리 결과 기반 선택은 인증의 모든 run에서 실행 실패가 0건이었지만, run별로 15개 중 {min(sum(not g["bound_pass"] for g in p["groups"]) for p in value_certs)}~{max(sum(not g["bound_pass"] for g in p["groups"]) for p in value_certs)}개 그룹의 상한 조건을 통과하지 못했다. recovery와 그 domain 교차 그룹은 실행이 0개여서 상한이 1로 남았다. 따라서 이 정책의 미인증은 관측 실패와 별개로 표본 수와 정책의 실행 범위에서 비롯된다.',
      '', '모든 run에서 항상 재해석과 항상 새 촬영 감독 정책만 인증을 통과했고, 선택된 정책은 항상 재해석이었다. 이 정책의 nominal 및 joint shift 평균 비용은 각각 1.1239와 1.1454로, 항상 보류의 비용 1보다 높다. 활성 후보의 위험 검증에 성공했지만 운영 가치까지 확인된 상태는 아니다.',
      '', '선택한 정책의 새 test 결과는 registered_selection_by_run.csv 및 registered_selection_pooled.csv에 따로 저장했다. 이 선택은 test 결과에서 최선의 행을 고른 것이 아니다.',
      '', '## 8. 가정 밖 조건에서 남은 실패',
      '', main_table('out_of_bounds'),
      '', '이 조건은 장애물의 가능한 속도를 4.0 m/s로 높이고 관측 잡음을 2배로 하며, 실제 제어 지연을 0.10초로, 실제 퇴피 가속도 한계를 4 m/s²로 바꾼다. 감독기의 선언된 속도·지연·제동 한계는 그대로다. 따라서 알려진 조건에서 얻은 인증을 이 조건으로 옮기지 않는다.',
      '', '여러 요인이 함께 변하므로 관측 오차, 빠른 접근, 늦은 제어, 약한 제동 각각의 단독 기여를 이 실험으로 분리했다고 주장하지 않는다. 결과에는 중단 명령 이후 충돌한 경우도 그대로 실패로 남는다.',
      '', f'물리 결과 기반 선택의 실패 {len(stress_fail)}건 중 {int(stress_fail.aborted.sum())}건 모두 퇴피 명령이 있었고, 같은 query의 원래 nominal 경로에서도 {int(stress_fail.nominal_failed.sum())}건 모두 실패할 사례였다. 일시 침범 {int(stress_fail["case"].eq(CONFIG["case_names"].index("temporary_intrusion")).sum())}건과 drift {int(stress_fail["case"].eq(CONFIG["case_names"].index("drift")).sum())}건이다. 퇴피 명령부터 실제 적용까지는 0.10초, 명령부터 최초 침범까지의 중앙값은 {num((stress_fail.first_violation-stress_fail.abort_at).median(),4)}초였다. 퇴피가 이전에 안전했던 경로에 새 충돌을 만든 경우는 이 실패 집합에서 확인되지 않았다.',
      '', f'이 {len(stress_fail)}개 parent는 기존 위험 판단 정책이 모두 시작을 보류했다. 물리 결과 기반 선택이 고른 query의 nominal 위험 예측은 {pct(stress_fail.predicted_risk.min())}~{pct(stress_fail.predicted_risk.max())}, 중앙값 {pct(stress_fail.predicted_risk.median())}였다. 이 확률은 감독·퇴피 이후의 잔여 위험 예측이 아니다. 물리 대응을 전제로 선택한 어려운 경우에서 경계 가정이 함께 무너진 것이므로, 단순히 위험 예측이 0에 가까워서 발생한 실패로 해석하지 않는다.',
      '', '시간 예측 정책은 가정 밖 조건의 실패를 49건에서 46건으로 줄였지만, run별 차이는 −2, −1, −3, +3, 0건이었다. 비용 차이의 탐색적 95% 구간은 [−0.1782, +0.1096]으로 0을 포함한다. 현재 test를 이용해 새로운 위험 임계값을 맞추거나 시간 예측의 우월성을 주장하지 않았다.',
      '', '### 실제 경계 위반 진단', ''])
    env_rows=[]
    for dom in ['nominal','joint_shift','out_of_bounds']:
        ep=[p for b in env if b['domain']==dom for p in b['parents']]
        env_rows.append([dom,len(ep),sum(p['motion']['declared_speed_bound_violated'] for p in ep),
                         sum(p['sensor']['bound_miss_count'] for p in ep),
                         sum(p['sensor']['audited_interpretations'] for p in ep),
                         num(max(p['motion']['maximum_true_speed'] for p in ep),3),
                         num(max(p['map']['normal_equation_residual'] for p in ep),10)])
    lines.extend([table(['조건','parent','속도 경계 위반 parent','관측 오차 경계 위반','감사한 해석 수','최대 실제 속도','최대 WLS 잔차'],env_rows),
      '', '알려진 조건의 유한 오차 경계는 데이터로부터 실제 장비에 대해 입증한 경계가 아니라 시뮬레이터의 구성 조건이다. 실제 적용에는 독립 측정과 지연·제동·가림 조건의 검증이 추가로 필요하다.',
      '', '## 9. 실제 VO 로그와 기존 계약의 연결',
      '', '기존 TUM RGB-D fr1_xyz의 792개 추정 pose와 프레임별 측정 처리시간을 읽어, 단일 작업자가 FIFO로 처리할 때의 가용 시각을 재생했다. RGB·depth가 모두 도착한 시점과 이전 처리가 끝난 시점을 고려하고, 원래 촬영 시각을 보존한다. 이 값은 실제 휴대전화의 sensor-to-actuator 지연 측정이 아니다.',
      '', '어댑터는 추정 pose 로그만 받으며 정답 궤적 파일을 입력 스키마에서 거부한다. 미래 결과는 조회할 수 없고, 최신 tracking failure가 있을 때 과거 valid pose로 조용히 되돌아가지 않는다. 새 pose가 도착하면 기존 permit을 무효화하고, 너무 오래된 pose는 UNKNOWN으로 처리한다.',
      '', '이 계층이 발행하는 claim은 유효하고 충분히 최근인 pose가 있다는 것이다. 작업 공간이 비어 있다거나 로봇 움직임이 안전하다는 claim은 아니다. 기존 VO를 loop-closing SLAM이라고 부르지 않으며, 합성 물리 실험과 실제 영상 파이프라인의 전체 통합 평가는 아직 남아 있다.',
      '', table(['VO 가용성 지표','결과'],[
          ['입력 capture 구간',num(vo['capture_span_seconds'],3)+'초'],
          ['기록된 총 처리 수요',num(vo['service_seconds_sum'],3)+'초'],
          ['가용 시점의 관측 나이 중앙값',num(vo['age_at_availability_seconds_quantiles']['0.5'],3)+'초'],
          ['가용 시점의 관측 나이 95백분위',num(vo['age_at_availability_seconds_quantiles']['0.95'],3)+'초'],
          ['가용 시점의 관측 나이 최댓값',num(vo['age_at_availability_seconds_quantiles']['1.0'],3)+'초'],
          ['0.20초 신선도 기준의 valid pose',str(vo['max_age_0p20_seconds_valid_pose_count'])+' / '+str(vo['frame_count'])],
          ['같은 기준의 UNKNOWN',vo['max_age_0p20_seconds_unknown_count']]]),
      '', 'FIFO 재생에서는 처리 대기가 누적되어 792개 중 3개만 0.20초 신선도 기준을 통과했다. 따라서 인과적 어댑터의 검증 통과를 실시간 성능 달성으로 해석할 수 없다. 프레임을 버리는 최신 우선 처리와 추정 품질 저하의 관계, 처리 가속을 실제 영상으로 다시 평가하는 단계가 남아 있다. 세부 수치와 입력 hash는 real_vo_causal_adapter.json에 있다.',
      '', '## 10. 검증 범위',
      '', '58개 단위·행동 검증이 통과했다. 미래 관측 차단, 관측 시각 보존, 시작 보류, 실제 감속·퇴피, 경고만 한 경우의 실패 유지, 늦은 명령 이후의 충돌, 센서·제동 가정 위반, 연속 구간 중간 충돌, 검열 처리, 위험 검증 분모와 다중검정을 포함한다.',
      '', f'사전에 정한 각 run·domain의 첫 8개 parent, 모든 9개 정책에 대해 총 {len(audits):,}개 독립 runtime 감사 기록을 생성했다. 기하 계산은 다른 다항식 표현으로 다시 구성했고, 관측 도착 순서와 중단·복귀 시각, 실제 가속도 한계도 검사했다. 부동소수점 계산의 독립 교차검증이며 형식적 수치 증명은 아니다.',
      '', f'verify_results.py는 원본 manifest, 고정 source와 모델 hash, parent 분리, 저장된 예측의 모델 재계산, query 선택, 실제 비용 항등식, 인증 상한, 선택한 정책의 test 행, 원시 결과와 집계의 일치를 검사한다. 총 {verification["checks"]:,}개 검사가 통과했고 실패 항목은 0개다. 최대 절대 수치 차이는 {verification["maximum_absolute_numeric_error"]:.3g}였다. 검증 기록은 verification.json에 있다.',
      '', '독립 연속 기하 감사는 등록된 1,080개 행을 대상으로 하며 모든 67,500개 행의 물리를 독립 재실행한 것은 아니다. 모든 행에는 부호·비용·집계 검사를 수행했다. bootstrap 구간의 양 끝은 다시 생성하지 않고, 쌍을 맞춘 평균 차이와 구간 순서를 검사했다. 모델 선택이 test 이전이라는 점은 고정 소스 순서와 hash·기록을 검사했으며 외부 시각 인증은 아니다.',
      '', '완료된 run은 재사용하며 부분 run을 조용히 덮어쓰지 않는다. 단계별 자동 resume는 아직 구현하지 않았다. 원본 데이터 다운로드나 패키지 설치, GPU 사용은 이번 실행에 포함하지 않았다.',
      '', '## 11. Specialty의 적용과 아직 구현하지 않은 범위',
      '', table(['연구 요소','이번에 구현한 연결','현재 한계'],[
       ['관측 보정·ABC 방향','방향성 correction cue와 잔여 오차 범위를 물리 판단에 전달','실제 detector/NMS 후보를 사용하는 원래 ABC의 재현은 아님'],
       ['PHT의 상태·시간 관점','검열을 반영한 최초 침범 시간과 검사 주기 연결','PHT LSTM 또는 실제 physical health state 모델을 재현한 것은 아님'],
       ['불확실성 기반 의사결정','query별 실제 감독·퇴피 비용을 학습한 critic와 정책 위험 검증','GP→MILP solver를 연결하지 않았고 전역 최적성을 주장하지 않음'],
       ['SLAM과 증거 시각','합성 병진 pose graph와 실제 VO의 causal adapter','실제 영상 SLAM·객체 검출·로봇 제어의 전체 통합은 미완료']]),
      '', '## 12. 남은 과제와 다음 변경의 기준',
      '', '첫째, 생산성이다. 전역 최대 접근 속도를 모든 관측에 적용하면 안전한 stationary·recovery 사례도 중단할 수 있다. 다음 개선에서는 여러 관측의 속도와 가속도 정보를 이용한 가능한 움직임 집합을 구축하고, 그 집합의 오류를 독립 자료로 검증해야 한다. 현재 경계를 근거 없이 줄이는 방식은 적절하지 않다.',
      '', '둘째, 정보의 범위다. 가려진 접근 경로, 새로운 물체의 등장, identity 변경은 현재 단일 물체 환경보다 어렵다. 실제로 관측 가능한 전조와 전조가 없는 사건을 구분하는 추가 실험이 필요하다.',
      '', '셋째, 정책 선택이다. 평균 비용과 완료율의 개선이 강한 재해석 기준선 및 항상 보류 기준선에 대해 유지되는지 확인해야 한다. 위험 상한만 통과하거나 관측 호출 수만 줄어든 결과로 전체 우월성을 주장하지 않는다.',
      '', '새 인증 설계에서는 필요한 실행 표본 수를 사전에 계산하고, 정책이 거의 실행하지 않는 그룹을 어떻게 다룰지 모집단과 허용 보류율에 맞춰 먼저 결정해야 한다. 실행 확률이 0인 그룹은 데이터 수만 늘려도 실행 조건부 위험을 추정할 수 없다. 이번 결과를 통과시키기 위해 사후에 필수 그룹을 삭제하지 않았다.',
      '', '넷째, 실제 시스템 연결이다. 실제 SLAM의 pose·revision 가용 시각과 객체의 독립 정답 경로를 함께 기록하고, 장비의 반응 지연과 제동·퇴피 능력을 측정해야 한다. 공식 카메라 궤적 정답만으로 작업 안전의 정답을 대신할 수는 없다.',
      '', '## 13. 재현 파일과 근거',
      '', '구현과 원시 결과는 Workcell_R_v08_Experiments_2026-11-25.zip에 포함한다. README.md에 읽기 전용 검증과 별도 출력 디렉터리에서의 재현 명령을 기재했다. MANIFEST.json은 전달 파일의 크기와 SHA256을 기록한다.',
      '', '내부 근거:',
      '', '- results/locked_v08/protocol.json: 고정 설정과 구현 hash.',
      '- run_*/models.joblib, train.npz, probability_calibration.npz, value.npz: 모델과 분리된 학습 근거.',
      '- run_*/policy_certificate.json, selection_freeze.json: 최종 검증과 test 이전 선택.',
      '- run_*/outcomes_*.csv, test_*.npz: 정책별 실제 결과와 입력·예측.',
      '- pooled_metrics.csv, case_metrics.csv, paired_comparisons.csv: 집계와 짝지은 비교.',
      '- independent_runtime_audit.json, audited_traces.json: 연속 기하와 인과적 실행 기록.',
      '- verification.json, preservation_audit.json: 수치·모델·원본 보존 검증.',
      '- final_results_diagnostics.json: 원시 결과를 다시 대조한 인증·실패 기전·생산성·VO 진단.',
      '', '외부 방법론 근거:',
      '', '- [Learn then Test, §3.2](https://arxiv.org/pdf/2110.01052): 선택한 표본의 조건부 오류와 고정 후보군 다중검정.',
      '- [Implementing Speed and Separation Monitoring in Collaborative Robot Workcells](https://pmc.ncbi.nlm.nih.gov/articles/PMC5117641/): 반응 시간, 제동, 측정 불확실성의 역할.',
      '- [Control Barrier Functions for Sampled-Data Systems with Input Delays](https://arxiv.org/abs/2005.06418): 샘플 사이 연속 움직임과 제어 지연.',
      '- [A predictive safety filter for learning-based control](https://arxiv.org/abs/1812.05506): 제약과 불확실성을 고려한 제어 입력 검사.',
      '- [Performance Metrics of Speed and Separation Monitoring](https://www.nist.gov/publications/performance-metrics-speed-and-separation-monitoring-shared-workspaces): 안전·생산성 및 침범 정도 평가.',
      '- [TUM RGB-D 공식 데이터](https://cvg.cit.tum.de/data/datasets/rgbd-dataset): 기존 실제 VO 로그의 원 데이터.',
      '', '외부 연구는 설계 근거이며, 본 구현이 해당 논문의 모든 조건과 보장을 재현했다는 뜻은 아니다.',
    ])
    destination=ROOT/'Workcell_R_v08_Development_Report_KO.md'
    destination.write_text('\n'.join(lines)+'\n')
    print(str(destination))

if __name__=='__main__':main()
