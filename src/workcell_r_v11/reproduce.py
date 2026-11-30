"""One entry point preserving preregistration and isolated runtime order."""
from __future__ import annotations
import os
for _n in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ.setdefault(_n,'1')
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path
from . import study
from . import certification_extension as extension


def run(out,workers=3,smoke=False):
    out=Path(out)
    if out.exists() and any(out.iterdir()):
        raise RuntimeError('Choose a new output directory; previous evidence is preserved')
    out.mkdir(parents=True,exist_ok=True)
    main=out/'main';extra=out/'certification_extension'
    protocol=study.freeze(main,smoke)
    if not smoke:extension.preregister(main,extra)
    with ProcessPoolExecutor(max_workers=min(workers,len(protocol['config']['runs']))) as pool:
        for result in as_completed([pool.submit(study.run_one,main,r) for r in protocol['config']['runs']]):
            result.result()
    study.summarize(main)
    if not smoke:
        summaries=[]
        with ProcessPoolExecutor(max_workers=workers) as pool:
            for result in as_completed([pool.submit(extension.one,main,extra,r) for r in protocol['config']['runs']]):
                summaries.append(result.result())
        study.write(extra/'completion.json',dict(complete=True,runs=summaries,independent_new_parents=2400,
            combined_certificate_parents=4800,release_endpoint='combined1600only'))
        # No experimental worker competes intentionally with measured timing.
        from .runtime_study import run as runtime_run
        from .query_study import run as query_run
        runtime_run(main,out/'measured_runtime')
        query_run(out/'query_diagnostics')
    study.write(out/'reproduction_complete.json',dict(complete=True,smoke=smoke,main=str(main),
        extension=None if smoke else str(extra),
        followup='Run workcell_r_v11.verify and analyze on these paths; native assets remain external'))


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);p.add_argument('--workers',type=int,default=3)
    p.add_argument('--smoke',action='store_true');a=p.parse_args();run(a.out,a.workers,a.smoke)
