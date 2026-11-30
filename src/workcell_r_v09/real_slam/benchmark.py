#!/usr/bin/env python3
"""Locked official-source RGB-D SLAM benchmark; no GT is passed to tracking.

Two independent named sequences and two queue policies. Repeated runs measure
host/scheduler variation, not independent scenes. All files are headless.
"""
from __future__ import annotations
import argparse,csv,hashlib,json,os,platform,subprocess,time
from pathlib import Path
from datetime import datetime,timezone
import numpy as np
from scipy.spatial.transform import Rotation

ROOT=Path(__file__).resolve().parent
REPO=ROOT/'sources/ORB_SLAM3'
CONFIG={
 'version':'workcell-real-slam-0.9.0',
 'upstream_commit':'4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4',
 'sequences':{'fr1_xyz':['rgbd_dataset_freiburg1_xyz','TUM1.yaml'],
              'fr2_desk':['rgbd_dataset_freiburg2_desk','TUM2.yaml']},
 'policies':['fifo','latest'],'repetitions':2,'opencv_threads':1,'eigen_threads':1,
 'seed':20261126,'rgb_depth_tolerance_s':0.02,'groundtruth_tolerance_s':0.02,
 'rpe_delta_s':1.0,'rpe_delta_tolerance_s':0.02,'freshness_limit_s':0.2,
 'decision_grid_s':0.05,'camera_scale':1.0,
 'latest_policy':'at each worker service start, keep latest RGB-D pair whose both captures have arrived; drop older unprocessed pairs',
 'availability':'actual steady-clock decode+SLAM+snapshot completion, relative to sensor replay origin; startup recorded separately',
 'map_snapshot':'before/after map id and change counter are sampled diagnostics; they are not an atomic certificate binding pose to map revision',
 'gt_use':'tracking binary never opens groundtruth; numerical scoring starts after all registered tracking runs',
 'claims':'real public RGB-D SLAM and runtime replay only; no task-space object/control integration or phone measurement',
}

def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(4*1024*1024),b''):h.update(b)
 return h.hexdigest()
def write(p,o):
 Path(p).write_text(json.dumps(o,indent=2,ensure_ascii=False,allow_nan=False)+'\n')
def table(p):
 return [s.split() for s in Path(p).read_text().splitlines() if s.strip() and not s.lstrip().startswith('#')]
def associate(a,b,tol):
 a=np.asarray(a);b=np.asarray(b);c=[]
 for i,t in enumerate(a):
  for j in range(np.searchsorted(b,t-tol,'right'),np.searchsorted(b,t+tol,'left')):
   c.append((abs(t-b[j]),float(t),float(b[j]),i,j))
 ai=set();bj=set();out=[]
 for _,_,_,i,j in sorted(c):
  if i not in ai and j not in bj:out.append((i,j));ai.add(i);bj.add(j)
 return sorted(out)
def prepare():
 (ROOT/'results').mkdir(exist_ok=True)
 (ROOT/'inputs').mkdir(exist_ok=True)
 for name,(folder,setting) in CONFIG['sequences'].items():
  d=ROOT/'data'/folder
  rgb=table(d/'rgb.txt');dep=table(d/'depth.txt')
  pairs=associate([float(x[0]) for x in rgb],[float(x[0]) for x in dep],CONFIG['rgb_depth_tolerance_s'])
  p=ROOT/'inputs'/f'{name}_associations.txt'
  p.write_text('\n'.join(' '.join(rgb[i]+dep[j]) for i,j in pairs)+'\n')
  (ROOT/'inputs'/setting).write_bytes((REPO/'Examples/RGB-D'/setting).read_bytes())
 files=[ROOT/'rgbd_replay.cc',ROOT/'patch_upstream.py',Path(__file__)]
 files+=sorted((ROOT/'inputs').glob('*'))
 files += [REPO/'src/System.cc',REPO/'include/System.h',REPO/'src/LoopClosing.cc',REPO/'CMakeLists.txt']
 files += list(REPO.glob('Examples*/**/workcell_rgbd_replay'))
 r={'created_at_utc':datetime.now(timezone.utc).isoformat(),'config':CONFIG,
    'files':{str(p.relative_to(ROOT)):sha(p) for p in files},
    'environment':{'platform':platform.platform(),'python':platform.python_version(),'numpy':np.__version__},
    'sources':{'ORB_SLAM3':'https://github.com/UZ-SLAMLab/ORB_SLAM3',
     'TUM_evaluation':'https://cvg.cit.tum.de/data/datasets/rgbd-dataset/tools',
     'TUM_fr1_xyz':'https://cvg.cit.tum.de/rgbd/dataset/freiburg1/rgbd_dataset_freiburg1_xyz.tgz',
     'TUM_fr2_desk':'https://cvg.cit.tum.de/rgbd/dataset/freiburg2/rgbd_dataset_freiburg2_desk.tgz'}}
 p=ROOT/'results/protocol.json'
 if p.exists():
  old=json.loads(p.read_text())
  assert old['config']==r['config'] and old['files']==r['files'],'frozen source or protocol changed'
  return old
 write(p,r);return r
