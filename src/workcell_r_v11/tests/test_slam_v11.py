from dataclasses import replace
from pathlib import Path
import json
import numpy as np
import pytest
from workcell_r_v11.real_slam.queueing import QueueConfig, choose_index, simulate_service_trace
from workcell_r_v11.real_slam.registration import (AnchorObservation,RegistrationSupport,
    register_anchors,bind_registered,rigid_fit,RegisteredTaskFrameGate)
from workcell_r_v11.real_slam.publication import ProducerQualification,publication_from_packet,TaskFrameGate
from workcell_r_v11.real_slam.patch_atomic_publication import patched_sources,COMMIT
from workcell_r_v11.real_slam.native_study import preflight,default_manifest
from workcell_r_v11.real_slam.evaluate_native import temporal_metrics,score_study
from workcell_r_v11.real_slam.associations import build_associations,read_timestamp_file
from workcell_r_v11.real_slam.native_setup import check_owned_source_path,bounded_command,source_preflight


def test_future_queue_frames_and_reinserted_inputs_rejected():
    cfg=QueueConfig()
    with pytest.raises(ValueError):choose_index([0,.1],[0,.2],.1,None,config=cfg)
    with pytest.raises(ValueError):choose_index([.1,.2],[.1,.2],.2,.1,config=cfg)


@pytest.mark.parametrize('policy',['fifo','latest','fresh_gap'])
@pytest.mark.parametrize('overlap',[False,True])
def test_queue_exhaustive_accounting_release_and_bounds(policy,overlap):
    rng=np.random.default_rng(1140)
    captures=np.arange(100)*.033
    release=captures+.008
    decode=rng.uniform(.005,.025,100);tracking=rng.uniform(.01,.08,100)
    result=simulate_service_trace(captures,release,decode,tracking,QueueConfig(policy,2,overlap_decode=overlap))
    rows=result['publications'];drops=result['drops'];prior=-1;end=-np.inf
    assert sorted([r['input_index'] for r in rows]+[r['input_index'] for r in drops])==list(range(100))
    assert result['metrics']['decoded_queue_high_water']<=2
    for row in rows:
        assert row['input_index']>prior
        assert row['decode_start']>=row['release_at']-1e-12
        assert row['track_start']>=row['decode_end']-1e-12
        assert row['track_start']>=end-1e-12
        assert row['availability_s']>=row['track_start']
        prior=row['input_index'];end=row['availability_s']
    for row in drops:assert row['at']>=release[row['input_index']]-1e-12


def test_overlap_removes_serial_bottleneck_for_controlled_service_fixture():
    captures=np.arange(100)*.03;release=captures.copy();decode=np.full(100,.02);tracking=np.full(100,.02)
    a=simulate_service_trace(captures,release,decode,tracking,QueueConfig('fifo',overlap_decode=False))
    b=simulate_service_trace(captures,release,decode,tracking,QueueConfig('fifo'))
    assert a['metrics']['processed_frames']==b['metrics']['processed_frames']==100
    assert b['metrics']['publication_age_p95_s']<a['metrics']['publication_age_p95_s']


def test_gap_policy_preserves_a_ready_bridge_and_records_freshness_fallback():
    cfg=QueueConfig(max_capture_gap_s=.1)
    assert choose_index([.06,.09,.15],[.06,.09,.15],.15,0,config=cfg)==(1,'fresh_within_capture_gap')
    assert choose_index([.06,.09,.35],[.06,.09,.35],.35,0,config=cfg)==(2,'freshness_fallback_gap_unavoidable')
    assert choose_index([.03,.06],[.03,.06],.06,0,config=cfg,unstable=True)[0]==0


def anchors(with_outlier=True):
    # Synthetic test fixture only; these are not measured task-frame evidence.
    points=np.array([[0,0,0],[1,0,0],[0,1,0],[0,0,1],[1,1,1],[-1,.3,.5],
                     [.3,-.5,.6],[.4,.8,-.2],[-.7,.1,-.4]])
    theta=.25;r=np.array([[np.cos(theta),-np.sin(theta),0],[np.sin(theta),np.cos(theta),0],[0,0,1]])
    translation=np.array([.3,-.1,.2]);target=points@r.T+translation
    if with_outlier:target[4]+=[.8,-.6,.2]
    observations=[AnchorObservation(f'o{i}',f'landmark{i}','fixture_session',0,3,'workcell',.99,1.02,
        tuple(x),tuple(y),'external_fiducial','calibration_fixture') for i,(x,y) in enumerate(zip(points,target))]
    expected=np.eye(4);expected[:3,:3]=r;expected[:3,3]=translation
    return observations[:6],observations[6:],expected


