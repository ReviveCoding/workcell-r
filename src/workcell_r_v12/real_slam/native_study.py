"""Executable matched native study with preflight, no-fault controls and two scenes.

No run is reported complete unless the real binary finishes and its files exist.
Ground truth is reserved for post-run evaluation and never passed to tracking.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import hashlib
import json
import os
import shutil
import subprocess
import time

ROOT=Path(__file__).resolve().parent
WORKSPACE=ROOT.parents[1]


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def default_manifest():
    base=ROOT/'external'
    reference=WORKSPACE/'workcell_r_v09/real_slam/reference_data'
    return {'binary':str(ROOT/'native/build/wrapper/workcell_rgbd_replay_v11'),
        'vocabulary':str(base/'ORB_SLAM3/Vocabulary/ORBvoc.txt'),
        'patch':str(ROOT/'results/atomic_patch/atomic_publication.patch'),
        'clip_s':20.,'blackout_onset_s':10.,'blackout_durations_s':[0.,.5,2.],
        'repeats':2,'capacity':3,'per_run_timeout_s':180.,
        'queue_modes':[['fifo','sync'],['latest','sync'],['fifo','async'],['latest','async'],['fresh_gap','async']],
        'scenes':[{'id':scene,'dataset':str(base/'data'/folder),
            'associations':str(ROOT/'inputs/associations'/f'{scene}_associations.txt'),
            'association_mode':'build_from_actual_timestamps',
            'settings':str(ROOT/'inputs'/settings),
            'evaluation_groundtruth':str(reference/f'{scene}_groundtruth.txt')}
            for scene,folder,settings in [('fr1_xyz','rgbd_dataset_freiburg1_xyz','TUM1.yaml'),
                                        ('fr2_desk','rgbd_dataset_freiburg2_desk','TUM2.yaml')]],
        'atomic_qualification':None,'external_anchor_measurements':None,
        'scope':'native performance study; no physical authorization without independent producer and workcell evidence'}


def preflight(manifest):
    if len(manifest['scenes'])<2 or len({x['id'] for x in manifest['scenes']})<2:
        raise ValueError('At least two distinct scenes required')
    if 0. not in manifest['blackout_durations_s']:
        raise ValueError('Matched no-fault controls required')
    missing=[];present={};deferred=[]
    targets=[manifest['binary'],manifest['vocabulary'],manifest['patch'],*manifest.get('runtime_libraries_sha256',{})]
    for s in manifest['scenes']:
        targets.extend([s['settings'],s['evaluation_groundtruth']])
        if Path(s['associations']).is_file():
            targets.append(s['associations'])
            association_receipt=Path(s['associations']).with_suffix(Path(s['associations']).suffix+'.receipt.json')
            if association_receipt.is_file():targets.append(str(association_receipt))
        elif s.get('association_mode')=='build_from_actual_timestamps':
            deferred.append({'artifact':s['associations'],'generated_by':'workcell_r_v11.real_slam.associations.build_associations',
                'requires':[str(Path(s['dataset'])/'rgb.txt'),str(Path(s['dataset'])/'depth.txt'),'actual listed image files']})
            if Path(s['dataset']).is_dir():
                missing.extend(str(Path(s['dataset'])/name) for name in ('rgb.txt','depth.txt') if not (Path(s['dataset'])/name).is_file())
        else:missing.append(s['associations'])
        if not Path(s['dataset']).is_dir():missing.append(s['dataset'])
        elif Path(s['associations']).is_file():
            for fields in association_rows(s['associations'],manifest['clip_s']):
                for index in (1,3):
                    p=Path(s['dataset'])/fields[index]
                    if not p.is_file():missing.append(str(p))
    for value in targets:
        p=Path(value)
        if not p.is_file():missing.append(str(p))
        else:present[str(p)]=sha(p)
    for path,expected in manifest.get('runtime_libraries_sha256',{}).items():
        if path in present and present[path]!=expected:raise ValueError('Runtime dependency identity mismatch: '+path)
    return {'status':'BLOCKED_NATIVE_ASSETS' if missing else 'PREPARE_ASSOCIATIONS' if deferred else 'READY',
        'missing':sorted(set(missing)),'present_sha256':present,
        'deferred_generated_artifacts':deferred,
        'native_runs':0,'producer_qualified':bool(manifest.get('atomic_qualification')),
        'physical_anchors_available':bool(manifest.get('external_anchor_measurements'))}


def prepare_associations(manifest):
    from .associations import build_associations
    receipts=[]
    for scene in manifest['scenes']:
        if Path(scene['associations']).is_file() or scene.get('association_mode')!='build_from_actual_timestamps':continue
        dataset=Path(scene['dataset'])
        if not (dataset/'rgb.txt').is_file() or not (dataset/'depth.txt').is_file():
            receipts.append({'scene':scene['id'],'status':'DEFERRED_UNTIL_ACTUAL_TIMESTAMP_FILES_AVAILABLE'})
            continue
        receipt=build_associations(dataset,scene['associations'],clip_s=manifest['clip_s'])
        receipts.append({'scene':scene['id'],**{k:v for k,v in receipt.items() if k!='images'}})
    return receipts


def association_rows(path,clip_s):
    rows=[line.split() for line in Path(path).read_text().splitlines() if line.strip() and not line.startswith('#')]
    if not rows or any(len(r)!=4 for r in rows):raise ValueError('Invalid RGB-D associations')
    origin=float(rows[0][0]);rows=[r for r in rows if float(r[0])-origin<=clip_s]
    captures=[float(r[0]) for r in rows];releases=[max(float(r[0]),float(r[2])) for r in rows]
    if any(a>=b for a,b in zip(captures,captures[1:])) or any(a>b for a,b in zip(releases,releases[1:])):
        raise ValueError('Nonmonotone RGB-D association')
    return rows


def run(manifest,out,*,execute=False,checkpoint_root=None):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    if (out/'execution.json').exists():raise FileExistsError('Use a new study directory')
    preparations=prepare_associations(manifest)
    status=preflight(manifest)
    source_files=list(ROOT.glob('*.py'))+list((ROOT/'native').glob('*.cc'))+list((ROOT/'native').glob('*.hpp'))+list((ROOT/'native').glob('*.h'))
    source_files+=[ROOT/'native/CMakeLists.txt',ROOT/'inputs/TUM1.yaml',ROOT/'inputs/TUM2.yaml',ROOT/'inputs/official_config_provenance.json']
    source_hashes={str(p.relative_to(WORKSPACE)):sha(p) for p in sorted(source_files)}
    protocol={'manifest':manifest,'preflight':status,'source_sha256':source_hashes,'association_preparation':preparations,
        'no_fault_included':True,'gt_use':'only offline evaluator after all tracking runs',
        'order':'repeat zero forward, repeat one reverse; one native process at a time',
        'host_scope':'shared host; logged load does not establish equal-load conditions',
        'created_unix':time.time()}
    (out/'protocol.json').write_text(json.dumps(protocol,indent=2)+'\n')
    if status['status']!='READY' or not execute:
        if status['status']=='READY':status['status']='PREFLIGHT_ONLY'
        (out/'execution.json').write_text(json.dumps(status,indent=2)+'\n')
        return status
    durable=Path(checkpoint_root) if checkpoint_root else None
    if durable is not None:
        durable.mkdir(parents=True,exist_ok=True)
        if (durable/'execution.json').exists():raise FileExistsError('Use a new durable study directory')
        shutil.copy2(out/'protocol.json',durable/'protocol.json')
    def checkpoint(status,records,target=None):
        if target is not None:
            records[-1]['files_sha256']={p.name:sha(p) for p in sorted(target.iterdir()) if p.is_file() and p.name!='receipt.json'}
            (target/'receipt.json').write_text(json.dumps(records[-1],indent=2)+'\n')
            if durable is not None:shutil.copytree(target,durable/target.name)
        value={**status,'runs':records,'native_runs':sum(r['returncode']==0 for r in records)}
        for root in (out,durable):
            if root is not None:
                temporary=root/'execution.json.tmp';temporary.write_text(json.dumps(value,indent=2)+'\n')
                temporary.replace(root/'execution.json')
    status.update(status='NATIVE_RUNNING',planned_runs=len(manifest['scenes'])*len(manifest['blackout_durations_s'])*len(manifest['queue_modes'])*manifest['repeats'])
    checkpoint(status,[])
    import cv2
    import numpy as np
    order=[]
    for repeat in range(manifest['repeats']):
        items=[(s,fault,policy,mode) for s in manifest['scenes'] for fault in manifest['blackout_durations_s']
               for policy,mode in manifest['queue_modes']]
        if repeat%2:items.reverse()
        for scene,fault,policy,mode in items:order.append((repeat,scene,fault,policy,mode))
    records=[]
    for repeat,scene,fault,policy,mode in order:
        name=f'{scene["id"]}_fault{round(fault*1000)}ms_{mode}_{policy}_r{repeat}'
        target=out/name;target.mkdir()
        rows=association_rows(scene['associations'],manifest['clip_s']);origin=float(rows[0][0]);affected=0
        if fault>0:
            for channel,index in [('rgb',1),('depth',3)]:
                image=cv2.imread(str(Path(scene['dataset'])/rows[0][index]),cv2.IMREAD_UNCHANGED)
                if image is None:raise ValueError('Cannot load fault template')
                cv2.imwrite(str(target/f'zero_{channel}.png'),np.zeros_like(image))
            for row in rows:
                if manifest['blackout_onset_s']<=float(row[0])-origin<manifest['blackout_onset_s']+fault:
                    # Absolute image paths work in the wrapper via dataset/. Input
                    # association entries below use a relative path from dataset.
                    row[1]=os.path.relpath(target/'zero_rgb.png',scene['dataset'])
                    row[3]=os.path.relpath(target/'zero_depth.png',scene['dataset']);affected+=1
        association=target/'associations.txt';association.write_text('\n'.join(' '.join(r) for r in rows)+'\n')
        command=[manifest['binary'],manifest['vocabulary'],scene['settings'],scene['dataset'],str(association),
            str(target),policy,mode,str(manifest['capacity']),'0',sha(manifest['binary']),sha(manifest['patch'])]
        began=time.time();before=os.getloadavg()
        with (target/'stdout.log').open('w') as log:
            try:
                proc=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,timeout=manifest['per_run_timeout_s'],
                    env={**os.environ,'OMP_NUM_THREADS':'1','OPENBLAS_NUM_THREADS':'1','MKL_NUM_THREADS':'1'})
                returncode=proc.returncode;reason='completed' if returncode==0 else 'native_returncode'
            except subprocess.TimeoutExpired:returncode=None;reason='timeout'
        record={'name':name,'returncode':returncode,'reason':reason,'wall_seconds':time.time()-began,
            'load_before':before,'load_after':os.getloadavg(),'faulted_frames':affected,'command':command}
        records.append(record)
        checkpoint(status,records,target)
        print(json.dumps({'completed_runs':sum(r['returncode']==0 for r in records),'attempted_runs':len(records),'name':name,'returncode':returncode}),flush=True)
        if returncode!=0 or not all((target/x).is_file() for x in ('online.csv','producer_packets.jsonl','run.json')):
            status.update(status='NATIVE_RUN_FAILED',native_runs=sum(r['returncode']==0 for r in records),runs=records)
            checkpoint(status,records);return status
    status.update(status='NATIVE_RUNS_COMPLETE_AWAITING_EVALUATION',native_runs=len(records),runs=records)
    checkpoint(status,records);return status


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path);p.add_argument('--out',type=Path,required=True)
    p.add_argument('--execute',action='store_true');a=p.parse_args()
    manifest=json.loads(a.manifest.read_text()) if a.manifest else default_manifest()
    print(json.dumps(run(manifest,a.out,execute=a.execute),indent=2))
