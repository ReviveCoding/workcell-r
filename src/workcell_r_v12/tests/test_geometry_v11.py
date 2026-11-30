import unittest
from dataclasses import replace
import numpy as np
from scipy.optimize import minimize

from workcell_r_v08.runtime import Observation
from workcell_r_v10.state_bounds import build_state
from workcell_r_v11.geometry import (certified_distance_lower, refine_distance_lower,
    independent_ball_lower, proved_empty_support)
from workcell_r_v11.state_bounds import tighten_state


class GeometryBoundsTests(unittest.TestCase):
    def test_analytic_intersection_lens(self):
        p=np.array([0.,1.,0.]);c=np.array([[-.8,0,0],[.8,0,0]]);r=np.ones(2)
        old=float(independent_ball_lower(p,c,r,2)[0])
        new,stats=certified_distance_lower(p,c,r,2,max_sweeps=4)
        self.assertAlmostEqual(old,np.sqrt(1.64)-1.)
        self.assertGreater(new,old+.1)
        self.assertLessEqual(new,.4)
        self.assertLess(.4-new,1e-8)
        self.assertEqual(stats['proved_empty_support_points'],0)

    def test_known_empty_rejects_but_unknown_has_no_new_permission(self):
        new,stats=certified_distance_lower([0,3,0],[[-2,0,0],[2,0,0]],[.5,.5],2)
        self.assertTrue(np.isneginf(new));self.assertEqual(stats['proved_empty_support_points'],1)
        p=[0.,2.,0.];c=np.array([[-1.,0,0],[1.,0,0]]);r=np.ones(2)
        new,stats=certified_distance_lower(p,c,r,2)
        self.assertEqual(new,float(independent_ball_lower(p,c,r,2)[0]))
        self.assertEqual(stats['unverified_support_points'],1)
        self.assertEqual(stats['improved_points'],0)

    def test_zero_error_tiny_and_zero_iteration_fallback(self):
        cases=[([0,1,0],[[0,0,0]],[0.],.08),
               ([1e6+1.,1.,0.],[[1e6,0,0],[1e6+1e-8,0,0]],[1e-7,1e-7],.08)]
        for p,c,r,s in cases:
            old=float(independent_ball_lower(p,c,r,s)[0])
            new,_=certified_distance_lower(p,c,r,s)
            self.assertTrue(np.isfinite(new));self.assertGreaterEqual(new,old)
            nofit,stats=certified_distance_lower(p,c,r,s,max_sweeps=0)
            self.assertEqual(nofit,old)
        p=[0.,1.,0.];c=[[-.8,0,0],[.8,0,0]];r=[1.,1.]
        new,_=certified_distance_lower(p,c,r,2,witness_sweeps=0)
        self.assertEqual(new,float(independent_ball_lower(p,c,r,2)[0]))

    def test_randomized_bounds_against_independent_convex_solver_and_feasible_samples(self):
        rng=np.random.default_rng(110211)
        gains=0
        for case in range(80):
            witness=rng.uniform(-.15,.15,3);witness[2]=rng.uniform(-.03,.03)
            c=rng.normal(0,.4,(rng.integers(2,8),3))
            r=np.linalg.norm(c-witness,axis=1)+rng.uniform(.03,.20,len(c))
            p=rng.normal(0,1.2,3);slab=.08
            bound,stats=certified_distance_lower(p,c,r,slab,max_sweeps=6)
            old=float(independent_ball_lower(p,c,r,slab)[0])
            self.assertGreaterEqual(bound,old)
            self.assertLessEqual(bound,np.linalg.norm(p-witness)+1e-10)
            constraints=[{'type':'ineq','fun':lambda x,c=c,r=r:r*r-np.sum((x-c)**2,axis=1)},
                         {'type':'ineq','fun':lambda x:slab-abs(x[2])}]
            res=minimize(lambda x:np.sum((x-p)**2),witness,method='SLSQP',
                constraints=constraints,options={'ftol':1e-12,'maxiter':300})
            self.assertTrue(res.success or np.max(np.linalg.norm(res.x-c,axis=1)-r)<1e-6)
            self.assertLessEqual(bound,np.linalg.norm(res.x-p)+2e-6)
            samples=witness+rng.normal(0,.02,(60,3))
            feasible=(np.linalg.norm(samples[:,None,:]-c,axis=2)<=r).all(axis=1)&(np.abs(samples[:,2])<=slab)
            if feasible.any():
                self.assertLessEqual(bound,float(np.linalg.norm(samples[feasible]-p,axis=1).min())+1e-10)
            gains+=int(bound>old+1e-5)
        self.assertGreater(gains,20)

    def test_work_cap_and_untouched_support(self):
        p=np.tile([0.,1.,0.],(10,1));c=np.tile(np.array([[-.8,0,0],[.8,0,0]])[:,None,:],(1,10,1));r=np.ones((2,10))
        cc,rr=c.copy(),r.copy()
        new,stats=refine_distance_lower(p,c,r,2,blocking_distance=1,max_points=3)
        self.assertEqual(stats['refined_points'],3)
        self.assertEqual(np.sum(new>independent_ball_lower(p,c,r,2)+1e-8),3)
        np.testing.assert_array_equal(c,cc);np.testing.assert_array_equal(r,rr)

    def test_state_dataclass_invalidity_and_future_evidence(self):
        now=Observation('present',0,.01,np.array([1.,0.,0.]),.1)
        future=Observation('future',2,2,np.array([100.,0.,0.]),.01)
        state=build_state([now,future],.05)
        tightened=tighten_state(state)
        self.assertEqual(tightened.packets,state.packets)
        self.assertEqual(tightened.velocity_balls,state.velocity_balls)
        invalid=replace(tightened,valid=False,reason='test_invalid')
        self.assertFalse(invalid.valid)
        with self.assertRaises(ValueError):invalid.distance_lower([[0,0,1]],[.05])

    def test_nonfinite_adversarial_inputs(self):
        for bad in (np.nan,np.inf,-np.inf,1e200):
            with self.assertRaises(ValueError):
                certified_distance_lower([bad,0,0],[[0,0,0]],[1.],.08)
        with self.assertRaises(ValueError):certified_distance_lower([0,1,0],[[0,0,0]],[-1.],.08)


if __name__=='__main__':unittest.main()
