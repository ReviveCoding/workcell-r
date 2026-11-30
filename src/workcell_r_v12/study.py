"""Frozen independent v11 synthetic follow-up and one-factor planner chain.

Truth and latent case/domain enter simulation and scoring, never the planner
or learned feature vector. The main clock is a conditional reserved-time model;
the separate runtime experiment enforces measured overruns.
"""
from __future__ import annotations
import os
for _name in ('OPENBLAS_NUM_THREADS', 'OMP_NUM_THREADS', 'MKL_NUM_THREADS'):
    os.environ.setdefault(_name, '1')
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import asdict, replace
import gzip
import hashlib
import json
from pathlib import Path
import platform
import time
import joblib
import numpy as np
import pandas as pd

from workcell_r_v08.environment import generate_episode, ENVIRONMENT_CONFIG, FEATURE_NAMES
from workcell_r_v08.certification import REQUIRED_ASSUMPTIONS
from workcell_r_v09.controller import ControllerConfig as LegacyConfig, evaluate_episode as legacy_evaluate
from workcell_r_v10.controller import ControllerConfig as V10Config, evaluate_episode as v10_evaluate
from workcell_r_v10.study import plain, write, sha, deferred, audit, retain_record, row as old_row
from workcell_r_v10.selection import (fit_selectors, freeze_selection,
    calibrate_selected_cost, coverage_report)
from workcell_r_v10.certification import certify_constrained_family
from .controller import ControllerConfig, evaluate_episode
from .selection import (METHODS, fit_paired_selectors, freeze_paired_selection,
    calibrate_paired_cost, paired_coverage_report)

ROOT = Path(__file__).resolve().parent
CATALOG = ((.04, 8.), (.10, 8.), (.04, 4.), (.10, 4.))
SENSOR_INFLATION = float(np.sqrt(3.) * (.025 + .01))
BASE = dict(max_capture_age_s=.2, require_motion_consistency=True)
MONITOR = dict(**BASE, enable_monitor_utility=True)
WINDOWS = dict(**MONITOR, enable_departure_windows=True)
RETAINED = dict(**WINDOWS, retain_departure_plan=True)
RETRY = dict(**RETAINED, conditional_retry=True)
PROFILES = dict(**RETRY, phase_speed_profiles=((.8, 1.0), (.6, 1.0)))
INTEGRATED = dict(**PROFILES, geometry_tightening=True, early_reject_catalog=True)
SPECS = {
    'legacy_wait_retry': ('v09', 'joint_wait_retry', {}),
    'speed_adaptive': ('v10', 'speed_adaptive', {}),
    'v10_schedule': ('v10', 'joint_schedule_retry', BASE),
    'monitor_only': ('v11', 'joint_schedule_retry', MONITOR),
    'departure_windows': ('v11', 'joint_schedule_retry', WINDOWS),
    'retained_plan': ('v11', 'joint_schedule_retry', RETAINED),
    'conditional_retry': ('v11', 'joint_schedule_retry', RETRY),
    'phase_profiles': ('v11', 'joint_schedule_retry', PROFILES),
    'integrated': ('v11', 'joint_schedule_retry', INTEGRATED),
    'robust_integrated': ('v11', 'joint_schedule_retry', dict(**INTEGRATED, actuator_models=CATALOG)),
    'wide_integrated': ('v11', 'joint_schedule_retry', dict(**INTEGRATED, actuator_models=CATALOG,
        obstacle_speed_bound=4., obstacle_acceleration_bound=16.)),
}
CORE = ('legacy_wait_retry', 'speed_adaptive', 'integrated', 'robust_integrated', 'wide_integrated')
SELECTED = tuple('selected_'+m for m in METHODS) + ('absolute_hgb', 'absolute_gp')
CONFIG = dict(version='0.11-independent-performance-followup', runs=[3109, 3203, 3301],
    seed_namespace=[20261127, 1111], counts=dict(train=160, selection=120, calibration=160,
        certification=800, test_per_domain=200, stress=200), core_arms=CORE,
    comparator='legacy_wait_retry', controller_budget_s=.02, selector_budget_s=.02,
    clock='conditional fixed20ms controller and selector reservations; real measured clock tested separately',
    loss=dict(completed=0., deferred=1., safe_abort=1.1, failed=20., per_observation=.005, per_guard=.001),
    loss_support=[0., 21.], completion_floor=.05, completion_noninferiority_margin=.01,
    family_delta=.05, risk_limit=.05, known_domains=['nominal', 'joint_shift'],
    case_names=['stationary', 'drift', 'temporary_intrusion', 'recovery'],
    scope='synthetic point-clearance, finite actuator catalog, independent parents; no physical robot/phone/PHT/ABC validation',
    selected_cost_calibration='independent non-defer conditional calibration, diagnostics only',
    ablation_pairs=[['v10_schedule', 'monitor_only'], ['monitor_only', 'departure_windows'],
        ['departure_windows', 'retained_plan'], ['retained_plan', 'conditional_retry'],
        ['conditional_retry', 'phase_profiles'], ['phase_profiles', 'integrated']],
    certification_candidates=['integrated', 'robust_integrated', 'wide_integrated', *SELECTED])


