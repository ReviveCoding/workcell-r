"""Read-only posthoc analysis of completed, frozen Workcell-R v0.9 outputs.

Writes a new report_data.json; never refits, recertifies, changes a policy,
regenerates a held-out outcome, or edits its input artifacts. Timing quantiles
use raw decision durations. Three registered fits are not three thousand fits.
"""
from __future__ import annotations
import argparse
from collections import Counter
import json
from pathlib import Path
import time
import joblib
import numpy as np
import pandas as pd
from .provenance import ROOT,digest,plain,write_json,check_source_hashes


CONTRASTS=[('joint_fixed','timed_speed'),('joint_adaptive','joint_fixed'),
 ('joint_adaptive','joint_independent_map'),('wait_distance','joint_adaptive'),
 ('wait_forecast','wait_distance'),('wait_slow','wait_forecast'),
 ('wait_retry','wait_slow'),('robust_wait_retry','wait_retry'),
 ('learned_hgb','wait_retry'),('learned_gp','learned_hgb')]
DOMAINS=('nominal','joint_shift','out_of_bounds')
OUTCOMES=('completed','safe_abort','deferred','failed')


def quantiles(values):
    values=np.asarray(values,float);values=values[np.isfinite(values)]
    if not len(values):return {'n':0,'p50':None,'p95':None,'max':None,'mean':None}
    return {'n':len(values),'p50':float(np.quantile(values,.5)),
            'p95':float(np.quantile(values,.95)),'max':float(values.max()),'mean':float(values.mean())}


def bool_column(series):
    if pd.api.types.is_bool_dtype(series):return series.fillna(False)
    if pd.api.types.is_numeric_dtype(series):
        if not series.dropna().isin([0,1]).all():raise ValueError('Nonbinary numeric flag')
        return series.fillna(0).astype(bool)
    mapped=series.map({True:True,False:False,'True':True,'False':False,'true':True,'false':False})
    if (series.notna() & mapped.isna()).any():raise ValueError('Unrecognized boolean values')
    return mapped.fillna(False).astype(bool)


def outcome_metrics(frame,keys,loss_config,case_names):
    records=[]
    for key,g in frame.groupby(keys,sort=False,dropna=False):
        key=key if isinstance(key,tuple) else (key,)
        label=dict(zip(keys,key));n=len(g);ex=g.started;bad=g.failed
        counts={name:int(g.outcome.eq(name).sum()) for name in OUTCOMES}
        if sum(counts.values())!=n:raise AssertionError('Unknown outcome')
        if np.any(g.completed & (~ex | bad)):raise AssertionError('Invalid completion state')
        terminal=float(g.outcome.map({k:loss_config[k] for k in OUTCOMES}).mean())
        components={'terminal':terminal,
            'observation':float(g.observations_used.mean()*loss_config['per_distinct_observation']),
            'guard':float(g.guard_checks.mean()*loss_config['per_guard_check'])}
        if abs(sum(components.values())-g.loss.mean())>1e-9:raise AssertionError('Cost identity mismatch')
        row={**label,'n_request_episodes':n,'n_unique_parent_episodes':int(g.parent.nunique()),
             'n_executed':int(ex.sum()),'n_failed_executed':int((ex&bad).sum()),
             'n_failed_without_execution':int((~ex&bad).sum()),'outcome_counts':counts,
             'failure_per_request':float(bad.mean()),
             'failure_given_execution':float((ex&bad).sum()/ex.sum()) if ex.sum() else None,
             'completion_per_request':float(g.completed.mean()),
             'completion_given_execution':float(g.completed.sum()/ex.sum()) if ex.sum() else None,
             'mean_loss':float(g.loss.mean()),'mean_loss_components':components,
             'mean_distinct_observations':float(g.observations_used.mean()),
             'mean_guard_checks':float(g.guard_checks.mean()),
             'minimum_margin_m':float(g.minimum_margin.min()),
             'denominator_scope':'one row per request for this policy; policies share paired parent episodes'}
        if 'case' in label:row['case_name']=case_names[int(label['case'])]
        records.append(row)
    return records


def _keys(index):return [[int(run),int(parent)] for run,parent in index]


def paired_contrasts(frame,by=('domain',),include_identities=True):
    records=[];available=set(frame.policy)
    for group,g in frame.groupby(list(by),sort=False,dropna=False):
        group=group if isinstance(group,tuple) else (group,)
        label=dict(zip(by,group))
        for left,right in CONTRASTS:
            if left not in available or right not in available:continue
            a=g[g.policy==left].set_index(['run','parent']).sort_index()
            b=g[g.policy==right].set_index(['run','parent']).sort_index()
            if not a.index.equals(b.index):raise AssertionError('Unpaired contrast')
            af,bf=a.failed,b.failed;ac,bc=a.completed,b.completed
            transitions=[]
            for source in OUTCOMES:
                for target in OUTCOMES:
                    count=int((b.outcome.eq(source)&a.outcome.eq(target)).sum())
                    if count:transitions.append({'from_right':source,'to_left':target,'n':count})
            wins=ac&~bc;losses=~ac&bc;rescued=~af&bf;new=af&~bf
            row={**label,'left':left,'right':right,'n_paired_parent_episodes':len(a),
                 'completion_difference':float(ac.mean()-bc.mean()),
                 'failure_difference':float(af.mean()-bf.mean()),
                 'mean_loss_difference':float((a.loss-b.loss).mean()),
                 'completion_gained':int(wins.sum()),'completion_lost':int(losses.sum()),
                 'failed_to_nonfailed':int(rescued.sum()),'new_failures':int(new.sum()),
                 'outcome_transitions':transitions,
                 'scope':'observed paired outcomes conditional on the registered fitted policies; not a new formal test or a future-fit generalization claim'}
            if include_identities:
                row.update(completion_gained_parent_keys=_keys(a.index[wins]),
                    completion_lost_parent_keys=_keys(a.index[losses]),
                    failed_to_nonfailed_parent_keys=_keys(a.index[rescued]),
                    new_failure_parent_keys=_keys(a.index[new]))
            records.append(row)
    return records


def utilization(frame):
    records=[]
    for (domain,policy),g in frame.groupby(['domain','policy'],sort=False):
        executed=g.started;retry=g.retries.fillna(0)>0;wait=g.home_wait_s.fillna(0)>0
        slow=executed & (g.planned_speed.fillna(np.inf)<.8-1e-10)
        records.append({'domain':domain,'policy':policy,'n_requests':len(g),'n_executed':int(executed.sum()),
            'home_wait_request_count':int(wait.sum()),'retry_request_count':int(retry.sum()),
            'retry_attempts_total':int(g.retries.fillna(0).sum()),'attempts_total':int(g.attempts.fillna(0).sum()),
            'last_attempt_slow_count':int(slow.sum()),
            'slow_scope':'planned_speed is the final started attempt speed; earlier slow attempts are not recoverable from scalar rows',
            'completed_after_any_abort':int((g.completed & g.aborted).sum()),
            'completed_after_retry':int((g.completed & retry).sum()),
            'completed_after_home_wait':int((g.completed & wait).sum()),
            'home_wait_seconds_all_requests':quantiles(g.home_wait_s.fillna(0)),
            'task_end_seconds_completed':quantiles(g.loc[g.completed,'task_end']),
            'selected_configuration_counts':{str(k):int(v) for k,v in g.selected_configuration.value_counts(dropna=False).items()},
            'scope':'request-level action utilization, not independent counts of every control decision'})
    return records


