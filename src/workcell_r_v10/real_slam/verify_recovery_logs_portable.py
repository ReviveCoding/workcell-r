#!/usr/bin/env python3
"""Portable raw-log audit; missing external native assets are explicitly unverified."""
from __future__ import annotations
import csv,json,hashlib,math,argparse
from pathlib import Path
import numpy as np

ROOT=Path(__file__).resolve().parent
def digest(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for x in iter(lambda:f.read(1024*1024),b''):h.update(x)
 return h.hexdigest()
def main(results_dir=None):
 RESULTS=ROOT/'resource_retry_results' if results_dir is None else Path(results_dir).resolve()
 protocol=json.loads((RESULTS/'protocol.json').read_text());summary=json.loads((RESULTS/'summary.json').read_text())
 checks=0;details=[]
 def check(condition,message):
  nonlocal checks
  checks+=1
  if not condition:raise AssertionError(message)
 external_unverified=[]; included_sources=[]
 for original,h in protocol['files'].items():
  matched=None
  for marker in ('workcell_r_v10/','workcell_r_v09/'):
   if marker in original:
    matched=ROOT.parents[1]/(marker+original.split(marker,1)[1]);break
  if matched is not None and matched.is_file():
   check(digest(matched)==h,'included recorded source '+str(matched));included_sources.append(str(matched.relative_to(ROOT.parents[1])))
  else:external_unverified.append(original)
 check(len(included_sources)+len(external_unverified)==len(protocol['files']),'source inventory explicit')
 check(summary['protocol_sha256']==digest(RESULTS/'protocol.json'),'protocol provenance')
 for fixture in protocol['input_fixtures'].values():
  original=fixture['path']; marker='workcell_r_v10/'
  relocated=ROOT.parents[1]/(marker+original.split(marker,1)[1])
  check(digest(relocated)==fixture['sha256'],'relocated input association hash')
 for saved in summary['runs']:
  out=RESULTS/saved['name'];r=json.loads((out/'run.json').read_text())
  receipt=json.loads((out/'run_receipt.json').read_text())
  check(receipt['returncode']==0,'native success')
  check(receipt['protocol_sha256']==summary['protocol_sha256'],'native protocol binding')
  rows=list(csv.DictReader((out/'online.csv').open()));drop=list(csv.DictReader((out/'dropped.csv').open()))
  n=r['input_frames'];seen=[];seen_drop=[];previous_available=-math.inf;previous_capture=-math.inf
  restoration=protocol['config']['blackout_start_s']+saved['blackout_length_s'];freshness=protocol['config']['freshness_limit_s']
  recovered=[];fresh=[];stable=[]
  for row in rows:
   a={k:float(v) for k,v in row.items()};capture=a['rgb_timestamp']-r['capture_origin'];available=a['availability_s']
   check(all(math.isfinite(v) for v in a.values()),'native numeric values')
   index=int(a['input_index']);seen.append(index)
   check(index==a['input_index'] and 0<=index<n,'source index')
   release=max(a['rgb_timestamp'],a['depth_timestamp'])-r['capture_origin']
   check(abs(release-a['release_s'])<=1e-6,'sensor release')
   check(a['start_s']>=release-1e-6 and available>=a['start_s'],'causal processing')
   check(available>=previous_available and capture>previous_capture,'publication chronology')
   check(abs(available-capture-a['age_s'])<=1e-6,'unmodified capture age')
   previous_available=available;previous_capture=capture
   if capture>=restoration and int(a['state'])==2:
    recovered.append(a)
    if a['age_s']<=freshness:
     fresh.append(a)
     if a['map_id_before']==a['map_id_after'] and a['map_revision_before']==a['map_revision_after']:stable.append(a)
  for row in drop:
   a={k:float(v) for k,v in row.items()};i=int(a['input_index']);seen_drop.append(i)
   check(i==a['input_index'] and 0<=i<n,'drop identity')
   check(a['drop_decision_s']>=a['release_s']-1e-6,'drop only after release')
  check(len(seen)==len(set(seen)),'unique processed inputs')
  check(len(seen_drop)==len(set(seen_drop)),'unique dropped inputs')
  check(not (set(seen)&set(seen_drop)),'no input both processed and dropped')
  check(set(seen)|set(seen_drop)==set(range(n)),'complete input partition')
  check(len(rows)==r['processed'] and len(drop)==r['dropped'],'native conservation')
  recovery=saved['recovery']
  for array,key in [(recovered,'first_ok_delay_s'),(fresh,'first_fresh_ok_delay_s'),(stable,'first_fresh_snapshot_unchanged_delay_s')]:
   expected=None if not array else array[0]['availability_s']-restoration
   got=recovery[key]
   check((expected is None and got is None) or (expected is not None and got is not None and abs(expected-got)<1e-9),'recovery '+key)
  check(recovery['post_restoration_ok_publications']==len(recovered),'recovered count')
  check(recovery['post_restoration_fresh_ok_publications']==len(fresh),'fresh recovered count')
  check(recovery['post_restoration_fresh_snapshot_unchanged_publications']==len(stable),'stable recovered count')
  check(recovery['fresh_recovery_right_censored']==(not fresh),'fresh censor flag')
  check(not recovery['task_frame_ready_observed'] and recovery['task_frame_ready_delay_s'] is None,'no inferred task registration')
  check(not recovery['external_binding_data_present'],'explicit missing registration')
  availability=np.array([float(x['availability_s']) for x in rows]);capture=np.array([float(x['rgb_timestamp'])-r['capture_origin'] for x in rows])
  states=np.array([int(x['state']) for x in rows]);same=np.array([x['map_id_before']==x['map_id_after'] and x['map_revision_before']==x['map_revision_after'] for x in rows])
  grid=np.arange(0,r['capture_span_seconds']+1e-9,protocol['config']['decision_grid_s']);ix=np.searchsorted(availability,grid,side='right')-1
  valid=ix>=0;ix=np.maximum(ix,0);f=valid&(states[ix]==2)&((grid-capture[ix])<=freshness)
  check(int(f.sum())==saved['fresh_valid_decisions'],'grid fresh count')
  check(int((f&same[ix]).sum())==saved['fresh_snapshot_unchanged_decisions'],'grid snapshot count')
  check(saved['task_frame_ready_decisions']==0,'no task-ready authorization')
  for p,h in saved['files_sha256'].items():check(digest(out/p)==h,'raw output hash '+p)
  details.append({'run':saved['name'],'status':'PASS','processed':len(rows),'dropped':len(drop),
                  'post_restore_fresh':len(fresh),'fresh_recovery_censored':not bool(fresh)})
 result={'status':'RAW_LOG_PASS','checks':checks,'native_runs':len(details),'runs':details,
  'summary_sha256':digest(RESULTS/'summary.json'),'verifier_sha256':digest(Path(__file__)),
  'included_sources_checked':included_sources,'external_prerequisites_unverified':external_unverified,'native_reexecution_verified':False,'scope':'portable raw-log timing, input conservation, recovery and hash audit only; external binary, images and any omitted prerequisites are NOT verified, and native tracking is NOT rerun'}
 (RESULTS/'portable_verification.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--results-dir');a=p.parse_args();main(a.results_dir)
