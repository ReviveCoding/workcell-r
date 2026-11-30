"""Audit corrected native packets and score each observed map segment separately.

This is post-run evaluation only. Evaluation SE3 gauges never authorize a task frame.
"""
from __future__ import annotations
from pathlib import Path
import argparse, csv, hashlib, json, re
import numpy as np
from scipy.spatial.transform import Rotation
from .evaluate_native import read_online, temporal_metrics
from workcell_r_v09.real_slam.benchmark import read_pose, pose_metrics

def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()

def quantiles(values):
    a=np.asarray(values,float)
    if not len(a):return None
    if not np.isfinite(a).all():raise ValueError('Non-finite audit metric')
    return {key:float(value) for key,value in zip(('min','p50','p95','p99','max'),np.quantile(a,[0,.5,.95,.99,1]))}

def map_epochs(rows):
    epoch=-1;last=None;out=[]
    for row in rows:
        identity=int(row['map_id'])
        if identity!=last:epoch+=1;last=identity
        out.append(epoch)
    return np.asarray(out,int)

def score_by_map(times,poses,map_ids,epoch_ids,gt_time,gt):
    pieces=[]
    for epoch in sorted(set(map(int,epoch_ids))):
        keep=np.asarray(epoch_ids)==epoch
        quality,_=pose_metrics(np.asarray(times)[keep],np.asarray(poses)[keep],gt_time,gt)
        pieces.append({'epoch':epoch,'map_id':int(np.asarray(map_ids)[keep][0]),
            'capture_count':int(keep.sum()),'first_capture':float(np.asarray(times)[keep][0]),
            'last_capture':float(np.asarray(times)[keep][-1]),'quality':quality})
    aggregate={'matched':sum(p['quality']['matched'] for p in pieces),
        'rpe_pairs':sum(p['quality']['rpe_pairs'] for p in pieces),'segment_count':len(pieces)}
    for key,weight in [('ate_rmse_m','matched'),('rpe_1s_translation_rmse_m','rpe_pairs'),('rpe_1s_rotation_rmse_deg','rpe_pairs')]:
        valid=[p['quality'] for p in pieces if p['quality'].get(key) is not None and p['quality'][weight]>0]
        count=sum(p[weight] for p in valid)
        aggregate[key]=float(np.sqrt(sum(p[key]**2*p[weight] for p in valid)/count)) if count else None
        aggregate[key+'_scored_count']=count
    return {'per_map_segments':pieces,'pooled_within_map':aggregate,
        'alignment':'Independent offline rigid SE3 alignment per observed map segment, scale fixed at 1.',
        'rpe_scope':'One-second endpoint pairs are formed within one map segment only.',
        'task_frame_binding':False}

