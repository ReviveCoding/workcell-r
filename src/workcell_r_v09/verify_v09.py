#!/usr/bin/env python3
"""Read-only verification of saved Workcell-R v0.9 experimental artifacts.

Only a new verification report is written. This program neither trains policies nor
reruns a controller. Statistical calculations are independently expressed here;
the production certification and summary functions are not imported. Parent
identities remain int64 throughout, including when they exceed 2**53.
"""
from __future__ import annotations

import os
for _name in ('OMP_NUM_THREADS', 'OPENBLAS_NUM_THREADS', 'MKL_NUM_THREADS', 'NUMEXPR_NUM_THREADS'):
    os.environ.setdefault(_name, '1')
import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
import hashlib
import json
import math
from pathlib import Path
import sys
import time
import traceback
sys.dont_write_bytecode = True

import joblib
import numpy as np
import pandas as pd
from scipy.stats import beta, binom

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent
TOL = 1e-10
BASELINE_ARCHIVE_SHA256 = '3ab6bfb4c2754c1536b00ffc3cca43f1ee6356b98f6688b92c32bacf770382fb'
ASSUMPTIONS = ('policies_frozen_before_certification', 'groups_frozen_before_certification',
               'calibration_units_independent', 'future_population_matches_certification')
STAGES = (('train', 11, 'train', 'mixture'), ('calibration', 12, 'calibration', 'mixture'),
          ('selection', 13, 'selection', 'mixture'), ('certification', 14, 'certification', 'mixture'),
          ('test_nominal', 21, 'test_per_domain', 'nominal'),
          ('test_joint_shift', 22, 'test_per_domain', 'joint_shift'),
          ('test_out_of_bounds', 23, 'stress', 'out_of_bounds'))


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def read_json(path):
    return json.loads(Path(path).read_text())


def read_csv(path):
    return pd.read_csv(path, dtype={'parent': 'int64'}, float_precision='round_trip')


