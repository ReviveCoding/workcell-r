"""Read completed frozen v10 results; never run or retune a policy.

The paired intervals condition on the registered fitted policies. They resample
parents within each run and domain, do not resample fitted models, and are
exploratory without multiplicity correction. No output is written before all
completion, identity, numerical and coverage checks finish.
"""
from __future__ import annotations
import os
for _key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS','NUMEXPR_NUM_THREADS'):
    os.environ.setdefault(_key,'1')
import argparse
import hashlib
import json
from pathlib import Path
import joblib
import numpy as np
import pandas as pd
from .selection import coverage_report


PAIRS=(
 ('speed_adaptive','legacy_speed_fixed'),
 ('legacy_joint_adaptive','legacy_joint_fixed'),
 ('speed_adaptive','legacy_joint_adaptive'),
 ('schedule_retry','legacy_wait_retry'),
 ('schedule_catalog','legacy_robust_wait_retry'),
 ('schedule_wide','schedule_catalog'),
 ('learned_hgb','legacy_wait_retry'),
 ('learned_gp','learned_hgb'),
)
POPULATIONS=('nominal','joint_shift','out_of_bounds','known')
STAGES=('train','selection','calibration','certification','test_nominal','test_joint_shift','test_out_of_bounds')
INTERVAL_SCOPE=('paired parent bootstrap within fixed run and domain strata, conditional on the registered fitted policies; '
                'exploratory, no multiplicity correction, no future-refit variation')


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def plain(v):
    if isinstance(v,dict):return {str(k):plain(x) for k,x in v.items()}
    if isinstance(v,(list,tuple)):return [plain(x) for x in v]
    if isinstance(v,np.ndarray):return plain(v.tolist())
    if isinstance(v,(np.integer,np.bool_)):return v.item()
    if isinstance(v,(float,np.floating)):return float(v) if np.isfinite(v) else None
    return v


def read_json(path):
    return json.loads(Path(path).read_text())


def bool_column(series):
    if series.dtype==bool:return series
    m=series.map({'True':True,'False':False,'true':True,'false':False,'1':True,'0':False,1:True,0:False})
    if m.isna().any():raise AssertionError('Missing or invalid binary observation '+str(series.name))
    return m.astype(bool)


def subset(df,population):
    return df[df.domain.isin(('nominal','joint_shift'))] if population=='known' else df[df.domain==population]


def metrics(frame):
    n=len(frame);started=int(frame.started.sum());failed=int(frame.failed.sum())
    fields={'requests':n,'started':started,'completed':int(frame.completed.sum()),'failed':failed,
        'deferred':int((frame.outcome=='deferred').sum()),'safe_abort':int((frame.outcome=='safe_abort').sum()),
        'failed_without_start':int((frame.failed&~frame.started).sum()),
        'completion_per_request':float(frame.completed.mean()),'start_per_request':float(frame.started.mean()),
        'failure_per_request':float(frame.failed.mean()),'failure_per_started':failed/started if started else None,
        'mean_loss':float(frame.loss.mean()),'mean_terminal_loss':float(frame.terminal_loss.mean()),
        'mean_observation_loss':float(frame.observation_loss.mean()),'mean_guard_loss':float(frame.guard_loss.mean()),
        'mean_distinct_captures_consulted':float(frame.observations_used.mean()),
        'mean_guard_checks':float(frame.guard_checks.mean()),
        'retry_search_entries':int(frame.retry_search_entries.sum()),
        'actual_reapproaches':int(frame.actual_reapproaches.sum()),
        'requests_with_actual_reapproach':int((frame.actual_reapproaches>0).sum()),
        'completed_after_reapproach':int((frame.completed&(frame.actual_reapproaches>0)).sum()),
        'minimum_margin_min':float(frame.minimum_margin.min())}
    return fields


def grouped_metrics(frame,columns):
    rows=[]
    for keys,g in frame.groupby(columns,sort=True,dropna=False):
        if not isinstance(keys,tuple):keys=(keys,)
        rows.append({**dict(zip(columns,keys)),**metrics(g)})
    return rows


