from __future__ import annotations
from dataclasses import replace
from concurrent.futures import ProcessPoolExecutor,as_completed
from pathlib import Path
import json, math
import numpy as np,pandas as pd

from workcell_r_v08.environment import generate_episode
from workcell_r_v08.physics import PiecewiseTrajectory,_Builder,_rest_move,motion_duration,continuous_clearance,retreat_robot
from workcell_r_v12.controller import ControllerConfig,guard_candidate,_splice,_extend_linear,_actual_retreat
from workcell_r_v12.state_bounds import StateBuilder,observed_motion_consistency,tighten_state
from workcell_r_v12.planning import rank_schedules,phase_nominal_robot,duration_for

CAT=((.04,8.),(.10,8.),(.04,4.),(.10,4.))
INF=float(np.sqrt(3.)*(.025+.01))
PROFILES=tuple((d,u) for d in(.6,.8) for u in(.6,.8,1.,1.2,1.6) if (d,u) not in((.6,.6),(.8,.8)))
BASE=dict(max_capture_age_s=.2,require_motion_consistency=True,enable_monitor_utility=True,
 enable_departure_windows=True,retain_departure_plan=True,conditional_retry=False,
 geometry_tightening=True,early_reject_catalog=True,obstacle_speed_bound=4.,obstacle_acceleration_bound=16.,
 actuator_models=CAT,candidate_speeds=(.8,.6),phase_speed_profiles=PROFILES,max_schedule_candidates=12,
 task_deadline=5.,horizon=5.,planning_budget_s=.02,interval_s=.1,backup_speed=1.6,enforce_compute_budget=False)

def seed(di,i):
 s=np.random.SeedSequence([20261127,1231,di,i]).generate_state(2,dtype=np.uint32);return(int(s[0])<<31)^int(s[1])

def stage_plan(start,stage_z,horizon,home_z,amax,speed):
 b=_Builder(0.,[0.,0.,home_z]);b.append(start,[0,0,0]);_rest_move(b,stage_z,amax,speed);arrival=b.k[-1];b.append(horizon-b.k[-1],[0,0,0]);return b.trajectory(),float(arrival)

def commit_from_stage(prefix,release,stage_z,dwell,config,down_speed=.8,up_speed=1.6):
 p=prefix.prefix(release) if release>prefix.knots[0]+1e-12 else None
 b=_Builder(release,[0.,0.,stage_z]);_rest_move(b,0.,config.nominal_amax,down_speed);b.append(dwell,[0,0,0]);_rest_move(b,config.home_z,config.nominal_amax,up_speed);end=float(b.k[-1]);
 if end>config.horizon+1e-10: raise ValueError('commit does not fit')
 b.append(config.horizon-b.k[-1],[0,0,0]);tail=b.trajectory()
 if p is None:return tail,end
 return PiecewiseTrajectory(np.r_[p.knots,tail.knots[1:]],np.vstack((p.positions,tail.positions[1:])),np.vstack((p.velocities,tail.velocities[1:])),np.vstack((p.accelerations,tail.accelerations))),end

def state_builder(obs,cfg):
 return StateBuilder(obs,enable_cache=True,speed_bound=cfg.obstacle_speed_bound,acceleration_bound=cfg.obstacle_acceleration_bound,slab_bound=cfg.obstacle_z_bound,joint=True,shared_map=True,max_history=cfg.max_history)

def get_state(builder,t,cfg):
 s=builder.at(t)
 if s.valid and cfg.max_capture_age_s is not None and t-s.latest.captured_at>cfg.max_capture_age_s+1e-12:s=replace(s,valid=False,reason='latest_stale')
 if s.valid and cfg.require_motion_consistency:
  ok,reason=observed_motion_consistency(s,True)
  if not ok:s=replace(s,valid=False,reason=reason)
 if s.valid and cfg.geometry_tightening:s=tighten_state(s,blocking_distance=cfg.radius+cfg.required_margin+(cfg.backup_speed+cfg.obstacle_speed_bound)*cfg.coarse_step_s/2)
 return s

