from dataclasses import replace
import unittest
import numpy as np
from workcell_r_v08.runtime import Observation
from workcell_r_v08.physics import PiecewiseTrajectory
from workcell_r_v12 import supervisor
from workcell_r_v12.contracts import PermitLease
from workcell_r_v12.global_viability import CFG, ENVELOPE, HOME
from workcell_r_v12.priority_control import Transport, context, coupled, run_controller

def obs(t, x=30., valid=True):
    return Observation(str(t),float(t),float(t)+.0001,np.array([x,0.,0.]),.02,valid=valid)

class TestPriority(unittest.TestCase):
    def test_distant_positive(self):
        stream=[obs(i*.05) for i in range(76)]
        for strategy in ('rolling','latched'):
            r,_=run_controller(stream,.07,.5,coupled,strategy)
            self.assertEqual(r['outcome'],'completed')
            self.assertTrue(all(t['models']==4 for t in r['trace'] if t['permitted']))

    def test_release_invalidation_and_preloaded_fallback(self):
        stream=[obs(0.), obs(.08, valid=False)]
        r,_=run_controller(stream,.07,.5,coupled,'rolling')
        self.assertEqual(r['outcome'],'deferred')
        self.assertFalse(r['trace'][0]['release_check'])
        stream=[obs(0.),obs(.15),obs(.205,valid=False)]
        r,_=run_controller(stream,.07,.5,coupled,'rolling')
        self.assertEqual(r['outcome'],'safe_abort')
        self.assertAlmostEqual(r['fallback_command'],r['trace'][0]['deadline'])

    def test_epoch_clock_expiry_and_guard(self):
        s=Transport([obs(0.)]).at(.05,coupled)
        ctx=context(s); p=PiecewiseTrajectory.stationary(0.,5.,[0.,0.,HOME])
        lease,_=supervisor.evaluate_with_guard(ctx,p,.05,CFG,ENVELOPE)
        self.assertIsInstance(lease,PermitLease)
        for kw in (dict(map_epoch='new'),dict(frame_epoch='new'),dict(clock_epoch='new'),
                   dict(evidence_expires_at=.06),dict(state=replace(s.base,valid=False,reason='invalid'))):
            self.assertFalse(supervisor.permit_is_current(lease,replace(ctx,**kw),p,lease.released_at))
        self.assertTrue(supervisor.permit_is_current(lease,ctx,p,lease.released_at))

    def test_joint_bound_analytic(self):
        values=[Observation(str(i),t,t,np.array([1+.3*t,.4*t,0.]),.004) for i,t in enumerate(np.arange(0.,.6,.05))]
        state=Transport(values).at(.58,coupled)
        times=.58+np.arange(0.,.81,.02)
        point=np.zeros((len(times),3))
        lower=state.distance_lower(point,times)
        actual=np.hypot(1+.3*times,.4*times)
        self.assertTrue(np.all(lower<=actual+1e-8))
        self.assertTrue(np.all(lower>=state.base.distance_lower(point,times)-1e-10))

if __name__=='__main__':unittest.main()