def pair_data(df,left,right):
    columns=['run','domain','parent','case','completed','started','failed','loss','outcome']
    a=df[df.policy==left][columns].set_index(['run','parent']).sort_index()
    b=df[df.policy==right][columns].set_index(['run','parent']).sort_index()
    if not a.index.equals(b.index) or not a[['domain','case']].equals(b[['domain','case']]):
        raise AssertionError('Unpaired or mismatched parents in '+left+' versus '+right)
    return a,b


def transitions(a,b):
    return {'requests':len(a),'completion_gained':int((a.completed&~b.completed).sum()),
        'completion_lost':int((~a.completed&b.completed).sum()),
        'existing_failures_rescued':int((~a.failed&b.failed).sum()),
        'new_failures':int((a.failed&~b.failed).sum()),
        'new_starts':int((a.started&~b.started).sum()),'starts_removed':int((~a.started&b.started).sum()),
        'mean_completion_difference':float(a.completed.mean()-b.completed.mean()),
        'mean_failure_difference':float(a.failed.mean()-b.failed.mean()),
        'mean_loss_difference':float((a.loss-b.loss).mean())}


def paired_analysis(df,replicates):
    intervals=[];changes=[];case_changes=[]
    for pidx,(left,right) in enumerate(PAIRS):
        for didx,domain in enumerate(POPULATIONS):
            a,b=pair_data(subset(df,domain),left,right)
            changes.append({'population':domain,'left':left,'right':right,**transitions(a,b)})
            for case in sorted(a['case'].unique()):
                mask=a['case']==case
                case_changes.append({'population':domain,'case':int(case),'left':left,'right':right,**transitions(a[mask],b[mask])})
            diff=np.column_stack((a.completed.astype(float)-b.completed.astype(float),
                                  a.failed.astype(float)-b.failed.astype(float),a.loss-b.loss))
            # Resampling preserves each recorded run/domain proportion. Runs and
            # their fitted models remain fixed. All policies use paired indices.
            strata=[]
            for key,indices in a.reset_index().groupby(['run','domain'],sort=True).indices.items():
                strata.append((key,np.asarray(indices,int)))
            rng=np.random.default_rng(np.random.SeedSequence([20261126,1010,770,pidx,didx]))
            boots=np.zeros((replicates,3))
            for _,ix in strata:
                d=diff[ix];n=len(d)
                for begin in range(0,replicates,200):
                    end=min(replicates,begin+200)
                    sample=rng.integers(0,n,size=(end-begin,n))
                    boots[begin:end]+=d[sample].mean(axis=1)*(n/len(diff))
            for j,metric in enumerate(('completed','failed','loss')):
                lo,hi=np.quantile(boots[:,j],[.025,.975])
                intervals.append({'population':domain,'left':left,'right':right,'metric':metric,
                    'n_paired_parents':len(diff),'fixed_runs':a.index.get_level_values('run').nunique(),
                    'strata':len(strata),'mean_difference':float(diff[:,j].mean()),
                    'ci95_low':float(lo),'ci95_high':float(hi),'bootstrap_replicates':replicates,
                    'degenerate_observed_difference':bool(np.all(diff[:,j]==diff[0,j])),
                    'scope':INTERVAL_SCOPE})
    return pd.DataFrame(intervals),changes,case_changes


def certificate_summary(report):
    out={'method':report['method'],'claim_type':report['claim_type'],
        'policy_test_level':report['policy_test_level'],'risk_limit':report['target_conditional_risk'],
        'zero_failure_execution_requirement':report['zero_failure_execution_requirement'],
        'assumptions':report['assumptions'],'assumptions_satisfied':report['assumptions_satisfied'],
        'certified_policy_names':report['certified_policy_names'],'policies':[],
        'numerical_bound_scope':report['numerical_bound_scope']}
    for p in report['policies']:
        failed=[g for g in p['groups'] if not g['pass']]
        out['policies'].append({'policy':p['policy'],'certified':p['certified_under_declared_assumptions'],
            'risk_pass':p['risk_criteria_pass'],'utility_pass':p['utility_criteria_pass'],
            'component_p_values':p['component_p_values'],'joint_p_value':p['joint_p_value'],
            'failed_risk_group_count':len(failed),'zero_execution_groups':sum(g['n_executed']==0 for g in p['groups']),
            'failed_risk_groups':failed,'utility_results':p['utility_results'],
            'n_failed_without_execution':p['n_failed_without_execution']})
    return out