def sources():
    paths = [ROOT/n for n in ('controller.py', 'planning.py', 'geometry.py', 'state_bounds.py', 'selection.py', 'study.py')]
    for name in ('workcell_r_v08', 'workcell_r_v09', 'workcell_r_v10'):
        paths.extend((ROOT.parent/name).glob('*.py'))
    return {str(p.relative_to(ROOT.parent)):sha(p) for p in sorted(set(paths))}


def check_sources(protocol):
    for name, expected in protocol['sources'].items():
        if sha(ROOT.parent/name) != expected:
            raise RuntimeError('Frozen source changed: '+name)


def parent_seed(run, stage, index, namespace):
    a = np.random.SeedSequence([*namespace, run, stage, index]).generate_state(2, dtype=np.uint32)
    return (int(a[0]) << 31) ^ int(a[1])


def episode_items(run, stage, count, domain, namespace):
    rng = np.random.default_rng(np.random.SeedSequence([*namespace, run, stage, 919]))
    domains = np.where(rng.random(count) < .5, 'nominal', 'joint_shift') if domain == 'mixture' else [domain]*count
    for i, d in enumerate(domains):
        yield generate_episode(parent_seed(run, stage, i, namespace), str(d), with_labels=False)


def make_config(domain, arm, *, enforce=False, record=False):
    version, _, changes = SPECS[arm]
    cls = {'v09':LegacyConfig, 'v10':V10Config, 'v11':ControllerConfig}[version]
    cfg = cls(planning_budget_s=.02, enforce_compute_budget=enforce, record_state=record)
    cfg = replace(cfg, **changes)
    # Latent domain selects the plant for scoring. Declared support and policy
    # thresholds are fixed uniformly across all domains.
    if domain == 'out_of_bounds':
        cfg = replace(cfg, actual_control_delay_s=.10, actual_retreat_amax=4.)
    return cfg


def observations(episode, arm, query=0):
    bank = episode.observations_for_action(query)
    if arm == 'wide_integrated':
        return tuple(replace(o, error_radius=o.error_radius+SENSOR_INFLATION) for o in bank)
    return bank


def evaluate(episode, arm, *, enforce=False, record=False, compute_times=None,
             query=0, start_override=None, observations_override=None):
    version, mode, _ = SPECS[arm]
    cfg = make_config(episode.domain, arm, enforce=enforce, record=record)
    f = {'v09':legacy_evaluate, 'v10':v10_evaluate, 'v11':evaluate_episode}[version]
    start = float(episode.query_starts[query])+.02 if start_override is None else start_override
    r = f(episode, query, cfg, mode, start_override=start,
        observations_override=observations(episode, arm, query) if observations_override is None else observations_override,
        compute_times_override=compute_times)
    return r, cfg