def observation_cost_sensitivity(frame,loss_config):
    """Reweight frozen outcomes only; this does not rerun or select a policy."""
    rows=[];registered=float(loss_config['per_distinct_observation'])
    for (domain,policy),g in frame.groupby(['domain','policy'],sort=False):
        terminal=float(g.outcome.map({k:loss_config[k] for k in OUTCOMES}).mean())
        observations=float(g.observations_used.mean());checks=float(g.guard_checks.mean())
        fixed=terminal+float(loss_config['per_guard_check'])*checks
        break_even=(1.-fixed)/observations if observations>0 else None
        if observations==0:
            feasibility='equal_for_all_observation_prices' if abs(fixed-1.)<1e-12 else (
                'below_for_all_observation_prices' if fixed<1. else 'above_for_all_observation_prices')
        elif break_even<=0:
            feasibility='no_nonnegative_observation_price_gives_strict_improvement'
        else:
            feasibility='strictly_below_defer_for_0_leq_price_lt_break_even'
        rows.append({'domain':domain,'policy':policy,'n_request_episodes':len(g),
            'mean_terminal_loss':terminal,'mean_guard_loss':float(loss_config['per_guard_check'])*checks,
            'fixed_loss_without_observation_cost':fixed,
            'mean_distinct_arrived_captures_used_per_request':observations,'mean_guard_checks_per_request':checks,
            'registered_observation_coefficient':registered,
            'registered_observation_loss':registered*observations,'registered_mean_loss':float(g.loss.mean()),
            'defer_reference_loss':1.,'observation_cost_break_even_coefficient':break_even,
            'break_even_relative_to_registered':break_even/registered if break_even is not None and registered else None,
            'strict_improvement_feasibility':feasibility,
            'saved_outcome_reweightings':[{'observation_coefficient':coefficient,
                'mean_loss':fixed+coefficient*observations,'mean_loss_minus_defer':fixed+coefficient*observations-1.}
                for coefficient in sorted({0.,.001,.0025,registered})],
            'scope':'posthoc proxy-cost sensitivity with the same saved outcomes, terminal coefficients and guard coefficient; no new rollout, policy retuning, threshold selection, recertification or physical-acquisition cost claim'})
    return {'formula':'mean_terminal_loss + fixed_guard_coefficient * mean_guard_checks + observation_coefficient * mean_distinct_arrived_captures_used = 1',
        'fixed_terminal_coefficients':{k:loss_config[k] for k in OUTCOMES},
        'fixed_guard_coefficient':loss_config['per_guard_check'],
        'observation_semantics':'Distinct capture IDs consulted by the controller within a request may be cached or passively received; reading them is not the same as taking new physical measurements.',
        'denominator_scope':'each policy has one fixed outcome per parent request; the known combined slice pools three fixed fitted runs with equal nominal/joint_shift test counts',
        'rows':rows}


def stress_failures(frame,case_names):
    stress=frame[frame.domain=='out_of_bounds'];records=[]
    for policy,g in stress.groupby('policy',sort=False):
        failures=g[g.failed];started=g[g.started]
        declared=bool_column(g.actual_actuator_in_catalog)
        fdecl=bool_column(failures.actual_actuator_in_catalog)
        phases=Counter();details=[]
        for r in failures.itertuples(index=False):
            if not r.aborted or pd.isna(r.abort_at):phase='no_abort_command_recorded'
            elif r.first_violation < r.abort_at-1e-10:phase='before_last_recorded_abort_command'
            elif r.first_violation < r.applied_at-1e-10:phase='during_last_recorded_command_delay'
            else:phase='after_last_recorded_abort_applied'
            phases[phase]+=1
            details.append({'run':int(r.run),'parent':int(r.parent),'case':case_names[int(r.case)],
                'selected_configuration':r.selected_configuration,'phase':phase,'abort_at':r.abort_at,
                'applied_at':r.applied_at,'first_violation':r.first_violation,
                'returned_home_at':r.returned_home_at,'minimum_margin_m':r.minimum_margin,
                'attempts':r.attempts,'retries':r.retries,'nominal_first_attempt_failed':r.nominal_failed,
                'actual_actuator_in_catalog':None if pd.isna(r.actual_actuator_in_catalog) else bool_column(pd.Series([r.actual_actuator_in_catalog])).iloc[0]})
        records.append({'policy':policy,'n_requests':len(g),'n_executed':len(started),'n_failed':len(failures),
            'failed_by_case':{case_names[int(k)]:int(v) for k,v in failures['case'].value_counts().items()},
            'executed_with_actual_actuator_in_declared_catalog':int((g.started&declared).sum()),
            'failed_with_actual_actuator_in_declared_catalog':int(fdecl.sum()),
            'failed_with_actual_actuator_outside_declared_catalog':int((~fdecl).sum()),
            'failure_phases':dict(phases),
            'failure_phase_scope':'relative to the final abort_at/applied_at scalar fields; with retries these are not a complete command history or causal attribution',
            'penetration_depth_m':quantiles(-failures.minimum_margin),
            'last_abort_command_to_first_violation_s':quantiles(failures.first_violation-failures.abort_at),
            'last_abort_application_to_first_violation_s':quantiles(failures.first_violation-failures.applied_at),
            'post_horizon_extension_request_count':int(bool_column(g.post_horizon_constant_velocity_extension).sum()),
            'failure_parent_details':details,
            'scope':'descriptive stress mechanisms; actuator catalog inclusion does not imply motion or observation bounds hold; multiple policy failures can share one parent'})
    return records