def choose_guard(plan,t,state,cfg,event=False):
 intervals=(.1,) if not event else (.1,.05,.025)
 last=None
 for iv in intervals:
  c=replace(cfg,interval_s=iv)
  a=guard_candidate(plan,t,state,c,adaptive=True);last=(a,c)
  if a['allowed']:return a,c
 return last

def future_commit_ok(plan,t,state,cfg,points):
 # Causal strong screen: reuse only current arrived evidence, propagated forward.
 for q in points:
  if q<=t+1e-9:continue
  ans=guard_candidate(plan,q,state,cfg,adaptive=True)
  if not ans['allowed']:return False,float(ans['lower_margin'] if ans['lower_margin'] is not None else -math.inf)
 return True,math.inf

def score_episode(e,robot,cfg,completed,started,trace,attempts,first_abort_reason):
 eval_end=max(cfg.horizon,float(robot.knots[-1]));obs=e.obstacle
 if eval_end>obs.knots[-1]+1e-10:obs=_extend_linear(obs,eval_end)
 robot=_extend_linear(robot,eval_end);sc=continuous_clearance(robot,obs,0.,eval_end,cfg.radius)
 outcome='failed' if sc['failed'] else ('completed' if completed else ('safe_abort' if started else 'deferred'))
 return dict(outcome=outcome,started=started,completed=outcome=='completed',failed=outcome=='failed',safe_abort=outcome=='safe_abort',minimum_margin=sc['minimum_margin'],first_violation=sc['first_violation'],guards=len(trace),attempts=attempts,first_abort_reason=first_abort_reason,trace=trace)

def run_direct(e,cfg,obs,*,event=False,precommit=False,backup_speed=None):
 if backup_speed is not None:cfg=replace(cfg,backup_speed=backup_speed)
 builder=state_builder(obs,cfg);now=float(e.query_starts[0])+cfg.planning_budget_s;robot=PiecewiseTrajectory.stationary(0.,cfg.horizon,[0,0,cfg.home_z]);trace=[];started=False;completed=False;attempts=0;first_abort=None;plan=None;task_end=None
 while now<cfg.task_deadline-1e-10:
  state=get_state(builder,now,cfg)
  options=rank_schedules(state,now,float(e.dwell),cfg.candidate_speeds,cfg,None) if state.valid else []
  chosen=None
  for o in options:
   if o['wait_s']>1e-10:continue
   cand=_splice(robot,o['nominal_plan'],now+cfg.planning_budget_s)
   ans,cused=choose_guard(cand,now,state,cfg,event)
   if ans['allowed'] and precommit:
    down=motion_duration(cfg.home_z,cfg.nominal_amax,o['profile'][0]);points=[o['release_at']+.55*down,o['release_at']+down,o['release_at']+down+float(e.dwell)/2,o['end_at']]
    ok,m=future_commit_ok(cand,now,state,cused,points)
    if not ok:ans=dict(ans,allowed=False,reason='precommit_future_bound',lower_margin=m)
   trace.append({'stage':'start','at':now,'allowed':ans['allowed'],'reason':ans['reason'],'margin':ans.get('lower_margin'),'interval':cused.interval_s})
   if ans['allowed']:
    chosen=(cand,o,cused);break
  if chosen:
   plan,o,active_cfg=chosen;robot=plan;started=True;attempts+=1;task_end=o['end_at'];now=o['release_at']+active_cfg.interval_s
   break
  now+=cfg.planning_budget_s+cfg.wait_step_s
  remaining=min(duration_for(p,float(e.dwell),cfg) for p in [(s,s) for s in cfg.candidate_speeds]+list(cfg.phase_speed_profiles))
  if now+cfg.planning_budget_s+remaining>cfg.task_deadline:break
 if not started:return score_episode(e,robot,cfg,False,False,trace,attempts,first_abort)
 while now<task_end-1e-10:
  state=get_state(builder,now,cfg);ans,active_cfg=choose_guard(plan,now,state,cfg,event);trace.append({'stage':'monitor','at':now,'allowed':ans['allowed'],'reason':ans['reason'],'margin':ans.get('lower_margin'),'interval':active_cfg.interval_s})
  if ans['allowed']:
   now+=cfg.planning_budget_s+active_cfg.interval_s;continue
  first_abort=ans['reason'];robot,applied,home=_actual_retreat(plan,now+cfg.planning_budget_s,cfg);return score_episode(e,robot,cfg,False,True,trace,attempts,first_abort)
 completed=True
 return score_episode(e,robot,cfg,completed,True,trace,attempts,first_abort)