def row(episode, result, arm, run, stage):
    out = old_row(episode, result, arm, run, stage)
    for k in ('departure_plan_revisions', 'conditional_retry_candidate_rejections'):
        out[k] = result.get(k, 0)
    out['departure_plan_retentions'] = result.get('retained_departure_decisions', 0)
    for stage_name in ('state', 'schedule', 'guard'):
        out['profile_'+stage_name+'_s'] = result.get('planning_stage_seconds', {}).get(stage_name)
    out['compute_p99_s'] = float(np.quantile(result['compute_times_s'], .99)) if result['compute_times_s'] else 0.
    return out


def stage(folder, run, name, stage_id, count, domain, protocol, *, models=None, is_test=False):
    check_sources(protocol)
    arms = tuple(SPECS) if is_test else CORE
    receipt_path = folder/(name+'_receipt.json')
    if receipt_path.exists():
        receipt = json.loads(receipt_path.read_text())
        if receipt['parents'] != count or receipt['arms'] != list(arms):
            raise RuntimeError('Checkpoint identity mismatch')
        for f, digest in receipt['files'].items():
            if sha(folder/f) != digest: raise RuntimeError('Checkpoint changed: '+f)
        with np.load(folder/(name+'.npz')) as z:
            data = {k:z[k].copy() for k in z.files}
        return pd.read_csv(folder/(name+'.csv')), data
    targets = [folder/(name+s) for s in ('.csv', '.npz', '_traces.jsonl.gz', '_trajectories.jsonl.gz', '_audit.json')]
    existing = [p for p in targets if p.exists()]
    if existing:
        archive = folder/'incomplete_stages'/(name+'_'+str(time.time_ns())); archive.mkdir(parents=True)
        for p in existing: p.rename(archive/p.name)
    rows=[]; identities=[]; features=[]; costs=[]; completion=[]; outcomes=[]; obs=[]; guards=[]; timing=[]
    audited=[]
    with gzip.open(folder/(name+'_traces.jsonl.gz'), 'wt') as tf, gzip.open(folder/(name+'_trajectories.jsonl.gz'), 'wt') as gf:
        for ordinal, e in enumerate(episode_items(run, stage_id, count, domain, protocol['config']['seed_namespace'])):
            results={}; configs={}; rr={}
            for arm in arms:
                r, cfg = evaluate(e, arm, record=is_test and ordinal < 2)
                results[arm]=r; configs[arm]=cfg; rr[arm]=row(e, r, arm, run, name); rows.append(rr[arm])
                for t in r['trace']:
                    timing.append((e.seed, arms.index(arm), t['at'], t['compute_s'], t['stage']))
                if is_test:
                    checked = audit(e, r, cfg, arm); audited.append(dict(parent=e.seed, policy=arm, **checked))
                    rec = retain_record(e, r, cfg, arm, ['all_test_geometry'])
                    gf.write(json.dumps(plain({k:v for k,v in rec.items() if k not in ('trace', 'state_cache_counts')}), separators=(',', ':'), allow_nan=False)+'\n')
            dr = row(e, deferred(e), 'always_defer', run, name); dr['selected_configuration']='defer'; rows.append(dr)
            if models is not None:
                paired, absolute = models
                for method in METHODS:
                    tic=time.perf_counter(); pred=paired.predict(e.pre_features, method); elapsed=time.perf_counter()-tic
                    a=int(pred['action'][0]); arm='defer' if a == len(CORE) else CORE[a]
                    rows.append(dict(dr if arm == 'defer' else rr[arm], policy='selected_'+method,
                        selected_configuration=arm, selector_seconds=elapsed, selector_override=bool(pred['override'][0])))
                for method in ('hgb', 'gp'):
                    tic=time.perf_counter(); pred=absolute.predict(e.pre_features, method=method); elapsed=time.perf_counter()-tic
                    a=int(pred[method+'_action'][0]); arm='defer' if a == len(CORE) else CORE[a]
                    rows.append(dict(dr if arm == 'defer' else rr[arm], policy='absolute_'+method,
                        selected_configuration=arm, selector_seconds=elapsed))
            if is_test:
                base = results['legacy_wait_retry']['outcome'] == 'completed'
                for arm, r in results.items():
                    reasons=[]
                    if ordinal < 2: reasons.append('first2')
                    if r['failed']: reasons.append('failure')
                    if (r['outcome'] == 'completed') != base: reasons.append('completion_disagreement')
                    if reasons:
                        tf.write(json.dumps(plain(retain_record(e, r, configs[arm], arm, reasons)), separators=(',', ':'), allow_nan=False)+'\n')
            identities.append(e.seed); features.append(e.pre_features)
            costs.append([rr[a]['loss'] for a in CORE]); completion.append([rr[a]['completed'] for a in CORE])
            outcomes.append([rr[a]['outcome'] for a in CORE]); obs.append([rr[a]['observations_used'] for a in CORE]); guards.append([rr[a]['guard_checks'] for a in CORE])
            if (ordinal+1) % 50 == 0:
                print(json.dumps(dict(run=run, stage=name, done=ordinal+1, total=count)), flush=True)
    frame=pd.DataFrame(rows); frame.to_csv(folder/(name+'.csv'), index=False)
    ta=np.asarray(timing, dtype=object)
    data=dict(parent=np.asarray(identities, np.int64), pre=np.asarray(features), cost=np.asarray(costs),
        completed=np.asarray(completion, bool), outcome=np.asarray(outcomes), observations=np.asarray(obs, np.int16),
        guards=np.asarray(guards, np.int16), timing_parent=np.asarray(ta[:,0], np.int64),
        timing_arm=np.asarray(ta[:,1], np.uint8), timing_at=np.asarray(ta[:,2], float),
        timing_seconds=np.asarray(ta[:,3], float), timing_stage=np.asarray(ta[:,4], str), timing_arms=np.asarray(arms))
    np.savez_compressed(folder/(name+'.npz'), **data)
    write(folder/(name+'_audit.json'), dict(passed=all(a['passed'] for a in audited),
        audits=audited, scope='independent polynomial continuous-clearance implementation and causal packet checks'))
    write(receipt_path, dict(run=run, stage=name, parents=count, arms=list(arms),
        files={p.name:sha(p) for p in targets if p.exists()}))
    return frame, data


