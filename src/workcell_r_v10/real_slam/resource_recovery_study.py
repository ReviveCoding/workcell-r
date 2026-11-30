#!/usr/bin/env python3
"""Preregistered matched RGB-D blackout replay with FIFO and latest queues.

Native tracking uses the frozen v0.9 instrumented official ORB-SLAM3 binary.
The same sensor input and blackout onset are used for both queue policies.
All transforms from GT are evaluation-only and never establish a task frame.
"""
from __future__ import annotations
import argparse,csv,hashlib,importlib.util,json,os,subprocess,time
from datetime import datetime,timezone
from pathlib import Path
import numpy as np
from .contracts import TaskFrameGate,read_online,recovery_metrics

ROOT=Path(__file__).resolve().parent
BASE=ROOT.parents[1]/'workcell_r_v09'/'real_slam'
RESULTS=ROOT/'resource_results'
CONFIG={
 'version':'workcell-r-v10-matched-fault-resource-2',
 'sequence':'fr2_desk','clip_duration_s':20.0,'blackout_start_s':10.0,
 'blackout_lengths_s':[.5,2.0],'queue_policies':['fifo','latest'],'repetitions':2,
 'freshness_limit_s':.2,'decision_grid_s':.05,'groundtruth_tolerance_s':.02,
 'fault':'both RGB and depth become all-zero pixels during the same timestamp interval; timestamps retained',
 'source_scope':'controlled fault on official TUM RGB-D images, not an unmodified public benchmark score',
 'ordering':'r0 short then long, fifo then latest; r1 long then short, latest then fifo',
 'registration':'No external task-frame registration is supplied. Fresh tracking recovery is separate from task-frame readiness.',
 'resource_adaptation':'New20s clip after first30s FIFO run ended with SIGKILL at238.967s; original protocol and partial logs preserved. Same10s onset and fixed fault durations; no completed30s result used for tuning.',
 'supersedes_failed_track':'results/protocol.json',
 'atomic_pose_map_binding':False,'viewer':False,'ground_truth_input_to_tracking':False,
 'repeat_scope':'two repeated runs on one scene; repeated runs and frames are not independent scenes',
 'runtime_scope':'measured shared Linux host replay; parent pauses main study during this track; no hardware/mobile claim',
}

def sha(path):
 h=hashlib.sha256()
 with Path(path).open('rb') as f:
  for x in iter(lambda:f.read(1024*1024),b''):h.update(x)
 return h.hexdigest()
def write(path,value):
 Path(path).write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
def benchmark():
 spec=importlib.util.spec_from_file_location('v09_slam_readonly_benchmark',BASE/'benchmark.py')
 b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b);return b
def runs():
 for rep in range(2):
  for length in CONFIG['blackout_lengths_s'][::1 if rep==0 else -1]:
   for policy in CONFIG['queue_policies'][::1 if rep==0 else -1]:
    yield rep,length,policy,f'blackout_{int(length*1000)}ms_{policy}_r{rep}'

def prepare():
 RESULTS.mkdir(exist_ok=True)
 b=benchmark();data=ROOT/'resource_inputs';data.mkdir(exist_ok=True)
 source=BASE/'data/rgbd_dataset_freiburg2_desk'
 for name in ('rgb','depth'):
  target=data/name
  if not target.exists():target.symlink_to(source/name,target_is_directory=True)
 # Reuse the exact all-zero image fixtures, with no source-image duplication.
 for name in ('zero_rgb.png','zero_depth.png'):
  target=data/name
  if not target.exists():target.symlink_to(BASE/'fault_data'/name)
 rows=b.table(BASE/'inputs/fr2_desk_associations.txt');origin=float(rows[0][0])
 inputs={}
 for length in CONFIG['blackout_lengths_s']:
  chosen=[];affected=[]
  for row in rows:
   t=float(row[0])-origin
   if t>CONFIG['clip_duration_s']:break
   row=list(row)
   if CONFIG['blackout_start_s']<=t<CONFIG['blackout_start_s']+length:
    row[1]='zero_rgb.png';row[3]='zero_depth.png';affected.append(len(chosen))
   chosen.append(row)
  path=data/f'associations_{int(length*1000)}ms.txt'
  content='\n'.join(' '.join(x) for x in chosen)+'\n'
  if path.exists() and path.read_text()!=content:raise RuntimeError('Existing input differs; preserve it')
  if not path.exists():path.write_text(content)
  inputs[str(length)]={'path':str(path),'input_frames':len(chosen),'affected_indices':affected,'sha256':sha(path)}
 paths=[Path(__file__),ROOT/'contracts.py',BASE/'benchmark.py',BASE/'inputs/TUM2.yaml',b.binary(),
        BASE/'fault_data/zero_rgb.png',BASE/'fault_data/zero_depth.png',BASE/'reference_data/fr2_desk_groundtruth.txt']
 payload={'config':CONFIG,'input_fixtures':inputs,'native_binary':str(b.binary()),'files':{str(p):sha(p) for p in paths},
          'run_order':[name for *_,name in runs()],'registered_utc':datetime.now(timezone.utc).isoformat(),
          'initial_load_average':list(os.getloadavg()),'external_registration_events':0}
 dest=RESULTS/'protocol.json'
 if dest.exists():
  old=json.loads(dest.read_text())
  for k in ('config','input_fixtures','native_binary','files','run_order'):
   if old[k]!=payload[k]:raise RuntimeError('Frozen protocol/source/input changed: '+k)
  return old
 write(dest,payload);return payload