def packet():
    return {'source_id':'rgbd:1','captured_at':1.,'available_at':1.01,'tracking_state':2,
        'map_id':0,'map_revision':3,'world_from_camera':np.eye(4).ravel().tolist(),
        'snapshot_under_map_lock':True,'pose_valid':True,'binary_sha256':'a'*64,'patch_sha256':'b'*64}


def qualification():
    return ProducerQualification('a'*64,'b'*64,'synthetic_fixture_only',True,True,'synthetic_contract_fixture')


def test_unqualified_atomic_flag_and_fixture_cannot_authorize_default_gate():
    for q in (None,qualification()):
        p=publication_from_packet(packet(),q)
        assert not p.atomic_pose_map
        assert not TaskFrameGate().observe(p)['ready']
    q=replace(qualification(),binary_sha256='c'*64)
    assert not publication_from_packet(packet(),q,allow_fixture=True).atomic_pose_map


def test_rigid_anchor_outlier_rejection_heldout_validation_and_support():
    fit,validation,expected=anchors()
    result=register_anchors(fit,validation,now=1.03)
    assert result.rejected_ids==('o4',)
    assert np.allclose(np.array(result.task_from_map).reshape(4,4),expected,atol=1e-12)
    assert result.heldout_max_error_m<1e-12
    gate=RegisteredTaskFrameGate();gate.observe(publication_from_packet(packet(),qualification(),allow_fixture=True))
    with pytest.raises(ValueError):bind_registered(gate,result,None,now=1.04,expires_at=1.1)
    support=RegistrationSupport('measured_fixture_bound','calibration_fixture','workcell',.01,.02,.9,1.2)
    decision=bind_registered(gate,result,support,now=1.04,expires_at=1.1)
    assert decision['ready'];assert np.allclose(decision['task_pose'],expected)
    assert gate.decision(1.05)['registration_translation_bound_m']==.01
    assert gate.decision(1.06)['physical_control_support_complete'] is False
    assert support.point_error_bound(1.)>.029
    assert not gate.decision(1.1)['ready']


def test_anchor_registration_rejects_leakage_staleness_wrong_map_and_bad_validation():
    fit,val,_=anchors()
    with pytest.raises(ValueError):register_anchors(fit,[fit[0],*val[:2]],now=1.03)
    with pytest.raises(ValueError):register_anchors(fit,val,now=2.)
    with pytest.raises(ValueError):register_anchors(fit,[replace(val[0],map_revision=4),*val[1:]],now=1.03)
    bad=[replace(val[0],task_point=(5.,5.,5.)),*val[1:]]
    with pytest.raises(ValueError):register_anchors(fit,bad,now=1.03)
    with pytest.raises(ValueError):replace(fit[0],evidence_kind='evaluation_ground_truth')
    with pytest.raises(ValueError):rigid_fit([[0,0,0],[1,0,0],[2,0,0]],[[0,0,0],[1,0,0],[2,0,0]])


def test_map_revision_revokes_an_external_binding():
    fit,val,_=anchors();result=register_anchors(fit,val,now=1.03)
    gate=RegisteredTaskFrameGate();gate.observe(publication_from_packet(packet(),qualification(),allow_fixture=True))
    support=RegistrationSupport('fixture','calibration_fixture','workcell',.01,.02,.9,2.)
    bind_registered(gate,result,support,now=1.04,expires_at=1.8)
    changed={**packet(),'source_id':'rgbd:2','captured_at':1.05,'available_at':1.06,'map_revision':4}
    decision=gate.observe(publication_from_packet(changed,qualification(),allow_fixture=True))
    assert not decision['ready'];assert gate.binding is None


def test_atomic_patch_exact_source_hash_and_scope_order():
    source=Path(__file__).parents[1]/'real_slam/upstream_reference'
    original,modified=patched_sources(source)
    text=modified['src/Tracking.cc'];begin=text.index('void Tracking::Track()\n{')
    body=text[begin:text.index('void Tracking::StereoInitialization()',begin)]
    assert body.index('mWorkcellPublication=WorkcellPublication()')<body.index('unique_lock<mutex> lock(pCurrentMap->mMutexMapUpdate)')
    assert body.index('unique_lock<mutex> lock(pCurrentMap->mMutexMapUpdate)')<body.index('WorkcellScopeExit<decltype(workcell_publish)>')
    assert 'lock.unlock(' not in body
    assert 'WorkcellMapSnapshot' not in modified['src/System.cc']


