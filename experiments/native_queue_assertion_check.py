"""Rerun the existing queue self-test with assertions explicitly enabled."""
from pathlib import Path
import hashlib,json,subprocess,time
REPO=Path(__file__).resolve().parents[1]
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
    matrix=REPO/'experiment_runs/native-matrix-20261130'
    assert json.loads((matrix/'evaluation.json').read_text())['native_run_count']==60
    assert json.loads((matrix/'frozen_source_verification.json').read_text())['status']=='PASS'
    out=REPO/'experiment_runs/native-postmatrix-validation-20261130';out.mkdir()
    native=REPO/'src/workcell_r_v12/real_slam/native'
    executable=Path('/home/bjw-0/workcell-native-continuation-20261130/queue_assertions_enabled')
    wrapper=Path('/home/bjw-0/workcell-native-continuation-20261130/build/wrapper/workcell_rgbd_replay_v11')
    prior=sha(wrapper);steps=[]
    commands=[['/usr/bin/g++','-std=c++17','-O2','-UNDEBUG','-pthread',str(native/'queue_selftest.cc'),'-o',str(executable)],[str(executable)]]
    for index,command in enumerate(commands):
        start=time.monotonic()
        with (out/f'step_{index}.log').open('w') as stream:
            result=subprocess.run(command,stdout=stream,stderr=subprocess.STDOUT,timeout=90)
        steps.append({'command':command,'returncode':result.returncode,'seconds':time.monotonic()-start,'log':f'step_{index}.log'})
        if result.returncode:break
    receipt={'status':'ASSERTION_ENABLED_QUEUE_TEST_PASS' if len(steps)==2 and all(s['returncode']==0 for s in steps) else 'FAIL',
        'assertions':'Explicit -UNDEBUG, no -DNDEBUG in command; ordinary assert expressions enabled.',
        'steps':steps,'source_sha256':sha(native/'queue_selftest.cc'),'queue_header_sha256':sha(native/'bounded_decode_queue.hpp'),
        'test_binary_sha256':sha(executable) if executable.exists() else None,
        'compiler_version':subprocess.check_output(['/usr/bin/g++','--version'],text=True).splitlines()[0],
        'registered_wrapper_sha256_before':prior,'registered_wrapper_sha256_after':sha(wrapper),
        'earlier_release_queue_receipt':'execution-only: Release -DNDEBUG disabled its assert expressions',
        'scope':'Queue fixture assertions only; not ORB producer or physical task qualification.'}
    (out/'queue_assertions_receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt,indent=2))
    if receipt['status']=='FAIL' or prior!=sha(wrapper):raise RuntimeError('Queue validation failed or native wrapper changed')
if __name__=='__main__':main()
