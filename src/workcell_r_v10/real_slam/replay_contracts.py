#!/usr/bin/env python3
"""Replay existing measured online logs through the new task-frame contract.

This is not a new SLAM run or a reconstructed latest-queue fault experiment.
No external transform or atomic producer binding is invented for public data.
"""
from pathlib import Path
import json,hashlib
import numpy as np
from .contracts import TaskFrameGate,read_online,recovery_metrics

ROOT=Path(__file__).resolve().parent
BASE=ROOT.parents[1]/'workcell_r_v09'/'real_slam'
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def main():
 out=ROOT/'contract_replay';out.mkdir(exist_ok=True)
 paths=[BASE/'results'/f'{sequence}_{policy}_r{rep}' for sequence in ['fr1_xyz','fr2_desk'] for policy in ['fifo','latest'] for rep in [0,1]]
 paths += [BASE/'results/fault_blackout_r0',BASE/'results/fault_short_blackout_r0']
 rows=[];checks=0
 for folder in paths:
  meta=json.loads((folder/'run.json').read_text());publications=read_online(folder/'online.csv',meta['capture_origin'])
  gate=TaskFrameGate(.2,require_atomic=True);reasons={};ready=0
  for p in publications:
   decision=gate.observe(p)
   reasons[decision['reason']]=reasons.get(decision['reason'],0)+1
   ready+=int(decision['ready']);checks+=1
   assert not decision['ready'],'No external registration or atomic producer evidence exists'
   assert decision['task_pose'] is None,'No task pose may be fabricated'
   checks+=1
  assert len(publications)==meta['processed'];checks+=1
  assert sum(p.state_ok for p in publications)==meta['valid'];checks+=1
  grid=np.arange(0,meta['capture_span_seconds']+1e-9,.05)
  available=np.asarray([p.available_at for p in publications]);capture=np.asarray([p.captured_at for p in publications])
  valid=np.asarray([p.state_ok for p in publications]);stable=np.asarray([p.snapshot_unchanged for p in publications])
  ix=np.searchsorted(available,grid,'right')-1;has=ix>=0;ix=np.maximum(ix,0)
  fresh=has&valid[ix]&((grid-capture[ix])<=.2)
  record={'source_run':folder.name,'processed_publications':len(publications),'ok_publications':int(valid.sum()),
   'fresh_ok_publications':sum(p.state_ok and p.available_at-p.captured_at<=.2 for p in publications),
   'grid_count':len(grid),'fresh_ok_decisions':int(fresh.sum()),'fresh_snapshot_unchanged_decisions':int((fresh&stable[ix]).sum()),
   'strict_task_frame_ready_publications':ready,'blocked_reason_counts':reasons,
   'map_identity_changes':sum(a.map_id!=b.map_id for a,b in zip(publications,publications[1:])),
   'binding_revocation_events':len(gate.events),'input_files_sha256':{p.name:sha(p) for p in [folder/'run.json',folder/'online.csv']}}
  if folder.name.startswith('fault'):
   restored=10.5 if 'short' in folder.name else 22.
   recovery=recovery_metrics(publications,restored)
   original=json.loads((folder/'metrics.json').read_text())
   assert abs(recovery['first_ok_delay_s']-original['recovery_publication_delay_from_sensor_restoration_s'])<1e-9;checks+=1
   assert recovery['post_restoration_fresh_ok_publications']==0;checks+=1
   record['recovery']=recovery
  else:
   original=json.loads((folder/'metrics.json').read_text())
   assert record['fresh_ok_decisions']==original['fresh_valid_decisions'];checks+=1
   assert record['fresh_snapshot_unchanged_decisions']==original['fresh_and_unchanged_snapshot_decisions'];checks+=1
  rows.append(record)
 result={'status':'PASS','checks':checks,'streams':len(rows),'total_publications':sum(r['processed_publications'] for r in rows),
  'strict_task_frame_ready_publications':sum(r['strict_task_frame_ready_publications'] for r in rows),
  'source_sha256':{p.name:sha(p) for p in [Path(__file__),ROOT/'contracts.py']},'runs':rows,
  'scope':'causal contract replay of previously recorded real SLAM publications; no new SLAM execution and no external workcell registration',
  'limitations':['All strict task permissions are blocked because native pose-map atomicity and independent workcell transforms are absent.',
                'Zero unauthorized permissions is a software fail-closed result, not evidence of a productive physical controller.',
                'Freshness comparison rechecks prior recorded results; it does not complete the new matched fault study.']}
 (out/'verification.json').write_text(json.dumps(result,indent=2)+'\n')
 print(json.dumps({k:v for k,v in result.items() if k!='runs'},indent=2))
if __name__=='__main__':main()
