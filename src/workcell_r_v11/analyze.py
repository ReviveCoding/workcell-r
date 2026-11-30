"""Read-only analysis of finalized v0.11 artifacts, independent of policy code.

The paired bootstrap conditions on the saved fitted policies. It is exploratory,
not adjusted for multiplicity, and does not estimate model-training uncertainty.
No code in this module fits a policy or changes a release decision.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import time
import numpy as np
import pandas as pd

IDENTITY = ['run', 'parent', 'domain']
TERMINAL = {'completed':0., 'deferred':1., 'safe_abort':1.1, 'failed':20.}
METHOD_POLICIES = {'paired':'selected_paired', 'consistent':'selected_consistent',
                   'hybrid':'selected_hybrid', 'hgb':'absolute_hgb', 'gp':'absolute_gp'}
BOOL_COLUMNS = ('started','failed','aborted','completed','selector_watchdog_triggered',
                'reserved_clock_completed','reserved_clock_failed','identical_trajectory',
                'watchdog','used_fresh_packet')


def digest(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()


def plain(value):
    if isinstance(value,dict):return {str(k):plain(v) for k,v in value.items()}
    if isinstance(value,(list,tuple)):return [plain(v) for v in value]
    if isinstance(value,np.ndarray):return plain(value.tolist())
    if isinstance(value,(np.integer,np.bool_)):return value.item()
    if isinstance(value,(float,np.floating)):return float(value) if np.isfinite(value) else None
    if isinstance(value,Path):return str(value)
    return value


class Inputs:
    def __init__(self):self.files={}

    def record(self,path):
        p=Path(path).resolve()
        if not p.is_file():raise FileNotFoundError(p)
        self.files[str(p)]={'sha256':digest(p),'size_bytes':p.stat().st_size}
        return p

    def json(self,path):
        return json.loads(self.record(path).read_text())

    def csv(self,path):
        p=self.record(path)
        # Integer parent IDs exceed exact float64 range. Never allow a float
        # conversion on the identity route or merge through an array of floats.
        columns=pd.read_csv(p,nrows=0).columns
        types={k:'int64' for k in ('run','parent','case','repeat') if k in columns}
        df=pd.read_csv(p,dtype=types)
        for c in BOOL_COLUMNS:
            if c not in df:continue
            if df[c].dtype==bool:continue
            mapped=df[c].map({True:True,False:False,'True':True,'False':False,
                              'true':True,'false':False,1:True,0:False})
            if mapped.isna().any():raise ValueError(f'Nonbinary or missing column {c} in {p}')
            df[c]=mapped.astype(bool)
        return df


def unique(frame,keys,label):
    if frame[keys].isna().any().any() or frame.duplicated(keys).any():
        raise ValueError(f'{label}: missing or duplicate identities {keys}')


def validate_losses(frame,label):
    required={'outcome','completed','failed','started','loss','observations_used','guard_checks'}
    if not required.issubset(frame):raise ValueError(f'{label}: incomplete outcome columns')
    if not frame.outcome.isin(TERMINAL).all():raise ValueError(f'{label}: unknown outcome')
    if not np.array_equal(frame.completed.to_numpy(),(frame.outcome=='completed').to_numpy()):
        raise ValueError(f'{label}: inconsistent completion label')
    if not np.array_equal(frame.failed.to_numpy(),(frame.outcome=='failed').to_numpy()):
        raise ValueError(f'{label}: inconsistent failure label')
    if (frame.completed & ~frame.started).any():raise ValueError(f'{label}: completion without start')
    for c,limit in (('observations_used',104),('guard_checks',64)):
        values=frame[c].to_numpy(float)
        if not np.isfinite(values).all() or (values<0).any() or (values>limit).any() or (values!=np.floor(values)).any():
            raise ValueError(f'{label}: count outside declared support: {c}')
    expected=frame.outcome.map(TERMINAL).to_numpy()+.005*frame.observations_used.to_numpy()+.001*frame.guard_checks.to_numpy()
    error=float(np.max(np.abs(expected-frame.loss.to_numpy(float)))) if len(frame) else 0.
    if error>1e-10 or not frame.loss.between(0.,21.).all():raise ValueError(f'{label}: cost basis changed')
    return error


def population(frame):
    if not frame.domain.isin(('nominal','joint_shift','out_of_bounds')).all():
        raise ValueError('Unknown evaluation domain')
    out=frame.copy();out['population']=np.where(out.domain=='out_of_bounds','stress','known')
    return out


def summarize_group(frame,keys):
    rows=[]
    for values,g in frame.groupby(keys,sort=True,dropna=False):
        values=(values,) if not isinstance(values,tuple) else values
        n=len(g);started=int(g.started.sum());failed=int(g.failed.sum())
        row=dict(zip(keys,values))
        row.update(parents=n,started=started,completed=int(g.completed.sum()),failed=failed,
            safe_abort=int((g.outcome=='safe_abort').sum()),deferred=int((g.outcome=='deferred').sum()),
            completion_rate=float(g.completed.mean()),failure_rate=float(g.failed.mean()),
            observed_failure_rate_given_start=failed/started if started else None,
            mean_loss=float(g.loss.mean()),mean_observation_loss=float((.005*g.observations_used).mean()),
            mean_guard_loss=float((.001*g.guard_checks).mean()),
            mean_guard_checks=float(g.guard_checks.mean()),mean_observations_used=float(g.observations_used.mean()),
            actual_reapproaches=int(g.actual_reapproaches.sum()),retry_search_entries=int(g.retry_search_entries.sum()))
        rows.append(row)
    return pd.DataFrame(rows)


def pair_frame(frame,reference,candidate):
    selected=frame[frame.policy.isin((reference,candidate))]
    a=selected[selected.policy==reference].drop(columns='policy')
    b=selected[selected.policy==candidate].drop(columns='policy')
    if not len(a) or not len(b):raise ValueError(f'Missing paired policy {reference}/{candidate}')
    unique(a,IDENTITY,reference);unique(b,IDENTITY,candidate)
    joined=a.merge(b,on=IDENTITY,how='outer',suffixes=('_reference','_candidate'),
                   validate='one_to_one',indicator=True)
    if not joined['_merge'].eq('both').all():raise ValueError(f'Unpaired parents in {reference}/{candidate}')
    if not joined.case_reference.eq(joined.case_candidate).all():raise ValueError('Paired case mismatch')
    if 'obstacle_path_sha256_reference' in joined and not joined.obstacle_path_sha256_reference.eq(joined.obstacle_path_sha256_candidate).all():
        raise ValueError('Paired obstacle truth differs')
    joined['case']=joined.case_reference
    joined['population']=joined.population_reference
    return joined.sort_values(IDENTITY).reset_index(drop=True)


def bootstrap_pair(joined,replicates,seed):
    differences=np.column_stack((
        joined.completed_candidate.to_numpy(int)-joined.completed_reference.to_numpy(int),
        joined.failed_candidate.to_numpy(int)-joined.failed_reference.to_numpy(int),
        joined.loss_candidate.to_numpy(float)-joined.loss_reference.to_numpy(float)))
    rng=np.random.default_rng(seed);sample=np.zeros((replicates,3))
    # Fix each observed run/domain stratum size. A row always carries both
    # policies and all three outcome differences into the same resample.
    indices=joined.groupby(['run','domain'],sort=True).indices
    for idx in indices.values():
        part=differences[np.asarray(idx)]
        sampled=rng.integers(0,len(part),size=(replicates,len(part)))
        sample+=part[sampled].sum(axis=1)
    sample/=len(joined)
    bounds=np.quantile(sample,[.025,.975],axis=0)
    return {name+'_bootstrap95_'+side:float(bounds[i,j])
        for j,name in enumerate(('completion_rate_difference','failure_rate_difference','mean_loss_difference'))
        for i,side in enumerate(('lower','upper'))}


def pair_metrics(joined,reference,candidate,*,replicates=None,seed=0):
    ac=joined.completed_reference.to_numpy(bool);bc=joined.completed_candidate.to_numpy(bool)
    af=joined.failed_reference.to_numpy(bool);bf=joined.failed_candidate.to_numpy(bool)
    row=dict(reference=reference,candidate=candidate,parents=len(joined),
        reference_completed=int(ac.sum()),candidate_completed=int(bc.sum()),
        gained_completions=int((bc&~ac).sum()),lost_completions=int((ac&~bc).sum()),
        completion_count_difference=int(bc.sum()-ac.sum()),completion_rate_difference=float(bc.mean()-ac.mean()),
        reference_failed=int(af.sum()),candidate_failed=int(bf.sum()),
        new_failures=int((bf&~af).sum()),resolved_failures=int((af&~bf).sum()),
        failure_count_difference=int(bf.sum()-af.sum()),failure_rate_difference=float(bf.mean()-af.mean()),
        reference_mean_loss=float(joined.loss_reference.mean()),candidate_mean_loss=float(joined.loss_candidate.mean()),
        mean_loss_difference=float((joined.loss_candidate-joined.loss_reference).mean()),
        reference_reapproaches=int(joined.actual_reapproaches_reference.sum()),
        candidate_reapproaches=int(joined.actual_reapproaches_candidate.sum()))
    row['relative_loss_reduction']=(1-row['candidate_mean_loss']/row['reference_mean_loss']) if row['reference_mean_loss'] else None
    if replicates is not None:row.update(bootstrap_pair(joined,replicates,seed))
    return row


def comparisons(protocol,policies):
    pairs=[tuple(x) for x in protocol['config'].get('ablation_pairs',[])]
    pairs += [('legacy_wait_retry','integrated'),('v10_schedule','integrated'),
              ('integrated','robust_integrated'),('robust_integrated','wide_integrated')]
    for candidate in ('selected_paired','selected_consistent','selected_hybrid'):
        for reference in ('legacy_wait_retry','absolute_hgb','absolute_gp'):
            pairs.append((reference,candidate))
    return list(dict.fromkeys((a,b) for a,b in pairs if a in policies and b in policies))


def main_analysis(main,inputs,replicates):
    protocol=inputs.json(main/'protocol.json');completion=inputs.json(main/'completion.json')
    if not completion.get('complete'):raise ValueError('Main study is incomplete')
    if completion.get('protocol_sha256')!=digest(main/'protocol.json'):
        raise ValueError('Main completion/protocol mismatch')
    frame=population(inputs.csv(main/'test_outcomes.csv'))
    unique(frame,[*IDENTITY,'policy'],'main test')
    units=frame[IDENTITY].drop_duplicates()
    if units.parent.duplicated().any():raise ValueError('Parent identity reused across runs/domains')
    expected_rows=len(units)*frame.policy.nunique()
    if len(frame)!=expected_rows:raise ValueError('Not every parent has every frozen policy')
    costs=validate_losses(frame,'main test')
    registered=protocol['config']['counts'];runs=protocol['config']['runs']
    if sorted(frame.run.unique())!=sorted(runs):raise ValueError('Test run mismatch')
    expected_per_run=2*registered['test_per_domain']+registered['stress']
    if any(len(g)!=expected_per_run for _,g in units.groupby('run')):raise ValueError('Test parent count mismatch')
    for (run,domain),g in units.groupby(['run','domain']):
        expected=registered['stress'] if domain=='out_of_bounds' else registered['test_per_domain']
        if len(g)!=expected:raise ValueError(f'Test parent count differs from protocol in {run}/{domain}')
    if completion.get('independent_test_parents')!=len(units):raise ValueError('Completion parent receipt mismatch')
    for name,value in completion.get('files',{}).items():
        if name=='test_outcomes.csv' and digest(main/name)!=value:raise ValueError('Main outcome receipt hash mismatch')
    cases=protocol['config'].get('case_names',[])
    frame['case_name']=frame['case'].map(dict(enumerate(cases)))
    if frame.case_name.isna().any():raise ValueError('Unregistered case')
    tables={
        'pooled_policy_metrics':summarize_group(frame,['population','policy']),
        'domain_policy_metrics':summarize_group(frame,['domain','policy']),
        'case_policy_metrics':summarize_group(frame,['population','case_name','policy']),
        'domain_case_policy_metrics':summarize_group(frame,['domain','case_name','policy']),
        'run_policy_metrics':summarize_group(frame,['run','population','policy'])}
    paired=[];by_domain=[];by_case=[];by_run=[]
    for ref,cand in comparisons(protocol,set(frame.policy)):
        joined=pair_frame(frame,ref,cand)
        for pop,g in joined.groupby('population',sort=True):
            seed=int.from_bytes(hashlib.sha256(f'v11:{ref}:{cand}:{pop}'.encode()).digest()[:8],'little')
            paired.append(dict(population=pop,**pair_metrics(g.reset_index(drop=True),ref,cand,replicates=replicates,seed=seed)))
        for domain,g in joined.groupby('domain',sort=True):
            by_domain.append(dict(domain=domain,**pair_metrics(g,ref,cand)))
        for (pop,case),g in joined.groupby(['population','case'],sort=True):
            by_case.append(dict(population=pop,case_name=cases[int(case)],**pair_metrics(g,ref,cand)))
        for (run,pop),g in joined.groupby(['run','population'],sort=True):
            by_run.append(dict(run=int(run),population=pop,**pair_metrics(g,ref,cand)))
    tables.update(paired_comparisons=pd.DataFrame(paired),paired_by_domain=pd.DataFrame(by_domain),
                  paired_by_case=pd.DataFrame(by_case),paired_by_run=pd.DataFrame(by_run))
    core=protocol['config']['core_arms'];headroom=[]
    for pop,g in frame.groupby('population',sort=True):
        wide=g.pivot(index=IDENTITY,columns='policy',values='completed')
        loss=g.pivot(index=IDENTITY,columns='policy',values='loss')
        union=wide[core].any(axis=1)
        for policy in ('legacy_wait_retry','selected_paired','selected_consistent','selected_hybrid','absolute_hgb','absolute_gp'):
            selected=wide[policy]
            if (selected & ~union).any():raise ValueError('Selector completion outside fixed core union')
            headroom.append(dict(population=pop,policy=policy,parents=len(wide),core_arms=';'.join(core),
                union_completions=int(union.sum()),policy_completions=int(selected.sum()),
                missed_union_completions=int((union&~selected).sum()),
                hindsight_minimum_recorded_core_mean_loss=float(loss[core].min(axis=1).mean()),
                scope='hindsight_fixed_arm_recordings_not_causal_or_safely_attainable'))
    tables['fixed_core_headroom']=pd.DataFrame(headroom)
    overview=dict(independent_test_parents=len(units),policy_rows=len(frame),fitted_runs=len(runs),
        policies=frame.policy.nunique(),known_parents=units[units.domain!='out_of_bounds'].shape[0],
        stress_parents=units[units.domain=='out_of_bounds'].shape[0],
        maximum_loss_recomputation_error=costs,scope=protocol['config']['scope'],
        clock=protocol['config']['clock'],smoke=bool(protocol.get('smoke',False)))
    return protocol,frame,tables,overview


def coverage_analysis(main,protocol,frame,inputs):
    coverage=[];calibration=[];selection=[]
    for run in protocol['config']['runs']:
        folder=main/f'run_{run}'
        cal=inputs.json(folder/'calibration.json');freeze=inputs.json(folder/'model_freeze.json')
        choices=inputs.json(folder/'selection_freeze.json')
        for method,entry in cal.items():
            policy=METHOD_POLICIES[method];q=entry.get('additive_quantile',entry.get('q'))
            fingerprint=entry.get('fingerprint',entry.get('policy_fingerprint'))
            if freeze['policy_fingerprints'][policy]!=fingerprint:raise ValueError('Calibration policy fingerprint mismatch')
            vacuous=bool(entry['vacuous'])
            if entry.get('policy_changed',entry.get('used_to_change_policy',False)):
                raise ValueError('Calibration reports a changed deployment policy')
            calibration.append(dict(run=run,policy=policy,
                parents=entry.get('n_parents',entry.get('n_parent_requests')),
                nondefer=entry.get('n_nondefer',entry.get('n_selected_configurations')),
                rank=entry.get('finite_sample_rank',entry.get('rank')),
                target=entry.get('coverage',entry.get('coverage_target')),quantile=q,vacuous=vacuous,
                nonvacuous_finite=bool(not vacuous and q is not None and np.isfinite(q)),
                numeric_finite_quantile=bool(q is not None and np.isfinite(q)),
                policy_changed=bool(entry.get('policy_changed',entry.get('used_to_change_policy',False))),
                fingerprint=fingerprint))
        for method,entry in choices.get('paired',{}).get('methods',{}).items():
            selected=entry['selected']
            selection.append(dict(run=run,policy=METHOD_POLICIES[method],
                constraints_satisfied=entry['selection_constraints_satisfied'],
                completion_rate=selected['completion_rate'],completion_difference=selected['completion_difference'],
                mean_cost=selected['mean_cost'],override_rate=selected['override_rate'],
                parameters=json.dumps(selected['parameters'],sort_keys=True)))
        for domain in ('nominal','joint_shift','out_of_bounds'):
            report=inputs.json(folder/f'test_{domain}_coverage.json')
            for method,entry in report.items():
                n=entry.get('n_parents',entry.get('n_requests'))
                active=entry.get('nondefer_count',entry.get('n_active_configurations'))
                hit=entry.get('nondefer_covered',entry.get('n_selected_costs_covered'))
                if not 0<=hit<=active<=n:raise ValueError('Invalid selected-cost coverage counts')
                selected_rows=frame[(frame.run==run)&(frame.domain==domain)&(frame.policy==METHOD_POLICIES[method])]
                if n!=len(selected_rows) or active!=int((selected_rows.selected_configuration!='defer').sum()):
                    raise ValueError('Coverage denominator differs from recorded frozen policy selections')
                coverage.append(dict(run=run,domain=domain,population='stress' if domain=='out_of_bounds' else 'known',
                    policy=METHOD_POLICIES[method],parents=n,nondefer=active,nondefer_covered=hit,
                    nondefer_coverage=hit/active if active else None,
                    reported_all_covered=entry.get('covered'),
                    reported_all_coverage=entry.get('coverage'),
                    vacuous=bool(cal[method]['vacuous'])))
    cdf=pd.DataFrame(coverage);pooled=[]
    for (pop,policy),g in cdf.groupby(['population','policy'],sort=True):
        active=int(g.nondefer.sum());hit=int(g.nondefer_covered.sum())
        pooled.append(dict(population=pop,policy=policy,parents=int(g.parents.sum()),
            nondefer=active,nondefer_covered=hit,nondefer_coverage=hit/active if active else None,
            vacuous_run_domains=int(g.vacuous.sum()),run_domains=len(g),
            guarantee='exchangeable_fixed_nondefer_population_only_no_domain_shift_or_physical_safety_guarantee'))
    return {'coverage_per_run_domain':cdf,'coverage_pooled':pd.DataFrame(pooled),
            'calibration_status':pd.DataFrame(calibration),'selection_choices':pd.DataFrame(selection)}


def certificate_analysis(main,extension,protocol,inputs):
    tables=[];groups=[];release=[];endpoint='unavailable_combined_extension_not_supplied'
    extension_protocol=None
    if extension is not None:
        extension_protocol=inputs.json(extension/'protocol.json');done=inputs.json(extension/'completion.json')
        if not done.get('complete'):raise ValueError('Certification extension is incomplete')
        if extension_protocol['main_protocol_sha256']!=digest(main/'protocol.json'):
            raise ValueError('Extension/main protocol mismatch')
        if sorted(extension_protocol['runs'])!=sorted(protocol['config']['runs']):raise ValueError('Extension run mismatch')
        if extension_protocol['release_endpoint']!='combined1600only':raise ValueError('Unregistered release endpoint')
        endpoint=extension_protocol['release_endpoint']
    for run in protocol['config']['runs']:
        sources=[('initial_diagnostic',main/f'run_{run}'/'certificate.json',False)]
        if extension is not None:sources.append(('combined_release',extension/f'run_{run}'/'combined_certificate.json',True))
        for name,path,eligible in sources:
            cert=inputs.json(path)
            if {x['policy'] for x in cert['policies']}!=set(protocol['config']['certification_candidates']):
                raise ValueError('Certificate candidate family differs from protocol')
            csv_path=(extension/f'run_{run}'/'combined_certification.csv' if eligible
                      else main/f'run_{run}'/'certification.csv')
            raw=inputs.csv(csv_path)
            unique(raw,['parent','policy'],'certification');validate_losses(raw,'certification')
            if raw.parent.nunique()!=cert['parent_episodes'] or not raw.domain.isin(protocol['config']['known_domains']).all():
                raise ValueError('Certificate parent count or population differs from recorded rows')
            if eligible:
                receipt=inputs.json(extension/f'run_{run}'/'completion.json')
                if (not receipt.get('complete') or not receipt.get('combined1600_is_release_endpoint')
                        or not receipt.get('frozen_models_unchanged')):
                    raise ValueError('Combined endpoint completion missing')
                if digest(csv_path)!=receipt['combined_csv_sha256']:raise ValueError('Combined certificate CSV changed')
                if cert['parent_episodes']!=extension_protocol['combined_parents_per_run']:
                    raise ValueError('Combined endpoint parent count mismatch')
            level=cert['policy_test_level']
            for item in cert['policies']:
                observed=raw[raw.policy==item['policy']]
                if len(observed)!=cert['parent_episodes']:raise ValueError('Missing certified policy parent rows')
                case_ids={n:i for i,n in enumerate(protocol['config']['case_names'])}
                for group in item['groups']:
                    group_name=group['group']
                    if group_name=='all':mask=np.ones(len(observed),bool)
                    elif group_name in protocol['config']['known_domains']:mask=(observed.domain==group_name).to_numpy()
                    elif group_name in case_ids:mask=(observed['case']==case_ids[group_name]).to_numpy()
                    elif '__' in group_name:
                        domain,case_name=group_name.split('__',1)
                        if domain not in protocol['config']['known_domains'] or case_name not in case_ids:
                            raise ValueError('Unknown certification group')
                        mask=((observed.domain==domain)&(observed['case']==case_ids[case_name])).to_numpy()
                    else:raise ValueError('Unknown certification group')
                    started=mask&observed.started.to_numpy(bool)
                    counts=(int(mask.sum()),int(started.sum()),int((started&observed.failed.to_numpy(bool)).sum()))
                    if counts!=(group['n_parents'],group['n_executed'],group['n_failed_executed']):
                        raise ValueError('Certificate subgroup counts differ from recorded parents')
                utility=item['utility_results']
                def passed(key):
                    value=utility[key]
                    return bool(value.get('passes_at_policy_level',value['p_value']<=level))
                row=dict(run=run,endpoint=name,release_eligible=eligible,policy=item['policy'],
                    parents=cert['parent_episodes'],policy_test_level=level,
                    zero_failure_execution_requirement=cert['zero_failure_execution_requirement'],
                    risk_groups=len(item['groups']),risk_groups_passed=sum(x['pass'] for x in item['groups']),
                    minimum_group_executions=min(x['n_executed'] for x in item['groups']),
                    maximum_group_risk_upper=max(x['risk_upper_at_policy_level'] for x in item['groups']),
                    risk_passed=item['risk_criteria_pass'],
                    completion_floor_passed=passed('completion_floor'),
                    completion_noninferiority_passed=passed('completion_noninferiority'),
                    mean_cost_passed=passed('mean_cost_below_limit'),
                    paired_cost_passed=passed('paired_cost_superiority'),
                    all_criteria_passed=item['certified_under_declared_assumptions'],
                    release_passed=bool(eligible and item['certified_under_declared_assumptions']),
                    joint_p_value=item['joint_p_value'],
                    failed_components=';'.join(k for k,v in item['component_p_values'].items() if v>level))
                tables.append(row)
                for group in item['groups']:groups.append(dict(run=run,endpoint=name,policy=item['policy'],**group))
                if eligible:release.append(row)
    summary=dict(release_endpoint=endpoint,release_candidate_fit_count=len(release),
        release_passed_count=sum(x['release_passed'] for x in release),
        release_passed=[{'run':x['run'],'policy':x['policy']} for x in release if x['release_passed']],
        initial_certification_is_diagnostic_only=True,
        physical_robot_safety_certification=False,
        uncertainty_scope='IUT over registered criteria/groups; Bonferroni across frozen policies and fits; assumptions conditional')
    return {'certificate_policy_gates':pd.DataFrame(tables),'certificate_group_gates':pd.DataFrame(groups)},summary


def runtime_analysis(folder,inputs,main_protocol_sha256=None):
    protocol=inputs.json(folder/'protocol.json');verification=inputs.json(folder/'verification.json')
    if not verification.get('passed'):raise ValueError('Runtime verification has not passed')
    if main_protocol_sha256 is not None and protocol['main_protocol_sha256']!=main_protocol_sha256:
        raise ValueError('Runtime was not run against this frozen main protocol')
    frame=population(inputs.csv(folder/'outcomes.csv'));times=inputs.csv(folder/'decision_times.csv')
    unique(frame,[*IDENTITY,'policy','repeat'],'runtime');validate_losses(frame,'runtime')
    expected={(int(p),d) for d,ps in protocol['parents'].items() for p in ps}
    observed=set(frame[['parent','domain']].itertuples(index=False,name=None))
    if observed!=expected or set(frame.policy)!=set(protocol['policies']):
        raise ValueError('Runtime population or policy differs from its protocol')
    if len(frame)!=len(expected)*len(protocol['policies'])*protocol['repeats']:
        raise ValueError('Runtime repeat/parent/policy rows incomplete')
    if not np.isfinite(times.seconds).all() or (times.seconds<0).any():raise ValueError('Invalid runtime durations')
    timing_keys=['parent','domain','policy','repeat']
    merged=times.merge(frame[timing_keys],on=timing_keys,how='left',validate='many_to_one',indicator=True)
    if not merged['_merge'].eq('both').all():raise ValueError('Runtime decision without outcome')
    if len(times)!=int(frame.guard_checks.sum()):raise ValueError('Runtime decision count mismatch')
    if int(times.watchdog.sum())!=int(frame.compute_watchdogs.sum()):
        raise ValueError('Runtime watchdog counts differ from decisions')
    rows=[];domains=[];by_repeat=[];variability=[]
    def summarize(g,key):
        selected=times.merge(g[timing_keys],on=timing_keys,how='inner',validate='many_to_one')
        values=selected.seconds.to_numpy(float)
        selector=g.loc[g.selector_seconds>0,'selector_seconds'].to_numpy(float)
        result=dict(key,independent_parents=int(g.parent.nunique()),repeated_policy_rows=len(g),
            repeats=int(g.repeat.nunique()),started=int(g.started.sum()),completed=int(g.completed.sum()),
            failed=int(g.failed.sum()),unique_parents_with_any_failure=int(g.loc[g.failed,'parent'].nunique()),
            mean_loss=float(g.loss.mean()),controller_watchdogs=int(g.compute_watchdogs.sum()),
            selector_watchdogs=int(g.selector_watchdog_triggered.sum()),decision_count=len(values),
            decision_p50_s=float(np.quantile(values,.5)) if len(values) else None,
            decision_p95_s=float(np.quantile(values,.95)) if len(values) else None,
            decision_p99_s=float(np.quantile(values,.99)) if len(values) else None,
            decision_max_s=float(values.max()) if len(values) else None,
            observed_over_budget_decisions=int((values>protocol['controller_budget_s']).sum()),
            selector_calls=len(selector),selector_p50_s=float(np.quantile(selector,.5)) if len(selector) else None,
            selector_p95_s=float(np.quantile(selector,.95)) if len(selector) else None,
            selector_p99_s=float(np.quantile(selector,.99)) if len(selector) else None,
            reserved_clock_completed=int(g.reserved_clock_completed.sum()),
            gained_completions_against_reserved=int((g.completed&~g.reserved_clock_completed).sum()),
            lost_completions_against_reserved=int((~g.completed&g.reserved_clock_completed).sum()),
            new_failures_against_reserved=int((g.failed&~g.reserved_clock_failed).sum()),
            resolved_failures_against_reserved=int((~g.failed&g.reserved_clock_failed).sum()),
            mean_loss_difference_from_reserved=float((g.loss-g.reserved_clock_loss).mean()))
        return result
    for policy,g in frame.groupby('policy',sort=True):
        rows.append(summarize(g,{'policy':policy}))
        spread=g.groupby(['parent','domain']).agg(outcomes=('outcome','nunique'),arms=('selected_configuration','nunique'))
        variability.append(dict(policy=policy,independent_parents=len(spread),
            parents_with_repeat_outcome_changes=int((spread.outcomes>1).sum()),
            parents_with_repeat_selected_arm_changes=int((spread.arms>1).sum())))
    for (policy,domain),g in frame.groupby(['policy','domain'],sort=True):
        domains.append(summarize(g,{'policy':policy,'domain':domain}))
    for (policy,repeat),g in frame.groupby(['policy','repeat'],sort=True):
        by_repeat.append(summarize(g,{'policy':policy,'repeat':int(repeat)}))
    return {'runtime_policy':pd.DataFrame(rows),'runtime_domain':pd.DataFrame(domains),
        'runtime_repeat':pd.DataFrame(by_repeat),'runtime_variability':pd.DataFrame(variability)},dict(
            independent_parents=int(frame.parent.nunique()),repeated_rows=len(frame),decisions=len(times),
            new_independent_parents=0,same_main_test_parent_subset=True,
            repeated_rows_independent=False,latency_quantiles='pooled decisions; correlated within parent and repeat',
            clock_replays_identical=bool(verification['all_clock_replays_identical']),
            scope=protocol['scope'],physical_robot_hardware=False)


def query_analysis(folder,inputs,main_sources=None):
    protocol=inputs.json(folder/'protocol.json');verification=inputs.json(folder/'verification.json')
    if not verification.get('passed'):raise ValueError('Query verification has not passed')
    if main_sources is not None and protocol['source_hashes']!=main_sources:
        raise ValueError('Query policy sources differ from the frozen main study')
    frame=population(inputs.csv(folder/'outcomes.csv'));saved=inputs.csv(folder/'paired_contrasts.csv')
    unique(frame,[*IDENTITY,'policy','condition'],'query');validate_losses(frame,'query')
    charges={'immediate_reuse':0.,'delayed_passive':0.,
             'delayed_onefresh':protocol['additional_query_charge'],
             'delayed_fresh_revised':protocol['additional_query_charge']}
    expected_parents=protocol['per_domain']*len(protocol['domains'])
    if (frame.parent.nunique()!=expected_parents or set(frame.policy)!=set(protocol['arms']) or
            set(frame.condition)!=set(charges) or len(frame)!=expected_parents*len(protocol['arms'])*len(charges)):
        raise ValueError('Query population or condition rows incomplete')
    if not np.allclose(frame.query_charge,frame.condition.map(charges),atol=1e-12,rtol=0):
        raise ValueError('Query acquisition charges differ from the protocol')
    if not np.allclose(frame.loss_with_query_charge,frame.loss+frame.query_charge,atol=1e-12,rtol=0):
        raise ValueError('Query acquisition charge does not match controller loss')
    contrasts=[('waiting','immediate_reuse','delayed_passive'),
               ('single_packet','delayed_passive','delayed_onefresh'),
               ('cache_revision','delayed_onefresh','delayed_fresh_revised')]
    pairs=[];summaries=[];domain_summaries=[]
    for label,control,treatment in contrasts:
        a=frame[frame.condition==control];b=frame[frame.condition==treatment]
        key=[*IDENTITY,'policy']
        joined=a.merge(b,on=key,how='outer',validate='one_to_one',indicator=True,suffixes=('_control','_treatment'))
        if not joined['_merge'].eq('both').all():raise ValueError('Unpaired query conditions')
        for row in joined.itertuples(index=False):
            ref=saved[(saved.parent==row.parent)&(saved.domain==row.domain)&(saved.arm==row.policy)&
                      (saved.control==control)&(saved.treatment==treatment)]
            if len(ref)!=1:raise ValueError('Missing/duplicate saved query contrast')
            same=row.trajectory_sha256_control==row.trajectory_sha256_treatment
            dc=int(row.completed_treatment)-int(row.completed_control)
            df=int(row.failed_treatment)-int(row.failed_control)
            if bool(ref.iloc[0].identical_trajectory)!=same or int(ref.iloc[0].completion_difference)!=dc or int(ref.iloc[0].failure_difference)!=df:
                raise ValueError('Query saved contrast differs from outcome rows')
            pairs.append(dict(run=int(row.run),parent=int(row.parent),domain=row.domain,
                population=row.population_control,arm=row.policy,contrast=label,control=control,treatment=treatment,
                trajectory_changed=not same,
                gained_completion=bool(row.completed_treatment and not row.completed_control),
                lost_completion=bool(row.completed_control and not row.completed_treatment),
                new_failure=bool(row.failed_treatment and not row.failed_control),
                resolved_failure=bool(row.failed_control and not row.failed_treatment),
                completion_difference=dc,failure_difference=df,
                controller_loss_difference=float(row.loss_treatment-row.loss_control),
                acquisition_charge_difference=float(row.query_charge_treatment-row.query_charge_control),
                loss_including_query_difference=float(row.loss_with_query_charge_treatment-row.loss_with_query_charge_control),
                used_fresh_packet=bool(ref.iloc[0].used_fresh_packet)))
    pdf=pd.DataFrame(pairs)
    def summary(g,keys):
        return dict(keys,paired_parents=len(g),trajectory_changes=int(g.trajectory_changed.sum()),
            gained_completions=int(g.gained_completion.sum()),lost_completions=int(g.lost_completion.sum()),
            completion_difference=int(g.completion_difference.sum()),new_failures=int(g.new_failure.sum()),
            resolved_failures=int(g.resolved_failure.sum()),failure_difference=int(g.failure_difference.sum()),
            mean_controller_loss_difference=float(g.controller_loss_difference.mean()),
            mean_acquisition_charge_difference=float(g.acquisition_charge_difference.mean()),
            mean_loss_including_query_difference=float(g.loss_including_query_difference.mean()),
            fresh_packet_used=int(g.used_fresh_packet.sum()))
    for (arm,label),g in pdf.groupby(['arm','contrast'],sort=True):summaries.append(summary(g,{'arm':arm,'contrast':label}))
    for (arm,label,domain),g in pdf.groupby(['arm','contrast','domain'],sort=True):
        domain_summaries.append(summary(g,{'arm':arm,'contrast':label,'domain':domain}))
    return {'query_paired_rows':pdf,'query_contrasts':pd.DataFrame(summaries),
        'query_contrasts_by_domain':pd.DataFrame(domain_summaries)},dict(
            independent_parents=int(frame.parent.nunique()),condition_policy_rows=len(frame),paired_contrasts=len(pdf),
            query_charge=protocol['additional_query_charge'],cost_basis_preserved=True,
            condition_rows_are_not_independent_parents=True,
            scope=protocol['scope'],adaptive_query_value_model_validated=False)


def run(main,out,*,extension=None,runtime=None,query=None,replicates=2000):
    main=Path(main).resolve();out=Path(out).resolve();inputs=Inputs()
    if replicates<2:raise ValueError('At least two bootstrap replicates required')
    if out.exists() and any(out.iterdir()):raise ValueError('Preserve existing analysis; use a new output directory')
    extension=Path(extension).resolve() if extension is not None else None
    runtime=Path(runtime).resolve() if runtime is not None else None
    query=Path(query).resolve() if query is not None else None
    protocol,frame,tables,overview=main_analysis(main,inputs,replicates)
    tables.update(coverage_analysis(main,protocol,frame,inputs))
    ct,certificate=certificate_analysis(main,extension,protocol,inputs);tables.update(ct)
    runtime_summary=None;query_summary=None
    if runtime is not None:
        rt,runtime_summary=runtime_analysis(runtime,inputs,digest(main/'protocol.json'));tables.update(rt)
    if query is not None:
        qt,query_summary=query_analysis(query,inputs,protocol['sources']);tables.update(qt)
    inputs.record(Path(__file__))
    report=dict(version='v11-readonly-analysis-v1',main=overview,certification=certificate,
        runtime=runtime_summary,query=query_summary,
        bootstrap=dict(replicates=replicates,interval='percentile2.5_to97.5',
            strata='run × domain; paired parent resampling within each fixed-size stratum',
            fitted_policies_fixed=True,exploratory=True,multiplicity_adjusted=False,
            training_uncertainty_included=False,used_for_release_decisions=False,
            scope='descriptive fixed-fit uncertainty; zero observed failures can give degenerate bootstrap intervals, not a population risk bound'),
        difference_signs=dict(completion='candidate minus reference; positive is more completions',
            failure='candidate minus reference; positive is more failures',
            loss='candidate minus reference; negative is lower preserved proxy loss'),
        table_rows={name:len(table) for name,table in tables.items()},
        tables={name:table.to_dict('records') for name,table in tables.items()})
    out.mkdir(parents=True,exist_ok=True)
    for name,table in tables.items():table.to_csv(out/(name+'.csv'),index=False)
    (out/'analysis.json').write_text(json.dumps(plain(report),indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    sources=dict(created_unix=time.time(),inputs=inputs.files,
        outputs={p.name:{'sha256':digest(p),'size_bytes':p.stat().st_size} for p in sorted(out.iterdir()) if p.is_file()},
        policy_sources_modified=False,models_refitted=False)
    (out/'sources.json').write_text(json.dumps(sources,indent=2,ensure_ascii=False)+'\n')
    return dict(output=str(out),main=overview,certification=certificate,table_rows=report['table_rows'])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--main',required=True);parser.add_argument('--out',required=True)
    parser.add_argument('--extension');parser.add_argument('--runtime');parser.add_argument('--query')
    parser.add_argument('--bootstrap-replicates',type=int,default=2000)
    args=parser.parse_args()
    print(json.dumps(plain(run(args.main,args.out,extension=args.extension,runtime=args.runtime,
        query=args.query,replicates=args.bootstrap_replicates)),ensure_ascii=False,allow_nan=False))