def timing_summary(timing,budget):
    rows=[]
    def aggregate(g):
        v=g.seconds.to_numpy(float)
        return {'decisions':len(v),'p50_ms':float(np.quantile(v,.5)*1000),
            'p95_ms':float(np.quantile(v,.95)*1000),'max_ms':float(v.max()*1000),
            'mean_ms':float(v.mean()*1000),'measured_over_budget':int((v>budget).sum()),
            'over_budget_fraction':float(np.mean(v>budget))}
    for keys,g in timing.groupby(['stage','configuration','phase'],sort=True):
        rows.append(dict(zip(('data_stage','configuration','decision_phase'),keys))|aggregate(g))
    return {'all_recorded_stages':aggregate(timing),'stage_configuration_phase':rows,
        'budget_seconds':budget,
        'scope':'recorded shared-host CPU time in conditional-clock policy runs; overrun never changes main-study decisions; no hardware deadline guarantee'}


def cost_sensitivity(df):
    rows=[]
    for population in POPULATIONS:
        for policy,g in subset(df,population).groupby('policy',sort=True):
            terminal=float(g.terminal_loss.mean());guards=float(g.guard_loss.mean())
            captures=float(g.observations_used.mean());without=terminal+guards
            threshold=(1.-without)/captures if captures>0 else None
            rows.append({'population':population,'policy':policy,'n_requests':len(g),
                'terminal_cost':terminal,'guard_cost':guards,'mean_consulted_captures':captures,
                'cost_without_observation_charge':without,'observation_price_break_even':threshold,
                'registered_observation_price':.005,
                'nonnegative_price_can_strictly_beat_defer':bool(without<1.),
                'fixed_outcome_reweighting':[{'price':price,'mean_cost':without+price*captures}
                    for price in (0.,.001,.0025,.005)]})
    return {'scope':'posthoc sensitivity of legacy proxy on the SAME saved actions; no retraining, rollout, physical acquisition cost or recertification claim',
        'guard_price_unchanged':.001,'terminal_prices_unchanged':{'completed':0.,'deferred':1.,'safe_abort':1.1,'failed':20.},
        'rows':rows}