def certificate(frame, protocol):
    names = protocol['config']['certification_candidates']
    parents=frame.drop_duplicates('parent').set_index('parent').sort_index()
    def matrix(field, policies):
        return frame.pivot(index='parent', columns='policy', values=field).reindex(index=parents.index, columns=policies).to_numpy()
    groups={'all':np.ones(len(parents), bool)}
    for d in CONFIG['known_domains']: groups[d]=(parents.domain == d).to_numpy()
    for k, c in enumerate(CONFIG['case_names']):
        groups[c]=(parents['case'] == k).to_numpy()
        for d in CONFIG['known_domains']: groups[d+'__'+c]=((parents['case'] == k) & (parents.domain == d)).to_numpy()
    return certify_constrained_family(matrix('started', names), matrix('failed', names), groups, names,
        list(parents.index), alpha=.05, delta=.05/len(protocol['config']['runs']),
        assumptions={k:True for k in REQUIRED_ASSUMPTIONS},
        completed=matrix('completed', names), comparator_completed=matrix('completed', ['legacy_wait_retry'])[:,0],
        losses=matrix('loss', names), comparator_losses=matrix('loss', ['legacy_wait_retry'])[:,0],
        loss_bounds=(0.,21.), maximum_mean_loss=1., comparator_name='legacy_wait_retry',
        completion_margin=.01, minimum_completion=.05)