def audit_run(directory,record,manifest,protocol):
    directory=Path(directory)
    rows,ids,times,poses=read_online(directory/'online.csv')
    packets=[json.loads(s) for s in (directory/'producer_packets.jsonl').read_text().splitlines() if s.strip()]
    summary=json.loads((directory/'run.json').read_text())
    drops=list(csv.DictReader((directory/'dropped.csv').open()))
    associations=[r.split() for r in (directory/'associations.txt').read_text().splitlines() if r.strip() and not r.startswith('#')]
    if not rows or len(rows)!=len(packets):raise ValueError('Incomplete native packet stream')
    processed=[int(r['input_index']) for r in rows];dropped=[int(r['input_index']) for r in drops]
    if len(set(processed))!=len(processed) or len(set(dropped))!=len(dropped) or set(processed)&set(dropped):
        raise ValueError('Duplicate or overlapping retained/dropped input IDs')
    if sorted(processed+dropped)!=list(range(len(associations))):raise ValueError('Input conservation failed')
    if processed!=sorted(processed):raise ValueError('Nonmonotone processed input IDs')
    binary=protocol['preflight']['present_sha256'][manifest['binary']]
    patch=protocol['preflight']['present_sha256'][manifest['patch']]
    sequence=0
    for row,packet in zip(rows,packets):
        index=int(row['input_index']);stamp=float(row['rgb_timestamp'])
        if float(associations[index][0])!=stamp or float(row['producer_captured_at'])!=stamp:
            raise ValueError('Producer capture identity mismatch')
        if packet['source_id']!='rgbd:'+str(index) or packet['producer_captured_at']!=stamp:
            raise ValueError('Packet request identity mismatch')
        if int(row['producer_sequence'])!=sequence+1 or packet['producer_sequence']!=sequence+1:
            raise ValueError('Producer sequence discontinuity')
        sequence+=1
        if packet['binary_sha256']!=binary or packet['patch_sha256']!=patch:raise ValueError('Producer artifact identity mismatch')
        fields={'producer_frame_id':'producer_frame_id','map_id':'map_id','map_revision':'map_revision',
            'state':'tracking_state','pose_valid':'pose_valid','snapshot_under_map_lock':'snapshot_under_map_lock',
            'frame_replaced':'frame_replaced','frame_identity_matches':'frame_identity_matches','source_map_is_current':'source_map_is_current'}
        if any(int(row[a])!=int(packet[b]) for a,b in fields.items()):raise ValueError('CSV and immutable packet disagree')
        if int(row['pose_valid']) and (int(row['state'])!=2 or not int(row['frame_identity_matches']) or int(row['frame_replaced'])
                or not int(row['source_map_is_current']) or not int(row['snapshot_under_map_lock'])):
            raise ValueError('Invalid/reset pose accepted')
        for a,b in [('decode_start_s','release_s'),('decode_end_s','decode_start_s'),
                    ('tracking_start_s','decode_end_s'),('availability_s','tracking_start_s')]:
            if float(row[a])+1e-8<float(row[b]):raise ValueError('Noncausal service ordering')
        if abs(packet['captured_at']-(stamp-summary['capture_origin']))>1e-8 or packet['available_at']!=float(row['availability_s']):
            raise ValueError('Packet clock mismatch')
        matrix=np.asarray(packet['world_from_camera'],float).reshape(4,4)
        csv_rotation=Rotation.from_quat([float(row[k]) for k in ('qx','qy','qz','qw')]).as_matrix()
        if not np.isfinite(matrix).all() or not np.allclose(matrix[:3,:3],csv_rotation,atol=1e-6,rtol=0) or not np.allclose(matrix[:3,3],[float(row[k]) for k in ('tx','ty','tz')],atol=1e-10,rtol=0):
            raise ValueError('CSV pose and immutable packet disagree')
        if not np.allclose(matrix[3],[0,0,0,1],atol=1e-10,rtol=0):raise ValueError('Malformed homogeneous pose')
        if abs(float(row['age_s'])-(float(row['availability_s'])-(stamp-summary['capture_origin'])))>1e-8:
            raise ValueError('Publication age inconsistent with clocks')
    if len(rows)!=summary['processed'] or len(drops)!=summary['dropped'] or len(associations)!=summary['input_frames']:
        raise ValueError('Summary counts disagree with raw evidence')
    if len(ids)!=summary['valid'] or summary['decoded_queue_high_water']>manifest['capacity']:
        raise ValueError('Valid count or queue capacity mismatch')
    for name,expected in record.get('files_sha256',{}).items():
        if sha(directory/name)!=expected:raise ValueError('Changed recorded file: '+name)
    valid_mask=np.asarray([int(r['state'])==2 and int(r['pose_valid'])==1 for r in rows])
    map_ids=np.asarray([int(r['map_id']) for r in rows])[valid_mask]
    epochs=map_epochs(rows)[valid_mask]
    text=(directory/'stdout.log').read_text(errors='replace')
    transitions=sum(int(a['map_id'])!=int(b['map_id']) for a,b in zip(rows,rows[1:]))
    revisions=sum(a['map_id']==b['map_id'] and a['map_revision']!=b['map_revision'] for a,b in zip(rows,rows[1:]))
    grid=np.arange(0.,manifest['clip_s'],.05)
    releases=np.asarray([max(float(r[0]),float(r[2]))-summary['capture_origin'] for r in associations])
    started=np.asarray([float(r['tracking_start_s']) for r in rows])
    drop_times=np.sort(np.asarray([float(r['drop_decision_s']) for r in drops]))
    backlog=np.searchsorted(releases,grid,side='right')-np.searchsorted(started,grid,side='right')-np.searchsorted(drop_times,grid,side='right')
    if np.any(backlog<0):raise ValueError('Impossible negative released-input backlog')
    operational={'input_frames':len(associations),'processed':len(rows),'dropped':len(drops),'valid_online_poses':len(ids),
        'retained_fraction':len(rows)/len(associations),'released_input_backlog_counts':quantiles(backlog),
        'backlog_definition':'Released sensor pairs not yet taken for tracking or dropped, on 50ms decision grid; distinct from decoded capacity.','decoded_queue_high_water':summary['decoded_queue_high_water'],
        'tracking_seconds':quantiles([float(r['tracking_seconds']) for r in rows]),
        'decode_seconds':quantiles([float(r['decode_seconds']) for r in rows]),
        'sensor_to_decode_start_seconds':quantiles([float(r['decode_start_s'])-float(r['release_s']) for r in rows]),
        'decoded_to_tracking_start_seconds':quantiles([float(r['tracking_start_s'])-float(r['decode_end_s']) for r in rows]),
        'publication_age_seconds':quantiles([float(r['age_s']) for r in rows]),
        'drain_after_clip_seconds':max(0.,float(summary['until_last_publication_s'])-manifest['clip_s']),
        'map_id_transitions':transitions,'observed_map_revision_changes':revisions,
        'frame_replacement_publications':sum(int(r['frame_replaced']) for r in rows),
        'map_creation_log_events':text.count('Creation of new map with id:'),
        'relocalization_attempt_log_events':text.count('Starting relocalization'),
        'successful_relocalization_log_events':text.count('Relocalized!!'),
        'active_map_reset_log_events':text.count('Reseting current map')+text.count('SYSTEM-> Reseting active map'),
        'checks':'PASS','readiness':{'qualified_task_ready_fraction':None,
            'status':'NOT_EVALUATED_MISSING_PRODUCER_QUALIFICATION_AND_PHYSICAL_ANCHORS',
            'producer_qualified':False,'physical_anchors_available':False}}
    return rows,ids,times,poses,map_ids,epochs,summary,operational

