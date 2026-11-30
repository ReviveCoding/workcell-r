import unittest
from dataclasses import replace
import numpy as np

from workcell_r_v08.runtime import Observation
from workcell_r_v10.contracts import TaskFrameTransform
from workcell_r_v11.specialty import (BrakeMeasurement,HealthContext,causal_health_features,
    validate_session_splits,training_arrays,calibrate_joint_directional_residuals,
    DirectionalSupportAttestation,DirectionalOccupancy,resolve_directional_occupancy)


def brake(k=0,session='s'):
    return BrakeMeasurement(session,session,f'{session}-{k}',float(k),k+.05,k+.25,k+.3,
        1.,25.,1.,0.,float(k),'test-fixture','synthetic_fixture')


class SpecialtyTests(unittest.TestCase):
    def test_health_features_do_not_consume_unfinished_or_future_stops(self):
        old=brake(0);future=brake(2)
        ctx=HealthContext('s',1.,1.,25.,1.,1.,0.)
        x,used=causal_health_features([old],ctx)
        xx,more=causal_health_features([old,future],ctx)
        np.testing.assert_array_equal(x,xx);self.assertEqual(used,more)
        changed=replace(future,load_kg=100,brake_onset_at=2.2,stopped_at=2.4,available_at=2.5)
        xxx,_=causal_health_features([old,changed],ctx)
        np.testing.assert_array_equal(x,xxx)
        unavailable=replace(old,available_at=1.1)
        y,receipt=causal_health_features([unavailable],ctx)
        self.assertEqual(receipt['used_history_count'],0)
        self.assertNotEqual(y[7],x[7])

    def test_current_target_is_not_a_training_feature(self):
        records=[brake(0),brake(1),brake(2)]
        x,y,ids,used=training_arrays(records)
        changed=[records[0],replace(records[1],brake_onset_at=1.1),records[2]]
        xx,yy,_,_=training_arrays(changed)
        np.testing.assert_array_equal(x[1],xx[1])
        self.assertNotEqual(y[1,0],yy[1,0])
        self.assertEqual(used[1]['used_sample_ids'],['s-0'])

    def test_session_and_parent_split_leakage_rejected(self):
        with self.assertRaises(ValueError):validate_session_splits({'train':[brake(0)],'test':[brake(1)]})
        with self.assertRaises(ValueError):validate_session_splits({'train':[brake(0)],'test':[replace(brake(1,'q'),parent_id='s')]})
        result=validate_session_splits({'train':[brake(0)],'test':[brake(0,'q')]})
        self.assertTrue(result['split_disjoint'])

    def test_joint3d_calibration_and_shape_leakage(self):
        truth=np.tile([1.,1.,1.],(40,1));centers=np.zeros_like(truth)
        ids=[str(i) for i in range(40)]
        c=calibrate_joint_directional_residuals(centers,truth,np.eye(3),ids,
            model_id='m',evidence_id='e',evidence_kind='synthetic_fixture',coverage=.9)
        self.assertAlmostEqual(c['q'],np.sqrt(3))
        with self.assertRaises(ValueError):
            calibrate_joint_directional_residuals(centers,truth,np.eye(3),ids,
                model_id='m',evidence_id='e',evidence_kind='synthetic_fixture',shape_training_parent_ids=['0'])

    def _inputs(self):
        cal={'kind':'joint_directional_residual_3d','model_id':'m','q':.01,'evidence_kind':'synthetic_fixture'}
        transform=TaskFrameTransform('camera','workcell',2,np.eye(4),.01,.02,0.,2.,'tf','synthetic_fixture','map7')
        args=dict(model_id='m',source_frame='camera',map_id='map7',map_revision=2,
            captured_at=0.,available_at=.01,now=.1,required_until=1.,speed_bound=.2)
        base=Observation('base',0,.01,np.array([1.,0,0]),.5)
        a=DirectionalSupportAttestation('m','camera',np.diag([.1,.02,.01]),'physical','synthetic_fixture',0.,2.)
        return cal,transform,args,base,a

    def test_statistics_alone_preserve_baseline_and_synthetic_rejected_live(self):
        cal,tf,args,base,a=self._inputs()
        positional=([1.,0,0],[.1,.02,.03],np.eye(3),[0,0,1],.02,cal,tf)
        no=resolve_directional_occupancy(*positional,**args,base_observation=base,allow_synthetic=True)
        self.assertFalse(no['accepted']);self.assertIs(no['observation'],base)
        no=resolve_directional_occupancy(*positional,**args,physical_attestation=a)
        self.assertFalse(no['accepted']);self.assertEqual(no['reason'],'synthetic_fixture_not_deployment_evidence')
        yes=resolve_directional_occupancy(*positional,**args,physical_attestation=a,allow_synthetic=True)
        self.assertTrue(yes['accepted'])
        # The tiny statistical q cannot shrink independently attested geometry.
        np.testing.assert_allclose(yes['occupancy'].residual_shape,a.residual_shape)
        self.assertGreater(yes['transform_error_radius'],.01+2*np.sin(.01))
        stale=replace(a,valid_until=.5)
        no=resolve_directional_occupancy(*positional,**args,physical_attestation=stale,allow_synthetic=True)
        self.assertFalse(no['accepted'])

    def test_directional_lower_bound_covers_full_minkowski_shape(self):
        rng=np.random.default_rng(110212)
        occupancy=DirectionalOccupancy(np.array([1.,.3,0.]),np.array([.2,.02,.03]),np.eye(3),
            np.diag([.1,.01,.015]),np.array([0.,0,1]),.025,.01,.2,0,.01,2.,'workcell','fixture')
        time=.6
        samples=5000
        box=rng.uniform(-1,1,(samples,3))*occupancy.extent_half_sizes
        u=rng.normal(size=(samples,3));u/=np.linalg.norm(u,axis=1)[:,None];u*=rng.random(samples)[:,None]**(1/3)
        v=rng.normal(size=(samples,3));v/=np.linalg.norm(v,axis=1)[:,None];v*=rng.random(samples)[:,None]**(1/3)
        shape=occupancy.center+box+u@occupancy.residual_shape.T
        shape+=rng.uniform(-1,1,(samples,1))*occupancy.depth_axis*occupancy.depth_error_bound
        shape+=v*(occupancy.isotropic_error_bound+occupancy.speed_bound*time)
        for p in rng.normal(0,2,(40,3)):
            lower=float(occupancy.distance_lower(p,time)[0])
            upper=float(np.linalg.norm(shape-p,axis=1).min())
            self.assertLessEqual(lower,upper+1e-10)
        with self.assertRaises(ValueError):occupancy.distance_lower([[0,0,0]],2.1)
        with self.assertRaises(ValueError):occupancy.distance_lower([[0,0,0]],0.)


if __name__=='__main__':unittest.main()