def freeze(out, smoke=False):
    out=Path(out); out.mkdir(parents=True, exist_ok=True)
    cfg=json.loads(json.dumps(plain(CONFIG)))
    if smoke:
        cfg.update(runs=[9903109], seed_namespace=[20261127, 1100],
            counts=dict(train=40, selection=24, calibration=24, certification=32, test_per_domain=8, stress=8))
    protocol=dict(config=cfg, specs=plain(SPECS), sources=sources(), environment=ENVIRONMENT_CONFIG,
        feature_names=FEATURE_NAMES, registered_unix=time.time(), python=platform.python_version(), smoke=smoke,
        baseline_manifest_sha256=sha(ROOT/'baseline_preservation.json'))
    target=out/'protocol.json'
    if target.exists():
        old=json.loads(target.read_text())
        for key in ('config', 'specs', 'sources', 'environment', 'feature_names', 'smoke'):
            if old[key] != protocol[key]: raise RuntimeError('Use a new output directory for changed source/protocol')
        return old
    write(target, protocol)
    snap=out/'source_snapshot'
    for name in protocol['sources']:
        dest=snap/name; dest.parent.mkdir(parents=True, exist_ok=True); dest.write_bytes((ROOT.parent/name).read_bytes())
    return protocol


def run_one(out, run):
    out=Path(out); protocol=json.loads((out/'protocol.json').read_text()); check_sources(protocol)
    folder=out/f'run_{run}'; folder.mkdir(exist_ok=True)
    counts=protocol['config']['counts']; tic=time.time()
    if (folder/'complete.json').exists():
        saved=json.loads((folder/'complete.json').read_text())
        if saved['protocol_sha256'] != sha(out/'protocol.json'):
            raise RuntimeError('Completed run protocol differs')
        for name,digest in saved['files'].items():
            if sha(folder/name) != digest:raise RuntimeError('Completed result changed: '+name)
        return saved
    def perform(name, stage_id, n, domain, **kw):
        return stage(folder, run, name, stage_id, n, domain, protocol, **kw)
    _, tr=perform('train', 21, counts['train'], 'mixture')
    paired=fit_paired_selectors(tr['pre'], tr['outcome'], tr['observations'], tr['guards'], CORE,
        'legacy_wait_retry', run, tr['parent'])
    absolute=fit_selectors(tr['pre'], tr['cost'], tr['completed'], CORE, run, tr['parent'])
    _, se=perform('selection', 22, counts['selection'], 'mixture')
    pr=freeze_paired_selection(paired, se['pre'], se['cost'], se['completed'], se['parent'])
    ar=freeze_selection(absolute, se['pre'], se['cost'], se['completed'], se['completed'][:,0], se['parent'])
    write(folder/'selection_freeze.json', dict(paired=pr, absolute=ar))
    _, ca=perform('calibration', 23, counts['calibration'], 'mixture', models=(paired, absolute))
    cal={m:calibrate_paired_cost(paired, ca['pre'], ca['cost'], ca['parent'], m) for m in METHODS}
    cal.update({m:calibrate_selected_cost(absolute, ca['pre'], ca['cost'], m, parent_ids=ca['parent']) for m in ('hgb', 'gp')})
    write(folder/'calibration.json', cal)
    fingerprints={**{'selected_'+m:paired.policy_fingerprint(m) for m in METHODS},
        **{'absolute_'+m:absolute.policy_fingerprint(m) for m in ('hgb','gp')}}
    if (folder/'model_freeze.json').exists():
        previous=json.loads((folder/'model_freeze.json').read_text())
        if previous['policy_fingerprints'] != fingerprints:
            raise RuntimeError('Resumed fit changed frozen prediction functions')
        for kind in ('paired','absolute'):
            if sha(folder/(kind+'.joblib')) != previous[kind+'_sha256']:
                raise RuntimeError('Saved model changed')
        paired=joblib.load(folder/'paired.joblib');absolute=joblib.load(folder/'absolute.joblib')
    else:
        joblib.dump(paired, folder/'paired.joblib'); joblib.dump(absolute, folder/'absolute.joblib')
        write(folder/'model_freeze.json', dict(paired_sha256=sha(folder/'paired.joblib'), absolute_sha256=sha(folder/'absolute.joblib'),
            policy_fingerprints=fingerprints, frozen_before_certification_and_test=True))
    ce, _=perform('certification', 24, counts['certification'], 'mixture', models=(paired, absolute))
    cert=certificate(ce, protocol); write(folder/'certificate.json', cert)
    tests=[]
    for stage_id, domain, n in ((25,'nominal',counts['test_per_domain']), (26,'joint_shift',counts['test_per_domain']), (27,'out_of_bounds',counts['stress'])):
        name='test_'+domain
        frame, data=perform(name, stage_id, n, domain, models=(paired, absolute), is_test=True); tests.append(frame)
        coverage={m:paired_coverage_report(paired, data['pre'], data['cost'], m) for m in METHODS}
        coverage.update({m:coverage_report(absolute, data['pre'], data['cost'], m) for m in ('hgb','gp')})
        write(folder/(name+'_coverage.json'), coverage)
    pd.concat(tests, ignore_index=True).to_csv(folder/'test_outcomes.csv', index=False)
    check_sources(protocol)
    done=dict(complete=True, run=run, elapsed_seconds=time.time()-tic, protocol_sha256=sha(out/'protocol.json'),
        certified_policy_names=cert['certified_policy_names'],
        files={p.name:sha(p) for p in folder.iterdir() if p.is_file() and p.name != 'complete.json'})
    write(folder/'complete.json', done)
    print(json.dumps(dict(run=run, complete=True, seconds=done['elapsed_seconds'])), flush=True)
    return done


