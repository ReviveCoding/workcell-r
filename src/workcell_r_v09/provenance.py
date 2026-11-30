"""Immutable-baseline checks and explicit protocol/artifact hashing."""
from __future__ import annotations
from pathlib import Path
import hashlib
import json
import math
import time
import numpy as np

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):
            h.update(block)
    return h.hexdigest()


def plain(value):
    if isinstance(value,dict):
        return {str(k):plain(v) for k,v in value.items()}
    if isinstance(value,(tuple,list)):
        return [plain(v) for v in value]
    if isinstance(value,np.ndarray):
        return plain(value.tolist())
    if isinstance(value,(np.bool_,np.integer)):
        return value.item()
    if isinstance(value,(float,np.floating)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value,Path):
        return str(value)
    return value


def write_json(path,value):
    p=Path(path);p.parent.mkdir(parents=True,exist_ok=True)
    content=json.dumps(plain(value),ensure_ascii=False,indent=2,allow_nan=False)+'\n'
    temp=p.with_suffix(p.suffix+'.tmp')
    temp.write_text(content)
    temp.replace(p)


def verify_v08():
    manifest=WORKSPACE/'workcell_r_v08/MANIFEST.json'
    data=json.loads(manifest.read_text())
    failures=[]
    for row in data['files']:
        p=WORKSPACE/row['path']
        if not p.is_file() or p.stat().st_size!=row['bytes'] or digest(p)!=row['sha256']:
            failures.append(row['path'])
    archive=WORKSPACE/'Workcell_R_v08_Experiments_2026-11-25.zip'
    expected='3ab6bfb4c2754c1536b00ffc3cca43f1ee6356b98f6688b92c32bacf770382fb'
    if not archive.is_file() or digest(archive)!=expected:
        failures.append(archive.name)
    result={'checked_files':len(data['files']),'failures':failures,'passed':not failures,
            'manifest_sha256':digest(manifest),'archive_sha256':expected,
            'scope':'v0.8 delivered file bytes and exact archive preserved; no old source or result edits'}
    if failures:
        raise RuntimeError('Baseline preservation failure: '+repr(failures))
    return result


def source_hashes(names):
    return {name:digest(ROOT/name) for name in names}


def check_source_hashes(saved):
    for name,expected in saved.items():
        if digest(ROOT/name)!=expected:
            raise RuntimeError('Frozen v0.9 source changed: '+name)


def parent_seed(run,stage,index):
    """Independent explicit identities; never uses policy-dependent RNG calls."""
    raw=np.random.SeedSequence([20261126,902,int(run),int(stage),int(index)]).generate_state(2,dtype=np.uint32)
    return int((int(raw[0]) << 31) ^ int(raw[1]))


def environment_fingerprint(episode):
    """Evaluator-only pairing hash; not an input feature."""
    h=hashlib.sha256()
    for a in (episode.obstacle.knots,episode.obstacle.positions,episode.obstacle.velocities,episode.obstacle.accelerations):
        h.update(np.ascontiguousarray(a).tobytes())
    return h.hexdigest()
