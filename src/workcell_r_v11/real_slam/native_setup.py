"""Concrete native setup, bounded dependency probe and opt-in local build.

No package installation or network download is performed. Baseline v09/v10
trees cannot be patched. Full native success is recorded only after building.
"""
from __future__ import annotations
import argparse
from pathlib import Path
import hashlib
import json
import os
import shutil
import signal
import subprocess
import tarfile
import time
from .associations import build_associations
from .patch_atomic_publication import COMMIT,BLOBS,generate,patched_sources

ROOT=Path(__file__).resolve().parent


def sha(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def write_json(path,value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,indent=2)+'\n')


def _popen_process_group(command,**kwargs):
    if os.name=='nt':
        kwargs['creationflags']=subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs['start_new_session']=True
    return subprocess.Popen(command,**kwargs)


def _terminate_process_group(child,*,force=False):
    if child.poll() is not None:return
    if os.name=='nt':
        taskkill=shutil.which('taskkill')
        if taskkill:
            subprocess.run([taskkill,'/PID',str(child.pid),'/T','/F'],
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=False)
        if child.poll() is None:child.kill()
        return
    os.killpg(child.pid,signal.SIGKILL if force else signal.SIGTERM)


def bounded_command(command,log_path,timeout_s,*,cwd=None):
    started=time.monotonic();log_path=Path(log_path);log_path.parent.mkdir(parents=True,exist_ok=True)
    with log_path.open('w') as log:
        child=_popen_process_group(command,cwd=cwd,stdout=log,stderr=subprocess.STDOUT)
        timed_out=False
        try:returncode=child.wait(timeout=timeout_s)
        except subprocess.TimeoutExpired:
            timed_out=True;_terminate_process_group(child)
            try:returncode=child.wait(timeout=5.)
            except subprocess.TimeoutExpired:
                _terminate_process_group(child,force=True);returncode=child.wait()
    return {'command':list(map(str,command)),'returncode':returncode,'timed_out':timed_out,
            'wall_seconds':time.monotonic()-started,'log':str(log_path.resolve())}


def check_owned_source_path(orb_root):
    root=Path(orb_root).resolve()
    if any(part in ('workcell_r_v08','workcell_r_v09','workcell_r_v10') for part in root.parts):
        raise ValueError('Frozen baseline source trees cannot be patched; use a separate v11 clone/copy')
    return root


def dependency_probe(out,*,prefix_paths=()):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    tools={name:shutil.which(name) for name in ('cmake','g++','git')}
    if not all(tools.values()):return {'status':'BLOCKED_BUILD_TOOLS','tools':tools,'native_build_performed':False}
    source=out/'dependency_source';source.mkdir(exist_ok=True)
    (source/'CMakeLists.txt').write_text('''cmake_minimum_required(VERSION 3.18)
project(workcell_native_dependencies LANGUAGES CXX)
find_package(OpenCV 4.4 REQUIRED)
find_package(Eigen3 3.1 REQUIRED)
find_package(Pangolin REQUIRED)
find_package(OpenSSL REQUIRED)
find_package(Boost REQUIRED COMPONENTS serialization)
message(STATUS "Workcell native dependency probe passed")
''')
    command=[tools['cmake'],'-S',str(source),'-B',str(out/'dependency_build'),'-DCMAKE_POLICY_VERSION_MINIMUM=3.5']
    if prefix_paths:command.append('-DCMAKE_PREFIX_PATH='+';'.join(map(str,prefix_paths)))
    result=bounded_command(command,out/'dependency_probe.log',30.)
    return {'status':'DEPENDENCIES_AVAILABLE' if result['returncode']==0 else 'BLOCKED_NATIVE_DEPENDENCIES',
        'tools':tools,'probe':result,'native_build_performed':False,
        'requirements':['OpenCV>=4.4','Eigen3>=3.1','Pangolin','OpenSSL','Boost serialization']}


