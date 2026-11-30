from dataclasses import replace
from pathlib import Path
import json, numpy as np
from workcell_r_v08.environment import generate_episode
from workcell_r_v12.controller import ControllerConfig,evaluate_episode
from workcell_r_v12.feasibility_v12 import CATALOG,SENSOR_INFLATION,PROFILES
PARENTS=[8981388653760083548,8174562516622292000]
rows=[]
for parent in PARENTS:
    e=generate_episode(parent,'out_of_bounds',with_labels=False)
    cfg=ControllerConfig(max_capture_age_s=.2,require_motion_consistency=True,enable_monitor_utility=True,enable_departure_windows=True,retain_departure_plan=True,conditional_retry=True,geometry_tightening=True,early_reject_catalog=True,obstacle_speed_bound=4.,obstacle_acceleration_bound=16.,actuator_models=CATALOG,candidate_speeds=(.8,.6),phase_speed_profiles=PROFILES,max_schedule_candidates=12,task_deadline=5.,horizon=5.,planning_budget_s=.02,enforce_compute_budget=False,actual_control_delay_s=.10,actual_retreat_amax=4.)
    obs=tuple(replace(o,error_radius=o.error_radius+SENSOR_INFLATION) for o in e.observations_for_action(0))
    r=evaluate_episode(e,0,cfg,'joint_schedule_retry',start_override=float(e.query_starts[0])+.02,observations_override=obs)
    rows.append(dict(parent=parent,case=e.case,outcome=r['outcome'],failed=r['outcome']=='failed',minimum_margin=float(r['minimum_margin']),first_abort_reason=r['first_abort_reason'],attempts=int(r['attempts']),reapproaches=int(r['actual_reapproaches'])))
out=Path('/workspace/scratch/5e23af386ff1/workcell_r_v12/results/g1_s01_regression');out.mkdir(parents=True,exist_ok=True)
(out/'s01_regression.json').write_text(json.dumps({'scope':'two frozen v0.11 residual-failure parents; development regression only','global_envelope':{'vmax':4.,'amax':16.,'actuator_catalog':CATALOG,'sensor_support_inflation':SENSOR_INFLATION},'rows':rows,'passed':all(not x['failed'] for x in rows)},indent=2))
print(json.dumps(rows,indent=2))
