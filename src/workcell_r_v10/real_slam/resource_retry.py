#!/usr/bin/env python3
"""Resource-guarded retry of the unchanged registered 20-second native plan.

Original failed attempts and frozen source files remain untouched. This wrapper
changes output provenance and records current resource conditions; it never
changes SLAM algorithms, images, blackout timing, queue policy or score metrics.
"""
from __future__ import annotations
import argparse,copy,json,os,resource,subprocess,time
from pathlib import Path
from datetime import datetime,timezone
from . import resource_recovery_study as registered

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'resource_retry_results'
OLD=ROOT/'resource_results/protocol.json'
MIN_START_AVAILABLE_BYTES=3_500_000_000
MIN_RUNNING_AVAILABLE_BYTES=600_000_000

def resources():
 mem={k:int(v.strip().split()[0])*1024 for k,v in (line.split(':',1) for line in Path('/proc/meminfo').read_text().splitlines())}
 cgroup_file=Path('/proc/self/cgroup')
 mounts=[x for x in Path('/proc/self/mountinfo').read_text().splitlines() if 'cgroup' in x]
 return {'at_utc':datetime.now(timezone.utc).isoformat(),'mem_total_bytes':mem['MemTotal'],
  'mem_available_bytes':mem['MemAvailable'],'swap_total_bytes':mem['SwapTotal'],
  'load_average':list(os.getloadavg()),'rlimit_as':list(resource.getrlimit(resource.RLIMIT_AS)),
  'rlimit_data':list(resource.getrlimit(resource.RLIMIT_DATA)),'rlimit_cpu':list(resource.getrlimit(resource.RLIMIT_CPU)),
  'cgroup':cgroup_file.read_text().strip() if cgroup_file.exists() else None,
  'cgroup_mounts':mounts,'cgroup_limits_inspectable':Path('/sys/fs/cgroup').exists(),
  'cgroup_limit_conclusion':'unavailable; no conclusion that no cgroup limit exists'}

def physical_config(config):
 return {k:v for k,v in config.items() if k not in ('version','runtime_scope')}

def activate(protocol):
 registered.RESULTS=OUT
 registered.CONFIG=protocol['config']

def prepare():
 old=json.loads(OLD.read_text())
 for file,h in old['files'].items():
  if registered.sha(file)!=h:raise RuntimeError('Original frozen source/input differs: '+file)
 for fixture in old['input_fixtures'].values():
  if registered.sha(fixture['path'])!=fixture['sha256']:raise RuntimeError('Original fixture differs')
 OUT.mkdir(exist_ok=True)
 p=copy.deepcopy(old)
 p['config']['version']=old['config']['version']+'-resource-retry-1'
 p['config']['runtime_scope']='Measured shared Linux host with parent streamed main study concurrently active; no quiet-host or mobile claim.'
 if physical_config(p['config'])!=physical_config(old['config']):raise AssertionError('The physical/evaluation protocol may not change')
 p['original_registration_utc']=old['registered_utc'];p['registered_utc']=datetime.now(timezone.utc).isoformat()
 p['retry_of']={'protocol_path':str(OLD),'protocol_sha256':registered.sha(OLD),
  'preserved_failure_summary_path':str(ROOT/'resource_results/failure_summary.json'),
  'earlier_30s_failure_path':str(ROOT/'results/failure_summary.json'),
  'reason':'Available memory and host load materially improved after two preserved SIGKILL failures; unchanged20s native plan.',
  'previous_available_memory_approx_bytes':1_340_000_000,'algorithm_sensor_timewindow_metrics_changes':False}
 p['resource_guard']={'minimum_start_mem_available_bytes':MIN_START_AVAILABLE_BYTES,
  'minimum_running_mem_available_bytes':MIN_RUNNING_AVAILABLE_BYTES,'sample_interval_s':2.,
  'per_run_wall_timeout_s':600.,'stop_on_first_failed_or_killed_native':True,'one_native_process_at_a_time':True,
  'memory_metric_scope':'system MemAvailable; cgroup limit and exact OOM cause are not observable'}
 p['preflight_resources']=resources()
 p['files'][str(Path(__file__))]=registered.sha(Path(__file__))
 p['files'][str(OLD)]=registered.sha(OLD)
 path=OUT/'protocol.json'
 if path.exists():
  previous=json.loads(path.read_text())
  for k in ['config','files','input_fixtures','run_order','resource_guard','retry_of']:
   if previous[k]!=p[k]:raise RuntimeError('Retry registration differs: '+k)
  p=previous
 else:registered.write(path,p)
 activate(p);return p

def status():
 protocol=json.loads((OUT/'protocol.json').read_text()) if (OUT/'protocol.json').exists() else None
 receipts=[]
 if protocol:
  for name in protocol['run_order']:
   p=OUT/name/'run_receipt.json'
   if p.exists():receipts.append(json.loads(p.read_text()))
 complete=[r for r in receipts if r['returncode']==0]
 failed=[r for r in receipts if r['returncode']!=0]
 summary=OUT/'summary.json';verification=OUT/'verification.json'
 all_done=len(complete)==8 and not failed
 result={'schema_version':'workcell-r-v10-native-execution-status-1',
  'status':'COMPLETE_VERIFIED' if all_done and verification.exists() else ('COMPLETE_UNVERIFIED' if all_done else ('RETRY_FAILED' if failed else 'RETRY_PENDING_OR_RUNNING')),
  'completed_runs':len(complete),'failed_attempts':2+len(failed),'prior_failed_attempts':2,'retry_failed_attempts':len(failed),
  'planned_retry_runs':8,'current_retry_complete':all_done,
  'latest_summary_path':str(summary.relative_to(ROOT.parent.parent)) if summary.exists() else None,
  'latest_verification_path':str(verification.relative_to(ROOT.parent.parent)) if verification.exists() else None,
  'retry_protocol_sha256':registered.sha(OUT/'protocol.json') if protocol else None,
  'retry_receipts':[{'name':r['name'],'returncode':r['returncode'],'elapsed_seconds':r['elapsed_seconds']} for r in receipts],
  'prior_failure_summaries':['workcell_r_v10/real_slam/results/failure_summary.json','workcell_r_v10/real_slam/resource_results/failure_summary.json'],
  'contract_replay_verification':'workcell_r_v10/real_slam/contract_replay/verification.json',
  'scope':'New native retries are separate from preexisting v09 measurement replay and from two preserved failed attempts.'}
 registered.write(ROOT/'native_execution_status.json',result)
 return result