def analyze(out):
    out=Path(out).resolve()
    completion=read_json(out/'completion.json');protocol=read_json(out/'protocol.json')
    if not completion.get('complete'):raise RuntimeError('Study is incomplete; analysis is prohibited')
    workspace=Path(__file__).resolve().parent.parent
    for relative,expected_sha in protocol['sources'].items():
        source=workspace/relative
        if not source.is_file() or sha(source)!=expected_sha:
            raise RuntimeError('Frozen source changed before analysis: '+relative)
    analyzer_key=str(Path(__file__).resolve().relative_to(workspace))
    if not protocol.get('smoke') and analyzer_key not in protocol['sources']:
        raise RuntimeError('Final analysis source was not frozen in the primary protocol')
    cfg=protocol['config'];runs=cfg['runs'];input_hashes={}
    if completion['runs']!=runs:raise AssertionError('Completion run list differs from protocol')
    def track(path):
        input_hashes[str(Path(path).relative_to(out))]=sha(path);return path
    track(out/'completion.json');track(out/'protocol.json')
    counts=cfg['counts'];expected={'train':counts['train'],'selection':counts['selection'],
        'calibration':counts['calibration'],'certification':counts['certification'],
        'test_nominal':counts['test_per_domain'],'test_joint_shift':counts['test_per_domain'],
        'test_out_of_bounds':counts['stress']}
    frames=[];all_ids=[];stage_counts=[];timings=[];selector_timings=[];certificates=[];selections=[];calibrations=[];coverages=[]
    recomputed_actions=0;checked_source_receipts=0
    for run in runs:
        folder=out/f'run_{run}';done=read_json(track(folder/'complete.json'))
        if not done.get('complete') or done.get('protocol_sha256')!=sha(out/'protocol.json'):
            raise AssertionError('Incomplete or mismatched run '+str(run))
        for name,expected_sha in done['files'].items():
            path=folder/name
            if sha(path)!=expected_sha:raise AssertionError('Changed saved run file '+str(path))
            track(path);checked_source_receipts+=1
        selection=read_json(folder/'selection_freeze.json');selections.append({'run':run,**selection})
        cal=read_json(folder/'selected_cost_calibration.json');calibrations.append({'run':run,'selected':cal,
            'joint':read_json(folder/'joint_cost_calibration.json') if (folder/'joint_cost_calibration.json').exists() else None})
        cert=read_json(folder/'certificate.json')
        certificates.append({'run':run,'constrained':certificate_summary(cert['constrained']),
            'legacy_superiority_reference':certificate_summary(cert['legacy_superiority_reference']),
            'only_registered_release_gate':'constrained'})
        model=joblib.load(folder/'selectors.joblib')
        for stage in STAGES:
            with np.load(folder/(stage+'.npz')) as raw:
                data={k:raw[k].copy() for k in raw.files}
            ids=data['parent'].astype(np.int64)
            if len(ids)!=expected[stage] or len(np.unique(ids))!=len(ids):raise AssertionError('Stage parent count/identity')
            all_ids.extend(map(int,ids));stage_counts.append({'run':run,'stage':stage,'parents':len(ids)})
            frame=pd.read_csv(folder/(stage+'.csv'),dtype={'parent':'int64'})
            for field in ('started','completed','failed','aborted'):frame[field]=bool_column(frame[field])
            if frame[['parent','policy']].duplicated().any() or set(frame.parent)!=set(map(int,ids)):
                raise AssertionError('Stage rows have duplicate/missing parent identities')
            for field in ('terminal_loss','observation_loss','guard_loss','loss'):
                if not np.isfinite(frame[field]).all():raise AssertionError('Nonfinite recorded cost')
            terminal=frame.outcome.map(cfg['loss'])
            if terminal.isna().any():raise AssertionError('Unknown terminal outcome')
            expected_cost=terminal+.005*frame.observations_used+.001*frame.guard_checks
            if (not np.allclose(frame.loss,expected_cost,atol=1e-10,rtol=0)
                    or not np.allclose(frame.terminal_loss,terminal,atol=1e-10,rtol=0)
                    or not np.allclose(frame.observation_loss,.005*frame.observations_used,atol=1e-10,rtol=0)
                    or not np.allclose(frame.guard_loss,.001*frame.guard_checks,atol=1e-10,rtol=0)):
                raise AssertionError('Cost decomposition mismatch')
            if np.any(frame.completed&(~frame.started|frame.failed)) or not np.array_equal(frame.completed,frame.outcome=='completed'):
                raise AssertionError('Inconsistent completion labels')
            sel=frame[frame.policy.isin(('learned_hgb','learned_gp'))]
            if len(sel):
                if not np.isfinite(sel.selector_seconds).all() or np.any(sel.selector_seconds<0):
                    raise AssertionError('Invalid recorded selector time')
                selector_timings.append(sel[['run','stage','domain','policy','selector_seconds']])
            names=data['timing_arm_names'].astype(str);ai=data['timing_arm'].astype(int)
            seconds=data['timing_seconds'].astype(float)
            if np.any(ai<0) or np.any(ai>=len(names)) or not np.isfinite(seconds).all() or np.any(seconds<0):
                raise AssertionError('Invalid raw decision timing')
            tm=pd.DataFrame({'run':run,'stage':stage,'parent':data['timing_parent'],
                'configuration':names[ai],'phase':data['timing_stage'].astype(str),'seconds':seconds})
            if not set(map(int,tm.parent)).issubset(set(map(int,ids))):raise AssertionError('Unknown timing parent')
            sums=tm.groupby(['parent','configuration']).seconds.agg(['size','sum'])
            base=frame[frame.policy.isin(names)].set_index(['parent','policy'])
            sums=sums.reindex(base.index).fillna(0)
            if not np.array_equal(sums['size'].to_numpy(),base.guard_checks.to_numpy()):raise AssertionError('Raw decision count mismatch')
            if not np.allclose(sums['sum'],base.compute_seconds_sum,atol=1e-10,rtol=1e-10):raise AssertionError('Raw CPU sum mismatch')
            timings.append(tm)
            if not stage.startswith('test_'):continue
            if not frame.groupby('parent').size().eq(len(protocol['arm_specs'])+3).all():raise AssertionError('Incomplete test policy family')
            for metric,key in (('loss','cost'),('completed','completed')):
                target=frame.pivot(index='parent',columns='policy',values=metric).reindex(index=ids,columns=model.arms).to_numpy()
                if not np.allclose(target.astype(float),data[key].astype(float),atol=1e-10,rtol=0):
                    raise AssertionError('Counterfactual target matrix differs from recorded rows')
            recorded=read_json(folder/(stage+'_coverage.json'))
            for method in ('hgb','gp'):
                selected=frame[frame.policy=='learned_'+method].set_index('parent').reindex(ids)
                pred=model.predict(data['pre'],method=method);actions=pred[method+'_action']
                configurations=np.asarray(list(model.arms)+['defer'])[actions]
                if not np.array_equal(configurations,selected.selected_configuration.astype(str).to_numpy()):
                    raise AssertionError('Saved action differs from frozen model')
                recomputed_actions+=len(ids)
                cov=coverage_report(model,data['pre'],data['cost'],method,started=selected.started.to_numpy(bool))
                if plain(cov)!=recorded[method]:raise AssertionError('Stored held-out coverage mismatch')
                coverages.append({'run':run,'domain':stage.removeprefix('test_'),**cov})
            frames.append(frame)
    if len(all_ids)!=len(set(all_ids)):raise AssertionError('Parent reuse across stages or runs')
    df=pd.concat(frames,ignore_index=True)
    if len(df)!=completion['test_policy_rows'] or df.parent.nunique()!=completion['test_parents']:
        raise AssertionError('Top-level completion counts differ')
    intervals,changes,case_changes=paired_analysis(df,int(cfg['bootstrap_replicates']))
    known=subset(df,'known');timing=pd.concat(timings,ignore_index=True)
    selector_rows=[]
    if selector_timings:
        for keys,g in pd.concat(selector_timings,ignore_index=True).groupby(['stage','policy'],sort=True):
            s=g.selector_seconds.to_numpy(float);budget=float(cfg['selector_reservation_s'])
            selector_rows.append({'data_stage':keys[0],'policy':keys[1],'requests':len(s),
                'p50_ms':float(np.quantile(s,.5)*1000),'p95_ms':float(np.quantile(s,.95)*1000),
                'max_ms':float(s.max()*1000),'mean_ms':float(s.mean()*1000),
                'measured_over_budget':int((s>budget).sum()),'budget_seconds':budget})
    pooled=[]
    for population in POPULATIONS:
        c=[x for x in coverages if (x['domain'] in ('nominal','joint_shift') if population=='known' else x['domain']==population)]
        for method in ('hgb','gp'):
            r=[x for x in c if x['method']==method];n=sum(x['n_active_configurations'] for x in r)
            total=sum(x['n_requests'] for x in r);covered=sum(x['n_selected_costs_covered'] for x in r)
            q={'population':population,'method':method,'requests':total,'active_configurations':n,
                'physical_starts':sum(x['physical_starts'] for x in r),'selected_costs_covered':covered,
                'selected_cost_coverage':covered/n if n else None,
                'cells_with_vacuous_calibration':sum(x['vacuous'] for x in r),
                'scope':'descriptive pooling of different frozen/calibrated fits, not a certificate for a pooled model'}
            if method=='gp' and all('joint_arm_covered' in x for x in r):
                old=sum(int(round(x['old_joint_envelope_selected_coverage']*x['n_active_configurations'])) for x in r if x['n_active_configurations'])
                joint=sum(x['joint_arm_covered'] for x in r)
                q.update(joint_arm_covered=joint,joint_arm_coverage=joint/total,
                    old_joint_envelope_selected_covered=old,old_joint_envelope_selected_coverage=old/n if n else None)
            pooled.append(q)
    failed_rows=df[df.failed]
    failure_fields=['run','domain','parent','case','policy','selected_configuration','minimum_margin','first_violation',
        'first_abort_at','first_abort_applied_at','first_abort_reason','attempts','retry_search_entries','actual_reapproaches']
    report={'schema_version':'workcell-v10-analysis-1','analysis_source_sha256':sha(Path(__file__)),
        'analysis_source_in_protocol':analyzer_key in protocol['sources'],
        'input_files_sha256':input_hashes,'smoke':bool(protocol.get('smoke')),
        'scope':cfg['scope'],'main_clock':cfg['clock'],
        'denominators':{'all_main_independent_parents':len(all_ids),'test_independent_parents':int(df.parent.nunique()),
            'test_policy_rows':len(df),'fixed_fitted_runs':len(runs),'stage_counts':stage_counts,
            'rows_are_not_independent_parents':True},
        'checks':{'all_run_receipts_verified':True,'verified_run_files':checked_source_receipts,
            'frozen_source_hashes_match':True,
            'cross_stage_parent_overlap':0,'selected_decisions_recomputed':recomputed_actions,
            'stored_coverage_recomputed':True,'cost_decomposition_recomputed':True,'raw_timing_count_sum_reconciled':True},
        'domain_policy_metrics':grouped_metrics(df,['domain','policy']),
        'known_policy_metrics':grouped_metrics(known,['policy']),
        'domain_case_policy_metrics':grouped_metrics(df,['domain','case','policy']),
        'known_case_policy_metrics':grouped_metrics(known,['case','policy']),
        'run_domain_policy_metrics':grouped_metrics(df,['run','domain','policy']),
        'run_known_policy_metrics':grouped_metrics(known,['run','policy']),
        'paired_transitions':changes,'case_paired_transitions':case_changes,
        'paired_intervals':{'file':'paired_comparisons.csv','comparisons':len(intervals),'pairs':PAIRS,
            'scope':INTERVAL_SCOPE,'all_zero_failures_do_not_prove_zero_risk':True},
        'cost_sensitivity':cost_sensitivity(df),'selection':selections,'calibration':calibrations,
        'cost_coverage':{'run_domain':coverages,'pooled_descriptive':pooled},'certificates':certificates,
        'timing':timing_summary(timing,float(cfg['controller_budget_s'])),
        'selector_timing':{'by_stage_policy':selector_rows,
            'scope':'recorded prediction times only; fixed reservation in main study, no actual-time admission branch'},
        'failure_rows':failed_rows[[c for c in failure_fields if c in failed_rows]].to_dict('records'),
        'expanded_scope':{'policy':'schedule_wide','uniform_across_domains':True,
            'declaration':cfg['extended_envelope'],'sensor_radius_inflation':cfg['sensor_inflation_wide'],
            'meaning':'out_of_bounds is outside the legacy declaration, not automatically outside this new enlarged declaration; no arbitrary OOD claim'},
        'limits':['No physical robot or phone evaluation.',
            'No trained real detector ABC or PHT LSTM claim from contract fixtures.',
            'Real RGB-D SLAM and actual-time watchdog studies remain separate evidence tracks.',
            'Certification assumes the declared independent parent population and conditional time/physical bounds.',
            'Different action rates imply different selected populations; paired transitions are retained.',
            'Counterfactual rows from the same parent are dependent.',
            'Additional cost coverage does not authorize smaller physical safety bounds.']}
    # All validation precedes writes. These two products are derived analysis.
    intervals.to_csv(out/'paired_comparisons.csv',index=False)
    report['paired_intervals']['sha256']=sha(out/'paired_comparisons.csv')
    temp=out/'analysis.json.tmp';temp.write_text(json.dumps(plain(report),indent=2,ensure_ascii=False,allow_nan=False)+'\n')
    temp.replace(out/'analysis.json')
    print(json.dumps({'complete':True,'smoke':report['smoke'],'test_parents':int(df.parent.nunique()),
        'paired_intervals':len(intervals),'selected_decisions_recomputed':recomputed_actions,
        'passed':{str(x['run']):x['constrained']['certified_policy_names'] for x in certificates}}))
    return report


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--out',required=True)
    analyze(ap.parse_args().out)