def source_preflight(orb_root):
    root=check_owned_source_path(orb_root)
    missing=[str(root/p) for p in ('CMakeLists.txt','Thirdparty/DBoW2/CMakeLists.txt',
        'Thirdparty/g2o/CMakeLists.txt','Thirdparty/Sophus/CMakeLists.txt',*BLOBS) if not (root/p).is_file()]
    if missing:return {'status':'BLOCKED_ORB_SOURCE','missing':missing,'required_commit':COMMIT}
    git=shutil.which('git')
    if git is None:return {'status':'BLOCKED_BUILD_TOOLS','missing':['git']}
    result=subprocess.run([git,'-C',str(root),'rev-parse','HEAD'],capture_output=True,text=True,timeout=5.)
    if result.returncode or result.stdout.strip()!=COMMIT:
        return {'status':'BLOCKED_SOURCE_IDENTITY','required_commit':COMMIT,'observed_commit':result.stdout.strip()}
    expected_original,expected_patched=patched_sources(ROOT/'upstream_reference')
    observed={name:(root/name).read_text() for name in BLOBS}
    state=('original' if all(observed[n]==expected_original[n] for n in BLOBS)
           else 'patched' if all(observed[n]==expected_patched[n] for n in BLOBS) else 'unknown_changes')
    if state=='unknown_changes':return {'status':'BLOCKED_SOURCE_CHANGES','required_commit':COMMIT}
    changed=subprocess.run([git,'-C',str(root),'diff','--name-only'],capture_output=True,text=True,timeout=5.)
    if changed.returncode:raise RuntimeError('Cannot inspect source changes')
    unexpected=set(changed.stdout.splitlines())-set(BLOBS)
    if unexpected:return {'status':'BLOCKED_UNEXPECTED_SOURCE_CHANGES','paths':sorted(unexpected)}
    if state=='patched':
        header=root/'include/WorkcellPublication.h'
        if not header.is_file() or header.read_bytes()!=(ROOT/'native/WorkcellPublication.h').read_bytes():
            return {'status':'BLOCKED_PATCH_HEADER_MISMATCH'}
    return {'status':'PINNED_SOURCE_AVAILABLE','commit':COMMIT,'source_state':state,
            'source_sha256':{n:sha(root/n) for n in BLOBS}}


def build_native(orb_root,build_root,*,execute=False,jobs=1,stage_timeout_s=600.,total_timeout_s=2400.,prefix_paths=()):
    root=check_owned_source_path(orb_root);out=Path(build_root).resolve()
    if jobs<1 or jobs>4 or stage_timeout_s<=0 or total_timeout_s<=0:
        raise ValueError('Build jobs must be1..4 and timeouts must be positive')
    out.mkdir(parents=True,exist_ok=True)
    if (out/'build_receipt.json').exists():raise FileExistsError('Preserve prior build receipt; choose a new build root')
    deps=dependency_probe(out,prefix_paths=prefix_paths);source=source_preflight(root)
    receipt={'status':'PREFLIGHT_ONLY','dependencies':deps,'source':source,'jobs':jobs,
        'stage_timeout_s':stage_timeout_s,'total_timeout_s':total_timeout_s,'native_build_performed':False,
        'actual_ORB_atomic_qualification':False,'steps':[]}
    if deps['status']!='DEPENDENCIES_AVAILABLE' or source['status']!='PINNED_SOURCE_AVAILABLE':
        receipt['status']='BLOCKED_NATIVE_BUILD_PREREQUISITES';write_json(out/'build_receipt.json',receipt);return receipt
    if not execute:write_json(out/'build_receipt.json',receipt);return receipt
    generated=generate(ROOT/'upstream_reference',out/'producer_patch')
    patch=out/'producer_patch/atomic_publication.patch'
    if source['source_state']=='original':
        checked=bounded_command(['git','-C',str(root),'apply','--check',str(patch)],out/'patch_check.log',15.)
        receipt['steps'].append(checked)
        if checked['returncode']!=0:
            receipt['status']='PATCH_CHECK_FAILED';write_json(out/'build_receipt.json',receipt);return receipt
        applied=bounded_command(['git','-C',str(root),'apply',str(patch)],out/'patch_apply.log',15.)
        receipt['steps'].append(applied)
        if applied['returncode']!=0:
            receipt['status']='PATCH_APPLY_FAILED';write_json(out/'build_receipt.json',receipt);return receipt
    receipt['patch_sha256']=generated['patch_sha256'];began=time.monotonic()
    common=['-DCMAKE_BUILD_TYPE=Release','-DCMAKE_CXX_STANDARD=17','-DCMAKE_POLICY_VERSION_MINIMUM=3.5']
    if prefix_paths:common+=['-DCMAKE_PREFIX_PATH='+';'.join(map(str,prefix_paths))]
    components=[('dbow2',root/'Thirdparty/DBoW2',None),('g2o',root/'Thirdparty/g2o',None),
                ('sophus',root/'Thirdparty/Sophus',None),('orb',root,'ORB_SLAM3'),('wrapper',ROOT/'native','workcell_rgbd_replay_v11')]
    for name,src,target in components:
        commands=[['cmake','-S',str(src),'-B',str(out/name),*common],
                  ['cmake','--build',str(out/name),'--parallel',str(jobs)]]
        if name=='wrapper':commands[0]+=['-DWORKCELL_BUILD_ORB_REPLAY=ON','-DORB_SLAM3_ROOT='+str(root)]
        if target:commands[1]+=['--target',target]
        for step,command in enumerate(commands):
            remaining=total_timeout_s-(time.monotonic()-began)
            if remaining<=0:
                receipt['status']='BUILD_TOTAL_TIMEOUT';write_json(out/'build_receipt.json',receipt);return receipt
            result=bounded_command(command,out/f'{name}_{step}.log',min(stage_timeout_s,remaining))
            receipt['steps'].append(result);receipt['native_build_performed']=True
            if result['returncode']!=0:
                receipt['status']='BUILD_STEP_FAILED';write_json(out/'build_receipt.json',receipt);return receipt
    binary=out/'wrapper/workcell_rgbd_replay_v11'
    receipt.update(status='NATIVE_BINARY_BUILT_UNQUALIFIED',binary=str(binary),binary_sha256=sha(binary),
                   qualification_scope='successful compilation does not establish runtime map-writer atomicity or task readiness')
    write_json(out/'build_receipt.json',receipt);return receipt