def certificate_diagnostics(cert,selection,run):
    level=float(cert['policy_test_level']);policies=[]
    for p in cert['policies']:
        components=[]
        risk=p['risk_criteria_pass']
        components.append({'name':'risk_all_groups','passed':risk,
                           'p_value':p['component_p_values']['risk_all_groups']})
        for name,result in p['utility_results'].items():
            passed=bool(result.get('passes_at_policy_level',result['p_value']<=level))
            item={'name':name,'passed':passed,**result}
            if name=='completion_superiority':
                item['failure_reason']=None if passed else ('no_observed_mean_improvement' if result['mean_improvement']<=0 else 'positive_sample_improvement_but_insufficient_evidence')
            else:
                item['failure_reason']=None if passed else ('sample_mean_does_not_beat_threshold' if result['mean']>=result['null_mean_at_least'] else 'sample_mean_better_but_upper_bound_does_not_pass')
            components.append(item)
        groups=[]
        for g in p['groups']:
            if g['pass']:continue
            reason='zero_executions' if not g['n_executed'] else (
                'zero_failures_but_insufficient_execution_evidence' if not g['n_failed_executed'] else 'observed_failure_count_and_upper_limit_do_not_pass')
            groups.append({**g,'reason':reason})
        policies.append({'policy':p['policy'],'certified':p['certified_under_declared_assumptions'],
            'risk_pass':risk,'utility_pass':p['utility_criteria_pass'],'joint_p_value':p['joint_p_value'],
            'failed_components':[x['name'] for x in components if not x['passed']],
            'component_details':components,'failed_risk_groups':groups,
            'executions_by_group':{x['group']:x['n_executed'] for x in p['groups']}})
    return {'run':run,'n_certification_parents':cert['parent_episodes'],
        'policy_test_level':level,'family_error_probability':cert['family_error_probability'],
        'zero_failure_execution_requirement':cert['zero_failure_execution_requirement'],
        'comparator_fixed_before_certification':cert['comparator_name'],
        'risk_only_passed_policies':cert['risk_certified_policy_names'],
        'joint_passed_policies':cert['certified_policy_names'],
        'selected_policy_frozen_before_test':selection['selected_policy'],'policies':policies,
        'scope':'separate certificate for each fitted policy/run under declared conditional-clock assumptions; numerical group bounds are individually at policy level, not all simultaneously covered'}


def diagnostic_metrics(frame,keys):
    """Compatibility-controller metrics, with paid-query cost kept explicit."""
    rows=[]
    for key,g in frame.groupby(keys,sort=False,dropna=False):
        key=key if isinstance(key,tuple) else (key,)
        counts={v:int(g.outcome.eq(v).sum()) for v in OUTCOMES}
        if sum(counts.values())!=len(g):raise AssertionError('Unknown diagnostic outcome')
        pieces={'terminal':float(g.outcome.map({'completed':0.,'deferred':1.,'safe_abort':1.1,'failed':20.}).mean()),
                'query':float(g.query_cost.mean()),'observation':float(.005*g.observations_used.mean()),
                'guard':float(.001*g.guard_checks.mean())}
        if abs(sum(pieces.values())-g.loss.mean())>1e-9:raise AssertionError('Diagnostic cost identity')
        rows.append({**dict(zip(keys,key)),'n_requests':len(g),'n_unique_parent_ids':int(g.parent.nunique()),
            'n_executed':int(g.started.sum()),'n_failed':int(g.failed.sum()),'outcome_counts':counts,
            'failure_given_execution':float((g.failed&g.started).sum()/g.started.sum()) if g.started.sum() else None,
            'completion_per_request':float(g.completed.mean()),'mean_loss':float(g.loss.mean()),
            'mean_loss_components':pieces,'minimum_margin_m':float(g.minimum_margin.min()),
            'mean_start_s':float(g.start.mean()),'mean_observations_used':float(g.observations_used.mean()),
            'mean_guard_checks':float(g.guard_checks.mean())})
    return rows


def diagnostic_contrast(frame,left,right,*,column='policy',by=('domain',),identities=True):
    rows=[]
    groups=frame.groupby(list(by),sort=False,dropna=False) if by else [((),frame)]
    for label,g in groups:
        label=label if isinstance(label,tuple) else (label,)
        a=g[g[column]==left].set_index(['run','parent']).sort_index()
        b=g[g[column]==right].set_index(['run','parent']).sort_index()
        if not len(a) or not len(b):continue
        if not a.index.is_unique or not a.index.equals(b.index):raise AssertionError('Diagnostic pairing lost')
        gain=a.completed&~b.completed;lose=~a.completed&b.completed
        rescue=~a.failed&b.failed;new=a.failed&~b.failed
        transitions=[{'from_right':source,'to_left':target,'n':int((b.outcome.eq(source)&a.outcome.eq(target)).sum())}
                     for source in OUTCOMES for target in OUTCOMES
                     if (b.outcome.eq(source)&a.outcome.eq(target)).any()]
        changed=a.physical_path_sha256!=b.physical_path_sha256
        row={**dict(zip(by,label)),'left':left,'right':right,'contrast_column':column,
            'n_paired_parent_ids':len(a),'outcome_transitions':transitions,
            'completion_gained':int(gain.sum()),'completion_lost':int(lose.sum()),
            'failed_to_nonfailed':int(rescue.sum()),'new_failures':int(new.sum()),
            'completion_difference':float(a.completed.mean()-b.completed.mean()),
            'failure_difference':float(a.failed.mean()-b.failed.mean()),
            'mean_loss_difference':float((a.loss-b.loss).mean()),
            'mean_query_cost_difference':float((a.query_cost-b.query_cost).mean()),
            'mean_guard_count_difference':float((a.guard_checks-b.guard_checks).mean()),
            'mean_observation_count_difference':float((a.observations_used-b.observations_used).mean()),
            'mean_start_difference_s':float((a.start-b.start).mean()),
            'same_start_count':int(np.isclose(a.start,b.start,atol=1e-12,rtol=0).sum()),
            'changed_path_hash_count':int(changed.sum()),
            'same_nominal_plan_hash_count':int((a.nominal_plan_sha256==b.nominal_plan_sha256).sum()),
            'same_obstacle_path_hash_count':int((a.obstacle_path_sha256==b.obstacle_path_sha256).sum()),
            'scope':'paired descriptive mechanism comparison; changed path hashes need not imply different outcomes; not a population certificate'}
        if identities:
            row.update(completion_gained_parent_keys=_keys(a.index[gain]),completion_lost_parent_keys=_keys(a.index[lose]),
                failed_to_nonfailed_parent_keys=_keys(a.index[rescue]),new_failure_parent_keys=_keys(a.index[new]),
                changed_path_parent_keys=_keys(a.index[changed]))
        rows.append(row)
    return rows