def run_staged(e,cfg,obs,stage_z=.6,event=False,precommit=False):
 builder=state_builder(obs,cfg);now=float(e.query_starts[0])+cfg.planning_budget_s;robot=PiecewiseTrajectory.stationary(0.,cfg.horizon,[0,0,cfg.home_z]);trace=[];started=False;attempts=0;first_abort=None
 # Move to protected staging height.
 state=get_state(builder,now,cfg);move,arrival=stage_plan(now+cfg.planning_budget_s,stage_z,cfg.horizon,cfg.home_z,cfg.nominal_amax,.8);ans,active_cfg=choose_guard(move,now,state,cfg,event);trace.append({'stage':'stage_start','at':now,'allowed':ans['allowed'],'reason':ans['reason'],'margin':ans.get('lower_margin'),'interval':active_cfg.interval_s})
 if not ans['allowed']:return score_episode(e,robot,cfg,False,False,trace,attempts,ans['reason'])
 robot=move;started=True;attempts=1;now=now+cfg.planning_budget_s+active_cfg.interval_s
 while now<arrival-1e-10:
  state=get_state(builder,now,cfg);ans,active_cfg=choose_guard(robot,now,state,cfg,event);trace.append({'stage':'stage_monitor','at':now,'allowed':ans['allowed'],'reason':ans['reason'],'margin':ans.get('lower_margin'),'interval':active_cfg.interval_s})
  if not ans['allowed']:
   first_abort=ans['reason'];robot,_,_=_actual_retreat(robot,now+cfg.planning_budget_s,cfg);return score_episode(e,robot,cfg,False,True,trace,attempts,first_abort)
  now+=cfg.planning_budget_s+active_cfg.interval_s
 now=max(now,arrival)
 # Wait at staging and commit only when the final work segment is admissible.
 while now<cfg.task_deadline-1e-10:
  release=now+cfg.planning_budget_s
  try: cand,end=commit_from_stage(robot,release,stage_z,float(e.dwell),cfg,.8,1.6)
  except ValueError:break
  state=get_state(builder,now,cfg);ans,active_cfg=choose_guard(cand,now,state,cfg,event)
  if ans['allowed'] and precommit:
   down=motion_duration(stage_z,cfg.nominal_amax,.8);points=[release+.55*down,release+down,release+down+float(e.dwell)/2,end]
   ok,m=future_commit_ok(cand,now,state,active_cfg,points)
   if not ok:ans=dict(ans,allowed=False,reason='precommit_future_bound',lower_margin=m)
  trace.append({'stage':'commit_check','at':now,'allowed':ans['allowed'],'reason':ans['reason'],'margin':ans.get('lower_margin'),'interval':active_cfg.interval_s})
  if ans['allowed']:
   robot=cand;task_end=end;now=release+active_cfg.interval_s
   while now<task_end-1e-10:
    state=get_state(builder,now,cfg);a2,c2=choose_guard(robot,now,state,cfg,event);trace.append({'stage':'task_monitor','at':now,'allowed':a2['allowed'],'reason':a2['reason'],'margin':a2.get('lower_margin'),'interval':c2.interval_s})
    if not a2['allowed']:
     first_abort=a2['reason'];robot,_,_=_actual_retreat(robot,now+cfg.planning_budget_s,cfg);return score_episode(e,robot,cfg,False,True,trace,attempts,first_abort)
    now+=cfg.planning_budget_s+c2.interval_s
   return score_episode(e,robot,cfg,True,True,trace,attempts,first_abort)
  # Verify staging remains protected while waiting, then wait.
  hold=robot
  a_hold,c_hold=choose_guard(hold,now,state,cfg,event)
  if not a_hold['allowed']:
   first_abort=a_hold['reason'];robot,_,_=_actual_retreat(robot,now+cfg.planning_budget_s,cfg);return score_episode(e,robot,cfg,False,True,trace,attempts,first_abort)
  now+=cfg.planning_budget_s+c_hold.interval_s
 # No commit opportunity; return home safely.
 robot,_,_=_actual_retreat(robot,min(now,cfg.task_deadline-1e-6),cfg)
 return score_episode(e,robot,cfg,False,True,trace,attempts,first_abort)