def prepare_manifest(data_root,orb_root,out,*,binary=None,vocabulary=None):
    from .native_study import default_manifest,preflight,prepare_associations
    out=Path(out).resolve();out.mkdir(parents=True,exist_ok=True)
    if (out/'manifest.json').exists():raise FileExistsError('Choose a new preparation directory')
    manifest=default_manifest();data_root=Path(data_root).resolve();orb_root=Path(orb_root).resolve()
    manifest['vocabulary']=str(Path(vocabulary).resolve() if vocabulary else orb_root/'Vocabulary/ORBvoc.txt')
    manifest['binary']=str(Path(binary).resolve() if binary else ROOT/'native/build/wrapper/workcell_rgbd_replay_v11')
    for scene in manifest['scenes']:
        folder='rgbd_dataset_freiburg1_xyz' if scene['id']=='fr1_xyz' else 'rgbd_dataset_freiburg2_desk'
        scene['dataset']=str(data_root/folder);scene['associations']=str(out/(scene['id']+'_associations.txt'))
        scene['association_mode']='build_from_actual_timestamps'
    vocabulary_path=Path(manifest['vocabulary']);vocabulary_receipt={'status':'EXTERNAL_VOCABULARY_MISSING'}
    if vocabulary_path.is_file():
        vocabulary_receipt={'status':'VOCABULARY_FILE_PRESENT','sha256':sha(vocabulary_path)}
    elif vocabulary is None and (orb_root/'Vocabulary/ORBvoc.txt.tar.gz').is_file():
        check_owned_source_path(orb_root)
        archive=orb_root/'Vocabulary/ORBvoc.txt.tar.gz'
        with tarfile.open(archive,'r:gz') as tar:
            member=tar.getmember('ORBvoc.txt')
            if not member.isfile() or not 0<member.size<=512*1024*1024:
                raise ValueError('Unexpected vocabulary archive member')
            temporary=vocabulary_path.with_suffix('.txt.preparing')
            with tar.extractfile(member) as src,temporary.open('wb') as dst:shutil.copyfileobj(src,dst)
            if temporary.stat().st_size!=member.size:raise ValueError('Incomplete vocabulary extraction')
            temporary.replace(vocabulary_path)
        vocabulary_receipt={'status':'VOCABULARY_EXTRACTED_FROM_SUPPLIED_ARCHIVE','archive_sha256':sha(archive),
                            'sha256':sha(vocabulary_path),'bytes':vocabulary_path.stat().st_size}
    generated=prepare_associations(manifest);status=preflight(manifest)
    write_json(out/'manifest.json',manifest)
    receipt={'status':status['status'],'manifest':str(out/'manifest.json'),'association_preparation':generated,
             'vocabulary_preparation':vocabulary_receipt,
             'preflight':status,'setup_scope':'verified bundled configs and actual timestamp-derived associations; no downloads'}
    write_json(out/'prepare_receipt.json',receipt);return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='operation',required=True)
    b=sub.add_parser('build');b.add_argument('--orb-root',type=Path,required=True);b.add_argument('--build-root',type=Path,required=True)
    b.add_argument('--execute',action='store_true');b.add_argument('--jobs',type=int,default=1)
    b.add_argument('--stage-timeout',type=float,default=600.);b.add_argument('--total-timeout',type=float,default=2400.)
    b.add_argument('--prefix-path',type=Path,action='append',default=[])
    s=sub.add_parser('prepare');s.add_argument('--data-root',type=Path,required=True);s.add_argument('--orb-root',type=Path,required=True)
    s.add_argument('--out',type=Path,required=True);s.add_argument('--binary',type=Path);s.add_argument('--vocabulary',type=Path)
    a=p.parse_args()
    if a.operation=='build':result=build_native(a.orb_root,a.build_root,execute=a.execute,jobs=a.jobs,
        stage_timeout_s=a.stage_timeout,total_timeout_s=a.total_timeout,prefix_paths=a.prefix_path)
    else:result=prepare_manifest(a.data_root,a.orb_root,a.out,binary=a.binary,vocabulary=a.vocabulary)
    print(json.dumps(result,indent=2))
