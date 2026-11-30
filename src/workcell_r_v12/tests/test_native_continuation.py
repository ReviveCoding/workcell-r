import numpy as np
import pytest
from workcell_r_v12.real_slam.native_audit import score_by_map, map_epochs, quantiles
from workcell_r_v12.real_slam.evaluate_native import temporal_metrics
from workcell_r_v09.real_slam.benchmark import pose_metrics

def test_disconnected_maps_are_scored_separately_without_cross_map_rpe():
    times=np.arange(8)*.5
    gt=np.repeat(np.eye(4)[None],8,axis=0);gt[:,0,3]=times
    estimated=gt.copy();estimated[:4,0,3]+=100;estimated[4:,0,3]-=100
    maps=np.array([0]*4+[1]*4)
    score=score_by_map(times,estimated,maps,maps,times,gt)
    pooled=score['pooled_within_map']
    assert pooled['matched']==8 and pooled['rpe_pairs']==4
    assert pooled['ate_rmse_m']<1e-10
    assert pooled['rpe_1s_translation_rmse_m']<1e-10
    mixed,_=pose_metrics(times,estimated,times,gt)
    assert mixed['ate_rmse_m']>1
    assert not score['task_frame_binding']

def test_map_return_starts_a_new_epoch():
    rows=[{'map_id':m} for m in [0,0,1,1,0,0]]
    assert map_epochs(rows).tolist()==[0,0,1,1,2,2]

def test_fresh_pose_after_evaluation_window_is_right_censored():
    rows=[{'rgb_timestamp':20.,'availability_s':20.1,'state':2,'pose_valid':1}]
    result=temporal_metrics(rows,capture_origin=0.,clip_s=20.,restored_s=19.9)
    assert result['first_fresh_valid_recovery_s'] is None
    assert result['recovery_right_censored']
    assert result['fresh_valid_fraction']==0.

def test_empty_map_intersection_does_not_invent_accuracy():
    result=score_by_map(np.empty(0),np.empty((0,4,4)),np.empty(0,int),np.empty(0,int),np.empty(0),np.empty((0,4,4)))
    assert result['pooled_within_map']['matched']==0
    assert result['pooled_within_map']['ate_rmse_m'] is None

def test_nonfinite_metric_is_rejected():
    with pytest.raises(ValueError):quantiles([0.,float('nan')])

def _raw_fixture(tmp_path):
    import csv,json
    from workcell_r_v12.real_slam.native_audit import audit_run
    associations=['1000.0 rgb0 1000.0 dep0','1000.1 rgb1 1000.1 dep1','1000.2 rgb2 1000.2 dep2','1000.3 rgb3 1000.3 dep3']
    (tmp_path/'associations.txt').write_text('\n'.join(associations)+'\n')
    rows=[];packets=[]
    for seq,index in enumerate([0,2,3],1):
        timestamp=float(associations[index].split()[0]);captured=timestamp-1000.
        row=dict(input_index=index,rgb_timestamp=timestamp,producer_captured_at=timestamp,producer_sequence=seq,
            producer_frame_id=seq-1,map_id=0,map_revision=0,state=2,pose_valid=1,snapshot_under_map_lock=1,
            frame_replaced=0,frame_identity_matches=1,source_map_is_current=1,release_s=captured,
            decode_start_s=captured+.01,decode_end_s=captured+.02,tracking_start_s=captured+.02,
            availability_s=captured+.03,age_s=.03,tracking_seconds=.01,decode_seconds=.01,
            tx=index*.1,ty=0.,tz=0.,qx=0.,qy=0.,qz=0.,qw=1.)
        matrix=np.eye(4);matrix[0,3]=index*.1
        packet=dict(source_id='rgbd:'+str(index),producer_captured_at=timestamp,captured_at=captured,
            available_at=captured+.03,producer_sequence=seq,producer_frame_id=seq-1,map_id=0,map_revision=0,
            tracking_state=2,pose_valid=True,snapshot_under_map_lock=True,frame_replaced=False,
            frame_identity_matches=True,source_map_is_current=True,binary_sha256='a'*64,
            patch_sha256='b'*64,world_from_camera=matrix.ravel().tolist())
        rows.append(row);packets.append(packet)
    def save():
        with (tmp_path/'online.csv').open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
        (tmp_path/'producer_packets.jsonl').write_text('\n'.join(json.dumps(p) for p in packets)+'\n')
    save()
    (tmp_path/'dropped.csv').write_text('input_index,drop_decision_s,reason\n1,0.15,superseded_released_input\n')
    (tmp_path/'run.json').write_text(json.dumps(dict(capture_origin=1000.,processed=3,dropped=1,input_frames=4,
        valid=3,decoded_queue_high_water=1,until_last_publication_s=.33)))
    (tmp_path/'stdout.log').write_text('Creation of new map with id: 0\n')
    manifest={'binary':'/fixture/binary','patch':'/fixture/patch','capacity':3,'clip_s':1.}
    protocol={'preflight':{'present_sha256':{'/fixture/binary':'a'*64,'/fixture/patch':'b'*64}}}
    return rows,packets,save,lambda:audit_run(tmp_path,{},manifest,protocol)

def test_raw_audit_conserves_inputs_with_a_real_drop(tmp_path):
    _,_,_,audit=_raw_fixture(tmp_path)
    *_,result=audit()
    assert result['checks']=='PASS'
    assert result['input_frames']==4 and result['processed']==3 and result['dropped']==1
    assert result['readiness']['qualified_task_ready_fraction'] is None

@pytest.mark.parametrize('fault',['capture','sequence','pose','reset_valid'])
def test_raw_audit_rejects_inconsistent_publications(tmp_path,fault):
    rows,packets,save,audit=_raw_fixture(tmp_path)
    if fault=='capture':rows[-1]['producer_captured_at']+=1.
    elif fault=='sequence':packets[-1]['producer_sequence']=packets[-2]['producer_sequence']
    elif fault=='pose':packets[-1]['world_from_camera'][3]+=1.
    else:
        rows[-1]['frame_replaced']=1
        packets[-1]['frame_replaced']=True
    save()
    with pytest.raises(ValueError):audit()
