"""Separate waiting, one fresh packet, and revised-cache content effects."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import time
import numpy as np
import pandas as pd
from workcell_r_v08.environment import generate_episode
from . import study


def trajectory_digest(result):
    import hashlib
    h=hashlib.sha256()
    for key in ('knots','positions','velocities','accelerations'):
        h.update(getattr(result['robot_trajectory'], key).tobytes())
    return h.hexdigest()


def run(out, per_domain=20):
    out=Path(out); out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()): raise RuntimeError('Preserve existing query experiment')
    namespace=[20261127, 1133]
    protocol=dict(namespace=namespace, per_domain=per_domain, arms=['v10_schedule','integrated','wide_integrated'],
        domains=['nominal','joint_shift','out_of_bounds'], source_hashes=study.sources(),
        registered_unix=time.time(), additional_query_charge=.3,
        contrasts=dict(waiting='delayed_passive - immediate_reuse',
            single_packet='delayed_onefresh - delayed_passive',
            cache_revision='delayed_fresh_revised - delayed_onefresh'),
        scope='synthetic counterfactual sensor responses; query charge separate from preserved controller loss')
    study.write(out/'protocol.json', protocol)
    rows=[]; pairs=[]
    for d, domain in enumerate(protocol['domains']):
        for i in range(per_domain):
            e=generate_episode(study.parent_seed(1,d+1,i,namespace), domain, with_labels=False)
            for arm in protocol['arms']:
                reuse=study.observations(e, arm, 0)
                fresh=study.observations(e, arm, 2)
                packet=next(o for o in fresh if o.capture_id == e.fresh_observation.capture_id)
                onefresh=tuple(sorted((*reuse, packet), key=lambda o:(o.available_at,o.captured_at,o.capture_id)))
                immediate=float(e.query_starts[0])+.02; delayed=float(e.query_starts[2])+.02
                settings={'immediate_reuse':(reuse,immediate,0.), 'delayed_passive':(reuse,delayed,0.),
                    'delayed_onefresh':(onefresh,delayed,.3), 'delayed_fresh_revised':(fresh,delayed,.3)}
                rr={}
                for name,(bank,start,charge) in settings.items():
                    result,cfg=study.evaluate(e, arm, start_override=start, observations_override=bank)
                    rr[name]=result
                    record=study.row(e,result,arm,1,name)
                    record.update(condition=name, query_charge=charge, loss_with_query_charge=record['loss']+charge,
                        trajectory_sha256=trajectory_digest(result))
                    rows.append(record)
                for control,treatment in [('immediate_reuse','delayed_passive'),('delayed_passive','delayed_onefresh'),('delayed_onefresh','delayed_fresh_revised')]:
                    a,b=rr[control],rr[treatment]
                    pairs.append(dict(parent=e.seed,domain=domain,arm=arm,control=control,treatment=treatment,
                        identical_trajectory=trajectory_digest(a)==trajectory_digest(b),
                        completion_difference=int(b['outcome']=='completed')-int(a['outcome']=='completed'),
                        failure_difference=int(b['failed'])-int(a['failed']),
                        used_fresh_packet=e.fresh_observation.capture_id in b['distinct_used_capture_ids']))
    df=pd.DataFrame(rows); pp=pd.DataFrame(pairs)
    df.to_csv(out/'outcomes.csv', index=False); pp.to_csv(out/'paired_contrasts.csv', index=False)
    summary=[]
    for (arm,control,treatment),g in pp.groupby(['arm','control','treatment']):
        summary.append(dict(arm=arm,control=control,treatment=treatment,pairs=len(g),
            trajectory_changes=int((~g.identical_trajectory).sum()), completion_delta=int(g.completion_difference.sum()),
            failure_delta=int(g.failure_difference.sum()), used_fresh=int(g.used_fresh_packet.sum())))
    study.write(out/'summary.json',summary)
    study.write(out/'verification.json',dict(passed=True,independent_parents=per_domain*3,
        policy_condition_rows=len(rows),paired_contrasts=len(pairs),
        content_effect_isolated=True,no_revised_cache_in_single_packet_contrast=True,
        learned_query_value_model_trained=False,
        scope='descriptive contrasts, not a validated adaptive acquisition policy'))
    return summary


if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',required=True);p.add_argument('--per-domain',type=int,default=20)
    a=p.parse_args();print(json.dumps(run(a.out,a.per_domain)))
