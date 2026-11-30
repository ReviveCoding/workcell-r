"""Preregistered sample-size correction before reading certification outcomes.

With eight candidate policies and three fits, the registered 5% family level
requires at least 121 zero-failure executions in each domain/case cell. Eight
disjoint cells cannot each contain 121 examples in an800-parent sample. This
fixed extension is registered before certification results are inspected; the
combined1600-parent result is the release-decision endpoint. The original
800-parent gate is retained as a small-sample diagnostic, never a release claim.
"""
from __future__ import annotations
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
from pathlib import Path
import time
import joblib
import numpy as np
import pandas as pd
from . import study


def preregister(main,out):
    main=Path(main);out=Path(out);out.mkdir(parents=True,exist_ok=True)
    base=json.loads((main/'protocol.json').read_text());study.check_sources(base)
    target=out/'protocol.json'
    if target.exists():return json.loads(target.read_text())
    # Registration is blocked once any baseline certification result is ready.
    # Thus the count decision cannot depend on a saved gate or final test result.
    if any((main/f'run_{r}'/'certificate.json').exists() or (main/f'run_{r}'/'test_outcomes.csv').exists()
           for r in base['config']['runs']):
        raise RuntimeError('Sample-size correction must precede certification/test outcomes')
    delta=.05/(len(base['config']['runs'])*len(base['config']['certification_candidates']))
    minimum=int(np.ceil(np.log(delta)/np.log(.95)))
    protocol=dict(version='v11-fixed-certification-count-extension',registered_unix=time.time(),
        main_protocol_sha256=study.sha(main/'protocol.json'),source_sha256=study.sha(Path(__file__)),
        runs=base['config']['runs'],additional_parents_per_run=800,combined_parents_per_run=1600,
        stage_id=28,namespace=base['config']['seed_namespace'],minimum_zero_failure_exec_per_cell=minimum,
        local_policy_test_level=delta,release_endpoint='combined1600only',
        reason='analytical minimum counts;800parents cannot meet8disjoint cells each requiring121exec',
        registered_before_any_saved_certification_or_final_test_outcomes=True,
        adaptation_to_observed_results=False,stopping_rule='fixed800extra for everyfit regardless of results',
        guarantees='same8candidates and3fits; no additional selection or tuning; physical assumptions remain conditional')
    study.write(target,protocol);return protocol


def one(main,out,run):
    main=Path(main);out=Path(out);p=json.loads((out/'protocol.json').read_text())
    base=json.loads((main/'protocol.json').read_text());study.check_sources(base)
    if study.sha(main/'protocol.json')!=p['main_protocol_sha256'] or study.sha(Path(__file__))!=p['source_sha256']:
        raise RuntimeError('Registered extension/source changed')
    original=main/f'run_{run}';folder=out/f'run_{run}';folder.mkdir(exist_ok=True)
    receipt=json.loads((original/'model_freeze.json').read_text())
    for name in ('paired','absolute'):
        if study.sha(original/(name+'.joblib'))!=receipt[name+'_sha256']:
            raise RuntimeError('Frozen model changed')
    models=(joblib.load(original/'paired.joblib'),joblib.load(original/'absolute.joblib'))
    frame,data=study.stage(folder,run,'extra_certification',p['stage_id'],p['additional_parents_per_run'],
        'mixture',base,models=models)
    previous=pd.read_csv(original/'certification.csv')
    if set(previous.parent) & set(frame.parent):raise RuntimeError('Certification parent overlap')
    combined=pd.concat((previous,frame),ignore_index=True)
    if combined.parent.nunique()!=p['combined_parents_per_run']:raise RuntimeError('Incorrect combined parent count')
    cert=study.certificate(combined,base)
    study.write(folder/'combined_certificate.json',cert)
    combined.to_csv(folder/'combined_certification.csv',index=False)
    result=dict(complete=True,run=run,independent_parents=int(combined.parent.nunique()),
        original800_is_diagnostic=True,combined1600_is_release_endpoint=True,
        certified_policy_names=cert['certified_policy_names'],frozen_models_unchanged=True,
        combined_csv_sha256=study.sha(folder/'combined_certification.csv'))
    study.write(folder/'completion.json',result);return result


if __name__=='__main__':
    a=argparse.ArgumentParser();a.add_argument('--main',required=True);a.add_argument('--out',required=True)
    a.add_argument('--register-only',action='store_true');a.add_argument('--workers',type=int,default=3);x=a.parse_args()
    p=preregister(x.main,x.out)
    if x.register_only:print(json.dumps(p))
    else:
        results=[]
        with ProcessPoolExecutor(max_workers=x.workers) as pool:
            for future in as_completed([pool.submit(one,x.main,x.out,r) for r in p['runs']]):results.append(future.result())
        study.write(Path(x.out)/'completion.json',dict(complete=True,runs=results,
            independent_new_parents=2400,combined_certificate_parents=4800,release_endpoint='combined1600only'))
        print(json.dumps(results))
