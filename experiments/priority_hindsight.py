"""Post-hoc realized-path opportunity audit. No output is available to a controller."""
import argparse,gzip,json,os,sys
from pathlib import Path
for v in ('OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','OMP_NUM_THREADS'):os.environ[v]='1'
from actuator_study_protocol import ROOT
sys.path.insert(0,str(ROOT/'src'))
from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import PiecewiseTrajectory,continuous_clearance,motion_duration,retreat_robot
from workcell_r_v12.global_viability import CFG,HOME,STAGE,ENVELOPE,build_plan
from workcell_r_v12.priority_control import STEP,PROFILES

def score_trial(plan,obs,begin,end):
    return continuous_clearance(plan,obs,start=begin,end=end,radius=CFG.radius)['minimum_margin']

def check_branches(plan,obs,at,finish):
    k=0;checked=0;worst=99.
    while (t:=at+k*STEP)<finish-1e-9:
        k+=1
        command=t+CFG.planning_budget_s+STEP
        for delay,accel in ENVELOPE.actuator_models:
            applied=min(CFG.horizon,command+delay)
            try:backup,home=retreat_robot(plan,applied,CFG.horizon,HOME,accel,CFG.backup_speed)
            except ValueError:return False,checked,None
            checked+=1
            margin=score_trial(backup,obs,t,max(home,applied)+1e-12) if home<CFG.horizon-1e-10 else score_trial(backup,obs,t,CFG.horizon)
            worst=min(margin,worst)
            if margin<CFG.required_margin:return False,checked,worst
    return True,checked,worst

def main(pilot,out):
    out.mkdir(parents=True,exist_ok=False)
    reports=[]
    for f in sorted(pilot.glob('*.json.gz')):
        with gzip.open(f,'rt') as h:p=json.load(h)
        cert=next(v for v in p['rows'] if v['arm']=='rolling_packet')
        exact=next(v for v in p['rows'] if v['arm']=='oracle_current_rolling')
        e=generate_episode(int(p['parent']),p['domain'],with_labels=False)
        original=PiecewiseTrajectory.stationary(0.,CFG.horizon,[0.,0.,HOME])
        first=next(t['release'] for t in cert['trace'] if t['permitted'])
        stage,_=build_plan(original,first,'stage',e.dwell)
        rows=dict(parent=p['parent'],domain=p['domain'],nominal_witness=None,backup_witness=None,profiles_scored=0,
            backup_branches_scored=0,perfect_sensor_committed=exact['committed'])
        for tick in cert['trace']:
            if tick['phase']!='hold' or not tick['valid']:continue
            now=tick['t'];release=now+CFG.planning_budget_s
            for d,u in PROFILES:
                end=release+motion_duration(STAGE,CFG.nominal_amax,d)+e.dwell+motion_duration(HOME,CFG.nominal_amax,u)
                if end>CFG.task_deadline-1e-9:continue
                plan,end=build_plan(stage,release,'commit',e.dwell,(d,u))
                v=score_trial(plan,e.obstacle,0.,CFG.horizon)
                rows['profiles_scored']+=1
                if v<CFG.required_margin:continue
                witness=dict(release=release,profile=[d,u],home=end,margin=v)
                if rows['nominal_witness'] is None:rows['nominal_witness']=witness
                ok,n,minimum=check_branches(plan,e.obstacle,now,end)
                rows['backup_branches_scored']+=n
                if ok:
                    rows['backup_witness']=dict(witness,checked=n,minimum_retreat_margin=minimum)
                    break
            if rows['backup_witness'] is not None:break
        reports.append(rows)
    if len(reports)!=24:raise ValueError('Expected complete test roster')
    def group(rs):
        return dict(n=len(rs),realized_nominal=sum(r['nominal_witness'] is not None for r in rs),
                    realized_all_fixed_backups=sum(r['backup_witness'] is not None for r in rs),
                    profiles_scored=sum(r['profiles_scored'] for r in rs),
                    branches_scored=sum(r['backup_branches_scored'] for r in rs))
    summary={d:group([r for r in reports if d=='all' or r['domain']==d]) for d in ('all','nominal','joint_shift')}
    (out/'summary.json').write_text(json.dumps(summary,indent=2))
    (out/'witnesses.json').write_text(json.dumps(reports,indent=2))
    print(json.dumps(summary),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('pilot',type=Path);p.add_argument('out',type=Path)
    a=p.parse_args();main(a.pilot,a.out)