def detailed_diagnostics(location,track,read):
    """Read already-completed causal tracks without regenerating any episode."""
    location=Path(location).resolve();done=read(location/'diagnostic_completion.json')
    if done.get('status')!='complete':raise RuntimeError('Diagnostic studies incomplete')
    protocol=read(location/'diagnostic_protocol.json');check_source_hashes(protocol['sources'])
    output={'directory':str(location),'completion':done,'studies':{},'parent_ids_by_study':{},
        'clock_scope':done['config']['clock_scope'],
        'controller_scope':'v0.8 compatibility controller, separate from the v0.9 reserved-compute main controller',
        'inference_scope':'all results here are paired diagnostics, with no certification, fitted-model retuning or future-run inference'}
    seen_ids=[]
    query_contrasts=[('reinterpret','reinterpret_content_hidden'),('fresh','fresh_response_hidden'),
        ('fresh','fresh_all_query_content_hidden'),('reuse_wait_reinterpret','fixed_reuse'),
        ('reuse_wait_fresh','fixed_reuse'),('reinterpret','fixed_reuse'),('fresh','fixed_reuse')]
    for entry in done['studies']:
        name=entry['study']
        for filename,expected in entry['artifacts'].items():
            if digest(track(location/filename))!=expected:raise AssertionError('Diagnostic completion hash mismatch')
        complete=read(location/(name+'_complete.json'))
        if complete['artifacts']!=entry['artifacts']:raise AssertionError('Diagnostic manifest mismatch')
        frame=pd.read_csv(track(location/(name+'_rows.csv')),dtype={'parent':'int64','requested_parent':'Int64'})
        for flag in ('started','failed','completed','aborted'):frame[flag]=bool_column(frame[flag])
        checks=read(location/(name+'_checks.json'));summary=read(location/(name+'_summary.json'))
        dimensions=['domain']+(['factor'] if name=='factors' else ['branch'] if name=='branches' else [])+['policy']
        unique_keys=['run','parent']+(['factor'] if name=='factors' else ['branch'] if name=='branches' else [])+['policy']
        if frame[unique_keys].duplicated().any():raise AssertionError('Duplicate diagnostic key')
        seen_ids.extend(frame.parent.unique().tolist())
        output['parent_ids_by_study'][name]=[int(x) for x in frame.parent.unique()]
        data={'n_rows':len(frame),'n_unique_parent_ids':int(frame.parent.nunique()),
            'metrics':diagnostic_metrics(frame,dimensions),
            'case_metrics':diagnostic_metrics(frame,dimensions+['case']),
            'original_checks':checks,'original_summary':summary,
            'paired_transitions':[],'case_paired_transitions':[]}
        if name in ('query','passive_pause'):
            for left,right in query_contrasts:
                data['paired_transitions'].extend(diagnostic_contrast(frame,left,right))
                data['case_paired_transitions'].extend(diagnostic_contrast(frame,left,right,by=('domain','case')))
            content=checks['matched_content_checks']
            data['matched_content_interpretation']={
                'n_comparisons':len(content),'n_unique_parent_ids':len({x['parent'] for x in content}),
                'changed_physical_paths':sum(not x['same_physical_path'] for x in content),
                'changed_outcomes':sum(not x['same_outcome'] for x in content),
                'changed_started':sum(not x['same_started'] for x in content),
                'changed_checks':[x for x in content if not x['same_physical_path'] or not x['same_outcome']],
                'scope':'fixed start, same paid-query charge and unchanged common stream isolate the marginal reply-content intervention; reused cache packets retain original capture times',
                'fresh_response_hidden':'retains reinterpreted cached observations and hides only the fresh reply',
                'fresh_all_query_content_hidden':'hides both fresh and reinterpreted query content while retaining original cached packets',
                'delay_scope':'reuse_wait versus immediate reuse is the whole wait-strategy intervention, including common-stream arrivals during waiting, not an isolated latency penalty',
                'generalization_limit':'zero observed marginal reply effect in this stream/controller does not prove new observations are generally useless'}
        elif name=='actuator':
            baseline='delay_0.04_brake_8_fixed_declaration'
            for delay in done['config']['actual_actuator_delays']:
                for brake in done['config']['actual_retreat_accelerations']:
                    fixed=f'delay_{delay:.2f}_brake_{brake:.0f}_fixed_declaration'
                    matched=f'delay_{delay:.2f}_brake_{brake:.0f}_matched_declaration'
                    pairs=[(matched,fixed)]+([(fixed,baseline)] if fixed!=baseline else [])
                    for left,right in pairs:
                        data['paired_transitions'].extend(diagnostic_contrast(frame,left,right))
                        data['case_paired_transitions'].extend(diagnostic_contrast(frame,left,right,by=('domain','case')))
            data['guard_scope']={
                'paired_fixed_inputs':bool(checks['all_fixed_inputs_equal']),
                'fixed_declaration':{'command_delay_s':.04,'retreat_acceleration':8.},
                'nominal_plan_acceleration':8.,
                'matched_declaration_is_oracle_intervention':True,
                'interpretation':'matching the known plant tests declaration misspecification under the same obstacle, sensor bank and nominal path; it is not online actuator identification or a robust interval controller',
                'relation_to_main':'main robust_wait_retry independently covers all four declared fixed plant pairs; its benefit/cost must be read from paired main outcomes, not inferred from this exact-declaration diagnostic'}
        elif name=='factors':
            factors=frame.factor.drop_duplicates().tolist()
            for factor in factors:
                if factor=='baseline':continue
                data['paired_transitions'].extend(diagnostic_contrast(frame,factor,'baseline',column='factor',by=('domain','policy')))
                data['case_paired_transitions'].extend(diagnostic_contrast(frame,factor,'baseline',column='factor',by=('domain','policy','case')))
            data['paired_transitions'].extend(diagnostic_contrast(frame,'all_environment_plus_actuator','all_environment',column='factor',by=('domain','policy')))
            exposures=[]
            for (factor,policy),part in frame.groupby(['factor','policy'],sort=False):
                speed=part.true_max_obstacle_speed>2.5+1e-10
                acceleration=part.true_max_obstacle_acceleration>8.+1e-10
                sensor=part.sensor_bound_misses>0
                actuator=(abs(part.actual_control_delay_s-part.declared_control_delay_s)>1e-10)|(abs(part.actual_retreat_amax-part.declared_retreat_amax)>1e-10)
                within=~speed&~sensor&~actuator
                exposures.append({'factor':factor,'policy':policy,'n_parent_episodes':len(part),
                    'observed_speed_exceeds_declared_2_5_count':int(speed.sum()),
                    'observed_acceleration_exceeds_8_count':int(acceleration.sum()),
                    'parent_with_any_audited_sensor_bound_miss_count':int(sensor.sum()),
                    'audited_sensor_interpretation_misses_total':int(part.sensor_bound_misses.sum()),
                    'plant_mismatch_count':int(actuator.sum()),
                    'failed_with_observed_speed_exceedance':int((part.failed&speed).sum()),
                    'failed_with_observed_sensor_bound_miss':int((part.failed&sensor).sum()),
                    'failed_with_plant_mismatch':int((part.failed&actuator).sum()),
                    'failed_with_none_of_these_three_observed_breaches':int((part.failed&within).sum()),
                    'observed_max_speed_mps':float(part.true_max_obstacle_speed.max()),
                    'observed_max_acceleration_mps2':float(part.true_max_obstacle_acceleration.max()),
                    'scope':'one row per parent and factor/policy; breaches can overlap; sensor counts cover audited interpretations, including query/cache packets, not only controller-used packets'})
            data['observed_bound_exposures']=exposures
            data['guard_scope']={
                'declared_speed_mps':2.5,'declared_z_slab_m':.08,
                'acceleration_assumption_in_compatibility_guard':False,
                'acceleration_interpretation':'acceleration-only changes the motion process; exceeding 8 is not by itself a violation of this speed-only compatibility guard',
                'sensor_interpretation':'a doubled-noise intervention does not prove every realized packet violates its error radius; actual audited misses are counted',
                'latency_interpretation':'latency-only doubles common-stream arrival delay, retains capture times, and leaves paid-query timing fixed; it may cause conservatism without invalidating the aged reachable set',
                'scope_limit':'no recorded breach in a selected summary is not a new universal proof of every runtime assumption'}
        elif name=='branches':
            data['paired_transitions']=diagnostic_contrast(frame,'future_intrusion','stationary',column='branch',by=('policy',))
            data['common_prefix_interpretation']={
                'all_arrived_histories_identical_before_onset':checks['all_prefixes_equal'],
                'onset_s':done['config']['branch_onset'],'return_s':done['config']['branch_return'],
                'stationary_nominal_unsafe_request_count':int(bool_column(frame.loc[frame.branch=='stationary','constructed_nominal_failed']).sum()),
                'intrusion_nominal_unsafe_request_count':int(bool_column(frame.loc[frame.branch=='future_intrusion','constructed_nominal_failed']).sum()),
                'scope':'constructed stationary-source pairs show prefix indistinguishability and changed nominal safety labels; they do not show that monitored control inevitably fails or estimate an IID population rate'}
        failure_details=[]
        for r in frame[frame.failed].itertuples(index=False):
            phase='no_abort_command_recorded' if not r.aborted or pd.isna(r.abort_at) else (
                'before_abort_command' if r.first_violation<r.abort_at-1e-10 else
                'during_command_delay' if r.first_violation<r.applied_at-1e-10 else 'after_abort_applied')
            failure_details.append({k:getattr(r,k) for k in ['run','parent','domain','case','policy','outcome',
                'first_violation','abort_at','applied_at','returned_home_at','minimum_margin',
                'declared_control_delay_s','actual_control_delay_s','declared_retreat_amax','actual_retreat_amax']+
                (['factor'] if name=='factors' else ['branch'] if name=='branches' else [])}|{'phase':phase})
        data['failure_details']=failure_details
        data['host_timing_scope']='Only aggregate evaluation time and per-request maximum guard time were saved here; no true per-call p95 can be recovered from these diagnostic CSVs.'
        output['studies'][name]=data
    output['unique_parent_ids_across_studies']=len(set(seen_ids))
    output['parent_id_reuse_across_studies']=len(seen_ids)-len(set(seen_ids))
    output['denominator_note']='Study treatments share the same parent; branch sources were selected for a constructed experiment. Unique IDs do not prove IID sampling.'
    return output