def test_native_preflight_requires_real_assets_and_no_fault_control(tmp_path):
    manifest=default_manifest();manifest['binary']=str(tmp_path/'missing_binary')
    result=preflight(manifest)
    assert result['status']=='BLOCKED_NATIVE_ASSETS';assert result['native_runs']==0
    manifest['blackout_durations_s']=[.5,2.]
    with pytest.raises(ValueError):preflight(manifest)


def test_native_scorer_separates_brief_and_sustained_recovery_and_blocks_absent_runs(tmp_path):
    rows=[{'rgb_timestamp':str(i*.05),'availability_s':str(i*.05+.01),'state':2,'pose_valid':1}
          for i in range(25)]
    result=temporal_metrics(rows,capture_origin=0.,clip_s=1.25,restored_s=.5)
    assert np.isclose(result['first_fresh_valid_recovery_s'],.01)
    assert np.isclose(result['sustained_fresh_valid_recovery_s'],.05)
    assert result['task_frame_ready_evaluated'] is False
    (tmp_path/'protocol.json').write_text('{}')
    (tmp_path/'execution.json').write_text(json.dumps({'status':'BLOCKED_NATIVE_ASSETS'}))
    with pytest.raises(ValueError):score_study(tmp_path)


def test_timestamp_associations_preserve_literal_sensor_metadata_and_existing_files(tmp_path):
    # Synthetic metadata/file fixture. No native image quality is inferred.
    dataset=tmp_path/'dataset';dataset.mkdir()
    (dataset/'rgb.txt').write_text('# RGB fixture\n0.000000 rgb0.bin\n0.030000 rgb1.bin\n0.060000 rgb2.bin\n')
    (dataset/'depth.txt').write_text('# Depth fixture\n0.008000 depth0.bin\n0.040000 depth1.bin\n0.064000 depth2.bin\n')
    for kind in ('rgb','depth'):
        for i in range(3):(dataset/f'{kind}{i}.bin').write_bytes(f'fixture-{kind}-{i}'.encode())
    output=tmp_path/'associations.txt'
    receipt=build_associations(dataset,output,clip_s=.05)
    assert receipt['matched_pairs']==2
    assert output.read_text()=='0.000000 rgb0.bin 0.008000 depth0.bin\n0.030000 rgb1.bin 0.040000 depth1.bin\n'
    assert receipt['listed_image_files_verified'] and not receipt['image_decode_validated']
    assert len(receipt['images'])==4
    assert build_associations(dataset,output,clip_s=.05)['output_sha256']==receipt['output_sha256']


def test_association_builder_rejects_missing_images_and_duplicate_timestamps(tmp_path):
    (tmp_path/'rgb.txt').write_text('0.0 missing_rgb.png\n')
    (tmp_path/'depth.txt').write_text('0.005 missing_depth.png\n')
    with pytest.raises(FileNotFoundError):build_associations(tmp_path,tmp_path/'output.txt')
    assert not (tmp_path/'output.txt').exists()
    (tmp_path/'rgb.txt').write_text('0.0 a.png\n0.0 b.png\n')
    with pytest.raises(ValueError):read_timestamp_file(tmp_path/'rgb.txt')
    (tmp_path/'rgb.txt').write_text('0.0 ../outside.png\n')
    with pytest.raises(ValueError):read_timestamp_file(tmp_path/'rgb.txt')


def test_bundled_official_configs_match_verified_git_blobs():
    import hashlib
    root=Path(__file__).parents[1]/'real_slam/inputs'
    records=json.loads((root/'official_config_provenance.json').read_text())
    assert {r['file'] for r in records}=={'TUM1.yaml','TUM2.yaml'}
    for record in records:
        content=(root/record['file']).read_bytes()
        assert hashlib.sha256(content).hexdigest()==record['sha256']
        assert hashlib.sha1(b'blob '+str(len(content)).encode()+b'\0'+content).hexdigest()==record['git_blob']


def test_native_setup_protects_baselines_and_reports_real_source_blocks(tmp_path):
    with pytest.raises(ValueError):check_owned_source_path(tmp_path/'workcell_r_v10'/'ORB_SLAM3')
    assert source_preflight(tmp_path/'missing_orb')['status']=='BLOCKED_ORB_SOURCE'
    manifest=default_manifest();status=preflight(manifest)
    assert all('TUM1.yaml' not in x and 'TUM2.yaml' not in x and 'associations.txt' not in x for x in status['missing'])
    assert len(status['deferred_generated_artifacts'])==2


def test_native_build_timeout_terminates_its_process_group(tmp_path):
    import sys
    result=bounded_command([sys.executable,'-c','import time; time.sleep(5)'],tmp_path/'timeout.log',.05)
    assert result['timed_out'] and result['returncode']!=0