def score(out):
    out=Path(out);protocol=json.loads((out/'protocol.json').read_text());execution=json.loads((out/'execution.json').read_text())
    if execution['status']!='NATIVE_RUNS_COMPLETE_AWAITING_EVALUATION':raise ValueError('Incomplete matrix cannot be reported as complete')
    manifest=protocol['manifest'];results=[];groups={}
    expected=len(manifest['scenes'])*len(manifest['blackout_durations_s'])*len(manifest['queue_modes'])*manifest['repeats']
    if len(execution['runs'])!=expected or any(r['returncode']!=0 for r in execution['runs']):raise ValueError('Matrix size/status mismatch')
    for record in execution['runs']:
        name=record['name'];scene=next(s for s in manifest['scenes'] if name.startswith(s['id']+'_fault'))
        match=re.search(r'_fault(\d+)ms_(sync|async)_(.+)_r(\d+)$',name)
        fault_ms=int(match[1]);mode=match[2];policy=match[3];repeat=int(match[4])
        rows,ids,times,poses,map_ids,epochs,summary,operation=audit_run(out/name,record,manifest,protocol)
        gt_time,gt=read_pose(scene['evaluation_groundtruth'])
        quality=score_by_map(times,poses,map_ids,epochs,gt_time,gt)
        temporal=temporal_metrics(rows,capture_origin=summary['capture_origin'],clip_s=manifest['clip_s'],
            restored_s=None if not fault_ms else manifest['blackout_onset_s']+fault_ms/1000)
        result={'run':name,'scene':scene['id'],'fault_ms':fault_ms,'repeat':repeat,'decode_mode':mode,'queue_policy':policy,
            'online_quality_by_map':quality,'temporal':temporal,'operational':operation}
        results.append(result);groups.setdefault((scene['id'],fault_ms,repeat),[]).append(
            (result,ids,times,poses,map_ids,epochs,gt_time,gt))
    for group in groups.values():
        common=set(group[0][1])
        for _,ids,*_ in group[1:]:common.intersection_update(ids)
        for result,ids,times,poses,map_ids,epochs,gt_time,gt in group:
            keep=np.asarray([i in common for i in ids])
            result['shared_capture_count']=len(common)
            result['shared_capture_quality_by_map']=score_by_map(times[keep],poses[keep],map_ids[keep],epochs[keep],gt_time,gt)
    cells=[]
    for key in sorted({(r['scene'],r['fault_ms'],r['decode_mode'],r['queue_policy']) for r in results}):
        chosen=[r for r in results if (r['scene'],r['fault_ms'],r['decode_mode'],r['queue_policy'])==key]
        metrics={'fresh_valid_fraction':[r['temporal']['fresh_valid_fraction'] for r in chosen],
            'within_map_ate_rmse_m':[r['online_quality_by_map']['pooled_within_map']['ate_rmse_m'] for r in chosen],
            'within_map_rpe_1s_translation_rmse_m':[r['online_quality_by_map']['pooled_within_map']['rpe_1s_translation_rmse_m'] for r in chosen],
            'publication_age_p95_s':[r['operational']['publication_age_seconds']['p95'] for r in chosen],
            'retained_fraction':[r['operational']['retained_fraction'] for r in chosen]}
        cells.append({'scene':key[0],'fault_ms':key[1],'decode_mode':key[2],'queue_policy':key[3],
            'repeats':len(chosen),'metrics':{n:{'values':v,'mean':float(np.mean([x for x in v if x is not None])) if any(x is not None for x in v) else None}
            for n,v in metrics.items()}})
    report={'status':'NATIVE_TRACKING_METRICS_COMPLETE','native_run_count':len(results),'independent_scene_count':len(manifest['scenes']),
        'repeat_count':manifest['repeats'],'results':results,'cell_summary':cells,
        'scope':'Native RGB-D replay development evidence, repeated host timings; no real workcell/task-frame authorization.',
        'accuracy_scope':'Online poses scored after tracking; independent offline SE3 alignment per observed map segment, fixed unit scale. RPE never crosses map segments.',
        'independence_scope':'Only two independent scenes; sixty repeated policy/fault runs are not sixty independent environments.',
        'pairing_scope':'Policies share exact valid input-index intersection within scene, fault, and repeat; map segments remain separate.',
        'actual_ORB_atomic_qualification':False,'physical_task_ready_claim':False,
        'protocol_sha256':sha(out/'protocol.json'),'execution_sha256':sha(out/'execution.json'),
        'source_sha256':sha(__file__)}
    (out/'evaluation.json').write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    report=score(a.out);print(json.dumps({k:v for k,v in report.items() if k not in ('results','cell_summary')},indent=2))