def analyze_diagnostics_only(location,out):
    """Allow completed mechanism diagnostics before main results are available."""
    sources={}
    def track(path):
        path=Path(path).resolve();sources[str(path)]={'sha256':digest(path),'bytes':path.stat().st_size};return path
    def read(path):return json.loads(track(path).read_text())
    result=detailed_diagnostics(location,track,read)
    result['analysis_source_sha256']=digest(Path(__file__))
    for path,item in sources.items():
        if digest(path)!=item['sha256']:raise RuntimeError('Diagnostic input changed: '+path)
    result['source_files']=sources
    out=Path(out).resolve()
    if out==Path(location).resolve() or Path(location).resolve() in out.parents:raise ValueError('Use separate analysis output')
    out.mkdir(parents=True,exist_ok=True);destination=out/'diagnostic_report_data.json'
    if destination.exists():raise RuntimeError('Existing diagnostic analysis preserved; choose new output')
    snapshot=out/'analysis_source.py'
    if snapshot.exists():raise RuntimeError('Existing analysis source preserved; choose new output')
    snapshot.write_bytes(Path(__file__).read_bytes())
    result['analysis_source_snapshot']='analysis_source.py'
    write_json(destination,result)
    return {'diagnostic_report_data':str(destination),'sha256':digest(destination),'input_files_hashed':len(sources)}


