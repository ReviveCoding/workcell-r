"""Save the native source, binaries and resolved non-system runtime dependencies on E."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess
REPO=Path(__file__).resolve().parents[1]
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()
def main():
    out=REPO/'experiment_runs/native-build-20261130';work=Path('/home/bjw-0/workcell-native-continuation-20261130')
    old=Path('/home/bjw-0/workcell-priority-native');receipt=json.loads((out/'build_receipt.json').read_text())
    if receipt['status']!='NATIVE_BINARY_BUILT_UNQUALIFIED':raise RuntimeError('Build incomplete')
    bundle=out/'orb_upstream.bundle'
    subprocess.run(['/usr/bin/git','-C',str(work/'orb'),'bundle','create',str(bundle),'--all'],check=True)
    checked=subprocess.run(['/usr/bin/git','-C',str(work/'orb'),'bundle','verify',str(bundle)],capture_output=True,text=True,check=True)
    (out/'orb_bundle_verify.txt').write_text(checked.stdout+checked.stderr)
    for source,name in [(work/'WorkcellStandard.cmake','WorkcellStandard.cmake'),
        (Path(__file__).parent/'native_continuation_build.py','build_recipe.py'),
        (work/'build/orb/CMakeFiles/ORB_SLAM3.dir/flags.make','orb_flags.make'),
        (work/'build/orb/CMakeFiles/ORB_SLAM3.dir/link.txt','orb_link.txt'),
        (work/'build/wrapper/CMakeFiles/workcell_rgbd_replay_v11.dir/flags.make','wrapper_flags.make'),
        (work/'build/wrapper/CMakeFiles/workcell_rgbd_replay_v11.dir/link.txt','wrapper_link.txt')]:
        shutil.copy2(source,out/name)
    env={**os.environ,'LD_LIBRARY_PATH':receipt['env_library_paths']}
    dependencies=subprocess.run(['ldd',receipt['binary']],env=env,capture_output=True,text=True,check=True).stdout
    (out/'runtime_ldd.txt').write_text(dependencies)
    if 'not found' in dependencies:raise RuntimeError('Unresolved runtime dependency')
    runtime=out/'runtime-libs';runtime.mkdir()
    copied={}
    for line in dependencies.splitlines():
        items=line.split()
        paths=[Path(x) for x in items if x.startswith('/home/')]
        for source in paths:
            if not source.is_file():raise FileNotFoundError(source)
            target=runtime/source.name;digest=sha(source)
            if target.exists() and sha(target)!=digest:raise RuntimeError('Conflicting runtime basename')
            if not target.exists():shutil.copy2(source,target)
            copied[str(source)]={'file':str(target.relative_to(out)),'bytes':target.stat().st_size,'sha256':digest}
    packages=[]
    for path in sorted((old/'deps/conda-meta').glob('*.json')):
        item=json.loads(path.read_text())
        packages.append({key:item.get(key) for key in ('name','version','build','channel','url','sha256','md5')})
    (out/'environment_packages.json').write_text(json.dumps(packages,indent=2)+'\n')
    vocabulary=old/'orb/Vocabulary/ORBvoc.txt'
    shutil.copy2(vocabulary,out/'ORBvoc.txt')
    result={'status':'NATIVE_BUILD_AND_SOURCE_PRESERVED_ON_E','upstream_bundle_sha256':sha(bundle),
        'bundle_full_history_verified':True,'runtime_dependencies':copied,
        'vocabulary_sha256':sha(out/'ORBvoc.txt'),'producer_library_sha256':receipt['library_sha256'],
        'binary_sha256':sha(out/'workcell_rgbd_replay_v11'),'environment_package_count':len(packages),
        'scope':'Source bundle plus exact patch and build recipe; copied resolved non-system runtime libraries. Requires compatible Linux system libraries; no claim of a full OS image.'}
    (out/'preservation_receipt.json').write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'status':result['status'],'runtime_library_count':len(copied),'runtime_bytes':sum(v['bytes'] for v in copied.values())}))
if __name__=='__main__':main()
