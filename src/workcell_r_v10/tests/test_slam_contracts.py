from dataclasses import replace
import csv
import numpy as np
import pytest
from workcell_r_v10.real_slam.contracts import Publication,FrameBinding,TaskFrameGate,read_online,recovery_metrics

I=tuple(np.eye(4).ravel())
def pub(i=0,cap=0.,avail=.05,*,ok=True,map_id=0,rev=0,atomic=True,stable=True):
 return Publication(str(i),cap,avail,ok,map_id,rev if stable else rev-1,map_id,rev,I,atomic,'test_fixture_explicit_atomic_producer')
def binding(g,now=.06,expires=3.):
 p=g.latest
 return FrameBinding('workcell',g.epoch,p.map_id,p.revision,p.source_id,now,expires,I,'independent-fixture-registration','external_fiducial')

def test_fresh_pose_needs_explicit_external_binding():
 g=TaskFrameGate();assert not g.observe(pub())['ready']
 assert g.bind(binding(g),.06)['ready']
 assert g.decision(.07)['task_frame']=='workcell'

def test_invalid_latest_never_falls_back_or_auto_resumes():
 g=TaskFrameGate();g.observe(pub());g.bind(binding(g),.06)
 assert not g.observe(pub(1,.1,.12,ok=False))['ready']
 assert not g.observe(pub(2,.15,.17))['ready']
 assert g.binding is None
 assert g.bind(binding(g,now=.18),.18)['ready']

def test_stale_capture_revokes_permission_and_fresh_pose_needs_rebind():
 g=TaskFrameGate();g.observe(pub());g.bind(binding(g),.06)
 assert g.decision(.3)['reason']=='stale_capture'
 assert not g.observe(pub(1,.31,.33))['ready']
 assert g.bind(binding(g,now=.34),.34)['ready']

@pytest.mark.parametrize('map_id,rev',[(1,0),(0,1)])
def test_map_and_revision_change_revoke_binding(map_id,rev):
 g=TaskFrameGate();g.observe(pub());old=binding(g);g.bind(old,.06)
 assert not g.observe(pub(1,.1,.12,map_id=map_id,rev=rev))['ready']
 with pytest.raises(ValueError):g.bind(old,.13)

def test_native_counter_agreement_does_not_establish_atomicity():
 g=TaskFrameGate();p=pub(atomic=False)
 assert g.observe(p)['reason']=='atomic_pose_map_unproven'
 with pytest.raises(ValueError):g.bind(binding(g),.06)
 diagnostic=TaskFrameGate(require_atomic=False);diagnostic.observe(p)
 d=diagnostic.bind(binding(diagnostic),.06)
 assert d['ready'] and d['scope']=='diagnostic_snapshot_only' and not d['atomic_pose_map']

def test_binding_expiry_requires_registration_again():
 g=TaskFrameGate();g.observe(pub());g.bind(binding(g,expires=.1),.06)
 assert g.decision(.1)['reason']=='external_binding_expired'
 assert not g.decision(.11)['ready']

def test_no_future_publications_or_future_registration():
 with pytest.raises(ValueError):pub(cap=.2,avail=.1)
 g=TaskFrameGate()
 with pytest.raises(ValueError):g.observe(pub(),now=.01)
 g.observe(pub())
 with pytest.raises(ValueError):g.bind(binding(g,now=.09),.06)

def test_binding_rejects_gt_identity_shortcut_and_nonrigid_transform():
 g=TaskFrameGate();g.observe(pub());b=binding(g)
 with pytest.raises(ValueError):replace(b,evidence_kind='evaluation_ground_truth')
 with pytest.raises(ValueError):replace(b,evidence_id='')
 a=np.eye(4);a[0,0]=2
 with pytest.raises(ValueError):replace(b,task_from_map=tuple(a.ravel()))

def test_recovery_distinguishes_tracking_freshness_and_task_readiness():
 p=[pub(0,.8,.9),pub(1,1.1,1.8),pub(2,1.9,1.95)]
 r=recovery_metrics(p,1.)
 assert np.isclose(r['first_ok_delay_s'],.8)
 assert np.isclose(r['first_fresh_ok_delay_s'],.95)
 assert r['task_frame_ready_delay_s'] is None
 assert not r['external_binding_data_present']

def test_recovery_is_censored_when_all_valid_poses_are_old():
 r=recovery_metrics([pub(0,1.1,1.8),pub(1,1.9,2.5)],1.)
 assert r['first_ok_delay_s'] is not None
 assert r['first_fresh_ok_delay_s'] is None
 assert r['fresh_recovery_right_censored']

def test_snapshot_change_not_counted_as_stable_recovery():
 r=recovery_metrics([pub(0,1.1,1.15,stable=False)],1.)
 assert r['first_fresh_ok_delay_s'] is not None
 assert r['first_fresh_snapshot_unchanged_delay_s'] is None

def test_recovery_task_decisions_preserve_actual_capture_and_time():
 g=TaskFrameGate();p=pub(0,1.1,1.15);g.observe(p)
 d=g.bind(binding(g,now=1.16),1.16)
 r=recovery_metrics([p],1.,task_decisions=[d])
 assert np.isclose(r['task_frame_ready_delay_s'],.16)

def test_reader_rejects_changed_age_and_future_input(tmp_path):
 row={'input_index':0,'rgb_timestamp':100.,'depth_timestamp':100.01,'release_s':.01,'start_s':.02,
      'availability_s':.05,'age_s':.05,'state':2,'map_id_before':0,'map_revision_before':0,'map_id_after':0,
      'map_revision_after':0,'tx':0,'ty':0,'tz':0,'qx':0,'qy':0,'qz':0,'qw':1}
 p=tmp_path/'online.csv'
 def save(r):
  with p.open('w') as f:w=csv.DictWriter(f,fieldnames=r);w.writeheader();w.writerow(r)
 save(row);assert len(read_online(p,100.))==1
 save({**row,'age_s':.01})
 with pytest.raises(ValueError):read_online(p,100.)
 save({**row,'start_s':0.})
 with pytest.raises(ValueError):read_online(p,100.)

def test_reader_rejects_final_trajectory_even_if_renamed_content_not_native(tmp_path):
 p=tmp_path/'final_tum.txt';p.write_text('0 0 0 0 0 0 0 1\n')
 with pytest.raises(ValueError):read_online(p,0.)

def test_publication_sequence_is_monotonic():
 g=TaskFrameGate();g.observe(pub())
 with pytest.raises(ValueError):g.observe(pub(1,0.,.07))
 with pytest.raises(ValueError):g.decision(.01)

def test_external_transform_is_applied_with_correct_direction():
 pose=np.eye(4);pose[:3,3]=[1.,0.,0.]
 p=replace(pub(),pose=tuple(pose.ravel()))
 g=TaskFrameGate();g.observe(p)
 transform=np.array([[0.,-1.,0.,2.],[1.,0.,0.,3.],[0.,0.,1.,4.],[0.,0.,0.,1.]])
 d=g.bind(replace(binding(g),task_from_map=tuple(transform.ravel())),.06)
 assert np.allclose(np.asarray(d['task_pose'])[:3,3],[2.,4.,4.])

def test_unstable_snapshot_cannot_bind_even_with_atomic_flag():
 g=TaskFrameGate();g.observe(pub(stable=False))
 with pytest.raises(ValueError):g.bind(binding(g),.06)
