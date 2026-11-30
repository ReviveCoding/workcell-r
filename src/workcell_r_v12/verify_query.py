"""Read-only replay and independent geometry audit of the v11 query contrasts.

The query runner's own digest was not in its original preregistration. This
verifier records its current digest as replay provenance, never backdates it.
Measured CPU times are deliberately excluded from reserved-clock comparisons.
"""
from __future__ import annotations
import os
for _key in ('OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS'):
    os.environ.setdefault(_key,'1')
import argparse
from collections import Counter
from dataclasses import replace
import hashlib
import json
import math
from pathlib import Path
import time
import numpy as np
import pandas as pd
from workcell_r_v08.environment import generate_episode
from workcell_r_v10.study import CONFIG as V10_CONFIG
from . import study

ROOT=Path(__file__).resolve().parent
CONDITIONS=('immediate_reuse','delayed_passive','delayed_onefresh','delayed_fresh_revised')
CONTRASTS=(('immediate_reuse','delayed_passive'),('delayed_passive','delayed_onefresh'),
           ('delayed_onefresh','delayed_fresh_revised'))


def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def digest_trajectory(result):
    h=hashlib.sha256()
    for value in (result['robot_trajectory'].knots,result['robot_trajectory'].positions,
                  result['robot_trajectory'].velocities,result['robot_trajectory'].accelerations):h.update(value.tobytes())
    return h.hexdigest()


def seed(run,stage,index,namespace):
    values=np.random.SeedSequence([*namespace,run,stage,index]).generate_state(2,dtype=np.uint32)
    return (int(values[0])<<31)^int(values[1])


def same_packet(a,b):
    return (a.capture_id==b.capture_id and a.captured_at==b.captured_at and a.available_at==b.available_at
        and a.error_radius==b.error_radius and a.quality==b.quality and a.valid==b.valid
        and np.array_equal(a.position,b.position))


class ConditionEpisodeView:
    """Adapt the old audit's action-0 bank lookup without changing the episode."""
    def __init__(self,episode,bank):self.episode=episode;self.bank=bank
    def __getattr__(self,name):return getattr(self.episode,name)
    def observations_for_action(self,action):return self.bank


class Audit:
    def __init__(self):self.counts=Counter();self.failures=[];self.maximum={}
    def check(self,condition,group,detail):
        self.counts[group]+=1
        if not bool(condition):self.failures.append({'group':group,'detail':str(detail)})
    def numeric(self,actual,expected,group,detail,tolerance=1e-9):
        a=np.nan if actual is None else float(actual);b=np.nan if expected is None else float(expected)
        if np.isnan(a) or np.isnan(b):return self.check(np.isnan(a) and np.isnan(b),group,detail)
        delta=abs(a-b);self.maximum[group]=max(self.maximum.get(group,0.),delta)
        self.check(np.isfinite(a) and np.isfinite(b) and delta<=tolerance,group,detail)
    def report(self):return {'status':'PASS' if not self.failures else 'FAIL',
        'checks':sum(self.counts.values()),'checks_by_group':dict(self.counts),
        'max_absolute_differences':self.maximum,'failures':self.failures}


def registered_main_parents(config,first_stage):
    counts=config['counts'];sizes=[counts['train'],counts['selection'],counts['calibration'],
        counts['certification'],counts['test_per_domain'],counts['test_per_domain'],counts['stress']]
    return {seed(run,first_stage+j,i,config['seed_namespace']) for run in config['runs']
            for j,n in enumerate(sizes) for i in range(n)}


