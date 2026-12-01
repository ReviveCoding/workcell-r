"""Read preserved arrays and recount metrics; does not fit or execute a policy."""
from pathlib import Path
import csv
import hashlib
import io
import json
import zipfile
from collections import defaultdict
import numpy as np

BASE = Path(__file__).resolve().parents[1]
LIB = BASE / 'evidence/library'
OUT = BASE / 'review'
DOMAINS = ['in_distribution', 'observation_shift', 'dynamics_shift', 'both_shift']
records = []
sources = []
quality = defaultdict(int)

def raw(z, member):
    data = z.read(member)
    sources.append({'archive': Path(z.filename).name, 'member': member,
                    'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    return data

def probability_record(study, run, domain, model, calibration, y, p, threshold):
    execute = p <= threshold
    failed = execute & y.astype(bool)
    # The preserved v0.6 scorecard clips for all calibration metrics; its
    # bootstrap instead uses raw probabilities. v0.7 clips only for log loss.
    p_metric = np.clip(p, 1e-6, 1-1e-6) if study == 'v0.6 risk' else p
    records.append({'study': study, 'run': run, 'domain': domain, 'model': model,
        'calibration': calibration, 'threshold': threshold, 'n': len(y),
        'started': int(execute.sum()), 'failed': int(failed.sum()),
        'completed': int((execute & ~y.astype(bool)).sum()),
        'brier_sum': float(np.square(p_metric-y).sum()),
        'brier_raw_sum': float(np.square(p-y).sum()),
        'cost_sum': float((20*failed + ~execute).sum())})
    quality['nonfinite_probabilities'] += int((~np.isfinite(p)).sum())
    quality['out_of_range_probabilities'] += int(((p<0)|(p>1)).sum())

with zipfile.ZipFile(LIB/'Workcell_R_Initial_Experiments_2026-11-24.zip') as z:
    initial_protocol = json.loads(raw(z,'workcell_r_pilot/results/learning_preregistration.json'))
    for run in [11,23,37,53,71]:
        member=f'workcell_r_pilot/results/learning_predictions_seed_{run}.npz'
        with np.load(io.BytesIO(raw(z,member)),allow_pickle=False) as d:
            for domain in DOMAINS:
                y=d[domain+'__failed']
                quality['initial_label_mismatches'] += int((y != (d[domain+'__minimum']<0)).sum())
                quality['initial_nonfinite_features'] += int((~np.isfinite(d[domain+'__raw_features'])).sum())
                for key in d.files:
                    prefix=domain+'__probability__'
                    if key.startswith(prefix):
                        for threshold in [.01,.05,.1]:
                            probability_record('v0.6 risk',run,domain,key[len(prefix):],'id_only',y,d[key],threshold)
    initial_query=json.loads(raw(z,'workcell_r_pilot/results/query_summary.json'))
    initial_slam=json.loads(raw(z,'workcell_r_pilot/results/slam_backend_summary.json'))

coverage=[]
integrated=[]
cases=[]
with zipfile.ZipFile(LIB/'Workcell_R_v07_Experiments_2026-11-24.zip') as z:
    risk_protocol=json.loads(raw(z,'workcell_r_v07/results/risk_v07/preregistration.json'))
    spatial_protocol=json.loads(raw(z,'workcell_r_v07/results/integrated_v07/protocol.json'))
    for run in [101,131,167,191,223]:
        member=f'workcell_r_v07/results/risk_v07/test_run_{run}.npz'
        with np.load(io.BytesIO(raw(z,member)),allow_pickle=False) as d:
            for domain in DOMAINS:
                y=d[domain+'__failed']; minimum=d[domain+'__minimum']
                quality['v07_label_mismatches'] += int((y != (minimum<0)).sum())
                quality['v07_nonfinite_features'] += int((~np.isfinite(d[domain+'__raw_features'])).sum())
                for cal in ['id_only','source_balanced']:
                    for model in risk_protocol['config']['probability_models']:
                        for threshold in [.01,.05,.1]:
                            probability_record('v0.7 risk',run,domain,model,cal,y,d[f'{domain}__{cal}__p__{model}'],threshold)
                    for model in ['CQRLower95','CQRInterval90']:
                        lo=d[f'{domain}__{cal}__lower__{model}']; covered=minimum>=lo
                        if model=='CQRInterval90': covered &= minimum<=d[f'{domain}__{cal}__upper__{model}']
                        coverage.append({'run':run,'domain':domain,'calibration':cal,'model':model,'n':len(y),'covered':int(covered.sum())})
    for run in [301,331,367,401,431]:
        for domain in ['nominal','joint_shift']:
            member=f'workcell_r_v07/results/integrated_v07/test_seed_{run}_{domain}.npz'
            with np.load(io.BytesIO(raw(z,member)),allow_pickle=False) as d:
                n=len(d['case'])
                for policy in ['reuse','reinterpret','fresh','adaptive_value','always_defer']:
                    execute=d['execute_'+policy].astype(bool)
                    selected=d['selected_action'] if policy=='adaptive_value' else np.full(n, {'reuse':0,'reinterpret':1,'fresh':2,'always_defer':3}[policy])
                    failure=execute & d['failed'][np.arange(n),np.minimum(selected,2)]
                    qc=np.array([0.,.05,.3,0.])[selected]
                    cost=20*failure+(~execute).astype(float)+qc
                    quality['v07_integrated_cost_mismatches'] += int((np.abs(cost-d['loss_'+policy])>1e-10).sum())
                    for label, mask in [('all',np.ones(n,dtype=bool)),('temporary_intrusion',d['case']==2)]:
                        integrated.append({'run':run,'domain':domain,'policy':policy,'slice':label,'n':int(mask.sum()),'started':int(execute[mask].sum()),'failed':int(failure[mask].sum()),'completed':int((execute[mask]&~failure[mask]).sum()),'cost_sum':float(cost[mask].sum())})
                    if policy=='adaptive_value' and run==301:
                        chosen=np.flatnonzero(failure & (d['case']==2))[:1]
                        for row in chosen:
                            a=int(selected[row]);cases.append({'study':'v0.7 spatial','member':member,'run':run,'domain':domain,'row':int(row),'case':'temporary_intrusion','world':int(d['world'][row]),'selected_action':['reuse','reinterpret','fresh','defer'][a],'decision_s':float(d['decision'][row]),'dispatch_s':float(d['dispatch'][row]),'hold_s':float(d['duration'][row]),'start_s':float(d['starts'][row,a]),'predicted_failure_probability':float(d['probability'][row,a]),'true_minimum_margin_m':float(d['minimum'][row,a]),'outcome':'failed'})

def pool(rows, keys):
    out={}
    for r in rows:
        key=tuple(r[k] for k in keys)
        if key not in out: out[key]={k:r[k] for k in keys}
        for k,v in r.items():
            if k not in keys and k!='run': out[key][k]=out[key].get(k,0)+v
    return list(out.values())

pooled=pool(records,['study','domain','model','calibration','threshold'])
for r in pooled:
    r.update(brier=r['brier_sum']/r['n'],brier_raw=r['brier_raw_sum']/r['n'],mean_cost=r['cost_sum']/r['n'],completion_rate=r['completed']/r['n'],failure_rate=r['failed']/r['n'],failure_given_started=r['failed']/r['started'] if r['started'] else None)
coverage_pooled=pool(coverage,['domain','calibration','model'])
for r in coverage_pooled:r['coverage']=r['covered']/r['n']
integrated_pooled=pool(integrated,['domain','policy','slice'])
for r in integrated_pooled:r.update(mean_cost=r['cost_sum']/r['n'],completion_rate=r['completed']/r['n'],failure_given_started=r['failed']/r['started'] if r['started'] else None)
archives=[]
for name in ['Workcell_R_Initial_Experiments_2026-11-24.zip','Workcell_R_v07_Experiments_2026-11-24.zip']:
    p=LIB/name
    archives.append({'name':name,'bytes':p.stat().st_size,'sha256':hashlib.file_digest(p.open('rb'),'sha256').hexdigest()})
comparison={'probability_rows':0,'spatial_rows':0,'field_comparisons':0,'max_absolute_numeric_difference':0.,'mismatches':[]}
for archive,member,study in [('Workcell_R_Initial_Experiments_2026-11-24.zip','workcell_r_pilot/results/learning_pooled_scorecard.csv','v0.6 risk'),('Workcell_R_v07_Experiments_2026-11-24.zip','workcell_r_v07/results/risk_v07/summary.csv','v0.7 risk')]:
    with zipfile.ZipFile(LIB/archive) as z:
        old=list(csv.DictReader(io.StringIO(raw(z,member).decode())))
    for r in pooled:
        if r['study']!=study:continue
        match=[v for v in old if v['domain']==r['domain'] and v['model']==r['model'] and float(v['threshold'])==r['threshold'] and v.get('calibration','id_only')==r['calibration']]
        if len(match)!=1:raise ValueError('Ambiguous preserved summary row')
        v=match[0];mapping={'n':'n_test' if study=='v0.6 risk' else 'n','started':'n_execute','completed':'n_success','failed':'n_failure' if study=='v0.6 risk' else 'n_fail','brier':'brier','mean_cost':'loss_per_episode','completion_rate':'verified_success_all'}
        comparison['probability_rows']+=1
        for a,b in mapping.items():
            delta=abs(r[a]-float(v[b]));comparison['field_comparisons']+=1
            comparison['max_absolute_numeric_difference']=max(comparison['max_absolute_numeric_difference'],delta)
            if delta>1e-10:comparison['mismatches'].append({'study':study,'field':a,'delta':delta})
with zipfile.ZipFile(LIB/'Workcell_R_v07_Experiments_2026-11-24.zip') as z:
    old=list(csv.DictReader(io.StringIO(raw(z,'workcell_r_v07/results/integrated_v07/pooled.csv').decode())))
for r in integrated_pooled:
    v=next(v for v in old if all(v[k]==r[k] for k in ['domain','policy','slice']))
    comparison['spatial_rows']+=1
    for a,b in {'n':'n','started':'n_execute','failed':'n_failed','mean_cost':'loss','completion_rate':'success_all'}.items():
        delta=abs(r[a]-float(v[b]));comparison['field_comparisons']+=1
        comparison['max_absolute_numeric_difference']=max(comparison['max_absolute_numeric_difference'],delta)
        if delta>1e-10:comparison['mismatches'].append({'study':'v0.7 spatial','field':a,'delta':delta})
out={'schema':'workcell-preserved-early-evidence-recount-v1','scope':'Read-only reaggregation of saved predictions and outcomes. No fitting, policy execution, or new experiment. Confidence intervals remain the original reported intervals; they were not resampled here.','quality':dict(quality),'saved_summary_comparison':comparison,'archives':archives,'members':sources,'risk_pooled':pooled,'coverage_pooled':coverage_pooled,'integrated_pooled':integrated_pooled,'cases':cases,'original_protocols':{'initial_risk':initial_protocol,'v07_risk':risk_protocol,'v07_spatial':spatial_protocol},'initial_query_saved_summary':initial_query,'initial_pose_graph_saved_summary':initial_slam}
p=OUT/'early_evidence_recount.json';p.write_text(json.dumps(out,ensure_ascii=False,indent=2)+'\n')
print(json.dumps({'output':str(p),'quality':dict(quality),'risk_rows':len(records),'risk_pooled_rows':len(pooled),'spatial_rows':len(integrated),'representative_cases':cases},ensure_ascii=False))
