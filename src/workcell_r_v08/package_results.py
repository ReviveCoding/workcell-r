#!/usr/bin/env python3
"""Package verified files; no preview or external publication."""
from pathlib import Path
import hashlib
import json
import zipfile

ROOT=Path(__file__).resolve().parent
WORKSPACE=ROOT.parent

def main():
    verification=json.loads((ROOT/'results/locked_v08/verification.json').read_text())
    # The verifier uses an explicit success field. Fail closed on unknown schema.
    ok=verification.get('passed') is True or verification.get('status') in ('PASS','passed','pass')
    if not ok or verification.get('complete') is not True:
        raise RuntimeError('A successful complete verification is required before packaging.')
    old=json.loads((WORKSPACE/'workcell_r_v07/MANIFEST.json').read_text())
    paths={WORKSPACE/row['path'] for row in old['files']}
    paths.add(WORKSPACE/'workcell_r_v07/MANIFEST.json')
    for p in ROOT.rglob('*'):
        if not p.is_file() or p.name=='MANIFEST.json':continue
        relative=p.relative_to(ROOT)
        if any(part.startswith('.') or part=='__pycache__' for part in relative.parts):continue
        if 'results' in relative.parts and any(part.startswith('development_') for part in relative.parts):continue
        if p.suffix in ('.pyc','.zip'):continue
        paths.add(p)
    rows=[]
    for p in sorted(paths):
        b=p.read_bytes()
        rows.append({'path':str(p.relative_to(WORKSPACE)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()})
    manifest={'version':'0.8.0-delivery','files':rows,
              'excluded':['this manifest','development smoke outputs','bytecode','transfer helpers'],
              'baseline_source_archive_sha256':'66c4e2760f5bce08b9176421eb14fde876dc9077ad0322dd44c39fbb38c8d569',
              'scope':'immutable v0.6/v0.7 package plus v0.8 code, models, raw results, audits and report'}
    mp=ROOT/'MANIFEST.json';mp.write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    target=WORKSPACE/'Workcell_R_v08_Experiments_2026-11-25.zip'
    with zipfile.ZipFile(target,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(paths|{mp}):z.write(p,str(p.relative_to(WORKSPACE)))
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None
        assert len(z.namelist())==len(paths)+1
    b=target.read_bytes()
    print(json.dumps({'path':str(target),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest(),
                      'entries':len(paths)+1},ensure_ascii=False))

if __name__=='__main__':main()
