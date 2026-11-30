"""Preserve the previous native tree and build the corrected pinned producer."""
from pathlib import Path
import argparse, hashlib, json, os, shutil, subprocess, sys, time
REPO=Path(__file__).resolve().parents[1]
REAL=REPO/'src/workcell_r_v12/real_slam'
sys.path.insert(0,str(REPO/'src'))
from workcell_r_v12.real_slam.patch_atomic_publication import generate, COMMIT
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def main():
    p=argparse.ArgumentParser();p.add_argument('--old-root',type=Path,required=True)
    p.add_argument('--workspace',type=Path,required=True);p.add_argument('--receipt-root',type=Path,required=True);p.add_argument('--resume-link',action='store_true')
    args=p.parse_args();old=args.old_root.resolve();work=args.workspace.resolve();receipts=args.receipt_root.resolve()
    if work.exists() and not args.resume_link:raise FileExistsError('Use a new native build workspace')
    work.mkdir(parents=True,exist_ok=args.resume_link);receipts.mkdir(parents=True,exist_ok=True)
    env=os.environ.copy();deps=old/'deps'
    env['PATH']=str(deps/'bin')+os.pathsep+env['PATH']
    env['LIBRARY_PATH']=str(deps/'lib')
    env['LD_LIBRARY_PATH']=':'.join(map(str,[deps/'lib',work/'orb/lib',work/'orb/Thirdparty/DBoW2/lib',work/'orb/Thirdparty/g2o/lib']))
    receipt={'status':'BUILDING','upstream_commit':COMMIT,'old_root':str(old),'workspace':str(work),
        'jobs':2,'steps':[],'actual_ORB_atomic_qualification':False,'started_unix':time.time()}
    if args.resume_link:
        prior=receipts/'build_receipt.json'
        receipt=json.loads(prior.read_text());receipt['resumed_from_sha256']=sha(prior)
        shutil.copy2(prior,receipts/'build_receipt_attempt1.json')
        receipt['status']='RESUMED_LINKING'
        receipt['link_library_path']=env['LIBRARY_PATH']
    receipt['build_recipe_sha256']=sha(__file__)
    def save():
        (receipts/'build_receipt.json').write_text(json.dumps(receipt,indent=2)+'\n')
    def run(cmd,label,timeout=1800):
        if args.resume_link:label+='_resume1'
        print(json.dumps({'stage':label,'command':list(map(str,cmd))}),flush=True)
        begin=time.monotonic();log=receipts/(label+'.log')
        with log.open('w') as f:
            result=subprocess.run(list(map(str,cmd)),stdout=f,stderr=subprocess.STDOUT,env=env,timeout=timeout)
        receipt['steps'].append({'stage':label,'returncode':result.returncode,'seconds':time.monotonic()-begin,'log':str(log),'command':list(map(str,cmd))});save()
        if result.returncode:
            receipt['status']='BUILD_STEP_FAILED';save()
            raise RuntimeError(label+' failed; see '+str(log))
    if not args.resume_link:
        run(['/usr/bin/git','clone','--no-hardlinks',old/'orb',work/'orb'],'clone')
        observed=subprocess.check_output(['/usr/bin/git','-C',str(work/'orb'),'rev-parse','HEAD'],text=True).strip()
        if observed!=COMMIT:raise RuntimeError('Unpinned source')
        receipt['dependencies']={}
        for rel in ['Thirdparty/DBoW2/lib/libDBoW2.so','Thirdparty/g2o/lib/libg2o.so']:
            dest=work/'orb'/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(old/'orb'/rel,dest)
            receipt['dependencies'][rel]=sha(dest)
        patch=generate(REAL/'upstream_reference',receipts/'producer_patch')
        receipt['patch_sha256']=patch['patch_sha256']
        run(['/usr/bin/git','-C',work/'orb','apply','--check',receipts/'producer_patch/atomic_publication.patch'],'patch_check')
        run(['/usr/bin/git','-C',work/'orb','apply',receipts/'producer_patch/atomic_publication.patch'],'patch_apply')
        compatibility=work/'WorkcellStandard.cmake'
        shutil.copy2(old/'build4/WorkcellStandard.cmake',compatibility)
        receipt['cmake_compatibility_sha256']=sha(compatibility)
        common=['-DCMAKE_BUILD_TYPE=Release','-DCMAKE_CXX_STANDARD=17','-DCMAKE_CXX_EXTENSIONS=OFF',
            '-DCMAKE_POLICY_VERSION_MINIMUM=3.5','-DCMAKE_PREFIX_PATH='+str(deps),
            '-DOPENGL_opengl_LIBRARY='+str(deps/'lib/libOpenGL.so.0'),'-DOpenGL_GL_PREFERENCE=GLVND',
            '-DCMAKE_POLICY_DEFAULT_CMP0072=NEW']
        run(['cmake','-S',work/'orb','-B',work/'build/orb',*common,
            '-DCMAKE_PROJECT_ORB_SLAM3_INCLUDE='+str(compatibility)],'orb_config')
    else:
        for f in (receipts/'producer_patch/patched').rglob('*'):
            if f.is_file() and sha(f)!=sha(work/'orb'/f.relative_to(receipts/'producer_patch/patched')):raise ValueError('Changed producer source')
        common=['-DCMAKE_BUILD_TYPE=Release','-DCMAKE_CXX_STANDARD=17','-DCMAKE_CXX_EXTENSIONS=OFF','-DCMAKE_POLICY_VERSION_MINIMUM=3.5','-DCMAKE_PREFIX_PATH='+str(deps),'-DOPENGL_opengl_LIBRARY='+str(deps/'lib/libOpenGL.so.0'),'-DOpenGL_GL_PREFERENCE=GLVND','-DCMAKE_POLICY_DEFAULT_CMP0072=NEW']
    run(['cmake','--build',work/'build/orb','--parallel','2','--target','ORB_SLAM3'],'orb_compile')
    run(['cmake','-S',REAL/'native','-B',work/'build/wrapper',*common,
        '-DWORKCELL_BUILD_ORB_REPLAY=ON','-DORB_SLAM3_ROOT='+str(work/'orb')],'wrapper_config')
    run(['cmake','--build',work/'build/wrapper','--parallel','2','--target',
        'workcell_rgbd_replay_v11','workcell_publication_selftest','workcell_queue_selftest'],'wrapper_compile')
    run([work/'build/wrapper/workcell_publication_selftest'],'publication_selftest',30)
    run([work/'build/wrapper/workcell_queue_selftest'],'queue_selftest',30)
    binary=work/'build/wrapper/workcell_rgbd_replay_v11'
    receipt.update(status='NATIVE_BINARY_BUILT_UNQUALIFIED',binary=str(binary),binary_sha256=sha(binary),
        library_sha256=sha(work/'orb/lib/libORB_SLAM3.so'),finished_unix=time.time(),
        env_library_paths=env['LD_LIBRARY_PATH'])
    receipt['producer_sources']={str(f.relative_to(receipts/'producer_patch/patched')):sha(work/'orb'/f.relative_to(receipts/'producer_patch/patched'))
        for f in (receipts/'producer_patch/patched').rglob('*') if f.is_file()}
    receipt['wrapper_sources']={f.name:sha(f) for f in (REAL/'native').iterdir() if f.is_file()}
    for name,source in [('workcell_rgbd_replay_v11',binary),('libORB_SLAM3.so',work/'orb/lib/libORB_SLAM3.so')]:
        shutil.copy2(source,receipts/name)
    save();print(json.dumps({'status':receipt['status'],'binary_sha256':receipt['binary_sha256']}),flush=True)
if __name__=='__main__':main()