def execute():
 protocol=json.loads((OUT/'protocol.json').read_text());activate(protocol);registered.verify_frozen()
 repo=registered.BASE/'sources/ORB_SLAM3'
 env=os.environ.copy();env.update(OMP_NUM_THREADS='1',OPENBLAS_NUM_THREADS='1',MKL_NUM_THREADS='1',PYTHONDONTWRITEBYTECODE='1')
 env['LD_LIBRARY_PATH']=':'.join(str(x) for x in [registered.BASE/'sysroot/usr/lib/x86_64-linux-gnu',registered.BASE/'prefix/lib',repo/'lib',repo/'Thirdparty/DBoW2/lib',repo/'Thirdparty/g2o/lib'])
 for rep,length,policy,name in registered.runs():
  registered.verify_frozen();out=OUT/name
  if (out/'run_receipt.json').exists():
   saved=json.loads((out/'run_receipt.json').read_text())
   if saved['returncode']!=0 or saved['protocol_sha256']!=registered.sha(OUT/'protocol.json'):
    raise RuntimeError('Failed or mismatched preserved retry; no automatic rerun')
   continue
  before=resources()
  if before['mem_available_bytes']<MIN_START_AVAILABLE_BYTES:
   registered.write(OUT/'resource_pause.json',{'before_run':name,'resources':before,'status':'PAUSED_BEFORE_NATIVE_ALLOCATION'})
   status();print(json.dumps({'resource_pause_before':name,'available_bytes':before['mem_available_bytes']}),flush=True)
   return
  if out.exists() and any(out.iterdir()):raise RuntimeError('Partial retry retained')
  out.mkdir(exist_ok=True)
  cmd=[protocol['native_binary'],str(repo/'Vocabulary/ORBvoc.txt'),str(registered.BASE/'inputs/TUM2.yaml'),str(ROOT/'resource_inputs'),
       protocol['input_fixtures'][str(length)]['path'],str(out),policy,'0']
  tic=time.monotonic();samples=[];stop_reason=None
  print(json.dumps({'starting':name,'available_bytes':before['mem_available_bytes'],'started_utc':before['at_utc']}),flush=True)
  with (out/'stdout.log').open('w') as f:
   child=subprocess.Popen(cmd,cwd=out,env=env,stdout=f,stderr=subprocess.STDOUT)
   while child.poll() is None:
    observation=resources();observation['elapsed_seconds']=time.monotonic()-tic
    proc=Path(f'/proc/{child.pid}/status')
    if proc.exists():
     try:
      fields=dict(line.split(':',1) for line in proc.read_text().splitlines() if ':' in line)
      observation['sampled_native_rss_bytes']=int(fields.get('VmRSS','0 kB').strip().split()[0])*1024
      observation['sampled_native_vmpeak_bytes']=int(fields.get('VmPeak','0 kB').strip().split()[0])*1024
     except (OSError,ValueError):pass
    samples.append(observation)
    if observation['mem_available_bytes']<MIN_RUNNING_AVAILABLE_BYTES:stop_reason='low_system_memory_guard'
    if observation['elapsed_seconds']>600:stop_reason='600s_wall_timeout'
    if stop_reason:
     child.terminate()
     try:child.wait(timeout=10)
     except subprocess.TimeoutExpired:child.kill();child.wait()
     break
    try:child.wait(timeout=2.)
    except subprocess.TimeoutExpired:pass
   code=child.wait()
  registered.write(out/'resource_samples.json',samples)
  receipt={'name':name,'repetition':rep,'blackout_length_s':length,'queue_policy':policy,'returncode':code,
    'started_utc':before['at_utc'],'elapsed_seconds':time.monotonic()-tic,'command':cmd,
    'binary_sha256':registered.sha(protocol['native_binary']),'protocol_sha256':registered.sha(OUT/'protocol.json'),
    'host_load_before':before['load_average'],'host_load_after':list(os.getloadavg()),'preflight_resources':before,
    'stop_reason':stop_reason,'resource_samples_sha256':registered.sha(out/'resource_samples.json'),
    'sampled_peak_native_rss_bytes':max((x.get('sampled_native_rss_bytes',0) for x in samples),default=0),
    'minimum_observed_mem_available_bytes':min((x['mem_available_bytes'] for x in samples),default=before['mem_available_bytes'])}
  registered.write(out/'run_receipt.json',receipt);status()
  if code:raise RuntimeError('First native retry failure retained; stopping all further runs: '+name)
  print(json.dumps({'completed':name,'elapsed_seconds':receipt['elapsed_seconds'],'sampled_rss_bytes':receipt['sampled_peak_native_rss_bytes']}),flush=True)
 print(json.dumps(status()),flush=True)

def score():
 p=json.loads((OUT/'protocol.json').read_text());activate(p)
 result=registered.score();status();return result

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('stage',choices=['prepare','run','score','status']);a=p.parse_args()
 result={'prepare':prepare,'run':execute,'score':score,'status':status}[a.stage]()
 if a.stage=='status':print(json.dumps(result,indent=2))