POLICIES={
 'direct_global':lambda e,c,o:run_direct(e,c,o),
 'direct_event':lambda e,c,o:run_direct(e,c,o,event=True),
 'direct_precommit':lambda e,c,o:run_direct(e,c,o,precommit=True),
 'direct_event_precommit':lambda e,c,o:run_direct(e,c,o,event=True,precommit=True),
 'direct_backup_2p4':lambda e,c,o:run_direct(e,c,o,backup_speed=2.4),
 'stage_0p60':lambda e,c,o:run_staged(e,c,o,.60,False,False),
 'stage_0p60_event':lambda e,c,o:run_staged(e,c,o,.60,True,False),
 'stage_0p60_precommit':lambda e,c,o:run_staged(e,c,o,.60,True,True),
 'stage_0p75':lambda e,c,o:run_staged(e,c,o,.75,True,False),
}

def one(x):
 di,d,i,p=x;e=generate_episode(seed(di,i),d,with_labels=False);cfg=ControllerConfig(**BASE,actual_control_delay_s=.1 if d=='out_of_bounds' else .04,actual_retreat_amax=4. if d=='out_of_bounds' else 8.);obs=tuple(replace(o,error_radius=o.error_radius+INF) for o in e.observations_for_action(0));r=POLICIES[p](e,cfg,obs);return dict(parent=e.seed,domain=d,case=e.case,policy=p,**{k:r[k] for k in ('outcome','started','completed','failed','safe_abort','minimum_margin','guards','attempts','first_abort_reason')})

def run(outdir,per_domain=20,workers=5):
 tasks=[(di,d,i,p) for di,d in enumerate(('nominal','joint_shift','out_of_bounds')) for i in range(per_domain) for p in POLICIES];rows=[]
 with ProcessPoolExecutor(max_workers=workers) as ex:
  for j,f in enumerate(as_completed([ex.submit(one,t) for t in tasks]),1):
   rows.append(f.result())
   if j%100==0:print(json.dumps({'done':j,'total':len(tasks)}),flush=True)
 df=pd.DataFrame(rows).sort_values(['policy','domain','parent']);out=Path(outdir);out.mkdir(parents=True,exist_ok=True);df.to_csv(out/'rows.csv',index=False)
 s=df.groupby(['policy','domain']).agg(n=('parent','count'),started=('started','sum'),completed=('completed','sum'),failed=('failed','sum'),safe_abort=('safe_abort','sum'),mean_guards=('guards','mean')).reset_index();s['completion_rate']=s.completed/s.n;s.to_csv(out/'by_domain.csv',index=False)
 known=df[df.domain!='out_of_bounds'].groupby('policy').agg(n=('parent','count'),started=('started','sum'),completed=('completed','sum'),failed=('failed','sum'),safe_abort=('safe_abort','sum'),mean_guards=('guards','mean')).reset_index();known['completion_rate']=known.completed/known.n;known=known.sort_values(['completed','policy'],ascending=[False,True]);known.to_csv(out/'known.csv',index=False)
 (out/'receipt.json').write_text(json.dumps({'known':known.to_dict('records'),'by_domain':s.to_dict('records')},indent=2));print(known.to_string(index=False))
if __name__=='__main__':run('/mnt/data/workcell_v12_full/workcell_r_v12/results/g2_control_search',20,5)
