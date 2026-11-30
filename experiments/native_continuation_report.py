"""Create the compact native continuation receipt from completed audited results."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,statistics
REPO=Path(__file__).resolve().parents[1]
SOURCE_COMMIT='b0ecd0821545cc6291c1f0a6081232ac4c23d33c'
def sha(p):
    h=hashlib.sha256()
    with Path(p).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):h.update(block)
    return h.hexdigest()
def main():
    out=REPO/'experiment_runs/native-matrix-20261130'
    evaluation=json.loads((out/'evaluation.json').read_text())
    execution=json.loads((out/'execution.json').read_text())
    protocol=json.loads((out/'protocol.json').read_text())
    if evaluation['status']!='NATIVE_TRACKING_METRICS_COMPLETE' or len(evaluation['results'])!=60:raise ValueError('Native matrix not complete')
    if len(execution['runs'])!=60 or any(r['returncode']!=0 for r in execution['runs']):raise ValueError('Incomplete execution')
    source_check={name:sha(REPO/'src'/name)==expected for name,expected in protocol['source_sha256'].items()}
    runtime_check={name:sha(name)==expected for name,expected in protocol['manifest']['runtime_libraries_sha256'].items()}
    if not all(source_check.values()) or not all(runtime_check.values()):raise ValueError('Frozen source/runtime changed')
    verified={'status':'PASS','source_commit':SOURCE_COMMIT,'source_checks':source_check,'runtime_checks':runtime_check,
        'verified_utc':datetime.now(timezone.utc).isoformat(),'scope':'Verified before any post-matrix assertion-only CMake change.'}
    (out/'frozen_source_verification.json').write_text(json.dumps(verified,indent=2)+'\n')
    results=evaluation['results']
    def aggregate(selected):
        def median_metric(key):
            values=[r['online_quality_by_map']['pooled_within_map'][key] for r in selected]
            values=[v for v in values if v is not None]
            return statistics.median(values) if values else None
        inputs=sum(r['operational']['input_frames'] for r in selected)
        return {'run_count':len(selected),'fresh_valid_fraction_mean':statistics.mean(r['temporal']['fresh_valid_fraction'] for r in selected),
            'publication_age_p95_s_median':statistics.median(r['operational']['publication_age_seconds']['p95'] for r in selected),
            'within_map_ate_rmse_m_median':median_metric('ate_rmse_m'),
            'within_map_rpe_1s_translation_rmse_m_median':median_metric('rpe_1s_translation_rmse_m'),
            'within_map_rpe_1s_rotation_rmse_deg_median':median_metric('rpe_1s_rotation_rmse_deg'),
            'input_frames':inputs,'processed_frames':sum(r['operational']['processed'] for r in selected),
            'dropped_frames':sum(r['operational']['dropped'] for r in selected),
            'valid_online_poses':sum(r['operational']['valid_online_poses'] for r in selected),
            'valid_input_coverage':sum(r['operational']['valid_online_poses'] for r in selected)/inputs,
            'map_segment_count':sum(r['online_quality_by_map']['pooled_within_map']['segment_count'] for r in selected),
            'frame_replacements':sum(r['operational']['frame_replacement_publications'] for r in selected),
            'map_id_transitions':sum(r['operational']['map_id_transitions'] for r in selected),
            'successful_relocalization_log_events':sum(r['operational']['successful_relocalization_log_events'] for r in selected),
            'recovery_right_censored_runs':sum(bool(r['temporal'].get('recovery_right_censored')) for r in selected)}
    modes=[('sync','fifo'),('sync','latest'),('async','fifo'),('async','latest'),('async','fresh_gap')]
    policy=[]
    fault_policy=[]
    for mode,name in modes:
        chosen=[r for r in results if r['decode_mode']==mode and r['queue_policy']==name]
        policy.append({'decode_mode':mode,'queue_policy':name,**aggregate(chosen)})
    for fault in [0,500,2000]:
        for mode,name in modes:
            chosen=[r for r in results if r['fault_ms']==fault and r['decode_mode']==mode and r['queue_policy']==name]
            fault_policy.append({'fault_ms':fault,'decode_mode':mode,'queue_policy':name,**aggregate(chosen)})
    comparison=[]
    for candidate in [('async','fifo'),('async','latest'),('async','fresh_gap')]:
        diffs=[]
        for r in results:
            if (r['decode_mode'],r['queue_policy'])!=candidate:continue
            reference=next(v for v in results if (v['scene'],v['fault_ms'],v['repeat'],v['decode_mode'],v['queue_policy'])==
                (r['scene'],r['fault_ms'],r['repeat'],'sync','fifo'))
            diffs.append(100*(r['temporal']['fresh_valid_fraction']-reference['temporal']['fresh_valid_fraction']))
        comparison.append({'candidate':candidate,'reference':['sync','fifo'],'paired_runs':len(diffs),
            'fresh_valid_difference_percentage_points':diffs,'mean_difference_pp':statistics.mean(diffs),
            'scope':'Descriptive paired repeated runs across two scenes; not an independent-environment significance test.'})
    build=json.loads((REPO/'experiment_runs/native-build-20261130/build_receipt.json').read_text())
    receipt={'status':'COMPLETE_AUDITED_NATIVE_MATRIX','evidence_class':'development native RGB-D replay',
        'source_commit':SOURCE_COMMIT,'native_runs':60,'independent_scenes':2,'repeats':2,'all_raw_audits_pass':all(r['operational']['checks']=='PASS' for r in results),
        'binary_sha256':build['binary_sha256'],'producer_library_sha256':build['library_sha256'],'patch_sha256':build['patch_sha256'],
        'protocol_sha256':sha(out/'protocol.json'),'execution_sha256':sha(out/'execution.json'),'evaluation_sha256':sha(out/'evaluation.json'),
        'frozen_source_verification_sha256':sha(out/'frozen_source_verification.json'),
        'protocol_registered_unix':protocol['created_unix'],'generated_utc':datetime.now(timezone.utc).isoformat(),
        'totals':aggregate(results),'by_policy':policy,'by_fault_and_policy':fault_policy,'paired_freshness_vs_sync_fifo':comparison,
        'producer_qualified':False,'physical_task_frame_evidence':False,'physical_task_ready_fraction':None,
        'host_overlap':{'control_analyzer_utc':['2026-11-30T14:52:34.119570Z','2026-11-30T14:52:34.736329Z'],
            'control_final_verifier_utc':['2026-11-30T14:56:12.270068Z','2026-11-30T14:56:13.656467Z'],
            'reported_validation_analysis_process_seconds':6.55,'other_validation_refinements_may_overlap':True,
            'scope':'Shared-host development timing. Per-run Linux load recorded; equal-load or standalone timing is not established.'},
        'limitations':['Two independent scenes; policies, repeats, frames and decision samples are not independent environments.',
            'Independent segment alignment can hide inter-map displacement/rotation drift and does not establish a globally continuous map.',
            'Fresh-valid tracking is distinct from a qualified and externally registered task frame.',
            'Local map reset and relocalization outputs include explicitly named observed/logged counts, not all-writer atomic qualification.',
            'A separate corrected-binary crash regression is excluded from the sixty-run matrix.']}
    target=REPO/'docs/NATIVE_CONTINUATION_RESULTS_20261130.json'
    target.write_text(json.dumps(receipt,indent=2,allow_nan=False)+'\n')
    report=REPO/'docs/NATIVE_CONTINUATION_20261130.md'
    text=report.read_text()
    text=text.replace('Native build, crash regression, matrix counts, and numerical results are recorded in the experiment receipts and will be added below after completion.',
        'The completed matrix and numerical results are reported below and in the compact result receipt.')
    text+='\n## Completed sixty-run comparison\n\nAll 60 registered corrected-binary runs completed with return code 0, and all 60 raw packet/count/clock/artifact audits passed. The 35,130 sensor-input opportunities are repeated observations from two scenes. They are not 35,130 independent environments. The separate crash regression is excluded.\n\n'
    text+='The table averages freshness over twelve runs per policy and reports the median of the twelve run-level 95th-percentile ages and within-map RMSEs. Coverage uses valid online poses divided by all registered input pairs.\n\n'
    text+='| Decode / queue | Fresh-valid decisions | Publication age p95 median (ms) | Within-map ATE median (m) | Within-map 1s RPE translation median (m) | Valid input coverage | Frame replacements |\n| --- | ---: | ---: | ---: | ---: | ---: | ---: |\n'
    def fmt(x,d=4):return 'not scored' if x is None else f'{x:.{d}f}'
    for r in policy:
        text+=f"| {r['decode_mode']} / {r['queue_policy']} | {100*r['fresh_valid_fraction_mean']:.3f}% | {1000*r['publication_age_p95_s_median']:.3f} | {fmt(r['within_map_ate_rmse_m_median'])} | {fmt(r['within_map_rpe_1s_translation_rmse_m_median'])} | {100*r['valid_input_coverage']:.3f}% | {r['frame_replacements']} |\n"
    text+='\nPer-fault results below average four runs per row, covering two scenes and two repetitions.\n\n'
    text+='| Blackout (ms) | Decode / queue | Fresh-valid decisions | Publication age p95 median (ms) | Within-map ATE median (m) | Map segments | Frame replacements |\n| ---: | --- | ---: | ---: | ---: | ---: | ---: |\n'
    for r in fault_policy:
        text+=f"| {r['fault_ms']} | {r['decode_mode']} / {r['queue_policy']} | {100*r['fresh_valid_fraction_mean']:.3f}% | {1000*r['publication_age_p95_s_median']:.3f} | {fmt(r['within_map_ate_rmse_m_median'])} | {r['map_segment_count']} | {r['frame_replacements']} |\n"
    text+='\nAll per-run and per-map results, scored-count denominators, shared-capture intersections, backlog quantiles, and recovery outcomes remain in evaluation.json. The [compact numerical receipt](NATIVE_CONTINUATION_RESULTS_20261130.json) preserves summary values and artifact hashes.\n\n'
    text+='No physical task-ready rate is reported. Producer qualification and external physical anchors remain absent. The map-segment alignment and logged event counts cannot establish global-map continuity or task-frame recovery.\n\n'
    text+='### Host timing scope\n\nThe matrix ran on a shared host with one native process at a time. A single-worker control diagnostic overlapped at 14:52:34.119570–14:52:34.736329 UTC, and its final independent verifier ran at 14:56:12.270068–14:56:13.656467 UTC on 2026-11-30. A related validation/analysis process had a reported wall duration of 6.55 seconds, and earlier validation refinements may also overlap. Exact before/after Linux load values are retained per native run. These records do not establish equal host load or isolated deployment latency.\n'
    report.write_text(text)
    print(json.dumps({'status':receipt['status'],'totals':receipt['totals'],'by_policy':policy,'paired_freshness_vs_sync_fifo':comparison},indent=2))
if __name__=='__main__':main()