def verify(source,out):
    started=time.time();source=Path(source);out=Path(out)
    if out.exists() and any(out.iterdir()):raise FileExistsError('Preserve existing query audit')
    out.mkdir(parents=True,exist_ok=True);audit=Audit()
    filenames=('protocol.json','outcomes.csv','paired_contrasts.csv','summary.json','verification.json')
    input_hashes={name:sha(source/name) for name in filenames}
    protocol=json.loads((source/'protocol.json').read_text())
    for name,expected in protocol['source_hashes'].items():
        audit.check(sha(ROOT.parent/name)==expected,'frozen_numeric_sources',name)
    if audit.failures:raise AssertionError(audit.failures)
    query_digest=sha(ROOT/'query_study.py')
    query_was_frozen='workcell_r_v11/query_study.py' in protocol['source_hashes']
    df=pd.read_csv(source/'outcomes.csv',dtype={'parent':'int64'})
    pairs=pd.read_csv(source/'paired_contrasts.csv',dtype={'parent':'int64'})
    summary=json.loads((source/'summary.json').read_text())
    expected_parents={seed(1,d+1,i,protocol['namespace']) for d,_ in enumerate(protocol['domains'])
                      for i in range(protocol['per_domain'])}
    audit.check(len(expected_parents)==len(protocol['domains'])*protocol['per_domain'],'parent_identity','unique generated parents')
    audit.check(set(df.parent)==expected_parents,'parent_identity','outcome parent set')
    audit.check(not df.duplicated(['parent','policy','condition']).any(),'row_identity','unique rows')
    audit.check(len(df)==len(expected_parents)*len(protocol['arms'])*4,'row_identity','row count')
    audit.check(set(df.policy)==set(protocol['arms']),'row_identity','arm catalog')
    audit.check(set(df.condition)==set(CONDITIONS),'row_identity','condition catalog')
    audit.check(not pairs.duplicated(['parent','arm','control','treatment']).any(),'pair_identity','unique pairs')
    audit.check(len(pairs)==len(expected_parents)*len(protocol['arms'])*3,'pair_identity','pair count')
    for label,cfg,stage in [('v10',V10_CONFIG,11),('v11',study.CONFIG,21)]:
        prior=registered_main_parents(cfg,stage)
        audit.check(not (prior&expected_parents),'registered_main_parent_disjointness',label)
    indexed=df.set_index(['parent','policy','condition']);paired=pairs.set_index(['parent','arm','control','treatment'])
    recomputed=[];recomputed_pairs=[];segments=0;events=0;geometry_max=0.;banks=0
    fields=('outcome','started','failed','completed','aborted','minimum_margin','first_violation',
        'first_warning','abort_at','applied_at','returned_home_at','task_end','actual_start','guard_checks',
        'observations_used','monitor_checks','planned_speed','attempts','retries','home_wait_s','deadline',
        'reserved_compute_seconds','compute_watchdogs','evaluation_end','post_horizon_constant_velocity_extension',
        'actual_actuator_in_catalog','first_abort_at','first_abort_applied_at','retry_search_entries','actual_reapproaches',
        'loss','terminal_loss','observation_loss','guard_loss','departure_plan_revisions',
        'conditional_retry_candidate_rejections','departure_plan_retentions')
    booleans={'started','failed','completed','aborted','post_horizon_constant_velocity_extension','actual_actuator_in_catalog'}
    for d,domain in enumerate(protocol['domains']):
        for i in range(protocol['per_domain']):
            parent=seed(1,d+1,i,protocol['namespace']);episode=generate_episode(parent,domain,with_labels=False)
            for arm in protocol['arms']:
                # Reconstruct source banks independently of query_study.run.
                reuse=episode.observations_for_action(0);fresh=episode.observations_for_action(2)
                if arm=='wide_integrated':
                    reuse=tuple(replace(o,error_radius=o.error_radius+study.SENSOR_INFLATION) for o in reuse)
                    fresh=tuple(replace(o,error_radius=o.error_radius+study.SENSOR_INFLATION) for o in fresh)
                fresh_id=episode.fresh_observation.capture_id
                packet=[o for o in fresh if o.capture_id==fresh_id]
                audit.check(len(packet)==1,'single_packet_isolation',f'{parent}/{arm}/fresh response')
                onefresh=tuple(sorted((*reuse,packet[0]),key=lambda o:(o.available_at,o.captured_at,o.capture_id)))
                oldmap={o.capture_id:o for o in reuse};onemap={o.capture_id:o for o in onefresh};revisedmap={o.capture_id:o for o in fresh}
                audit.check(set(onemap)-set(oldmap)=={fresh_id},'single_packet_isolation',f'{parent}/{arm}/one new capture')
                audit.check(fresh_id not in oldmap,'single_packet_isolation',f'{parent}/{arm}/passive excludes query response')
                for cid,original in oldmap.items():
                    audit.check(same_packet(original,onemap[cid]),'single_packet_isolation',f'{parent}/{arm}/{cid}/unchanged reuse')
                    audit.check(original.captured_at==revisedmap[cid].captured_at,'revision_capture_identity',f'{parent}/{arm}/{cid}')
                    if '-stream-' in cid:
                        audit.check(same_packet(original,revisedmap[cid]),'passive_stream_unchanged',f'{parent}/{arm}/{cid}')
                audit.check(set(onemap)==set(revisedmap),'revision_capture_identity',f'{parent}/{arm}/revisions add no capture')
                starts={k:float(episode.query_starts[0 if k=='immediate_reuse' else 2])+.02 for k in CONDITIONS}
                settings={'immediate_reuse':reuse,'delayed_passive':reuse,'delayed_onefresh':onefresh,'delayed_fresh_revised':fresh}
                audit.numeric(starts['delayed_passive']-starts['immediate_reuse'],.5,'waiting_contrast',f'{parent}/{arm}')
                outcomes={}
                for condition,bank in settings.items():
                    banks+=1;lookup={o.capture_id:o for o in bank};key=f'{parent}/{arm}/{condition}'
                    audit.check(len(lookup)==len(bank),'bank_unique_physical_captures',key)
                    for o in bank:audit.check(o.available_at>=o.captured_at,'bank_capture_release',key+'/'+o.capture_id)
                    result,cfg=study.evaluate(episode,arm,start_override=starts[condition],observations_override=bank)
                    audit.check(not cfg.enforce_compute_budget,'reserved_clock',key)
                    geometry=study.audit(ConditionEpisodeView(episode,bank),result,cfg,arm)
                    audit.check(geometry['passed'],'independent_polynomial_geometry',key)
                    geometry_max=max(geometry_max,geometry['geometry_error_m']);segments+=geometry['continuous_segments'];events+=geometry['checked_events']
                    record=study.row(episode,result,arm,1,condition);saved=indexed.loc[(parent,arm,condition)]
                    audit.check(saved['domain']==domain and int(saved['case'])==episode.case,'row_identity',key+'/domain and case')
                    audit.check(saved['stage']==condition and int(saved['run'])==1,'row_identity',key+'/run and stage')
                    for field in fields:
                        if field=='outcome':audit.check(saved[field]==record[field],'controller_replay_semantics',key+'/'+field)
                        elif field in booleans:audit.check(bool(saved[field])==bool(record[field]),'controller_replay_semantics',key+'/'+field)
                        else:audit.numeric(saved[field],record[field],'controller_replay_semantics',key+'/'+field)
                    trajectory_sha=digest_trajectory(result)
                    audit.check(saved['trajectory_sha256']==trajectory_sha,'trajectory_fingerprint',key)
                    audit.check(saved['obstacle_path_sha256']==record['obstacle_path_sha256'],'truth_fingerprint',key)
                    terminal={'completed':0.,'deferred':1.,'safe_abort':1.1,'failed':20.}[result['outcome']]
                    proxy=terminal+.005*result['observations_used']+.001*result['guard_checks']
                    charge=protocol['additional_query_charge'] if condition in ('delayed_onefresh','delayed_fresh_revised') else 0.
                    audit.numeric(saved['loss'],proxy,'query_charge_separation',key+'/main proxy excludes charge')
                    audit.numeric(saved['query_charge'],charge,'query_charge_separation',key+'/separate charge')
                    audit.numeric(saved['loss_with_query_charge'],proxy+charge,'query_charge_separation',key+'/separate charged loss')
                    for event in result['trace']:
                        audit.numeric(event['released_at']-event['at'],.02,'causal_reserved_release',key)
                        for cid in event['used_capture_ids']:
                            audit.check(cid in lookup,'causal_packet_membership',key+'/'+cid)
                            if cid not in lookup:continue
                            observation=lookup[cid]
                            audit.check(observation.available_at<=event['at']+1e-12,'causal_packet_availability',key+'/'+cid)
                            audit.check(observation.captured_at<=event['at']+1e-12,'causal_packet_capture',key+'/'+cid)
                            audit.check('utility-forecast' not in cid,'no_forecast_evidence',key+'/'+cid)
                        if event['capture_id'] is not None:
                            latest=lookup[event['capture_id']]
                            audit.numeric(event['captured_at'],latest.captured_at,'latest_packet_identity',key)
                            audit.numeric(event['available_at'],latest.available_at,'latest_packet_identity',key)
                    outcomes[condition]=(result,trajectory_sha)
                    recomputed.append({'parent':parent,'domain':domain,'arm':arm,'condition':condition,
                        'outcome':result['outcome'],'loss':proxy,'query_charge':charge,'loss_with_query_charge':proxy+charge,
                        'minimum_margin':result['minimum_margin'],'trajectory_sha256':trajectory_sha,
                        'continuous_segments':geometry['continuous_segments'],'geometry_error_m':geometry['geometry_error_m']})
                for control,treatment in CONTRASTS:
                    a,ad=outcomes[control];b,bd=outcomes[treatment]
                    record={'parent':parent,'domain':domain,'arm':arm,'control':control,'treatment':treatment,
                        'identical_trajectory':ad==bd,'completion_difference':int(b['outcome']=='completed')-int(a['outcome']=='completed'),
                        'failure_difference':int(b['failed'])-int(a['failed']),
                        'used_fresh_packet':fresh_id in b['distinct_used_capture_ids']}
                    saved=paired.loc[(parent,arm,control,treatment)]
                    for field in ('domain','identical_trajectory','completion_difference','failure_difference','used_fresh_packet'):
                        audit.check(saved[field]==record[field],'paired_contrast_replay',f'{parent}/{arm}/{control}/{treatment}/{field}')
                    recomputed_pairs.append(record)
            if (i+1)%10==0:print(json.dumps({'query_audit_domain':domain,'parents':i+1,'of':protocol['per_domain']}),flush=True)
    recomputed_summary=[]
    pp=pd.DataFrame(recomputed_pairs)
    for (arm,control,treatment),group in pp.groupby(['arm','control','treatment']):
        recomputed_summary.append({'arm':arm,'control':control,'treatment':treatment,'pairs':len(group),
            'trajectory_changes':int((~group.identical_trajectory).sum()),'completion_delta':int(group.completion_difference.sum()),
            'failure_delta':int(group.failure_difference.sum()),'used_fresh':int(group.used_fresh_packet.sum())})
    audit.check(len(summary)==len(recomputed_summary),'summary_aggregation','summary block count')
    for actual,expected in zip(summary,recomputed_summary):
        for key,value in expected.items():audit.check(actual.get(key)==value,'summary_aggregation',str((actual.get('arm'),actual.get('control'),key)))
    for name,expected in input_hashes.items():audit.check(sha(source/name)==expected,'original_results_preserved',name)
    for name,expected in protocol['source_hashes'].items():audit.check(sha(ROOT.parent/name)==expected,'frozen_numeric_sources_after',name)
    pd.DataFrame(recomputed).to_csv(out/'replayed_outcomes.csv',index=False)
    pp.to_csv(out/'replayed_contrasts.csv',index=False)
    report={**audit.report(),'independent_parents':len(expected_parents),'replayed_policy_condition_rows':len(recomputed),
        'paired_contrasts':len(recomputed_pairs),'reconstructed_banks':banks,'independently_scored_continuous_segments':segments,
        'checked_controller_events':events,'max_independent_geometry_error_m':geometry_max,
        'input_sha256':input_hashes,'query_runner_current_sha256':query_digest,
        'query_runner_hash_in_original_protocol':query_was_frozen,
        'query_runner_hash_scope':'current replay provenance only; absent original runner hash is not backdated',
        'verifier_current_sha256':sha(Path(__file__)),'wall_seconds':time.time()-started,
        'cpu_times_compared':False,'query_charge_excluded_from_original_main_proxy':True,
        'audit_bank_adaptation':'read-only episode view supplies the exact condition bank to the unchanged v10 audit',
        'scope':'deterministic reserved-clock replay plus independent v08 polynomial clearance; descriptive query contrasts, not learned query policy certification'}
    (out/'verification.json').write_text(json.dumps(report,indent=2)+'\n')
    if report['status']!='PASS':raise RuntimeError('Query replay audit failed; see retained verification.json')
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();r=verify(a.source,a.out)
    print(json.dumps({k:v for k,v in r.items() if k not in ('input_sha256','checks_by_group','failures')},indent=2))