def verify_frozen():
 p=json.loads((RESULTS/'protocol.json').read_text())
 for file,h in p['files'].items():
  if sha(file)!=h:raise RuntimeError('Frozen source changed: '+file)
 for x in p['input_fixtures'].values():
  if sha(x['path'])!=x['sha256']:raise RuntimeError('Frozen association changed')
 return p

def execute():
 protocol=verify_frozen();repo=BASE/'sources/ORB_SLAM3'
 env=os.environ.copy();env.update(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',PYTHONDONTWRITEBYTECODE='1')
 env['LD_LIBRARY_PATH']=':'.join(str(x) for x in [BASE/'sysroot/usr/lib/x86_64-linux-gnu',BASE/'prefix/lib',repo/'lib',repo/'Thirdparty/DBoW2/lib',repo/'Thirdparty/g2o/lib'])
 for rep,length,policy,name in runs():
  verify_frozen();out=RESULTS/name
  if (out/'run_receipt.json').exists():
   saved=json.loads((out/'run_receipt.json').read_text())
   if saved['returncode']!=0 or saved['protocol_sha256']!=sha(RESULTS/'protocol.json'):raise RuntimeError('Prior failed or mismatched run retained')
   continue
  if out.exists() and any(out.iterdir()):raise RuntimeError('Partial native run retained; no overwrite')
  out.mkdir(exist_ok=True)
  cmd=[protocol['native_binary'],str(repo/'Vocabulary/ORBvoc.txt'),str(BASE/'inputs/TUM2.yaml'),str(ROOT/'resource_inputs'),
       protocol['input_fixtures'][str(length)]['path'],str(out),policy,'0']
  start=datetime.now(timezone.utc).isoformat();tic=time.monotonic();before=list(os.getloadavg())
  print(json.dumps({'starting':name,'started_utc':start}),flush=True)
  with (out/'stdout.log').open('w') as f:
   result=subprocess.run(cmd,cwd=out,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=600)
  write(out/'run_receipt.json',{'name':name,'repetition':rep,'blackout_length_s':length,'queue_policy':policy,
     'returncode':result.returncode,'started_utc':start,'elapsed_seconds':time.monotonic()-tic,'command':cmd,
     'binary_sha256':sha(protocol['native_binary']),'protocol_sha256':sha(RESULTS/'protocol.json'),
     'host_load_before':before,'host_load_after':list(os.getloadavg())})
  if result.returncode:raise RuntimeError('Native run failed and was preserved: '+name)
  print(json.dumps({'completed':name,'elapsed_seconds':time.monotonic()-tic}),flush=True)

def score():
 protocol=verify_frozen();b=benchmark();gt_t,gt=b.read_pose(BASE/'reference_data/fr2_desk_groundtruth.txt')
 summaries=[];ready_rows=[];pose_cache={}
 for rep,length,policy,name in runs():
  out=RESULTS/name;receipt=json.loads((out/'run_receipt.json').read_text())
  if receipt['returncode']!=0:raise AssertionError(name)
  meta=json.loads((out/'run.json').read_text());pubs=read_online(out/'online.csv',meta['capture_origin'])
  arr={k:np.asarray([float(x[k]) for x in csv.DictReader((out/'online.csv').open())]) for k in ('input_index',)}
  online_t,online=b.read_pose(out/'online_valid_tum.txt');final_t,final=b.read_pose(out/'final_tum.txt')
  om,_=b.pose_metrics(online_t,online,gt_t,gt);fm,_=b.pose_metrics(final_t,final,gt_t,gt)
  pose_cache[(rep,length,policy)]=(online_t,online,final_t,final)
  grid=np.arange(0,meta['capture_span_seconds']+1e-9,CONFIG['decision_grid_s'])
  gate=TaskFrameGate(CONFIG['freshness_limit_s'],require_atomic=True);j=0;fresh=stable=ready=0
  for at in grid:
   while j<len(pubs) and pubs[j].available_at<=at:
    gate.observe(pubs[j]);j+=1
   d=gate.decision(float(at));p=gate.latest
   f=p is not None and p.state_ok and at-p.captured_at<=CONFIG['freshness_limit_s']
   fresh+=int(f);stable+=int(f and p.snapshot_unchanged);ready+=int(d['ready'])
   if d['ready']:ready_rows.append({'run':name,'at':float(at),'source_id':d['source_id']})
  recovery=recovery_metrics(pubs,CONFIG['blackout_start_s']+length,freshness_s=CONFIG['freshness_limit_s'])
  txt=(out/'stdout.log').read_text()
  checks={'input_conservation':meta['processed']+meta['dropped']==meta['input_frames'],
    'online_rows_match_processed':len(pubs)==meta['processed'],'pose_rows_match_valid':len(online_t)==meta['valid'],
    'valid_state_matches':sum(p.state_ok for p in pubs)==meta['valid'],'no_external_task_frame_permission':ready==0,
    'zero_gt_input_to_tracking':meta['ground_truth_read'] is False,'native_queue_policy_matches':meta['queue_policy']==policy,
    'source_ids_unique':len({p.source_id for p in pubs})==len(pubs)}
  if not all(checks.values()):raise AssertionError(checks)
  row={'name':name,'repetition':rep,'blackout_length_s':length,'queue_policy':policy,**meta,
    'injected_input_frames':len(protocol['input_fixtures'][str(length)]['affected_indices']),
    'processed_injected_frames':sum(CONFIG['blackout_start_s']<=p.captured_at<CONFIG['blackout_start_s']+length for p in pubs),
    'non_ok_frames':sum(not p.state_ok for p in pubs),'recovery':recovery,
    'decision_grid_count':len(grid),'fresh_valid_decisions':fresh,'fresh_valid_fraction':fresh/len(grid),
    'fresh_snapshot_unchanged_decisions':stable,'fresh_snapshot_unchanged_fraction':stable/len(grid),
    'task_frame_ready_decisions':ready,'task_frame_ready_fraction':ready/len(grid),
    'successful_relocalizations':txt.count('Relocalized!!'),'completed_loop_corrections':txt.count('WORKCELL_LOOP_CORRECTED timestamp='),
    'map_ids':sorted({p.map_id for p in pubs}),'online_pose_metrics':om,'final_pose_metrics':fm,
    'age_s_quantiles':b.quantiles([p.available_at-p.captured_at for p in pubs]),'checks':checks,
    'files_sha256':{p.name:sha(p) for p in out.iterdir() if p.is_file() and p.name!='metrics.json'}}
  write(out/'metrics.json',row);summaries.append(row)
 common=[]
 for rep in range(2):
  for length in CONFIG['blackout_lengths_s']:
   f=pose_cache[(rep,length,'fifo')];l=pose_cache[(rep,length,'latest')]
   item={'repetition':rep,'blackout_length_s':length}
   for label,i in [('online',0),('final',2)]:
    t,fi,li=np.intersect1d(f[i],l[i],return_indices=True)
    a,_=b.pose_metrics(t,f[i+1][fi],gt_t,gt);c,_=b.pose_metrics(t,l[i+1][li],gt_t,gt)
    item[label]={'common_timestamps':len(t),'fifo':a,'latest':c,
        'alignment_scope':'same capture timestamps and GT association; independent fixed-scale SE3 alignment for each trajectory'}
   common.append(item)
 result={'config':CONFIG,'protocol_sha256':sha(RESULTS/'protocol.json'),'runs':summaries,'common_capture_comparisons':common,
    'verification':{'status':'PASS','native_runs':len(summaries),'all_checks_pass':True,'task_frame_ready_without_external_registration':len(ready_rows)},
    'limitations':['One scene, two fault lengths, two order-reversed repeats; descriptive paired runs, no independent-scene inference.',
    'Fault lengths use the same onset and input clip; queue-dependent retained frames are part of each policy.',
    'No matched no-fault run, hence no absolute causal blackout penalty estimate.',
    'Same-timestamp accuracy controls scoring support but does not remove earlier-frame, asynchronous-map or shared-host effects.',
    'Fresh recovery is the first qualifying publication, not sustained readiness; absent events are right censored.',
    'Native map snapshots are not atomic pose-map bindings. No external task-frame registration exists in these data.',
    'GT is read only after tracking by the evaluation process; never by native SLAM or the permission gate.',
    'No physical actuator, actual detector/object occupancy, IMU, smartphone or end-to-end control claim.']}
 write(RESULTS/'summary.json',result)
 print(json.dumps([{'run':r['name'],'fresh':r['fresh_valid_fraction'],'first_fresh_delay':r['recovery']['first_fresh_ok_delay_s'],
                  'ok_delay':r['recovery']['first_ok_delay_s'],'map_ids':r['map_ids'],'ready':r['task_frame_ready_decisions']} for r in summaries],indent=2))
 return result

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('stage',choices=['prepare','run','score']);a=p.parse_args()
 {'prepare':prepare,'run':execute,'score':score}[a.stage]()
