import unittest
import numpy as np
from workcell_r_v08.physics import nominal_robot,PiecewiseTrajectory,motion_duration,retreat_robot
from workcell_r_v08.audit_checks import independent_clearance
from workcell_r_v12.verify import Audit,_dwell_check,_audit_mechanical_completion


def failed_then_mechanically_complete():
    """A real first-retreat intrusion followed by a full, unobstructed retry."""
    initial=nominal_robot(.1,.6,8.,vmax=.8)
    retreat,home=retreat_robot(initial,.75,horizon=8.,home_z=.9,amax=4.,vmax=1.6)
    retry=float(home+.1);dwell=.4
    second=nominal_robot(retry,dwell,8.,vmax=.8,beginning=retry)
    prefix=retreat.prefix(retry)
    robot=PiecewiseTrajectory(np.r_[prefix.knots,second.knots[1:]],
        np.vstack((prefix.positions,second.positions[1:])),np.vstack((prefix.velocities,second.velocities[1:])),
        np.vstack((prefix.accelerations,second.accelerations)))
    obstacle=PiecewiseTrajectory.from_accelerations([0.,1.1,1.5,1.9,8.],
        [0.,0.,0.],[0.,0.,0.],[[0.,0.,0.],[0.,20.,0.],[0.,-20.,0.],[0.,0.,0.]])
    end=retry+2*motion_duration(.9,8.,.8)+dwell
    attempt={'started_at':retry,'planned_end_at':end,'end_reason':'completed'}
    return robot,obstacle,attempt,dwell


class VerificationTests(unittest.TestCase):
    def test_dwell_requires_complete_last_attempt(self):
        first=nominal_robot(.1,.3,5.,vmax=.8)
        second=nominal_robot(5.2,.3,10.,vmax=.8,beginning=5.)
        joined=PiecewiseTrajectory(np.r_[first.knots,second.knots[1:]],
            np.vstack((first.positions,second.positions[1:])),np.vstack((first.velocities,second.velocities[1:])),
            np.vstack((first.accelerations,second.accelerations)))
        end=5.2+2*motion_duration(.9,8.,.8)+.3
        valid,length,start=_dwell_check(joined,end,.9,.6)
        self.assertFalse(valid);self.assertAlmostEqual(length,.3);self.assertAlmostEqual(start,5.2)
        self.assertTrue(_dwell_check(joined,end,.9,.3)[0])

    def test_missing_values_do_not_hide_numeric_mismatch(self):
        audit=Audit();audit.numeric([np.nan,1],[np.nan,2],'test','fixture')
        self.assertEqual(audit.report()['status'],'FAIL')
        self.assertEqual(audit.report()['checks'],2)
        self.assertEqual(audit.report()['failures'][0]['failed_units'],1)

    def test_early_failed_retreat_and_later_full_task_keep_episode_failed(self):
        robot,obstacle,attempt,dwell=failed_then_mechanically_complete()
        score=independent_clearance(robot,obstacle,0.,8.,.4)
        self.assertTrue(score['failed'])
        self.assertLess(score['first_violation'],attempt['started_at'])
        self.assertTrue(_dwell_check(robot,attempt['planned_end_at'],.9,dwell)[0])
        audit=Audit()
        _audit_mechanical_completion(audit,robot,attempt,{'home_z':.9,'task_deadline':8.},dwell,
            'physical_retry_fixture',episode_outcome='failed',independent_failed=score['failed'])
        self.assertEqual(audit.report()['status'],'PASS')
        # Relabelling the entire episode completed must still fail, even though
        # the last physical attempt genuinely finished its full dwell/return.
        forged=Audit()
        _audit_mechanical_completion(forged,robot,attempt,{'home_z':.9,'task_deadline':8.},dwell,
            'forged_episode_completion',episode_outcome='completed',independent_failed=score['failed'])
        self.assertEqual(forged.report()['status'],'FAIL')

    def test_mechanical_label_does_not_substitute_for_actual_full_dwell(self):
        robot,obstacle,attempt,dwell=failed_then_mechanically_complete()
        audit=Audit()
        _audit_mechanical_completion(audit,robot,attempt,{'home_z':.9,'task_deadline':8.},dwell+.1,
            'short_dwell_fixture',episode_outcome='failed',independent_failed=True)
        self.assertEqual(audit.report()['status'],'FAIL')
        self.assertIn('mechanical_completion_full_dwell',[x['group'] for x in audit.failures])


if __name__=='__main__':unittest.main()
