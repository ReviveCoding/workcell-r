"""Register and execute a corrected regression or the complete native matrix.

Prior native runs are preserved. Each completed matrix run is copied to E before
the next run starts. The regression is separate from the sixty comparison runs.
"""
from pathlib import Path
import argparse, json, os, shutil, subprocess, sys, time
REPO=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(REPO/'src'))
from workcell_r_v12.real_slam.native_study import run,preflight,sha
from workcell_r_v12.real_slam.native_audit import audit_run,score
def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['regression','matrix','score'])
    p.add_argument('--old-root',type=Path,default=Path('/home/bjw-0/workcell-priority-native'))
    p.add_argument('--workspace',type=Path,default=Path('/home/bjw-0/workcell-native-continuation-20261130'))
    p.add_argument('--build-receipt',type=Path,default=REPO/'experiment_runs/native-build-20261130/build_receipt.json')
    p.add_argument('--previous-protocol',type=Path,default=REPO.parent/'priority-g2/experiment_runs/priority-native/protocol.json')
    a=p.parse_args();build=json.loads(a.build_receipt.read_text())
    if build['status']!='NATIVE_BINARY_BUILT_UNQUALIFIED':raise RuntimeError('Native build incomplete')
    manifest=json.loads(a.previous_protocol.read_text())['manifest']
    manifest.update(binary=build['binary'],patch=str(a.build_receipt.parent/'producer_patch/atomic_publication.patch'),
        build_receipt_sha256=sha(a.build_receipt),binary_sha256=build['binary_sha256'],
        producer_library_sha256=build['library_sha256'],continuation_runner_sha256=sha(__file__),
        original_protocol_sha256=sha(a.previous_protocol),
        atomic_qualification=None,external_anchor_measurements=None,
        evidence_class='development native replay; original binary results are not pooled')
    for s in manifest['scenes']:
        s['settings']=str(REPO/'src/workcell_r_v12/real_slam/inputs'/Path(s['settings']).name)
        s['evaluation_groundtruth']=str(REPO/'src/workcell_r_v09/real_slam/reference_data'/Path(s['evaluation_groundtruth']).name)
    preserved=a.build_receipt.parent/'preservation_receipt.json'
    preservation=json.loads(preserved.read_text())
    manifest['runtime_preservation_receipt_sha256']=sha(preserved)
    manifest['runtime_libraries_sha256']={path:value['sha256'] for path,value in preservation['runtime_dependencies'].items()}
    for path,expected in manifest['runtime_libraries_sha256'].items():
        if sha(path)!=expected:raise ValueError('Changed native runtime dependency: '+path)
    if sha(manifest['binary'])!=build['binary_sha256']:raise ValueError('Changed native binary')
    if sha(a.workspace/'orb/lib/libORB_SLAM3.so')!=build['library_sha256']:raise ValueError('Changed native producer library')
    os.environ.update(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',
        LD_LIBRARY_PATH=build['env_library_paths'])
    if a.stage=='regression':
        out=a.workspace/'regression';durable=REPO/'experiment_runs/native-regression-20261130'
        out.mkdir();durable.mkdir(parents=True)
        previous=a.old_root/'native-runs/fr2_desk_fault2000ms_sync_fifo_r0'
        for name in ['associations.txt','zero_rgb.png','zero_depth.png']:shutil.copy2(previous/name,out/name)
        protocol={'manifest':manifest,'preflight':preflight(manifest),'stage':'separate crash regression','registered_unix':time.time()}
        (out/'protocol.json').write_text(json.dumps(protocol,indent=2)+'\n')
        shutil.copy2(out/'protocol.json',durable/'protocol.json')
        scene=next(s for s in manifest['scenes'] if s['id']=='fr2_desk')
        command=[manifest['binary'],manifest['vocabulary'],scene['settings'],scene['dataset'],str(out/'associations.txt'),
            str(out),'fifo','sync','3','0',sha(manifest['binary']),sha(manifest['patch'])]
        start=time.monotonic()
        with (out/'stdout.log').open('w') as log:process=subprocess.run(command,stdout=log,stderr=subprocess.STDOUT,timeout=180)
        record={'name':'fr2_desk_fault2000ms_sync_fifo_regression','returncode':process.returncode,'command':command,
            'wall_seconds':time.monotonic()-start,'files_sha256':{f.name:sha(f) for f in out.iterdir() if f.is_file()}}
        if process.returncode==0:
            *_,operational=audit_run(out,record,manifest,protocol)
            record['audit']=operational
            if operational['frame_replacement_publications']<1:raise RuntimeError('No reset exercised; regression is not decisive')
            record['status']='CRASH_CASE_COMPLETED_WITH_RESET_INVALIDATION'
        else:record['status']='REGRESSION_FAILED'
        (out/'regression_receipt.json').write_text(json.dumps(record,indent=2)+'\n')
        for f in out.iterdir():
            if f.is_file():shutil.copy2(f,durable/f.name)
        print(json.dumps(record,indent=2))
        if process.returncode:raise RuntimeError('Native regression failed')
    elif a.stage=='matrix':
        regression=json.loads((REPO/'experiment_runs/native-regression-20261130/regression_receipt.json').read_text())
        if regression['status']!='CRASH_CASE_COMPLETED_WITH_RESET_INVALIDATION':raise ValueError('Crash regression did not pass')
        manifest['regression_receipt_sha256']=sha(REPO/'experiment_runs/native-regression-20261130/regression_receipt.json')
        durable=REPO/'experiment_runs/native-matrix-20261130'
        execution=run(manifest,a.workspace/'native-runs',execute=True,checkpoint_root=durable)
        print(json.dumps({k:v for k,v in execution.items() if k!='runs'},indent=2))
        if execution['status']!='NATIVE_RUNS_COMPLETE_AWAITING_EVALUATION':raise RuntimeError('Native matrix incomplete')
        result=score(durable)
        print(json.dumps({k:v for k,v in result.items() if k not in ('results','cell_summary')},indent=2))
    else:
        result=score(REPO/'experiment_runs/native-matrix-20261130')
        print(json.dumps({k:v for k,v in result.items() if k not in ('results','cell_summary')},indent=2))
if __name__=='__main__':main()