def binary():
 found=list(REPO.glob('Examples*/**/workcell_rgbd_replay'))
 if len(found)!=1:raise RuntimeError(f'expected one binary, found {found}')
 return found[0]
def run():
 p=prepare();exe=binary()
 env=os.environ.copy()
 env.update(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1')
 env['LD_LIBRARY_PATH']=':'.join(str(x) for x in [ROOT/'sysroot/usr/lib/x86_64-linux-gnu',ROOT/'prefix/lib',REPO/'lib',REPO/'Thirdparty/DBoW2/lib',REPO/'Thirdparty/g2o/lib'])
 for rep in range(CONFIG['repetitions']):
  for name,(folder,setting) in CONFIG['sequences'].items():
   for policy in CONFIG['policies'][::1 if rep%2==0 else -1]:
    out=ROOT/'results'/f'{name}_{policy}_r{rep}'
    if (out/'run_receipt.json').exists():
     assert json.loads((out/'run_receipt.json').read_text())['returncode']==0
     continue
    if out.exists() and any(out.iterdir()):raise RuntimeError('partial run exists; preserve and inspect before retry')
    out.mkdir(exist_ok=True)
    cmd=[str(exe),str(REPO/'Vocabulary/ORBvoc.txt'),str(ROOT/'inputs'/setting),str(ROOT/'data'/folder),str(ROOT/'inputs'/f'{name}_associations.txt'),str(out),policy,'0']
    started=datetime.now(timezone.utc).isoformat();tic=time.monotonic()
    print(json.dumps({'starting':out.name}),flush=True)
    with (out/'stdout.log').open('w') as f:
     result=subprocess.run(cmd,cwd=out,env=env,stdout=f,stderr=subprocess.STDOUT,timeout=900)
    receipt={'started_utc':started,'elapsed_seconds':time.monotonic()-tic,'returncode':result.returncode,'command':cmd,'binary_sha256':sha(exe),'host_load_after':list(os.getloadavg())}
    write(out/'run_receipt.json',receipt)
    if result.returncode:raise RuntimeError(f'tracking failed: {out}')
    print(json.dumps({'completed':out.name,'elapsed_seconds':receipt['elapsed_seconds']}),flush=True)
 return p
def read_pose(p):
 a=np.asarray(table(p),float)
 if a.size==0:return np.empty((0,)),np.empty((0,4,4))
 a=a.reshape(-1,8)
 t=np.tile(np.eye(4),(len(a),1,1));t[:,:3,:3]=Rotation.from_quat(a[:,4:8]).as_matrix();t[:,:3,3]=a[:,1:4]
 return a[:,0],t
def rigid_align(est,gt):
 x=est-est.mean(0);y=gt-gt.mean(0)
 u,_,vt=np.linalg.svd(x.T@y);r=vt.T@u.T
 if np.linalg.det(r)<0:vt[-1]*=-1;r=vt.T@u.T
 tr=gt.mean(0)-r@est.mean(0)
 return r,tr
def pose_metrics(est_time,est,gt_time,gt):
 pairs=associate(est_time,gt_time,CONFIG['groundtruth_tolerance_s'])
 if len(pairs)<3:return {'matched':len(pairs),'ate_rmse_m':None,'rpe_1s_translation_rmse_m':None,'rpe_1s_rotation_rmse_deg':None,'rpe_pairs':0},[]
 ii,jj=np.asarray(pairs).T
 r,tr=rigid_align(est[ii,:3,3],gt[jj,:3,3]);error=np.linalg.norm(est[ii,:3,3]@r.T+tr-gt[jj,:3,3],axis=1)
 g={int(i):int(j) for i,j in pairs};rp=[]
 for i in ii:
  target=est_time[i]+CONFIG['rpe_delta_s'];k=int(np.searchsorted(est_time,target))
  candidates=[v for v in [k-1,k] if v>i and v<len(est_time)]
  if not candidates:continue
  k=min(candidates,key=lambda v:abs(est_time[v]-target))
  if abs(est_time[k]-target)>CONFIG['rpe_delta_tolerance_s'] or k not in g:continue
  er=np.linalg.inv(np.linalg.inv(gt[g[i]])@gt[g[k]])@(np.linalg.inv(est[i])@est[k])
  a=np.degrees(Rotation.from_matrix(er[:3,:3]).magnitude())
  rp.append((float(est_time[i]),float(est_time[k]),float(np.linalg.norm(er[:3,3])),float(a)))
 ret={'matched':len(pairs),'ate_rmse_m':float(np.sqrt(np.mean(error**2))),'ate_median_m':float(np.median(error)),
      'rpe_pairs':len(rp),'rpe_1s_translation_rmse_m':float(np.sqrt(np.mean(np.array(rp)[:,2]**2))) if rp else None,
      'rpe_1s_rotation_rmse_deg':float(np.sqrt(np.mean(np.array(rp)[:,3]**2))) if rp else None,
      'alignment':'one SE3 rigid alignment on matched translations; scale fixed at 1',
      'rpe_definition':'inverse(Q_i^-1 Q_j) (P_i^-1 P_j), nearest 1-second estimated endpoint within 0.02s; unique nearest GT matches'}
 return ret,rp
def quantiles(x):
 x=np.asarray(x,float)
 return dict(zip(['min','p50','p95','max'],map(float,np.quantile(x,[0,.5,.95,1])))) if len(x) else None
def score():
 protocol=json.loads((ROOT/'results/protocol.json').read_text())
 for p,h in protocol['files'].items():assert sha(ROOT/p)==h,p
 runs=[]
 for rep in range(CONFIG['repetitions']):
  for name,(folder,_) in CONFIG['sequences'].items():
   for policy in CONFIG['policies']:
    out=ROOT/'results'/f'{name}_{policy}_r{rep}'
    assert json.loads((out/'run_receipt.json').read_text())['returncode']==0
    result=json.loads((out/'run.json').read_text())
    rows=list(csv.DictReader((out/'online.csv').open()))
    arr={k:np.array([float(x[k]) for x in rows]) for k in rows[0]}
    gt_t,gt=read_pose(ROOT/'data'/folder/'groundtruth.txt')
    est_t,est=read_pose(out/'online_valid_tum.txt');fin_t,fin=read_pose(out/'final_tum.txt')
    online_metrics,online_pairs=pose_metrics(est_t,est,gt_t,gt)
    final_metrics,final_pairs=pose_metrics(fin_t,fin,gt_t,gt)
    for label,pairs in [('online',online_pairs),('final',final_pairs)]:
     with (out/f'{label}_rpe_pairs.csv').open('w') as f:
      wr=csv.writer(f);wr.writerow(['t0','t1','translation_error_m','rotation_error_deg']);wr.writerows(pairs)
    grid=np.arange(0,result['capture_span_seconds']+1e-9,CONFIG['decision_grid_s'])
    ix=np.searchsorted(arr['availability_s'],grid,'right')-1
    has=ix>=0;safe_ix=np.maximum(ix,0)
    valid=has & (arr['state'][safe_ix]==2)
    age=grid-(arr['rgb_timestamp'][safe_ix]-result['capture_origin'])
    fresh=valid & (age<=CONFIG['freshness_limit_s'])
    consistent=(arr['map_id_before'][safe_ix]==arr['map_id_after'][safe_ix]) & (arr['map_revision_before'][safe_ix]==arr['map_revision_after'][safe_ix])
    # First matched valid pose fixes the evaluation-only gauge. No future fit.
    matched=associate(est_t,gt_t,CONFIG['groundtruth_tolerance_s']);decision_errors=[]
    if matched:
     i,j=matched[0];gauge=gt[j]@np.linalg.inv(est[i])
     for n in np.where(fresh)[0]:
      row=safe_ix[n];target=result['capture_origin']+grid[n];gti=int(np.argmin(abs(gt_t-target)))
      if abs(gt_t[gti]-target)>CONFIG['groundtruth_tolerance_s']:continue
      point=gauge[:3,:3]@np.array([arr[k][row] for k in ['tx','ty','tz']])+gauge[:3,3]
      decision_errors.append(float(np.linalg.norm(point-gt[gti,:3,3])))
    checks={'input_conservation':result['processed']+result['dropped']==result['input_frames'],
     'no_future_input':bool(np.all(arr['start_s']>=arr['release_s']-1e-6)),
     'availability_after_start':bool(np.all(arr['availability_s']>=arr['start_s'])),
     'availability_monotonic':bool(np.all(np.diff(arr['availability_s'])>=0)),
     'state_count_matches':int(np.sum(arr['state']==2))==result['valid'],
     'pose_rows_match':len(est_t)==result['valid'],
     'all_processed_ids_unique':len(set(arr['input_index']))==len(rows)}
    assert all(checks.values()),checks
    text=(out/'stdout.log').read_text()
    r={'sequence':name,'queue_policy':policy,'repetition':rep,**result,
      'online_pose_metrics':online_metrics,'final_pose_metrics':final_metrics,
      'age_at_availability_seconds':quantiles(arr['age_s']),
      'tracking_seconds':quantiles(arr['tracking_seconds']),
      'decode_seconds':quantiles(arr['decode_seconds']),
      'fresh_valid_processed_count':int(np.sum((arr['state']==2)&(arr['age_s']<=CONFIG['freshness_limit_s']))),
      'decision_grid_count':len(grid),'fresh_valid_decisions':int(fresh.sum()),'fresh_valid_decision_fraction':float(fresh.mean()),
      'fresh_and_unchanged_snapshot_decisions':int(np.sum(fresh&consistent)),
      'decision_time_position_error_m':quantiles(decision_errors),'decision_time_position_error_count':len(decision_errors),
      'decision_time_error_alignment':'first matched valid pose only, evaluation gauge; not used by SLAM or controller',
      'completed_loop_corrections':text.count('WORKCELL_LOOP_CORRECTED timestamp='),
      'successful_relocalizations':text.count('Relocalized!!'),
      'observed_local_map_revision_changes':int(np.sum(np.diff(arr['map_revision_after'])!=0)),
      'observed_map_id_changes':int(np.sum(np.diff(arr['map_id_after'])!=0)),
      'checks':checks,'raw_files_sha256':{p.name:sha(p) for p in out.iterdir() if p.is_file() and p.name!='metrics.json'}}
    write(out/'metrics.json',r);runs.append(r)
 write(ROOT/'results/summary.json',{'config':CONFIG,'runs':runs,'limitations':[
  'Only two real public scenes, repeated twice; frame rows and repeated runs are not independent scenes.',
  'Measured host replay timing, including background SLAM workers. Not live sensor-to-actuator or phone latency.',
  'Frame drops are selected during replay and tracking is rerun on retained images; not retrospective pose subsampling.',
  'Final ATE and online-capture ATE use offline evaluation alignment; online decision-time error uses first-pose gauge only.',
  'Reported map counters are observed before/after tracking; they do not establish atomic pose/map revision binding.',
  'No ground-truth object occupancy or robot actuation is present; this is not a physical safety or end-to-end task benchmark.',
  'Protocol and implementation hashes establish recorded ordering, not externally attested timestamps.',
 ]})
 print(json.dumps([{'sequence':r['sequence'],'policy':r['queue_policy'],'rep':r['repetition'],'processed':r['processed'],'dropped':r['dropped'],'final_ate':r['final_pose_metrics']['ate_rmse_m'],'fresh_decisions':r['fresh_valid_decision_fraction'],'loops':r['completed_loop_corrections']} for r in runs],indent=2))

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('stage',choices=['prepare','run','score']);a=p.parse_args()
 {'prepare':prepare,'run':run,'score':score}[a.stage]()
