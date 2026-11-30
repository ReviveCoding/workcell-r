import argparse,csv,gzip,hashlib,json,sys
from pathlib import Path
from collections import Counter
from actuator_study_protocol import ROOT,ROSTER_SIZE,roster_rows
sys.path.insert(0,str(ROOT/'src'))
from workcell_r_v12.global_viability import ENVELOPE,digest
from run_priority_g2 import ARMS,lineup

def validate(out):
    receipt=json.loads((out/'receipt.json').read_text())
    hist={int(p['seed']) for phase in ROSTER_SIZE for p in roster_rows(phase)}
    base=ROOT/'baselines/v0.12_g2_extended/results'
    if base.exists():
        for path in base.rglob('*.csv'):
            with path.open(newline='',encoding='utf-8-sig') as f:
                for r in csv.DictReader(f):
                    for k in ('parent','seed'):
                        if (s:=r.get(k,'')) and s.isdigit():hist.add(int(s))
    seen=set();total_checks=0;records=0;max_fallback_drift=0.
    for phase in ('smoke','pilot'):
        counts={a:Counter() for a in ARMS}
        expected={(d,str(n)) for d,n in lineup(phase)};actual=set()
        for file in (out/phase).glob('*.json.gz'):
            with gzip.open(file,'rt') as f:p=json.load(f)
            pair=(p['domain'],p['parent'])
            if int(pair[1]) in hist or pair[1] in seen or pair in actual:raise ValueError('Parent collision')
            seen.add(pair[1]);actual.add(pair)
            if [row['arm'] for row in p['rows']]!=list(ARMS):raise ValueError('Missing paired arm')
            for r in p['rows']:
                records+=1
                sig=r.pop('certificate_digest')
                if digest(r)!=sig:raise ValueError('Bad trajectory seal')
                if (r['domain'],r['parent'])!=pair:raise ValueError('Pair identity')
                counts[r['arm']][r['outcome']]+=1
                last=None
                for t in r['trace']:
                    if t['available'] is not None and t['available']>t['t']:raise ValueError('Future observation')
                    if t['latest_release_available'] is not None and t['latest_release_available']>t['t']+.02+1e-10:raise ValueError('Future at release')
                    if t['permitted']:
                        if t['new_epoch'] or not t['fresh_valid'] or t['models']!=len(ENVELOPE.actuator_models):raise ValueError('Unverified permission')
                        last=t
                    if t.get('fallback') is not None:
                        if last is None:raise ValueError('No previous proof')
                        drift=abs(t['fallback']-last['deadline']);max_fallback_drift=max(max_fallback_drift,drift)
                        if drift>1e-9 or t['fallback']!=r['fallback_command']:raise ValueError('Unbound fallback')
                    total_checks+=1
                if r['outcome']=='completed' and (r['full_dwell']+1e-9<r['dwell'] or r['task_finished_at']>5.):raise ValueError('Incomplete task')
        if actual!=expected:raise ValueError('Roster differs')
        for a,c in counts.items():
            if any(c[k]!=receipt[phase]['arms'][a][k] for k in ('completed','failed','safe_abort','deferred')):raise ValueError('Outcome recount')
    return dict(parents=len(seen),sealed_trajectories=records,inspections_checked=total_checks,
        historic_parents_compared=len(hist),collisions=0,max_fallback_drift_s=max_fallback_drift)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('out',type=Path);p.add_argument('--receipt',type=Path);a=p.parse_args()
    result=validate(a.out);print(json.dumps(result))
    if a.receipt:a.receipt.write_text(json.dumps(result,indent=2))
