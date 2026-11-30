"""Post-run native SLAM quality/timeliness evaluation; never input to tracking."""
from __future__ import annotations
import argparse
from pathlib import Path
import csv
import json
import numpy as np
from scipy.spatial.transform import Rotation
from workcell_r_v09.real_slam.benchmark import read_pose, pose_metrics


def read_online(path):
    rows=list(csv.DictReader(Path(path).open()))
    valid=[r for r in rows if int(r['state'])==2 and int(r['pose_valid'])==1]
    ids=np.array([int(r['input_index']) for r in valid],int)
    if len(set(ids))!=len(ids) or np.any(np.diff(ids)<=0):raise ValueError('Duplicate/nonmonotone online poses')
    timestamps=np.array([float(r['rgb_timestamp']) for r in valid])
    poses=np.repeat(np.eye(4)[None,:,:],len(valid),axis=0)
    if valid:
        poses[:,:3,3]=np.array([[float(r[k]) for k in ('tx','ty','tz')] for r in valid])
        poses[:,:3,:3]=Rotation.from_quat([[float(r[k]) for k in ('qx','qy','qz','qw')] for r in valid]).as_matrix()
    return rows,ids,timestamps,poses


def temporal_metrics(rows,*,capture_origin,clip_s=20.,freshness_s=.2,decision_step_s=.05,restored_s=None):
    if not rows:return {'fresh_valid_fraction':0.,'fresh_valid_decisions':0,'decisions':int(np.ceil(clip_s/decision_step_s)),
                        'first_fresh_valid_recovery_s':None,'sustained_fresh_valid_recovery_s':None}
    captured=np.array([float(r['rgb_timestamp'])-capture_origin for r in rows])
    available=np.array([float(r['availability_s']) for r in rows])
    valid=np.array([int(r['state'])==2 and int(r['pose_valid'])==1 for r in rows])
    if np.any(np.diff(captured)<=0) or np.any(np.diff(available)<0) or np.any(available<captured):
        raise ValueError('Noncausal native result')
    grid=np.arange(0.,clip_s,decision_step_s);idx=np.searchsorted(available,grid,side='right')-1
    fresh=(idx>=0)&valid[np.maximum(idx,0)]&(grid-captured[np.maximum(idx,0)]<=freshness_s)
    first=None;sustained=None
    if restored_s is not None:
        recovered=(captured>=restored_s)&valid&(available<=clip_s)&(available-captured<=freshness_s)
        if recovered.any():first=float(available[np.flatnonzero(recovered)[0]]-restored_s)
        # Five hundred milliseconds of consecutive fresh-valid decision support.
        run=0;needed=int(np.ceil(.5/decision_step_s))+1
        for i,ok in enumerate(fresh):
            eligible=ok and captured[max(idx[i],0)]>=restored_s
            run=run+1 if eligible else 0
            if run>=needed:
                sustained=float(grid[i-needed+1]-restored_s);break
    return {'fresh_valid_decisions':int(fresh.sum()),'decisions':len(grid),'fresh_valid_fraction':float(fresh.mean()),
        'publication_age_p95_s':float(np.quantile(available-captured,.95)),
        'publication_age_p99_s':float(np.quantile(available-captured,.99)),
        'max_capture_gap_s':float(np.diff(captured).max()) if len(captured)>1 else None,
        'first_fresh_valid_recovery_s':first,'sustained_fresh_valid_recovery_s':sustained,
        'sustained_window_s':.5,'sustained_scope':'consecutive sampled decisions spanning at least0.5s, not a continuous-time proof',
        'recovery_right_censored':restored_s is not None and first is None,
        'task_frame_ready_evaluated':False,'scope':'native tracking and timestamp readiness, separate from externally registered task frame'}


def score_study(out):
    out=Path(out);protocol=json.loads((out/'protocol.json').read_text());execution=json.loads((out/'execution.json').read_text())
    if execution['status']!='NATIVE_RUNS_COMPLETE_AWAITING_EVALUATION':
        raise ValueError('Native runs not complete; cannot invent accuracy results')
    manifest=protocol['manifest'];results=[];groups={}
    for record in execution['runs']:
        name=record['name'];directory=out/name
        scene=next(s for s in manifest['scenes'] if name.startswith(s['id']+'_fault'))
        fault_ms=int(name.split('_fault',1)[1].split('ms_',1)[0]);repeat=name.rsplit('_r',1)[1]
        rows,ids,times,poses=read_online(directory/'online.csv')
        gt_time,gt=read_pose(scene['evaluation_groundtruth'])
        run=json.loads((directory/'run.json').read_text())
        quality,_=pose_metrics(times,poses,gt_time,gt)
        temporal=temporal_metrics(rows,capture_origin=run['capture_origin'],clip_s=manifest['clip_s'],
            restored_s=None if fault_ms==0 else manifest['blackout_onset_s']+fault_ms/1000)
        result={'run':name,'scene':scene['id'],'fault_ms':fault_ms,'repeat':int(repeat),
            'all_online_quality':quality,'temporal':temporal,'independent_task_frame_evidence':False}
        results.append(result)
        groups.setdefault((scene['id'],fault_ms,repeat),[]).append((result,ids,times,poses,gt_time,gt))
    for group in groups.values():
        common=set(group[0][1].tolist())
        for _,ids,*_ in group[1:]:common.intersection_update(ids.tolist())
        for result,ids,times,poses,gt_time,gt in group:
            keep=np.array([x in common for x in ids]);quality,_=pose_metrics(times[keep],poses[keep],gt_time,gt)
            result['shared_capture_online_quality']=quality;result['shared_capture_count']=len(common)
    report={'status':'NATIVE_TRACKING_METRICS_COMPLETE','native_run_count':len(results),
        'scene_count':len(manifest['scenes']),'results':results,'new_task_ready_claim':False,
        'accuracy_scope':'offline GT scoring of causally published online poses; per-run rigid SE3 alignment, scale1',
        'pairing_scope':'same scene,fault,repetition uses identical capture-index intersection across policies',
        'task_frame_scope':'requires separate producer qualification and measured external registration; GT alignment cannot bind task frame'}
    (out/'evaluation.json').write_text(json.dumps(report,indent=2)+'\n');return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    result=score_study(a.out);print(json.dumps({k:v for k,v in result.items() if k!='results'},indent=2))