def summarize(out):
    out=Path(out); protocol=json.loads((out/'protocol.json').read_text()); check_sources(protocol)
    frames=[pd.read_csv(out/f'run_{r}'/'test_outcomes.csv') for r in protocol['config']['runs']]
    df=pd.concat(frames, ignore_index=True); df.to_csv(out/'test_outcomes.csv', index=False)
    df['population']=np.where(df.domain == 'out_of_bounds', 'stress', 'known')
    summary=[]
    for (population, policy), g in df.groupby(['population','policy']):
        summary.append(dict(population=population, policy=policy, parents=len(g), started=int(g.started.sum()),
            completed=int(g.completed.sum()), failed=int(g.failed.sum()), mean_loss=float(g.loss.mean()),
            aborts=int((g.outcome == 'safe_abort').sum()), mean_guards=float(g.guard_checks.mean()),
            actual_reapproaches=int(g.actual_reapproaches.sum())))
    pd.DataFrame(summary).to_csv(out/'pooled_metrics.csv', index=False)
    write(out/'completion.json', dict(complete=True, runs=protocol['config']['runs'],
        independent_test_parents=int(df[['run','parent']].drop_duplicates().shape[0]), policy_rows=len(df),
        clock=CONFIG['clock'], real_hardware=False, protocol_sha256=sha(out/'protocol.json'),
        files={'test_outcomes.csv':sha(out/'test_outcomes.csv'), 'pooled_metrics.csv':sha(out/'pooled_metrics.csv')}))
    return summary


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--out', required=True); parser.add_argument('--workers', type=int, default=3)
    parser.add_argument('--smoke', action='store_true'); args=parser.parse_args()
    protocol=freeze(args.out, args.smoke)
    with ProcessPoolExecutor(max_workers=min(args.workers, len(protocol['config']['runs']))) as pool:
        for future in as_completed([pool.submit(run_one, args.out, r) for r in protocol['config']['runs']]): future.result()
    print(json.dumps(summarize(args.out)), flush=True)


if __name__ == '__main__':
    main()