def plain(value):
    if isinstance(value, dict):
        return {str(k): plain(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    if isinstance(value, np.ndarray):
        return plain(value.tolist())
    if isinstance(value, (np.integer, np.bool_)):
        return value.item()
    if isinstance(value, (float, np.floating)):
        return float(value) if math.isfinite(value) else None
    if isinstance(value, Path):
        return str(value)
    return value


def seed_for(namespace, run, stage, index):
    raw = np.random.SeedSequence([*namespace, int(run), int(stage), int(index)]).generate_state(2, dtype=np.uint32)
    return (int(raw[0]) << 31) ^ int(raw[1])


class Verifier:
    def __init__(self, out):
        self.out = Path(out).resolve()
        self.failures = []
        self.checks = Counter()
        self.sections = []
        self.details = {}
        self.max_numeric_error = 0.
        self.missing = []
        self.stage_ids = {}
        self.frames = {}
        self.arrays = {}
        self.models = {}
        self.selected = {}
        self.sources_ok = True

    def check(self, condition, label, detail=None):
        self.checks[label.split(':', 1)[0]] += 1
        if not bool(condition):
            self.failures.append({'check': label, 'detail': plain(detail)})
        return bool(condition)

    def equal(self, actual, expected, label, tolerance=TOL):
        if isinstance(expected, dict):
            if not self.check(isinstance(actual, dict), label + ':object'):
                return
            for key, value in expected.items():
                if self.check(key in actual, label + ':key:' + str(key)):
                    self.equal(actual[key], value, label + '.' + str(key), tolerance)
            return
        if isinstance(expected, (tuple, list)):
            if not self.check(isinstance(actual, (tuple, list)) and len(actual) == len(expected), label + ':length'):
                return
            for i, (a, e) in enumerate(zip(actual, expected)):
                self.equal(a, e, label + '[' + str(i) + ']', tolerance)
            return
        if expected is None or (isinstance(expected, float) and math.isnan(expected)):
            self.check(actual is None or (isinstance(actual, (float, np.floating)) and math.isnan(actual)), label, actual)
        elif isinstance(expected, (bool, np.bool_)):
            self.check(isinstance(actual, (bool, np.bool_)) and bool(actual) == bool(expected), label, {'actual': actual, 'expected': expected})
        elif isinstance(expected, (int, np.integer)):
            self.check(actual == expected, label, {'actual': actual, 'expected': expected})
        elif isinstance(expected, (float, np.floating)):
            try:
                error = abs(float(actual) - float(expected))
            except (TypeError, ValueError):
                error = math.inf
            if math.isfinite(error):
                self.max_numeric_error = max(self.max_numeric_error, error)
            self.check(error <= tolerance, label, {'actual': actual, 'expected': expected, 'absolute_error': error})
        else:
            self.check(actual == expected, label, {'actual': actual, 'expected': expected})

    def array(self, actual, expected, label, tolerance=TOL):
        a, e = np.asarray(actual), np.asarray(expected)
        if not self.check(a.shape == e.shape, label + ':shape', {'actual': a.shape, 'expected': e.shape}):
            return
        if np.issubdtype(a.dtype, np.integer) and np.issubdtype(e.dtype, np.integer):
            self.check(np.array_equal(a, e), label + ':exact_integer_values')
        elif np.issubdtype(a.dtype, np.number) and np.issubdtype(e.dtype, np.number):
            finite = np.isfinite(a) & np.isfinite(e)
            error = float(np.max(np.abs(a[finite] - e[finite]), initial=0.))
            self.max_numeric_error = max(self.max_numeric_error, error)
            self.check(np.allclose(a, e, rtol=0, atol=tolerance, equal_nan=True), label + ':numeric_values', {'maximum_error': error})
        else:
            self.check(np.array_equal(a, e), label + ':exact_values')

    def require(self, path):
        path = Path(path)
        if not path.is_file():
            self.missing.append(str(path))
            self.check(False, 'required_file:' + path.name, str(path))
            raise FileNotFoundError(path)
        return path

    def hashes(self, directory, records, label):
        for name, expected in records.items():
            path = Path(directory) / name
            if self.check(path.is_file(), label + ':exists:' + name):
                self.equal(digest(path), expected, label + ':sha256:' + name)

    @contextmanager
    def section(self, name):
        before = len(self.failures)
        start = time.time()
        try:
            yield
        except Exception as error:
            self.failures.append({'check': name + ':exception', 'detail': type(error).__name__ + ': ' + str(error),
                                  'traceback': traceback.format_exc(limit=4)})
        self.sections.append({'section': name, 'passed': len(self.failures) == before,
                              'elapsed_seconds': time.time() - start, 'failures': len(self.failures) - before})

    def compare_frames(self, actual, expected, keys, label, columns=None):
        if not self.check(not actual.duplicated(keys).any() and not expected.duplicated(keys).any(), label + ':unique_keys'):
            return
        a = actual.sort_values(keys).reset_index(drop=True)
        e = expected.sort_values(keys).reset_index(drop=True)
        if not self.check(len(a) == len(e), label + ':row_count', {'actual': len(a), 'expected': len(e)}):
            return
        for column in columns or list(e.columns):
            if not self.check(column in a.columns, label + ':column:' + column):
                continue
            x, y = a[column], e[column]
            if pd.api.types.is_numeric_dtype(x.dtype) and pd.api.types.is_numeric_dtype(y.dtype):
                self.array(x.to_numpy(), y.to_numpy(), label + ':' + column)
            else:
                self.array(x.fillna('<NA>').to_numpy(), y.fillna('<NA>').to_numpy(), label + ':' + column)


def check_sources(v, protocol):
    with v.section('source_and_baseline_hashes'):
        for name, expected in protocol['sources'].items():
            current = ROOT / name
            okay = current.is_file() and digest(current) == expected
            v.check(okay, 'source_hash:' + name)
            v.sources_ok &= okay
            snapshot = v.out / 'source_snapshot' / name
            if snapshot.exists():
                v.equal(digest(snapshot), expected, 'source_snapshot:' + name)
        manifest_path = WORKSPACE / 'workcell_r_v08/MANIFEST.json'
        manifest = read_json(v.require(manifest_path))
        v.equal(digest(manifest_path), protocol['old_manifest_sha256'], 'baseline:manifest_hash')
        for row in manifest['files']:
            path = WORKSPACE / row['path']
            if v.check(path.is_file(), 'baseline:exists:' + row['path']):
                v.equal(path.stat().st_size, row['bytes'], 'baseline:bytes:' + row['path'])
                v.equal(digest(path), row['sha256'], 'baseline:sha256:' + row['path'])
        archive = v.require(WORKSPACE / 'Workcell_R_v08_Experiments_2026-11-25.zip')
        v.equal(digest(archive), BASELINE_ARCHIVE_SHA256, 'baseline:archive_hash')
        v.equal(protocol['baseline_archive_sha256'], BASELINE_ARCHIVE_SHA256, 'baseline:registered_archive_hash')
        recorded = read_json(v.require(v.out / 'baseline_preservation.json'))
        v.equal(recorded, {'checked_files': len(manifest['files']), 'failures': [], 'passed': True,
                          'manifest_sha256': digest(manifest_path), 'archive_sha256': BASELINE_ARCHIVE_SHA256}, 'baseline:recorded_check')
        v.details['baseline_files_rehashed'] = len(manifest['files'])


def check_rows(v, frame, label, cfg=None):
    outcomes = {'completed', 'deferred', 'safe_abort', 'failed'}
    v.check(set(frame.outcome).issubset(outcomes), label + ':terminal_partition_names')
    v.array(frame.completed.astype(bool), frame.outcome.eq('completed'), label + ':completed_flag')
    v.array(frame.failed.astype(bool), frame.outcome.eq('failed'), label + ':failed_flag')
    v.check(not (frame.failed.astype(bool) & ~frame.started.astype(bool)).any(), label + ':no_failure_without_execution')
    v.check(frame.loc[frame.outcome.eq('deferred'), 'started'].eq(False).all(), label + ':deferred_never_started')
    v.check(frame.loc[frame.outcome.isin(['completed', 'safe_abort', 'failed']), 'started'].eq(True).all(), label + ':active_terminal_started')
    v.check(frame.loc[frame.outcome.eq('safe_abort'), 'aborted'].eq(True).all(), label + ':safe_abort_history')
    v.check(np.isfinite(frame.loss).all() and np.isfinite(frame.minimum_margin).all(), label + ':finite_cost_and_clearance')
    v.check(frame.loc[~frame.failed.astype(bool), 'minimum_margin'].ge(-TOL).all(), label + ':nonfailure_margin')
    v.check(frame.loc[frame.failed.astype(bool), 'minimum_margin'].lt(0.).all(), label + ':failure_margin')
    terminal = {'failed': 20., 'deferred': 1., 'safe_abort': 1.1, 'completed': 0.}
    if cfg:
        terminal = {key: cfg['loss'][key] for key in terminal}
    expected = frame.outcome.map(terminal) + .005 * frame.observations_used + .001 * frame.guard_checks + frame.query_cost
    v.array(frame.loss, expected, label + ':exact_cost_accounting')
    for column in ['observations_used', 'guard_checks']:
        values = frame[column].to_numpy(float)
        v.check(np.isfinite(values).all() and np.all(values >= 0) and np.all(values == np.floor(values)), label + ':nonnegative_integer:' + column)
    if not cfg:
        return
    v.check(frame.observations_used.le(104).all() and frame.guard_checks.le(64).all(), label + ':registered_count_bounds')
    v.check(frame.loss.between(*cfg['loss_support']).all(), label + ':registered_loss_support')
    v.check(frame.query_action.eq(0).all() and frame.query_cost.eq(0).all(), label + ':registered_reuse_action')
    v.check(frame.compute_watchdogs.eq(0).all(), label + ':conditional_clock_no_host_branch')
    if 'selector_watchdog_triggered' in frame:
        v.check(not frame.selector_watchdog_triggered.eq(True).any(), label + ':conditional_selector_no_host_branch')
    v.array(frame.reserved_compute_seconds, frame.guard_checks * cfg['controller_reservation_s'], label + ':charged_compute_reservations')
    complete = frame[frame.completed.astype(bool)]
    v.check(complete.task_end.le(complete.deadline + TOL).all(), label + ':completion_deadline')
    recovered = complete[complete.aborted.astype(bool)]
    v.check(recovered.retries.ge(1).all() and recovered.attempts.ge(2).all(), label + ':completion_after_retry_preserves_abort_history')
    aborted = frame[frame.aborted.astype(bool)]
    v.array(aborted.applied_at - aborted.abort_at, aborted.actual_control_delay_s, label + ':actual_abort_delay')
    v.check(aborted.returned_home_at.ge(aborted.applied_at).all(), label + ':physical_return_after_actuation')
    for column in ('case', 'domain', 'obstacle_path_sha256'):
        v.check(frame.groupby('parent')[column].nunique(dropna=False).eq(1).all(), label + ':paired_parent_' + column)


def check_stage(v, run, stage, code, count, domain, protocol):
    cfg = protocol['config']
    folder = v.out / f'run_{run}'
    label = f'stage:{run}:{stage}'
    frame = read_csv(v.require(folder / (stage + '.csv')))
    with np.load(v.require(folder / (stage + '.npz')), allow_pickle=False) as data:
        arrays = {key: data[key].copy() for key in data.files}
    v.frames[(run, stage)] = frame
    v.arrays[(run, stage)] = arrays
    ids = arrays['parent']
    v.check(ids.dtype == np.dtype('int64'), label + ':NPZ_int64_parent')
    expected_ids = np.asarray([seed_for(cfg['seed_namespace'], run, code, i) for i in range(count)], dtype=np.int64)
    v.array(ids, expected_ids, label + ':predeclared_parent_ids')
    v.check(len(np.unique(ids)) == count, label + ':independent_parent_identity_count')
    v.stage_ids[(run, stage)] = set(map(int, ids))
    small = stage in ('train', 'calibration')
    arms = cfg['selector_arms'] if small else list(protocol['arm_specs'])
    policies = arms + ['always_defer'] + ([] if small else ['learned_hgb', 'learned_gp'])
    v.check(len(frame) == count * len(policies), label + ':policy_row_count')
    v.check(frame.parent.dtype == np.dtype('int64'), label + ':CSV_int64_parent')
    v.check(not frame.duplicated(['parent', 'policy']).any(), label + ':unique_parent_policy')
    v.check(set(map(int, frame.parent)) == set(map(int, ids)), label + ':CSV_NPZ_parent_match')
    v.check(set(frame.policy) == set(policies), label + ':fixed_policy_roster')
    v.check(frame.groupby('parent').policy.nunique().eq(len(policies)).all(), label + ':all_policies_per_parent')
    v.check(frame.run.eq(run).all() and frame.stage.eq(stage).all(), label + ':run_stage_labels')
    parent_frame = frame.drop_duplicates('parent').set_index('parent').loc[ids]
    if domain == 'mixture':
        rng = np.random.default_rng(np.random.SeedSequence([*cfg['seed_namespace'], run, code, 999]))
        expected_domain = np.where(rng.random(count) < .5, 'nominal', 'joint_shift')
    else:
        expected_domain = np.repeat(domain, count)
    v.array(parent_frame.domain.to_numpy(), expected_domain, label + ':predeclared_domain_draws')
    v.check(parent_frame['case'].isin(range(len(cfg['case_names']))).all(), label + ':case_support')
    v.check(arrays['pre'].shape == (count, len(protocol['features'])) and np.isfinite(arrays['pre']).all(), label + ':observed_feature_matrix')
    costs = frame.pivot(index='parent', columns='policy', values='loss').reindex(index=ids, columns=cfg['selector_arms']).to_numpy()
    v.array(arrays['cost'], costs, label + ':counterfactual_cost_target_alignment')
    check_rows(v, frame, label, cfg)
    timing_keys = ('timing_parent', 'timing_arm', 'timing_at', 'timing_seconds', 'timing_arm_names')
    if all(key in arrays for key in timing_keys):
        v.array(arrays['timing_arm_names'], np.asarray(arms), label + ':timing_arm_roster')
        lengths = [len(arrays[key]) for key in timing_keys[:4]]
        v.check(len(set(lengths)) == 1, label + ':timing_array_lengths')
        v.check(arrays['timing_parent'].dtype == np.dtype('int64'), label + ':timing_parent_int64')
        v.check(set(map(int, arrays['timing_parent'])).issubset(set(map(int, ids))), label + ':timing_parent_membership')
        v.check(np.all(arrays['timing_arm'] < len(arms)), label + ':timing_arm_indices')
        v.check(np.isfinite(arrays['timing_seconds']).all() and np.all(arrays['timing_seconds'] >= 0), label + ':finite_nonnegative_timings')
        time_frame = pd.DataFrame({key.removeprefix('timing_'): arrays[key] for key in timing_keys[:4]})
        records = []
        for (parent, arm), group in time_frame.groupby(['parent', 'arm'], sort=False):
            values = group.seconds.to_numpy()
            v.check(np.all(np.diff(group['at'].to_numpy()) >= -TOL), label + ':decision_time_order')
            records.append({'parent': int(parent), 'policy': arms[int(arm)], 'guard_checks': len(values),
                            'compute_seconds_sum': float(values.sum()), 'compute_p50_s': float(np.quantile(values, .5)),
                            'compute_p95_s': float(np.quantile(values, .95)), 'compute_max_s': float(values.max()),
                            'measured_over_budget_events': int((values > cfg['controller_reservation_s']).sum())})
        expected = pd.DataFrame(records)
        physical = frame[frame.policy.isin(arms)]
        if len(expected):
            indexed = expected.set_index(['parent', 'policy']).reindex(pd.MultiIndex.from_frame(physical[['parent', 'policy']])).fillna(0).reset_index()
            v.compare_frames(physical, indexed, ['parent', 'policy'], label + ':decision_time_distribution')
    else:
        v.check(False, label + ':full_decision_timing_arrays_present')
    return frame, arrays


def cost_test(values, bounds, limit, level):
    values = np.asarray(values, dtype=float)
    n = len(values)
    lo, hi = map(float, bounds)
    mean = float(values.mean())
    variance = float(values.var(ddof=1)) if n > 1 else 0.
    if n < 2:
        upper = hi
        probability = 1.
    else:
        log_term = math.log(2. / level)
        upper = min(hi, mean + math.sqrt(2. * variance * log_term / n) + 7. * (hi - lo) * log_term / (3. * (n - 1)))
        gap = limit - mean
        probability = 1.
        if gap > 0:
            a = math.sqrt(2. * variance / n)
            b = 7. * (hi - lo) / (3. * (n - 1))
            root = 2. * gap / (math.sqrt(a * a + 4. * b * gap) + a)
            probability = min(1., 2. * math.exp(-root * root))
            probability = float(np.nextafter(probability, 1.))
    return {'n_parents': n, 'mean': mean, 'sample_variance': variance,
            'predeclared_support': [lo, hi], 'null_mean_at_least': float(limit),
            'upper_bound_at_policy_level': upper, 'policy_test_level': level,
            'p_value': probability, 'passes_at_policy_level': bool(upper < limit)}


def recompute_certificate(frame, cfg, comparator):
    names = cfg['certificate_candidates']
    parent = frame.drop_duplicates('parent').set_index('parent').sort_index()
    def pivot(field, columns):
        return frame.pivot(index='parent', columns='policy', values=field).reindex(index=parent.index, columns=columns).to_numpy()
    alpha = cfg['certificate']['alpha']
    delta = cfg['certificate']['family_delta_all_runs'] / len(cfg['runs'])
    level = delta / len(names)
    minimum = cfg['certificate'].get('min_executions', 1)
    groups = {'all': np.ones(len(parent), dtype=bool)}
    for domain in cfg['known_domains']:
        groups[domain] = parent.domain.eq(domain).to_numpy()
    for index, case in enumerate(cfg['case_names']):
        groups[case] = parent['case'].eq(index).to_numpy()
        for domain in cfg['known_domains']:
            groups[domain + '__' + case] = (parent.domain.eq(domain) & parent['case'].eq(index)).to_numpy()
    executions = pivot('started', names).astype(bool)
    failures = pivot('failed', names).astype(bool)
    completed = pivot('completed', names).astype(bool)
    costs = pivot('loss', names).astype(float)
    reference_completed = pivot('completed', [comparator])[:, 0].astype(bool)
    reference_costs = pivot('loss', [comparator])[:, 0].astype(float)
    policies = []
    risk_accepted, accepted = [], []
    for j, name in enumerate(names):
        group_rows = []
        for group, mask in groups.items():
            selected = mask & executions[:, j]
            n, k = int(selected.sum()), int((selected & failures[:, j]).sum())
            p = float(binom.cdf(k, n, alpha)) if n else 1.
            upper = 1. if not n or k == n else (-math.expm1(math.log(level) / n) if not k else float(beta.ppf(1. - level, k + 1, n - k)))
            enough = n >= minimum
            group_rows.append({'group': group, 'n_parents': int(mask.sum()), 'n_executed': n,
                'n_failed_executed': k, 'empirical_conditional_risk': k / n if n else None,
                'risk_upper_at_policy_level': upper, 'p_value': p, 'enough_executions': enough,
                'pass': bool(enough and p <= level and upper <= alpha)})
        wins = int((completed[:, j] & ~reference_completed).sum())
        losses = int((~completed[:, j] & reference_completed).sum())
        discordant = wins + losses
        completion_p = float(binom.sf(wins - 1, discordant, .5)) if discordant else 1.
        utility = {'completion_superiority': {'n_parents': len(parent), 'wins': wins, 'losses': losses,
                    'ties': len(parent) - discordant, 'mean_improvement': float(completed[:, j].mean() - reference_completed.mean()),
                    'p_value': completion_p},
                   'mean_cost_below_limit': cost_test(costs[:, j], cfg['loss_support'], 1., level),
                   'paired_cost_superiority': cost_test(costs[:, j] - reference_costs,
                        [cfg['loss_support'][0] - cfg['loss_support'][1], cfg['loss_support'][1] - cfg['loss_support'][0]], 0., level)}
        components = {'risk_all_groups': max(g['p_value'] if g['enough_executions'] else 1. for g in group_rows),
                      'completion_superiority': completion_p,
                      'mean_cost_below_limit': utility['mean_cost_below_limit']['p_value'],
                      'paired_cost_superiority': utility['paired_cost_superiority']['p_value']}
        unstarted = int((failures[:, j] & ~executions[:, j]).sum())
        if unstarted:
            components['observed_unstarted_failure_guard'] = 1.
        risk_pass = all(g['pass'] for g in group_rows) and not unstarted
        utility_pass = completion_p <= level and utility['mean_cost_below_limit']['passes_at_policy_level'] and utility['paired_cost_superiority']['passes_at_policy_level']
        joint_p = max(components.values())
        passed = risk_pass and utility_pass and joint_p <= level
        if risk_pass:
            risk_accepted.append(name)
        if passed:
            accepted.append(name)
        policies.append({'policy': name, 'groups': group_rows, 'component_p_values': components,
                         'joint_p_value': joint_p, 'risk_criteria_pass': bool(risk_pass),
                         'utility_criteria_pass': bool(utility_pass), 'utility_results': utility,
                         'n_failed_without_execution': unstarted, 'certified_under_declared_assumptions': bool(passed)})
    identity = json.dumps(list(map(str, parent.index)), separators=(',', ':')).encode()
    return {'claim_type': 'risk_completion_cost', 'target_conditional_risk': alpha, 'family_error_probability': delta,
            'candidate_count': len(names), 'policy_test_level': level, 'group_count': len(groups),
            'minimum_executions': minimum, 'zero_failure_execution_requirement': int(math.ceil(math.log(level) / math.log1p(-alpha))),
            'parent_episodes': len(parent), 'unique_independent_unit_ids': True,
            'assumptions': {name: True for name in ASSUMPTIONS}, 'assumptions_satisfied': True,
            'unit_id_sha256': hashlib.sha256(identity).hexdigest(), 'comparator_name': comparator,
            'policies': policies, 'risk_certified_policy_names': risk_accepted, 'certified_policy_names': accepted,
            'clock_condition': cfg['main_clock']}


def check_model_and_freezes(v, run, protocol):
    cfg = protocol['config']
    folder = v.out / f'run_{run}'
    model_freeze = read_json(v.require(folder / 'model_freeze.json'))
    selected_freeze = read_json(v.require(folder / 'selection_freeze.json'))
    complete = read_json(v.require(folder / 'complete.json'))
    model_path = v.require(folder / 'selectors.joblib')
    v.equal(digest(model_path), model_freeze['model_sha256'], f'model:{run}:hash')
    v.equal(model_freeze['sources'], protocol['sources'], f'model:{run}:frozen_sources')
    v.equal(digest(folder / 'selection.npz'), model_freeze['selection_data_sha256'], f'model:{run}:selection_data_hash')
    selection = v.frames[(run, 'selection')]
    means = selection.groupby('policy').agg(completed=('completed', 'mean'), loss=('loss', 'mean'))
    comparator = means.loc[cfg['comparator_candidates']].sort_values(['completed', 'loss'], ascending=[False, True]).index[0]
    ranking = means.loc[cfg['certificate_candidates']].sort_values(['loss', 'completed'], ascending=[True, False]).index.tolist()
    v.equal(model_freeze['comparator'], comparator, f'model:{run}:precertification_comparator')
    v.equal(model_freeze['candidate_ranking'], ranking, f'model:{run}:precertification_ranking')
    certificate = read_json(v.require(folder / 'certificate.json'))
    recomputed = recompute_certificate(v.frames[(run, 'certification')], cfg, comparator)
    v.equal(certificate, recomputed, f'certificate:{run}')
    accepted = recomputed['certified_policy_names']
    selected = next((name for name in ranking if name in accepted), 'always_defer')
    v.selected[run] = selected
    v.equal(selected_freeze, {'selected_policy': selected, 'certificate_sha256': digest(folder / 'certificate.json'),
                             'model_sha256': digest(model_path), 'comparator': comparator,
                             'candidate_ranking': ranking, 'test_generated_yet': False}, f'selection_freeze:{run}')
    v.check(protocol['registered_unix'] <= model_freeze['created_unix'] <= selected_freeze['created_unix'], f'freeze_order:{run}:recorded_timestamps')
    v.equal(complete, {'run': run, 'status': 'complete', 'selected_policy': selected, 'comparator': comparator,
                       'protocol_sha256': digest(v.out / 'protocol.json'),
                       'unique_main_parents': sum(cfg['counts'][key] for key in ('train', 'calibration', 'selection', 'certification', 'stress')) + 2 * cfg['counts']['test_per_domain']}, f'complete:{run}')
    required = {stage + suffix for stage, *_ in STAGES for suffix in ('.csv', '.npz')}
    required.update(stage + suffix for stage, *_ in STAGES if stage.startswith('test_') for suffix in ('_audits.json', '_traces.json'))
    required.update(('selectors.joblib', 'model_freeze.json', 'selection_freeze.json', 'certificate.json', 'cost_calibration.json'))
    v.check(required.issubset(complete['files']), f'complete:{run}:all_required_files_recorded')
    v.hashes(folder, complete['files'], f'run_hash:{run}')
    if not v.sources_ok:
        v.check(False, f'model:{run}:prediction_replay_blocked_by_source_mismatch')
        return
    model = joblib.load(model_path)
    v.models[run] = model
    v.equal(list(model.arms), cfg['selector_arms'], f'model:{run}:arm_roster')
    v.equal(model.feature_dimension, len(protocol['features']), f'model:{run}:feature_dimension')
    v.equal(model.gp_uncertainty_weight, .25, f'model:{run}:fixed_acquisition_weight')
    calibration = v.arrays[(run, 'calibration')]
    prediction = model.predict(calibration['pre'])
    scale = np.maximum(prediction['gp_std'], .05)
    scores = np.max((calibration['cost'] - prediction['gp_mean']) / scale, axis=1)
    rank = int(math.ceil((len(scores) + 1) * .9))
    q = float(np.sort(scores)[rank - 1]) if rank <= len(scores) else math.inf
    envelope = {'coverage_target': .9, 'n': len(scores), 'rank': rank, 'q': q if math.isfinite(q) else None,
                'calibration_empirical_joint_coverage': float(np.all(calibration['cost'] <= prediction['gp_mean'] + q * scale + 1e-12, axis=1).mean()),
                'used_to_change_policy_weight': False}
    v.equal(read_json(folder / 'cost_calibration.json'), envelope, f'calibration:{run}:recomputed')
    v.equal(plain(model.calibration), envelope, f'calibration:{run}:stored_model')
    count = 0
    for stage, *_ in STAGES[2:]:
        arrays = v.arrays[(run, stage)]
        frame = v.frames[(run, stage)]
        predictions = model.predict(arrays['pre'])
        indexed = frame.set_index(['parent', 'policy'], verify_integrity=True)
        for method in ('hgb', 'gp'):
            learned = indexed.xs('learned_' + method, level='policy').loc[arrays['parent']]
            choices = predictions[method + '_action']
            names = np.asarray([*model.arms, 'defer'])[choices]
            v.array(learned.selected_configuration.to_numpy(), names, f'selector:{run}:{stage}:{method}:replayed_choices')
            keys = pd.MultiIndex.from_arrays([arrays['parent'], np.where(names == 'defer', 'always_defer', names)], names=['parent', 'policy'])
            chosen = indexed.reindex(keys).reset_index()
            copied = learned.reset_index()
            ignored = {'policy', 'measured_selector_seconds', 'selector_budget_seconds', 'selector_overrun', 'selector_watchdog_triggered'}
            columns = [column for column in frame.columns if column not in ignored]
            v.compare_frames(copied, chosen, ['parent'], f'selector:{run}:{stage}:{method}:selected_physical_rows', columns)
            v.array(learned.selector_overrun.astype(bool), learned.measured_selector_seconds > cfg['selector_reservation_s'], f'selector:{run}:{stage}:{method}:measured_overrun_flag')
            v.array(learned.selector_budget_seconds, np.repeat(cfg['selector_reservation_s'], len(learned)), f'selector:{run}:{stage}:{method}:fixed_budget')
            count += len(learned)
    v.details.setdefault('selector_predictions_recomputed', {})[str(run)] = count


def metric_frame(frame, keys):
    records = []
    for key, group in frame.groupby(keys, sort=False):
        key = key if isinstance(key, tuple) else (key,)
        n, started, failed = len(group), int(group.started.sum()), int(group.failed.sum())
        records.append({**dict(zip(keys, key)), 'n': n, 'started': started, 'failed': failed,
                        'failure_all': failed / n, 'failure_started': failed / started if started else None,
                        'completed': int(group.completed.sum()), 'completion_rate': float(group.completed.mean()),
                        'safe_abort': int(group.outcome.eq('safe_abort').sum()), 'deferred': int(group.outcome.eq('deferred').sum()),
                        'loss': float(group.loss.mean()), 'observations_used': float(group.observations_used.mean()),
                        'retries': float(group.retries.mean()), 'home_wait_s': float(group.home_wait_s.mean()),
                        'measured_over_budget_events': float(group.measured_over_budget_events.sum()),
                        'minimum_margin': float(group.minimum_margin.min())})
    return pd.DataFrame(records)


def check_aggregates(v, protocol):
    cfg = protocol['config']
    frames, chosen = [], []
    for run in cfg['runs']:
        for domain in ('nominal', 'joint_shift', 'out_of_bounds'):
            frame = v.frames[(run, 'test_' + domain)]
            frames.append(frame)
            selected = v.selected[run]
            chosen.append(frame[frame.policy.eq(selected)].assign(selected_policy=selected))
    full, registered = pd.concat(frames, ignore_index=True), pd.concat(chosen, ignore_index=True)
    v.compare_frames(read_csv(v.require(v.out / 'test_outcomes.csv')), full, ['run', 'parent', 'policy'], 'aggregate:test_raw')
    v.compare_frames(read_csv(v.require(v.out / 'registered_policy_outcomes.csv')), registered, ['run', 'parent', 'policy'], 'aggregate:registered_raw')
    definitions = [('pooled_metrics.csv', full, ['domain', 'policy']), ('metrics_by_run.csv', full, ['run', 'domain', 'policy']),
                   ('case_metrics.csv', full, ['domain', 'case', 'policy']), ('registered_metrics.csv', registered, ['domain', 'selected_policy'])]
    for filename, frame, keys in definitions:
        v.compare_frames(read_csv(v.require(v.out / filename)), metric_frame(frame, keys), keys, 'aggregate:' + filename)
    comparisons = read_csv(v.require(v.out / 'paired_comparisons.csv'))
    contrasts = [('joint_fixed', 'timed_speed'), ('joint_adaptive', 'joint_fixed'), ('joint_adaptive', 'joint_independent_map'),
                 ('wait_distance', 'joint_adaptive'), ('wait_forecast', 'wait_distance'), ('wait_slow', 'wait_forecast'),
                 ('wait_retry', 'wait_slow'), ('robust_wait_retry', 'wait_retry'), ('learned_hgb', 'wait_retry'), ('learned_gp', 'learned_hgb')]
    expected = []
    for domain, group in full.groupby('domain'):
        for field in ('completed', 'failed', 'loss'):
            pivot = group.pivot(index=['run', 'parent'], columns='policy', values=field).astype(float)
            for left, right in contrasts:
                expected.append({'domain': domain, 'left': left, 'right': right, 'metric': field,
                                 'mean_difference': float((pivot[left] - pivot[right]).mean())})
    v.compare_frames(comparisons, pd.DataFrame(expected), ['domain', 'left', 'right', 'metric'], 'paired:means')
    v.check(np.isfinite(comparisons[['ci95_low', 'ci95_high']]).all().all() and comparisons.ci95_low.le(comparisons.ci95_high).all(), 'paired:interval_endpoints_ordered_and_finite')
    v.details['bootstrap_interval_endpoint_regeneration'] = 'not performed; paired sample means and endpoint ordering checked'
    done = read_json(v.require(v.out / 'completion.json'))
    v.equal(done, {'complete': True, 'test_parent_count': int(full.parent.nunique()), 'test_policy_rows': len(full),
                   'registered_runs': cfg['runs'], 'policies': sorted(full.policy.unique()), 'baseline_preservation': {'passed': True, 'failures': []}}, 'aggregate:completion')
    v.details['main_test_parents'] = int(full.parent.nunique())
    v.details['main_test_policy_rows'] = len(full)


def extend_linear(trajectory, end):
    from workcell_r_v08.physics import PiecewiseTrajectory
    if end <= trajectory.knots[-1] + TOL:
        return trajectory
    duration = end - trajectory.knots[-1]
    return PiecewiseTrajectory(np.r_[trajectory.knots, end],
        np.vstack([trajectory.positions, trajectory.positions[-1] + trajectory.velocities[-1] * duration]),
        np.vstack([trajectory.velocities, trajectory.velocities[-1]]),
        np.vstack([trajectory.accelerations, np.zeros(3)]))


def check_trace(v, saved, row, label, *, conditional=True, episode=None):
    from workcell_r_v08.physics import PiecewiseTrajectory
    from workcell_r_v08.audit_checks import independent_clearance
    cfg = saved['config']
    events = saved['trace']
    times = np.asarray(saved['compute_times_s'], float)
    v.equal(len(events), int(row['guard_checks']), label + ':guard_count')
    v.array(times, np.asarray([event['compute_s'] for event in events]), label + ':compute_receipt_alignment')
    v.equal(float(times.sum()), float(row['compute_seconds_sum']), label + ':compute_sum')
    v.check(np.all(np.diff([event['at'] for event in events]) >= -TOL), label + ':chronology')
    used = set()
    for i, event in enumerate(events):
        at = event['at']
        sub = label + ':event:' + str(i)
        v.equal(event['released_at'] - at, cfg['planning_budget_s'], sub + ':reservation')
        v.equal(event['result_available_at'] - at, event['compute_s'], sub + ':measured_completion_timestamp')
        v.equal(event['compute_overrun'], event['compute_s'] > cfg['planning_budget_s'], sub + ':overrun')
        v.equal(event['watchdog_triggered'], bool(event['compute_overrun'] and not conditional), sub + ':watchdog')
        v.equal(event['result_discarded'], bool(event['compute_overrun'] and not conditional), sub + ':discarded_result')
        if event.get('available_at') is not None:
            v.check(event['captured_at'] <= event['available_at'] <= at + TOL, sub + ':latest_capture_arrival')
        for packet in event.get('state_packets', []):
            v.check(packet['captured_at'] <= packet['available_at'] <= at + TOL, sub + ':causal_packet')
            v.check('utility-forecast' not in packet['capture_id'], sub + ':physical_state_packet')
        v.check(all('utility-forecast' not in name for name in event['used_capture_ids']), sub + ':no_forecast_used_as_observation')
        used.update(event['used_capture_ids'])
        if episode is not None:
            arrived = [packet for packet in episode.observations_for_action(0) if packet.available_at <= at + 1e-12]
            latest = max(arrived, key=lambda packet: (packet.captured_at, packet.available_at, packet.capture_id)) if arrived else None
            identity = None if latest is None or not latest.valid else latest.capture_id
            v.equal(event['capture_id'], identity, sub + ':latest_arrived_capture_identity')
    v.equal(len(used), int(row['observations_used']), label + ':distinct_observations')
    robot = PiecewiseTrajectory(saved['robot_knots'], saved['robot_positions'], saved['robot_velocities'], saved['robot_accelerations'])
    v.check(bool(cfg['enforce_compute_budget']) == (not conditional), label + ':clock_configuration')
    if row['completed']:
        position, velocity, _ = robot.state(float(row['task_end']))
        v.array(position, [0., 0., cfg['home_z']], label + ':completion_at_home', 1e-8)
        v.array(velocity, [0., 0., 0.], label + ':completion_at_rest', 1e-8)
    if episode is not None:
        obstacle = extend_linear(episode.obstacle, float(row['evaluation_end']))
        actual = independent_clearance(robot, obstacle, 0., float(row['evaluation_end']), cfg['radius'])
        v.equal(actual['minimum_margin'], float(row['minimum_margin']), label + ':independent_continuous_clearance', 1e-8)
        v.equal(actual['failed'], bool(row['failed']), label + ':independent_failure')
        recorded = row.get('first_violation')
        recorded = None if recorded is None or pd.isna(recorded) else float(recorded)
        v.equal(actual['first_violation'], recorded, label + ':independent_first_violation', 1e-7)


def check_audits(v, run, protocol):
    from workcell_r_v08.environment import generate_episode
    folder = v.out / f'run_{run}'
    count = protocol['config']['audit_parents_per_test_domain_per_run']
    arms = list(protocol['arm_specs'])
    total = 0
    for domain in ('nominal', 'joint_shift', 'out_of_bounds'):
        stage = 'test_' + domain
        frame = v.frames[(run, stage)].set_index(['parent', 'policy'], verify_integrity=True)
        arrays = v.arrays[(run, stage)]
        parents = list(map(int, arrays['parent'][:count]))
        expected_keys = {(parent, arm) for parent in parents for arm in arms}
        audits = read_json(v.require(folder / (stage + '_audits.json')))
        traces = read_json(v.require(folder / (stage + '_traces.json')))
        v.check(len(audits) == len(expected_keys) and {(item['parent'], item['policy']) for item in audits} == expected_keys, f'audits:{run}:{domain}:complete_prespecified_subset')
        v.check(len(traces) == len(expected_keys) and {(item['parent'], item['policy']) for item in traces} == expected_keys, f'traces:{run}:{domain}:complete_prespecified_subset')
        for audit in audits:
            label = f'audit_receipt:{run}:{domain}:{audit["parent"]}:{audit["policy"]}'
            v.equal(audit['passed'], True, label + ':passed')
            v.check(audit['minimum_absolute_error_m'] <= 1e-8 and audit['first_violation_absolute_error_s'] <= 1e-7, label + ':numerical_errors')
            v.equal(audit['known_domain'], domain != 'out_of_bounds', label + ':scope')
            if domain != 'out_of_bounds':
                v.equal(audit['backup_bound_violations'], 0, label + ':known_domain_bounds')
            v.equal(audit['guard_events'], int(frame.loc[(audit['parent'], audit['policy']), 'guard_checks']), label + ':guard_count')
        episodes = {parent: generate_episode(parent, domain, with_labels=False) for parent in parents}
        for trace in traces:
            parent, policy = trace['parent'], trace['policy']
            row = frame.loc[(parent, policy)].to_dict()
            v.equal(trace['run'], run, 'trace:run_label')
            v.equal(trace['stage'], stage, 'trace:stage_label')
            check_trace(v, trace, row, f'trace:{run}:{domain}:{parent}:{policy}', episode=episodes[parent])
            total += 1
    v.details.setdefault('independent_saved_trajectory_rescoring', {})[str(run)] = total


def check_splits(v, protocol):
    seen = {}
    for label, ids in v.stage_ids.items():
        duplicates = [parent for parent in ids if parent in seen]
        v.check(not duplicates, 'splits:disjoint:' + str(label), duplicates[:8])
        seen.update((parent, label) for parent in ids)
    v.details['unique_main_parent_identities'] = len(seen)
    # Development artifacts are checked only when present; no hypothetical
    # development history is inferred from their absence.
    smoke = ROOT / 'results/development_integration_smoke'
    smoke_ids = set()
    for path in sorted(smoke.glob('run_*/*.npz')):
        with np.load(path, allow_pickle=False) as data:
            smoke_ids.update(map(int, data['parent']))
    if smoke_ids and smoke.resolve() != v.out:
        v.check(not (set(seen) & smoke_ids), 'splits:development_smoke_disjoint', sorted(set(seen) & smoke_ids)[:8])
        v.details['development_smoke_parent_identities_checked'] = len(smoke_ids)


def check_diagnostics(v, path, protocol):
    path = Path(path).resolve()
    registered = read_json(v.require(path / 'diagnostic_protocol.json'))
    done = read_json(v.require(path / 'diagnostic_completion.json'))
    cfg = registered['config']
    v.equal(registered['sources'], protocol['sources'], 'diagnostics:frozen_sources')
    v.equal(registered['root_protocol']['sha256'], digest(v.out / 'protocol.json'), 'diagnostics:main_protocol_hash')
    v.equal(done['status'], 'complete', 'diagnostics:completion_status')
    v.equal(done['config'], cfg, 'diagnostics:completed_configuration')
    v.equal(done['no_final_policy_training_or_selection'], True, 'diagnostics:descriptive_scope')
    expected_counts = {'query': cfg['query_parents_per_domain'] * len(cfg['query_domains']) * 8,
                       'actuator': cfg['actuator_parents'] * 8,
                       'factors': cfg['factor_parents'] * (len(cfg['factors']) + int(cfg['include_environment_plus_actuator'])) * len(cfg['factor_query_actions']),
                       'branches': cfg['branch_pairs'] * 2 * len(cfg['branch_query_actions']),
                       'passive_pause': cfg['passive_pause_parents'] * 8}
    all_ids, total, completion_receipts = {}, 0, []
    for study, expected_count in expected_counts.items():
        frame = read_csv(v.require(path / (study + '_rows.csv')))
        complete = read_json(v.require(path / (study + '_complete.json')))
        checks = read_json(v.require(path / (study + '_checks.json')))
        summary = read_json(v.require(path / (study + '_summary.json')))
        label = 'diagnostics:' + study
        completion_receipts.append(complete)
        v.equal(complete, {'study': study, 'status': 'complete', 'rows': len(frame), 'unique_parent_ids': int(frame.parent.nunique()),
                           'source_guard_passed_before_after': True}, label + ':receipt')
        v.hashes(path, complete['artifacts'], label + ':artifact_hashes')
        v.equal(len(frame), expected_count, label + ':registered_count')
        check_rows(v, frame, label)
        v.check(frame.run.eq(cfg['run']).all(), label + ':registered_run')
        all_ids[study] = set(map(int, frame.parent))
        namespace = protocol['config']['seed_namespace']
        if study == 'query':
            for domain in cfg['query_domains']:
                expected_ids = {seed_for(namespace, cfg['run'], cfg['query_stage_codes'][domain], i)
                                for i in range(cfg['query_parents_per_domain'])}
                v.check(set(map(int, frame.loc[frame.domain.eq(domain), 'parent'])) == expected_ids,
                        label + ':predeclared_parents:' + domain)
        elif study in ('actuator', 'factors', 'passive_pause'):
            prefix = 'factor' if study == 'factors' else study
            expected_ids = {seed_for(namespace, cfg['run'], cfg[prefix + '_stage'], i)
                            for i in range(cfg[prefix + '_parents'])}
            v.check(all_ids[study] == expected_ids, label + ':predeclared_parents')
        metric_names = {'n_rows', 'n_independent_parents_in_slice', 'n_started', 'n_failed', 'n_failed_started',
                        'failure_all', 'failure_started', 'completed', 'safe_abort', 'deferred', 'loss', 'minimum_margin',
                        'mean_host_evaluation_s', 'p95_parent_max_host_guard_call_s', 'host_timing_scope'}
        for i, item in enumerate(summary):
            group = frame
            for key, value in item.items():
                if key not in metric_names:
                    group = group[group[key].eq(value)]
            n, started, failed = len(group), int(group.started.sum()), int(group.failed.sum())
            failed_started = int((group.failed & group.started).sum())
            expected = {'n_rows': n, 'n_independent_parents_in_slice': int(group.parent.nunique()),
                        'n_started': started, 'n_failed': failed, 'n_failed_started': failed_started,
                        'failure_all': failed / n, 'failure_started': failed_started / started if started else None,
                        'completed': float(group.outcome.eq('completed').mean()), 'safe_abort': float(group.outcome.eq('safe_abort').mean()),
                        'deferred': float(group.outcome.eq('deferred').mean()), 'loss': float(group.loss.mean()),
                        'minimum_margin': float(group.minimum_margin.min()), 'mean_host_evaluation_s': float(group.host_evaluation_seconds.mean()),
                        'p95_parent_max_host_guard_call_s': float(group.host_guard_max_seconds.quantile(.95))}
            v.equal(item, expected, label + ':summary:' + str(i))
        effect_fields = {'left', 'right', 'n_paired_parents', 'completion_difference', 'failure_all_difference',
                         'loss_difference', 'left_only_completion', 'right_only_completion',
                         'left_only_failure', 'right_only_failure', 'inference'}
        comparison_column = {'factors': 'factor', 'branches': 'branch'}.get(study, 'policy')
        for i, item in enumerate(checks.get('paired_effects', [])):
            group = frame
            for key, value in item.items():
                if key not in effect_fields:
                    group = group[group[key].eq(value)]
            a = group[group[comparison_column].eq(item['left'])].set_index('parent', verify_integrity=True)
            b = group[group[comparison_column].eq(item['right'])].set_index('parent', verify_integrity=True)
            v.check(set(a.index) == set(b.index), label + ':paired_effect_identity')
            b = b.loc[a.index]
            ac, bc = a.completed.to_numpy(bool), b.completed.to_numpy(bool)
            af, bf = a.failed.to_numpy(bool), b.failed.to_numpy(bool)
            expected = {'n_paired_parents': len(a), 'completion_difference': float((ac.astype(float) - bc).mean()),
                        'failure_all_difference': float((af.astype(float) - bf).mean()),
                        'loss_difference': float((a.loss - b.loss).mean()),
                        'left_only_completion': int((ac & ~bc).sum()), 'right_only_completion': int((~ac & bc).sum()),
                        'left_only_failure': int((af & ~bf).sum()), 'right_only_failure': int((~af & bf).sum())}
            v.equal(item, expected, label + ':paired_effect:' + str(i))
        if study in ('query', 'passive_pause'):
            indexed = frame.set_index(['parent', 'policy'], verify_integrity=True)
            matched = checks['matched_content_checks']
            v.equal(len(matched), 3 * frame.parent.nunique(), label + ':matched_pair_count')
            unchanged = []
            for item in matched:
                a = indexed.loc[(item['parent'], item['left'])]
                b = indexed.loc[(item['parent'], item['right'])]
                same = a.physical_path_sha256 == b.physical_path_sha256
                unchanged.append(same)
                v.equal(item['same_physical_path'], same, label + ':physical_path_equality')
                v.equal(item['same_outcome'], a.outcome == b.outcome, label + ':outcome_equality')
                v.equal(item['same_started'], bool(a.started == b.started), label + ':started_equality')
                v.check(item['same_start'] and item['common_stream_unchanged'] and item['initial_valid_packet_retained'], label + ':matched_control_receipt')
                v.equal(float(a['start']), float(b['start']), label + ':matched_start')
            if study == 'query':
                v.equal(checks['all_matched_physical_paths_equal'], all(unchanged), label + ':equality_summary')
            else:
                v.equal(checks['n_controls_with_changed_physical_path'], sum(not value for value in unchanged), label + ':changed_control_count')
        if study == 'actuator':
            for column in ('nominal_plan_sha256', 'observation_bank_sha256', 'obstacle_path_sha256'):
                v.check(frame.groupby('parent')[column].nunique().eq(1).all(), label + ':fixed_' + column)
            v.equal(checks['all_fixed_inputs_equal'], True, label + ':fixed_input_receipt')
            cells = frame[['actual_control_delay_s', 'actual_retreat_amax', 'declaration_matched_to_actual']].drop_duplicates()
            expected_cells = {(delay, acceleration, matched) for delay in cfg['actual_actuator_delays']
                              for acceleration in cfg['actual_retreat_accelerations'] for matched in (False, True)}
            v.check(set(cells.itertuples(index=False, name=None)) == expected_cells, label + ':registered_factorial_cells')
            v.check(frame.groupby('parent').size().eq(8).all(), label + ':eight_cells_per_physical_parent')
            fixed = frame[~frame.declaration_matched_to_actual]
            matched = frame[frame.declaration_matched_to_actual]
            v.check(fixed.declared_control_delay_s.eq(cfg['fixed_declared_delay']).all()
                    and fixed.declared_retreat_amax.eq(cfg['fixed_declared_retreat_acceleration']).all(), label + ':fixed_declaration')
            v.array(matched.declared_control_delay_s, matched.actual_control_delay_s, label + ':repaired_delay_declaration')
            v.array(matched.declared_retreat_amax, matched.actual_retreat_amax, label + ':repaired_brake_declaration')
            v.check(frame.nominal_plan_amax.eq(cfg['nominal_plan_acceleration']).all(), label + ':unchanged_nominal_plan_acceleration')
        if study == 'factors':
            v.equal(checks['all_required_pairing_checks_pass'], True, label + ':pairing_receipt')
            for item in checks['factor_pairing_checks']:
                v.check(all(item[key] for key in ('case_unchanged', 'query_start_times_unchanged', 'dwell_unchanged', 'map_unchanged'))
                        and (not item['unchanged_path_required'] or item['obstacle_path_unchanged']), label + ':factor_controls')
        if study == 'branches':
            v.equal(checks['all_prefixes_equal'], True, label + ':prefix_receipt')
            v.equal(len(checks['common_prefix_checks']), cfg['branch_pairs'], label + ':constructed_pair_count')
            for item in checks['common_prefix_checks']:
                v.check(item['passed'] and item['pre_features_equal'] and item['query_features_equal'] and all(q['equal'] for q in item['queries']), label + ':common_history_receipt')
                v.equal(item['actual_parent'] - item['requested_parent'], item['selection_offset'], label + ':construction_offset')
            requested = {seed_for(namespace, cfg['run'], cfg['branch_stage'], i) for i in range(cfg['branch_pairs'])}
            v.check({item['requested_parent'] for item in checks['common_prefix_checks']} == requested, label + ':registered_requested_parent_ids')
            v.check({item['actual_parent'] for item in checks['common_prefix_checks']} == all_ids[study], label + ':actual_physical_parent_ids')
            v.check(set(map(int, frame.requested_parent)) == requested, label + ':row_requested_parent_ids')
        total += len(frame)
    main_ids = set().union(*v.stage_ids.values()) if v.stage_ids else set()
    seen = set(main_ids)
    for study, ids in all_ids.items():
        v.check(not seen.intersection(ids), 'diagnostics:split_disjoint:' + study)
        seen.update(ids)
    v.equal(done['total_rows'], total, 'diagnostics:total_rows')
    v.equal(done['studies'], completion_receipts, 'diagnostics:completion_receipts')
    diagnostic_ids = set().union(*all_ids.values())
    v.details['diagnostic_rows_checked'] = total
    v.details['diagnostic_distinct_physical_parents'] = len(diagnostic_ids)
    v.details['diagnostic_parents_by_study'] = {name: len(ids) for name, ids in all_ids.items()}
    v.details['diagnostic_main_physical_parent_intersection'] = len(diagnostic_ids & main_ids)
    v.details['diagnostic_trajectory_replay'] = 'not performed; saved physical-path hashes, paired input receipts, scalar costs and summaries checked'


def check_runtime(v, path, protocol):
    path = Path(path).resolve()
    registered = read_json(v.require(path / 'protocol.json'))
    done = read_json(v.require(path / 'completion.json'))
    v.equal(done['complete'], True, 'runtime:complete')
    v.equal(done['no_population_certificate'], True, 'runtime:descriptive_scope')
    v.hashes(path, done['files'], 'runtime:artifact_hashes')
    v.equal(registered['main_protocol_sha256'], digest(v.out / 'protocol.json'), 'runtime:main_protocol')
    v.equal(registered['source_sha256'], digest(ROOT / 'runtime_study.py'), 'runtime:own_source_hash')
    run = registered['run']
    v.equal(registered['model_sha256'], digest(v.out / f'run_{run}/selectors.joblib'), 'runtime:frozen_model')
    selected = registered['selected_parent_ids']
    for domain, ids in selected.items():
        arrays = v.arrays[(run, 'test_' + domain)]
        v.equal(ids, list(map(int, arrays['parent'][:registered['parents_per_domain']])), 'runtime:prespecified_first_parents:' + domain)
        for kind, suffix in [('input_npz_sha256', '.npz'), ('counterpart_csv_sha256', '.csv')]:
            v.equal(registered[kind][domain], digest(v.out / f'run_{run}' / ('test_' + domain + suffix)), 'runtime:input_hash:' + domain + suffix)
    frame = read_csv(v.require(path / 'runtime_outcomes.csv'))
    check_rows(v, frame, 'runtime:rows')
    v.check(not frame.duplicated(['parent', 'policy']).any(), 'runtime:unique_parent_policy')
    expected_keys = {(parent, policy) for ids in selected.values() for parent in ids for policy in registered['config']['arms']}
    v.check(set(zip(frame.parent, frame.policy)) == expected_keys, 'runtime:complete_registered_policy_roster')
    v.equal(done['unique_parents'], sum(map(len, selected.values())), 'runtime:unique_parents')
    v.equal(done['policy_rows'], len(frame), 'runtime:row_count')
    replay = read_json(v.require(path / 'replay_checks.json'))
    physical = frame[frame.physical_rollout.astype(bool)]
    v.equal(replay, {'all_physical_replays_passed': True, 'physical_rollouts': len(physical), 'physical_replays': len(physical)}, 'runtime:replay_counts')
    v.equal(done['physical_rollouts'], len(physical), 'runtime:completion_physical_count')
    v.equal(len(replay['checks']), len(physical), 'runtime:receipt_count')
    for receipt in replay['checks']:
        v.equal(receipt['passed'], True, 'runtime:replay_passed')
        v.equal(receipt['exact_trajectory'], True, 'runtime:exact_trajectory_receipt')
    indexed = frame.set_index(['parent', 'policy'], verify_integrity=True)
    seen, decision_times, selector_times = set(), [], []
    with gzip.open(v.require(path / 'runtime_traces.jsonl.gz'), 'rt') as stream:
        for line in stream:
            record = json.loads(line)
            key = (record['parent'], record['policy'])
            v.check(key not in seen, 'runtime:unique_trace_receipt')
            seen.add(key)
            row = indexed.loc[key].to_dict()
            counterpart = v.frames[(run, 'test_' + record['domain'])].set_index(['parent', 'policy']).loc[key]
            for name in ('outcome', 'completed', 'failed', 'started', 'loss', 'selected_configuration'):
                v.equal(row['conditional_' + name], counterpart[name].item() if isinstance(counterpart[name], np.generic) else counterpart[name], 'runtime:paired_counterpart:' + name)
            selector_times.append(row['measured_selector_seconds'])
            if row['physical_rollout']:
                v.equal(record['replay']['passed'], True, 'runtime:trace_replay_passed')
                v.equal(record['replay']['exact_trajectory'], True, 'runtime:trace_exact_replay')
                v.equal(record['audit']['passed'], True, 'runtime:independent_audit_receipt')
                check_trace(v, record, row, 'runtime:trace:' + str(key), conditional=False)
                decision_times.extend(record['compute_times_s'])
            else:
                v.equal(row['selected_configuration'], 'defer', 'runtime:unexecuted_configuration')
                v.equal(record['trace'], [], 'runtime:deferred_trace_empty')
            v.equal(row['selector_watchdog_triggered'], bool(row['selector_overrun']), 'runtime:selector_watchdog')
            if record['policy'].startswith('learned_') and run in v.models:
                method = record['policy'].removeprefix('learned_')
                arrays = v.arrays[(run, 'test_' + record['domain'])]
                index = int(np.flatnonzero(arrays['parent'] == record['parent'])[0])
                model = v.models[run]
                choice = int(model.predict(arrays['pre'][index], method=method)[method + '_action'][0])
                if row['measured_selector_seconds'] > registered['selector_reservation_s']:
                    choice = len(model.arms)
                expected = 'defer' if choice == len(model.arms) else model.arms[choice]
                v.equal(row['selected_configuration'], expected, 'runtime:recorded_timing_selector_choice')
    v.check(seen == expected_keys, 'runtime:all_trace_receipts')
    timing = read_json(v.require(path / 'timing_summary.json'))
    for key, values in [('controller_decision_seconds', decision_times), ('selector_seconds_including_fixed_reserved_arms', selector_times)]:
        expected = {'n': len(values), 'p50': float(np.quantile(values, .5)) if values else None,
                    'p95': float(np.quantile(values, .95)) if values else None, 'max': max(values, default=None)}
        v.equal(timing[key], expected, 'runtime:timing_distribution:' + key)
    summaries = []
    for (domain, policy), group in frame.groupby(['domain', 'policy'], sort=False):
        n, started, failed = len(group), int(group.started.sum()), int(group.failed.sum())
        summaries.append({'domain': domain, 'policy': policy, 'parents': n, 'started': started, 'failed': failed,
            'failure_all': failed / n, 'failure_started': failed / started if started else None,
            'completed': int(group.completed.sum()), 'completion_rate': float(group.completed.mean()),
            'loss': float(group.loss.mean()), 'conditional_completed': int(group.conditional_completed.sum()),
            'conditional_failed': int(group.conditional_failed.sum()), 'conditional_loss': float(group.conditional_loss.mean()),
            'completion_difference': float(group.completed.mean() - group.conditional_completed.mean()),
            'failure_difference': float(group.failed.mean() - group.conditional_failed.mean()),
            'loss_difference': float((group.loss - group.conditional_loss).mean()),
            'new_failures': int((group.failed & ~group.conditional_failed).sum()),
            'prevented_failures': int((~group.failed & group.conditional_failed).sum()),
            'lost_completions': int((~group.completed & group.conditional_completed).sum()),
            'gained_completions': int((group.completed & ~group.conditional_completed).sum()),
            'selector_watchdogs': int(group.selector_watchdog_triggered.sum()),
            'controller_watchdogs': int(group.compute_watchdogs.sum()),
            'measured_selector_p50_s': float(group.measured_selector_seconds.median()),
            'measured_selector_p95_s': float(group.measured_selector_seconds.quantile(.95)),
            'measured_selector_max_s': float(group.measured_selector_seconds.max()),
            'maximum_controller_decision_s': float(group.compute_max_s.max())})
    v.compare_frames(read_csv(v.require(path / 'paired_summary.csv')), pd.DataFrame(summaries), ['domain', 'policy'], 'runtime:paired_summary')
    v.equal(timing['summary'], summaries, 'runtime:timing_embedded_summary')
    v.equal(timing['controller_watchdogs'], int(frame.compute_watchdogs.sum()), 'runtime:controller_watchdog_total')
    v.equal(timing['selector_watchdogs'], int(frame.selector_watchdog_triggered.sum()), 'runtime:selector_watchdog_total')
    v.details['runtime_replay_verification_scope'] = 'saved exact-trajectory replay receipts, frozen inputs, paired counterpart rows, selector choices under recorded timing, and causal watchdog chronology; physical replay not rerun by this verifier'


def check_slam(v, path):
    path = Path(path).resolve()
    results = path / 'results' if (path / 'results').is_dir() else path
    base = results.parent
    summary = read_json(v.require(results / 'summary.json'))
    protocol = read_json(v.require(results / 'protocol.json'))
    full_audit = results / 'verification.json'
    portable_audit = results / 'portable_verification.json'
    missing_registered = {name for name in protocol['files'] if not (base / name).is_file()}
    def permitted_external(name):
        relative = Path(name)
        return (not relative.is_absolute() and '..' not in relative.parts
                and relative.parts[:2] == ('sources', 'ORB_SLAM3'))
    # The delivered portable package intentionally omits the registered
    # external ORB-SLAM3 tree. Never use this exception for a missing project
    # source, association file, settings file, raw result, or arbitrary path.
    portable_needed = bool(missing_registered) and all(map(permitted_external, missing_registered))
    audit_path = portable_audit if portable_needed and portable_audit.is_file() else full_audit
    if not audit_path.is_file() and portable_audit.is_file():
        audit_path = portable_audit
    audit = read_json(v.require(audit_path))
    v.equal(audit['status'], 'PASS', 'slam:independent_audit_status')
    v.check(audit['checks'] > 0, 'slam:independent_audit_nonempty')
    v.equal(audit.get('available_frozen_files_unchanged'), True, 'slam:available_frozen_file_receipt')
    excluded_list = audit.get('excluded_external_source_or_binary_files', [])
    excluded = set(excluded_list)
    v.check(len(excluded_list) == len(excluded), 'slam:unique_portable_exclusions')
    v.check(excluded.issubset(protocol['files']), 'slam:exclusions_are_registered_files')
    v.check(all(map(permitted_external, excluded)), 'slam:only_external_ORB_SLAM3_exclusions')
    if audit_path == portable_audit:
        v.equal(audit.get('portable_audit_mode'), True, 'slam:portable_receipt_mode')
        v.check(missing_registered.issubset(excluded), 'slam:all_missing_files_explicitly_excluded', sorted(missing_registered - excluded))
    else:
        v.equal(audit.get('portable_audit_mode'), False, 'slam:full_receipt_mode')
        v.check(not excluded, 'slam:full_receipt_has_no_exclusions')
    eligible_exclusions = {name for name in excluded if permitted_external(name) and name in protocol['files']}
    if audit_path != portable_audit or audit.get('portable_audit_mode') is not True:
        eligible_exclusions = set()
    for name, expected in protocol['files'].items():
        if name in eligible_exclusions and not (base / name).is_file():
            continue
        v.equal(digest(v.require(base / name)), expected, 'slam:source_hash:' + name)
    reference = base / 'sources/ORB_SLAM3/evaluation/evaluate_ate_scale.py'
    if not reference.is_file():
        reference = base / 'reference_tools/evaluate_ate_scale_original.py'
    v.equal(digest(v.require(reference)), audit['reference_ate_file_sha256'], 'slam:reference_ate_file_hash')
    names = []
    for run in summary['runs']:
        name = f'{run["sequence"]}_{run["queue_policy"]}_r{run["repetition"]}'
        names.append(name)
        v.hashes(results / name, run['raw_files_sha256'], 'slam:raw_hash:' + name)
        v.equal(run['processed'] + run['dropped'], run['input_frames'], 'slam:frame_partition:' + name)
    v.check(set(names) == {row['run'] for row in audit['runs']}, 'slam:audited_run_roster')
    for row in audit['runs']:
        v.equal(row['status'], 'PASS', 'slam:run_audit_status:' + row['run'])
        v.check(row['maximum_reference_ate_difference_m'] <= TOL, 'slam:reference_ate_receipt:' + row['run'])
    v.details['real_slam_verification_scope'] = 'independent SLAM audit receipt, its registered run roster, frozen source hashes and raw file hashes; image tracking and ATE/RPE are not recomputed by this outer verifier'
    v.details['real_slam_audit_sha256'] = digest(audit_path)
    v.details['real_slam_audit_receipt_selected'] = audit_path.name
    v.details['real_slam_registered_external_files_not_locally_rehashed'] = sorted(missing_registered & eligible_exclusions)
    v.details['real_slam_portable_exclusions_in_receipt'] = sorted(excluded)


def run(out, diagnostics=None, runtime=None, slam=None, report_path=None):
    start = time.time()
    v = Verifier(out)
    output = Path(report_path).resolve() if report_path is not None else v.out / 'verification.json'
    if output.exists():
        raise FileExistsError('Verification reports are immutable. Choose a fresh --report path: ' + str(output))
    protocol = None
    with v.section('protocol'):
        protocol = read_json(v.require(v.out / 'protocol.json'))
        v.check(not protocol['controller_default']['enforce_compute_budget'], 'protocol:conditional_main_clock')
        v.check(protocol['config']['loss_support'] == [0., 21.], 'protocol:registered_bounded_cost')
    if protocol is not None:
        check_sources(v, protocol)
        for run_id in protocol['config']['runs']:
            for stage, code, count_key, domain in STAGES:
                with v.section(f'raw_stage:{run_id}:{stage}'):
                    check_stage(v, run_id, stage, code, protocol['config']['counts'][count_key], domain, protocol)
            with v.section(f'model_certificate_freezes:{run_id}'):
                check_model_and_freezes(v, run_id, protocol)
            with v.section(f'independent_trace_audits:{run_id}'):
                check_audits(v, run_id, protocol)
        with v.section('parent_splits'):
            check_splits(v, protocol)
        with v.section('aggregate_results'):
            check_aggregates(v, protocol)
        if diagnostics:
            with v.section('diagnostics'):
                check_diagnostics(v, diagnostics, protocol)
        if runtime:
            with v.section('runtime'):
                check_runtime(v, runtime, protocol)
        if slam:
            with v.section('real_slam'):
                check_slam(v, slam)
    status = 'INCOMPLETE' if v.missing else ('FAIL' if v.failures else 'PASS')
    report = {'status': status, 'verifier_version': '0.9-independent-results-verifier-1',
              'verifier_sha256': digest(Path(__file__)), 'main_results': str(v.out), 'report_path': str(output),
              'main_protocol_sha256': digest(v.out / 'protocol.json') if (v.out / 'protocol.json').is_file() else None,
              'checked_unix': time.time(), 'elapsed_seconds': time.time() - start,
              'checks': sum(v.checks.values()), 'checks_by_category': dict(v.checks),
              'maximum_numeric_comparison_error': v.max_numeric_error,
              'failure_count': len(v.failures), 'failures': v.failures, 'missing_files': v.missing,
              'sections': v.sections, 'details': v.details,
              'optional_inputs': {'diagnostics': diagnostics, 'runtime': runtime, 'slam': slam},
              'tolerances': {'raw_csv_and_derived_statistics_absolute': TOL, 'independent_geometry_m': 1e-8,
                             'independent_first_violation_s': 1e-7},
              'limitations': ['Recorded freeze ordering is internally checked; it is not externally timestamp-attested.',
                'Independent parent identities and registered seed construction are checked; identities alone do not prove probabilistic independence or future-population exchangeability.',
                'Main certificates are conditional on reserved compute completion and the declared simulator distribution, not shared-host timing or physical robot safety.',
                'Numerical geometry is independently rescored on the predeclared saved audit subset, not on every unsaved full trajectory.',
                'Bootstrap CI endpoints are not regenerated; paired means and endpoint ordering are checked.',
                'Diagnostic same-history/input receipts are checked against saved hashes and outcomes; all diagnostic trajectories and generators are not replayed.',
                'Optional runtime and real-SLAM scopes are receipt/hash verification unless their details explicitly state a recomputation.']}
    # This is the only write performed by the verifier. Existing experimental
    # raw data, freezes, certificates and summaries are never altered.
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x') as stream:
        stream.write(json.dumps(plain(report), ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True)
    parser.add_argument('--diagnostics')
    parser.add_argument('--runtime')
    parser.add_argument('--slam')
    parser.add_argument('--report', help='Fresh report destination; existing reports are never overwritten.')
    args = parser.parse_args()
    result = run(args.out, args.diagnostics, args.runtime, args.slam, report_path=args.report)
    print(json.dumps({key: result[key] for key in ('status', 'checks', 'failure_count', 'elapsed_seconds')}, allow_nan=False), flush=True)
    if result['failures']:
        print(json.dumps(result['failures'][:12], ensure_ascii=False, default=str), flush=True)
    raise SystemExit(0 if result['status'] == 'PASS' else 1)


if __name__ == '__main__':
    main()
