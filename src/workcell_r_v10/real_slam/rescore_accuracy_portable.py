#!/usr/bin/env python3
"""Recompute recorded native pose accuracy with the frozen evaluator and GT.

No images, native executable or original absolute paths are needed. This checks
score reproducibility, not a second SLAM run or independent implementation of
ATE/RPE. GT is evaluation-only, never a task-frame registration source.
"""
from __future__ import annotations
from pathlib import Path
import hashlib,importlib.util,json,math
import numpy as np

ROOT=Path(__file__).resolve().parent
WORKSPACE=ROOT.parents[1]
OUT=ROOT/'resource_retry_results'
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def main():
 protocol=json.loads((OUT/'protocol.json').read_text());summary=json.loads((OUT/'summary.json').read_text())
 source=WORKSPACE/'workcell_r_v09/real_slam/benchmark.py'
 gt_path=WORKSPACE/'workcell_r_v09/real_slam/reference_data/fr2_desk_groundtruth.txt'
 checks=0;max_diff=0.;compared=[]
 def check(condition,message):
  nonlocal checks
  checks+=1
  if not condition:raise AssertionError(message)
 for path in [source,gt_path]:
  suffix=str(path.relative_to(WORKSPACE));matches=[h for p,h in protocol['files'].items() if p.endswith('/'+suffix)]
  check(len(matches)==1,'unique original source provenance '+suffix)
  check(sha(path)==matches[0],'relocated source hash '+suffix)
 check(summary['protocol_sha256']==sha(OUT/'protocol.json'),'summary bound to native retry protocol')
 spec=importlib.util.spec_from_file_location('recorded_frozen_v09_pose_evaluator',source)
 b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)
 gt_t,gt=b.read_pose(gt_path);cache={}
 def compare(got,want,label):
  nonlocal max_diff
  for key,value in want.items():
   check(key in got,label+' field '+key)
   if value is None:check(got[key] is None,label+' missing '+key)
   elif isinstance(value,str):check(got[key]==value,label+' definition '+key)
   elif isinstance(value,(int,float)):
    difference=abs(float(got[key])-value);max_diff=max(max_diff,difference)
    check(math.isfinite(float(got[key])) and difference<=1e-9,label+' numeric '+key)
  compared.append(label)
 for row in summary['runs']:
  folder=OUT/row['name'];values=[]
  for label,file in [('online','online_valid_tum.txt'),('final','final_tum.txt')]:
   path=folder/file;check(sha(path)==row['files_sha256'][file],'raw pose hash '+row['name']+' '+file)
   times,poses=b.read_pose(path);metrics,_=b.pose_metrics(times,poses,gt_t,gt)
   compare(metrics,row[label+'_pose_metrics'],row['name']+' '+label)
   values.extend([times,poses])
  cache[(row['repetition'],row['blackout_length_s'],row['queue_policy'])]=values
 for row in summary['common_capture_comparisons']:
  fifo=cache[(row['repetition'],row['blackout_length_s'],'fifo')]
  latest=cache[(row['repetition'],row['blackout_length_s'],'latest')]
  for label,i in [('online',0),('final',2)]:
   times,fi,li=np.intersect1d(fifo[i],latest[i],return_indices=True)
   check(len(times)==row[label]['common_timestamps'],'common capture denominator')
   a,_=b.pose_metrics(times,fifo[i+1][fi],gt_t,gt);c,_=b.pose_metrics(times,latest[i+1][li],gt_t,gt)
   compare(a,row[label]['fifo'],f'common {row["repetition"]} {row["blackout_length_s"]} {label} fifo')
   compare(c,row[label]['latest'],f'common {row["repetition"]} {row["blackout_length_s"]} {label} latest')
 result={'status':'ACCURACY_RECOMPUTATION_PASS','checks':checks,'compared_metric_blocks':len(compared),
   'max_absolute_numeric_difference':max_diff,'summary_sha256':sha(OUT/'summary.json'),
   'source_sha256':{str(p.relative_to(WORKSPACE)):sha(p) for p in [Path(__file__),source,gt_path]},
   'ground_truth_use':'evaluation-only after native tracking; no transform sent to TaskFrameGate',
   'scope':'raw recorded online/final pose and common-timestamp ATE/RPE recomputation with the frozen evaluator; not a new native run or a second independent metric implementation'}
 (OUT/'accuracy_recomputation.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result,indent=2))
if __name__=='__main__':main()