def detailed_runtime(location,track,read):
    """Parse saved actual decision times, retaining the observational clock scope."""
    import gzip
    location=Path(location).resolve();done=read(location/'completion.json')
    if not done.get('complete'):raise RuntimeError('Runtime study incomplete')
    for filename,expected in done['files'].items():
        if digest(track(location/filename))!=expected:raise AssertionError('Runtime completion hash mismatch')
    protocol=read(location/'protocol.json')
    frame=pd.read_csv(track(location/'runtime_outcomes.csv'),dtype={'parent':'int64'})
    for field in ('started','failed','completed','aborted','conditional_started','conditional_failed',
                  'conditional_completed','selector_watchdog_triggered','physical_rollout','physical_replay_passed'):
        frame[field]=bool_column(frame[field])
    if frame[['run','parent','policy']].duplicated().any():raise AssertionError('Duplicate runtime key')
    if len(frame)!=done['policy_rows'] or frame.parent.nunique()!=done['unique_parents']:
        raise AssertionError('Runtime denominator mismatch')
    for domain,parents in protocol['selected_parent_ids'].items():
        if set(frame.loc[frame.domain==domain,'parent'])!=set(parents):
            raise AssertionError('Runtime parent selection differs from registered identities')
    calls=[];trace_rows=0
    with gzip.open(track(location/'runtime_traces.jsonl.gz'),'rt',encoding='utf-8') as handle:
        for line in handle:
            tr=json.loads(line);trace_rows+=1
            values=tr['compute_times_s']
            if len(values)!=len(tr['trace']):raise AssertionError('Runtime trace/time lengths differ')
            for i,elapsed in enumerate(values):
                calls.append({'run':tr['run'],'parent':tr['parent'],'domain':tr['domain'],
                    'policy':tr['policy'],'decision_index':i,'seconds':float(elapsed)})
    if trace_rows!=len(frame):raise AssertionError('Runtime CSV/trace count differs')
    calls=pd.DataFrame(calls,columns=['run','parent','domain','policy','decision_index','seconds'])
    budget=protocol['controller_reservation_s'];timings=[];selectors=[];pairs=[]
    for (domain,policy),g in frame.groupby(['domain','policy'],sort=False):
        part=calls[(calls.domain==domain)&(calls.policy==policy)]
        count=int((part.seconds>budget).sum())
        if count!=int(g.measured_over_budget_events.sum()):raise AssertionError('Runtime overrun identity mismatch')
        timings.append({'domain':domain,'policy':policy,'n_request_episodes':len(g),
            'n_physical_rollouts':int(g.physical_rollout.sum()),'raw_decision_seconds':quantiles(part.seconds),
            'budget_s':budget,'over_budget_decisions':count,
            'over_budget_decision_fraction':float(count/len(part)) if len(part) else None,
            'controller_watchdog_events':int(g.compute_watchdogs.sum())})
        if policy.startswith('learned_'):
            selectors.append({'domain':domain,'policy':policy,'n_request_episodes':len(g),
                'raw_selector_call_seconds':quantiles(g.measured_selector_seconds),
                'budget_s':protocol['selector_reservation_s'],
                'over_budget_calls':int((g.measured_selector_seconds>protocol['selector_reservation_s']).sum()),
                'selector_watchdog_events':int(g.selector_watchdog_triggered.sum())})
        a=g.set_index(['run','parent']).sort_index()
        gained=a.completed&~a.conditional_completed;lost=~a.completed&a.conditional_completed
        rescued=~a.failed&a.conditional_failed;new=a.failed&~a.conditional_failed
        pairs.append({'domain':domain,'policy':policy,'n_paired_parent_episodes':len(g),
            'completion_gained':int(gained.sum()),'completion_lost':int(lost.sum()),
            'failed_to_nonfailed':int(rescued.sum()),'new_failures':int(new.sum()),
            'mean_loss_difference_measured_minus_conditional':float((a.loss-a.conditional_loss).mean()),
            'configuration_changed_requests':int((a.selected_configuration!=a.conditional_selected_configuration).sum()),
            'outcome_transitions':[{'from_conditional':source,'to_measured':target,
                'n':int((a.conditional_outcome.eq(source)&a.outcome.eq(target)).sum())}
                for source in OUTCOMES for target in OUTCOMES
                if (a.conditional_outcome.eq(source)&a.outcome.eq(target)).any()],
            'completion_gained_parent_keys':_keys(a.index[gained]),'completion_lost_parent_keys':_keys(a.index[lost]),
            'failed_to_nonfailed_parent_keys':_keys(a.index[rescued]),'new_failure_parent_keys':_keys(a.index[new])})
    replay=read(location/'replay_checks.json')
    return {'directory':str(location),'completion':done,'protocol':protocol,
        'original_timing_summary':read(location/'timing_summary.json'),
        'replay_summary':{k:v for k,v in replay.items() if k!='checks'},
        'paired_summary':pd.read_csv(track(location/'paired_summary.csv')).to_dict(orient='records'),
        'exact_paired_transitions':pairs,'per_decision_timing':timings,'learned_selector_timing':selectors,
        'all_controller_decisions_seconds':quantiles(calls.seconds),
        'all_controller_decision_count':len(calls),'all_over_budget_decisions':int((calls.seconds>budget).sum()),
        'scope':'preselected first 40 parents/domain from first run by default; actual shared-host timing changes actions. Descriptive paired comparison and recorded-time replay only, with no IID timing/risk certificate or hardware watchdog validation.'}


