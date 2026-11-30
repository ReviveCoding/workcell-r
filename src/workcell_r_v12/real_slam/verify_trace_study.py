"""Independent arithmetic and causal accounting audit of saved timing replays."""
from __future__ import annotations
from pathlib import Path
import argparse
import csv
import hashlib
import json
import math
import numpy as np


def verify(out):
    out=Path(out);root=Path(__file__).resolve().parents[2]
    protocol=json.loads((out/'protocol.json').read_text())
    summary=json.loads((out/'summary.json').read_text());checks=0;max_error=0.
    def check(condition,message):
        nonlocal checks
        checks+=1
        if not condition:raise AssertionError(message)
    def equal(a,b,message,tolerance=2e-9):
        nonlocal max_error
        error=abs(float(a)-float(b));max_error=max(max_error,error)
        check(error<=tolerance,message)
    for name,expected in protocol['files'].items():
        check(hashlib.sha256((root/name).read_bytes()).hexdigest()==expected,'Native source hash changed')
    for name,expected in protocol['source_sha256'].items():
        check(hashlib.sha256((root/name).read_bytes()).hexdigest()==expected,'Replay source changed')
    for metric in summary['results']:
        name=metric['service_trace'];policy=metric['policy'];cfg=protocol['policy_parameters'][policy]
        if 'nofault' in name:
            scene=name.split('_nofault')[0];repeat=name.rsplit('_r',1)[1]
            source=root/f'workcell_r_v09/real_slam/results/{scene}_fifo_r{repeat}/online.csv'
        else:
            suffix=name.removeprefix('fr2_desk_').replace('_r','_fifo_r')
            source=root/f'workcell_r_v10/real_slam/resource_retry_results/{suffix}/online.csv'
        raw=list(csv.DictReader(source.open()));origin=float(raw[0]['rgb_timestamp'])
        raw=[r for r in raw if float(r['rgb_timestamp'])-origin<=protocol['clip_s']]
        result=json.loads((out/(name+'__'+policy+'.json')).read_text())
        pubs=result['publications'];drops=result['drops'];decodes=result['decode_events'];n=len(raw)
        tracked_ids=[r['input_index'] for r in pubs];drop_ids=[r['input_index'] for r in drops]
        check(sorted(tracked_ids+drop_ids)==list(range(n)),'Every input must have exactly one terminal disposition')
        check(all(a<b for a,b in zip(tracked_ids,tracked_ids[1:])),'Tracking order reversal')
        decoded={r['input_index']:r for r in decodes}
        check(len(decoded)==len(decodes),'Duplicate decode')
        previous_track_end=-math.inf
        ready_intervals=[]
        for record in decodes:
            i=record['input_index'];actual=raw[i]
            equal(record['release_at'],float(actual['release_s']),'Changed sensor release')
            check(record['decode_start']>=record['release_at']-1e-12,'Future pixels decoded')
            equal(record['decode_end']-record['decode_start'],float(actual['decode_seconds']),'Changed recorded decoder service')
        for p in pubs:
            i=p['input_index'];actual=raw[i]
            check(i in decoded,'Tracked image was never decoded')
            equal(p['captured_at'],float(actual['rgb_timestamp'])-origin,'Capture clock changed')
            equal(p['decode_start'],decoded[i]['decode_start'],'Decode provenance mismatch')
            equal(p['decode_end'],decoded[i]['decode_end'],'Decode completion mismatch')
            check(p['track_start']>=p['decode_end']-1e-12,'Tracking before decode completed')
            check(p['track_start']>=previous_track_end-1e-12,'Parallel tracking calls')
            service=float(actual['availability_s'])-float(actual['start_s'])-float(actual['decode_seconds'])
            equal(p['availability_s']-p['track_start'],service,'Post-decode service time changed')
            equal(p['age_s'],p['availability_s']-p['captured_at'],'Freshness clock changed')
            previous_track_end=p['availability_s'];ready_intervals.append((p['decode_end'],p['track_start']))
        for d in drops:
            i=d['input_index'];check(d['at']>=float(raw[i]['release_s'])-1e-12,'Future input dropped')
            if d['reason']=='superseded_decoded':
                check(i in decoded,'Drop falsely claims prior decode')
                check(d['at']>=decoded[i]['decode_end']-1e-12,'Dropped before decode ready')
                ready_intervals.append((decoded[i]['decode_end'],d['at']))
            else:check(i not in decoded,'Unprocessed drop nevertheless decoded')
        events=[]
        for start,end in ready_intervals:
            if end>start+1e-12:events.extend([(start,1),(end,-1)])
        occupancy=0;high=0
        for _,change in sorted(events):occupancy+=change;high=max(high,occupancy)
        check(high<=cfg['decoded_capacity'],'Reconstructed ready queue exceeded capacity')
        check(result['metrics']['decoded_queue_high_water']<=cfg['decoded_capacity'],'Reported queue exceeded capacity')
        ages=np.array([p['age_s'] for p in pubs])
        equal(result['metrics']['publication_age_p95_s'],np.quantile(ages,.95),'p95 error')
        equal(result['metrics']['publication_age_p99_s'],np.quantile(ages,.99),'p99 error')
        captures=np.array([p['captured_at'] for p in pubs]);gaps=np.diff(captures)
        equal(result['metrics']['capture_gap_p95_s'],np.quantile(gaps,.95),'capture gap p95 error')
        check(result['metrics']['capture_gap_limit_exceedances']==int((gaps>cfg['max_capture_gap_s']+1e-12).sum()),'Hidden gap exceedance')
        grid=np.arange(0.,float(raw[-1]['rgb_timestamp'])-origin+1e-12,.05)
        available=np.array([p['availability_s'] for p in pubs]);positions=np.searchsorted(available,grid+1e-12,side='right')-1
        fresh=(positions>=0)&(grid-captures[np.maximum(positions,0)]<=cfg['freshness_s']+1e-12)
        check(result['metrics']['freshness_decision_numerator']==int(fresh.sum()),'Fresh decision numerator error')
        check(result['metrics']['freshness_decision_denominator']==len(grid),'Fresh decision denominator error')
        check(result['metrics']['tracking_quality_recomputed'] is False,'Timing replay claimed new accuracy')
    receipt={'status':'PASS','checks':checks,'max_abs_arithmetic_difference':max_error,
        'native_input_files':len(protocol['files']),'timing_replays':len(summary['results']),
        'new_native_runs':0,'scope':'independent saved-output arithmetic/causality/accounting verification; not native ORB rerun'}
    (out/'independent_verification.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    print(json.dumps(verify(a.out),indent=2))