def analyze(main_out,out=None,runtime=None,diagnostics=None,slam=None):
    main_out=Path(main_out).resolve();out=Path(out).resolve() if out else main_out.parent/'analysis_v09'
    if out==main_out or main_out in out.parents:raise ValueError('Analysis must use a separate output directory')
    sources={}
    def track(path):
        path=Path(path);sources[str(path)]={'sha256':digest(path),'bytes':path.stat().st_size};return path
    def read(path):return json.loads(track(path).read_text())
    protocol=read(main_out/'protocol.json');check_source_hashes(protocol['sources'])
    completion=read(main_out/'completion.json')
    if not completion.get('complete'):raise RuntimeError('Main experiment is incomplete')
    cfg=protocol['config'];runs=cfg['runs'];all_frames=[];npz_data={};certificates=[];all_ids=[];stage_counts=[]
    timing_frames=[];coverage_rows=[];coverage_by_parent=[]
    for run in runs:
        folder=main_out/f'run_{run}';done=read(folder/'complete.json')
        if done['protocol_sha256']!=sources[str(main_out/'protocol.json')]['sha256']:raise AssertionError('Run protocol mismatch')
        if done.get('status')!='complete':raise RuntimeError('Registered run is incomplete')
        for filename,expected in done['files'].items():
            if digest(track(folder/filename))!=expected:raise AssertionError('Completed run file changed: '+filename)
        cert=read(folder/'certificate.json');selected=read(folder/'selection_freeze.json')
        certificates.append(certificate_diagnostics(cert,selected,run))
        model_path=track(folder/'selectors.joblib');model=joblib.load(model_path)
        model_freeze=read(folder/'model_freeze.json')
        if sources[str(model_path)]['sha256']!=model_freeze['model_sha256']:raise AssertionError('Model freeze mismatch')
        calibration=read(folder/'cost_calibration.json');q=float(calibration['q'])
        if tuple(model.arms)!=tuple(cfg['selector_arms']):raise AssertionError('Counterfactual arm order mismatch')
        for stage in ('train','calibration','selection','certification','test_nominal','test_joint_shift','test_out_of_bounds'):
            path=track(folder/(stage+'.npz'))
            with np.load(path) as saved:
                ids=saved['parent'].copy()
                all_ids.extend(int(x) for x in ids)
                stage_counts.append({'run':run,'stage':stage,'n_parents':len(ids)})
                if not stage.startswith('test_'):continue
                data={k:saved[k].copy() for k in saved.files}
            domain=stage.removeprefix('test_');npz_data[(run,domain)]=data
            csv=track(folder/(stage+'.csv'));frame=pd.read_csv(csv,dtype={'parent':'int64'})
            for flag in ('started','failed','completed','aborted'):frame[flag]=bool_column(frame[flag])
            if frame[['run','parent','policy']].duplicated().any():raise AssertionError('Duplicate parent-policy rows')
            if not set(frame.parent)==set(map(int,ids)):raise AssertionError('CSV/NPZ parent mismatch')
            all_frames.append(frame)
            names=data['timing_arm_names'].astype(str)
            ti=data['timing_arm'].astype(int)
            if np.any(ti<0) or np.any(ti>=len(names)):raise AssertionError('Timing arm index invalid')
            if not np.isfinite(data['timing_seconds']).all() or np.any(data['timing_seconds']<0):
                raise AssertionError('Invalid raw decision duration')
            if not set(map(int,data['timing_parent'])).issubset(set(map(int,ids))):
                raise AssertionError('Timing refers to a different parent')
            timing_frame=pd.DataFrame({'run':run,'domain':domain,'parent':data['timing_parent'],
                'configuration':names[ti],'at':data['timing_at'],'seconds':data['timing_seconds']})
            call_totals=timing_frame.groupby(['parent','configuration']).seconds.agg(['size','sum'])
            base_rows=frame[frame.policy.isin(names)].set_index(['parent','policy']).sort_index()
            call_totals=call_totals.reindex(base_rows.index).fillna(0)
            if not np.array_equal(call_totals['size'].to_numpy(),base_rows.guard_checks.to_numpy()):
                raise AssertionError('Raw decision count differs from controller rows')
            if not np.allclose(call_totals['sum'],base_rows.compute_seconds_sum,atol=1e-10,rtol=1e-10):
                raise AssertionError('Raw decision sums differ from controller rows')
            timing_frames.append(timing_frame)
            pred=model.predict(data['pre'],method='gp');sd=np.maximum(pred['gp_std'],.05)
            upper=pred['gp_mean']+q*sd;covered=data['cost']<=upper+1e-12
            target=frame.pivot(index='parent',columns='policy',values='loss').reindex(index=ids,columns=model.arms).to_numpy()
            if not np.allclose(target,data['cost'],atol=1e-10,rtol=0):raise AssertionError('Held-out counterfactual costs mismatch')
            selected_gp=frame[frame.policy=='learned_gp'].set_index('parent').reindex(ids)
            action_map={arm:i for i,arm in enumerate(model.arms)};action_map['defer']=len(model.arms)
            if not selected_gp.selected_configuration.isin(action_map).all():raise AssertionError('Unknown GP selected arm')
            action=selected_gp.selected_configuration.map(action_map).to_numpy(dtype=int)
            active=action<len(model.arms)
            active_covered=covered[np.flatnonzero(active),action[active]] if active.any() else np.array([],bool)
            row={'run':run,'domain':domain,'n_parent_vectors':len(ids),'n_arms':len(model.arms),
                'target_marginal_coverage':calibration['coverage_target'],'calibration_quantile':q,
                'joint_covered_vectors':int(covered.all(axis=1).sum()),'empirical_joint_coverage':float(covered.all(axis=1).mean()),
                'armwise_coverage':{arm:float(covered[:,i].mean()) for i,arm in enumerate(model.arms)},
                'active_gp_selected_count':int(active.sum()),'active_gp_selected_covered':int(active_covered.sum()),
                'recorded_vs_batch_predicted_action_mismatch_count':int((action!=pred['gp_action']).sum()),
                'active_selected_empirical_coverage':float(active_covered.mean()) if active.any() else None,
                'mean_upper_minus_prediction':float((upper-pred['gp_mean']).mean()),
                'scope':'held-out descriptive coverage of cost bounds, not task-safety or selected-group guarantee; the envelope did not change the fixed GP policy weight'}
            coverage_rows.append(row)
            for i,parent in enumerate(ids):
                coverage_by_parent.append({'run':run,'domain':domain,'parent':int(parent),
                    'joint_covered':bool(covered[i].all()),'active_selected':bool(active[i]),
                    'selected_covered':bool(covered[i,action[i]]) if active[i] else None})
    if len(all_ids)!=len(set(all_ids)):raise AssertionError('Main stages reuse parent identities')
    full=pd.concat(all_frames,ignore_index=True);timings=pd.concat(timing_frames,ignore_index=True)
    if int(full.parent.nunique())!=completion['test_parent_count'] or len(full)!=completion['test_policy_rows']:
        raise AssertionError('Main completion denominator mismatch')
    if sorted(full.policy.unique())!=completion['policies']:raise AssertionError('Main policy family mismatch')
    if not full.groupby(['run','parent']).size().eq(len(completion['policies'])).all():
        raise AssertionError('Some test parent lacks an evaluated policy')
    budgets={'controller':cfg['controller_reservation_s'],'selector':cfg['selector_reservation_s']}
    metrics=outcome_metrics(full,['domain','policy'],cfg['loss'],cfg['case_names'])
    by_case=outcome_metrics(full,['domain','case','policy'],cfg['loss'],cfg['case_names'])
    by_run=outcome_metrics(full,['run','domain','policy'],cfg['loss'],cfg['case_names'])
    known=full[full.domain.isin(cfg['known_domains'])].copy();known['domain']='known_equal_test_mix'
    timing_records=[];timing_by_run=[]
    for (domain,arm),g in timings.groupby(['domain','configuration'],sort=False):
        seconds=g.seconds.to_numpy();over=seconds>budgets['controller']
        recorded=full[(full.domain==domain)&(full.policy==arm)]
        if int(over.sum())!=int(recorded.measured_over_budget_events.sum()):raise AssertionError('Raw decision overrun count differs from rows')
        timing_records.append({'domain':domain,'policy':arm,'raw_decision_seconds':quantiles(seconds),
            'n_distinct_request_episodes':int(g.parent.nunique()),'budget_s':budgets['controller'],
            'over_budget_decisions':int(over.sum()),'over_budget_decision_fraction':float(over.mean()),
            'scope':'actual measured base-arm calls in the conditional-clock test; quantiles pooled from raw decisions, no IID timing guarantee'})
    for (run,domain,arm),g in timings.groupby(['run','domain','configuration'],sort=False):
        timing_by_run.append({'run':run,'domain':domain,'policy':arm,'raw_decision_seconds':quantiles(g.seconds),
            'n_distinct_request_episodes':int(g.parent.nunique()),
            'over_budget_decisions':int((g.seconds>budgets['controller']).sum()),
            'scope':'raw base-arm controller call durations for one registered fit and domain; host scheduling is uncontrolled'})
    selected_timing=[];selector_timing=[]
    for name in ('learned_hgb','learned_gp'):
        selected_rows=full[full.policy==name]
        for domain,part in selected_rows.groupby('domain',sort=False):
            selected_map=part[['run','parent','domain','selected_configuration']].rename(columns={'selected_configuration':'configuration'})
            chosen=timings.merge(selected_map,on=['run','parent','domain','configuration'],how='inner',validate='many_to_one')
            values=chosen.seconds.to_numpy()
            selected_timing.append({'domain':domain,'policy':name,'raw_decision_seconds':quantiles(values),
                'n_active_selected_requests':int((part.selected_configuration!='defer').sum()),
                'over_budget_decisions':int((values>budgets['controller']).sum()),
                'scope':'projection of recorded base-arm decision times onto selected configurations; not a separately measured learned-policy execution'})
            values=part.measured_selector_seconds.to_numpy()
            selector_timing.append({'domain':domain,'policy':name,'raw_selector_call_seconds':quantiles(values),
                'budget_s':budgets['selector'],'over_budget_calls':int((values>budgets['selector']).sum()),
                'scope':'one actual measured selector call per request; no timing branch in conditional main experiment'})
    cov=pd.DataFrame(coverage_by_parent);coverage_pooled=[]
    for name,part in [('known_equal_test_mix',cov[cov.domain.isin(cfg['known_domains'])]),('out_of_bounds',cov[cov.domain=='out_of_bounds'])]:
        active=part[part.active_selected]
        coverage_pooled.append({'population':name,'n_parent_vectors':len(part),
            'covered_vectors':int(part.joint_covered.sum()),'empirical_joint_coverage':float(part.joint_covered.mean()),
            'active_selected_count':len(active),'active_selected_covered':int(active.selected_covered.sum()),
            'active_selected_coverage':float(active.selected_covered.mean()) if len(active) else None,
            'scope':'descriptive pooling of three distinct calibrated models, with equal known-domain test counts; not a certificate for a new pooled model'})
    registered=[]
    for item in certificates:
        registered.append(full[(full.run==item['run'])&(full.policy==item['selected_policy_frozen_before_test'])])
    registered=pd.concat(registered,ignore_index=True)
    report={'schema_version':'workcell-r-v09-posthoc-report-data-1',
        'created_unix':time.time(),'main_out':str(main_out),'analysis_source_sha256':digest(Path(__file__)),
        'scope':'read-only posthoc interpretation of frozen results; no refitting, threshold tuning, recertification or new held-out generation',
        'denominators':{'unique_main_parent_episodes':len(set(all_ids)),'unique_test_parent_episodes':int(full.parent.nunique()),
            'test_policy_rows':len(full),'policies':sorted(full.policy.unique()),'registered_fitted_runs':list(runs),
            'stage_parent_counts':stage_counts,'note':'paired policies share parent episodes; frames, decisions and policy rows are not independent experimental episodes'},
        'conditional_clock':cfg['main_clock'],'selection_scope':cfg['selection_scope'],
        'domain_policy_metrics':metrics,'known_combined_policy_metrics':outcome_metrics(known,['domain','policy'],cfg['loss'],cfg['case_names']),
        'domain_case_policy_metrics':by_case,'run_domain_policy_metrics':by_run,
        'paired_transitions':paired_contrasts(full),
        'case_paired_transitions':paired_contrasts(full,by=('domain','case'),include_identities=False),
        'action_utilization':utilization(full),'stress_failure_diagnostics':stress_failures(full,cfg['case_names']),
        'observation_cost_sensitivity':observation_cost_sensitivity(pd.concat([full,known],ignore_index=True),cfg['loss']),
        'gp_cost_envelope':{'run_domain':coverage_rows,'pooled_descriptive':coverage_pooled},
        'timing':{'base_controller_per_decision':timing_records,'base_controller_per_decision_by_run':timing_by_run,'selected_controller_projection':selected_timing,
            'selector_per_request':selector_timing,'all_base_decisions_seconds':quantiles(timings.seconds),
            'all_base_decision_count':len(timings),'controller_budget_s':budgets['controller'],
            'all_base_excess_budget_count':int((timings.seconds>budgets['controller']).sum()),
            'scope':'held-out decision arrays only; quantiles are not averages of per-episode quantiles; main physical behavior uses reservations, not these observed host times'},
        'certificates':certificates,'registered_policy_metrics':outcome_metrics(registered,['run','domain','policy'],cfg['loss'],cfg['case_names']),
        'limits':['Three registered fits do not establish variation over future training runs.',
            'The main result is conditional on declared bounded computation and synthetic physical assumptions.',
            'All main policies query reuse; learned policies choose controller configurations.',
            'Actuator-catalog inclusion alone does not validate stress motion or measurement assumptions.',
            'Exploratory paired intervals are not an additional release certificate.',
            'Actual SLAM benchmark and synthetic task control are separate until measured end-to-end integration exists.']}
    contrast_path=main_out/'paired_comparisons.csv'
    if contrast_path.exists():
        report['precomputed_exploratory_intervals']=pd.read_csv(track(contrast_path)).to_dict(orient='records')
    optional={}
    for name,location in [('runtime',runtime),('diagnostics',diagnostics),('slam',slam)]:
        if location is None:continue
        location=Path(location).resolve();item={'directory':str(location)}
        if out==location or location in out.parents:raise ValueError('Analysis output overlaps an input evidence track')
        if name=='runtime':
            item=detailed_runtime(location,track,read)
            if item['protocol']['main_protocol_sha256']!=sources[str(main_out/'protocol.json')]['sha256']:
                raise AssertionError('Runtime references a different main study')
        elif name=='diagnostics':
            item=detailed_diagnostics(location,track,read)
            diagnostic_ids={parent for values in item['parent_ids_by_study'].values() for parent in values}
            overlap=diagnostic_ids.intersection(all_ids)
            item['main_parent_id_overlap_count']=len(overlap)
            if overlap:raise AssertionError('Diagnostic parents overlap main parents')
        else:
            item['summary']=read(location/'summary.json')
            if (location/'verification.json').exists():item['verification']=read(location/'verification.json')
            if (location/'protocol.json').exists():item['protocol']=read(location/'protocol.json')
        optional[name]=item
    report['separate_evidence_tracks']=optional
    verification_path=main_out/'verification.json'
    if verification_path.exists():
        verified=read(verification_path)
        if verified['status']!='PASS':raise AssertionError('Independent integration verifier did not pass')
        if verified['main_protocol_sha256']!=sources[str(main_out/'protocol.json')]['sha256']:
            raise AssertionError('Verification references a different protocol')
        report['independent_integration_verification']=verified
    check_source_hashes(protocol['sources'])
    # Recheck every read input before writing the new analysis artifact.
    for path,item in sources.items():
        if digest(path)!=item['sha256']:raise RuntimeError('Input changed during analysis: '+path)
    report['source_files']=sources
    out.mkdir(parents=True,exist_ok=True)
    destination=out/'report_data.json'
    if destination.exists():raise RuntimeError('Existing analysis preserved; choose a new output directory')
    snapshot=out/'analysis_source.py'
    if snapshot.exists():raise RuntimeError('Existing analysis source preserved; choose a new output directory')
    snapshot.write_bytes(Path(__file__).read_bytes())
    report['analysis_source_snapshot']='analysis_source.py'
    write_json(destination,report)
    return {'report_data':str(destination),'sha256':digest(destination),
            'unique_test_parents':int(full.parent.nunique()),'policy_rows':len(full),'input_files_hashed':len(sources)}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--main-out')
    parser.add_argument('--out');parser.add_argument('--runtime');parser.add_argument('--diagnostics');parser.add_argument('--slam')
    parser.add_argument('--diagnostics-only',action='store_true')
    args=parser.parse_args()
    if args.diagnostics_only:
        if not args.diagnostics or not args.out:parser.error('--diagnostics-only requires --diagnostics and --out')
        result=analyze_diagnostics_only(args.diagnostics,args.out)
    else:
        if not args.main_out:parser.error('--main-out is required unless --diagnostics-only')
        result=analyze(args.main_out,args.out,args.runtime,args.diagnostics,args.slam)
    print(json.dumps(result),flush=True)


if __name__=='__main__':main()
