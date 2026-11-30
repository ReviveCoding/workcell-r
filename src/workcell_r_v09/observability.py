"""Controlled same-history / different-future diagnostics, never training inputs.

These deliberately constructed branch pairs are not IID draws from the main
benchmark. They isolate information limits and must not be pooled into its
certification population. The object truth is used only to synthesize sensor
responses, exactly as in a simulator; controllers receive observations only.
"""
from __future__ import annotations
from dataclasses import replace
import numpy as np
from workcell_r_v08.environment import generate_episode, nominal_labels
from workcell_r_v08.physics import PiecewiseTrajectory


def stationary_source(seed):
    """Find a stationary development parent, recording the actual returned ID."""
    for offset in range(100):
        e=generate_episode(seed+offset,'nominal',with_labels=True)
        if e.case==0:
            return e
    raise RuntimeError('No stationary source in declared search window')


def branch_future(episode,onset=.7,return_at=1.7,speed_bound=2.,acceleration_bound=6.):
    if episode.case!=0:
        raise ValueError('Requires a stationary source')
    if onset<=.4 or return_at<=onset:
        raise ValueError('All query captures must precede the future branch')
    k=episode.obstacle.knots.copy()
    p0=episode.obstacle.position(0.)
    radius=float(np.linalg.norm(p0[:2]))
    unit=np.array([p0[0]/radius,p0[1]/radius,0.])
    p=np.empty((len(k),3));v=np.zeros_like(p);a=np.zeros((len(k)-1,3))
    p[0]=p0
    for j,dt in enumerate(np.diff(k)):
        if k[j]<onset:
            p[j+1]=p[j]
            v[j+1]=v[j]
            continue
        target=0. if onset<=k[j]<return_at else radius
        radial=float(p[j]@unit);velocity=float(v[j]@unit)
        desired=np.clip(4*(target-radial),-speed_bound,speed_bound)
        accel=np.clip((desired-velocity)/dt,-acceleration_bound,acceleration_bound)
        nxt=np.clip(velocity+accel*dt,-speed_bound,speed_bound)
        a[j]=unit*((nxt-velocity)/dt)
        p[j+1]=p[j]+v[j]*dt+.5*a[j]*dt*dt
        v[j+1]=v[j]+a[j]*dt
    path=PiecewiseTrajectory(k,p,v,a)
    def convert(o):
        delta=path.position(o.captured_at)-episode.obstacle.position(o.captured_at)
        return replace(o,position=o.position+delta)
    observations=tuple(convert(o) for o in episode.observations)
    fresh=convert(episode.fresh_observation)
    histories=tuple(tuple(convert(o) for o in h) for h in episode.query_histories)
    fail,minimum,hit=nominal_labels(path,episode.query_starts,episode.dwell)
    motion={**episode.motion_diagnostics,'onset_ground_truth_only':onset,
            'return_event_ground_truth_only':return_at,
            'maximum_true_speed':float(np.linalg.norm(v,axis=1).max()),
            'maximum_true_acceleration':float(np.linalg.norm(a,axis=1).max()),
            'diagnostic_branch_only':True}
    return replace(episode,case=2,obstacle=path,observations=observations,
                   fresh_observation=fresh,query_histories=histories,
                   nominal_failure=fail,nominal_minimum=minimum,nominal_hit_time=hit,
                   motion_diagnostics=motion)


def common_prefix_audit(first,second,until):
    checks=[]
    for q in range(3):
        a=[o for o in first.observations_for_action(q) if o.available_at<=until]
        b=[o for o in second.observations_for_action(q) if o.available_at<=until]
        equal=len(a)==len(b) and all(
            x.capture_id==y.capture_id and x.captured_at==y.captured_at
            and x.available_at==y.available_at
            and x.error_radius==y.error_radius
            and np.array_equal(x.position,y.position) for x,y in zip(a,b))
        checks.append({'query':q,'arrived_packets':len(a),'equal':equal})
    pre_equal=bool(np.array_equal(first.pre_features,second.pre_features))
    post_equal=bool(np.array_equal(first.post_features,second.post_features))
    return {'until':until,'pre_features_equal':pre_equal,'query_features_equal':post_equal,
            'queries':checks,'passed':pre_equal and post_equal and all(c['equal'] for c in checks),
            'stationary_nominal_failures':first.nominal_failure,
            'branched_nominal_failures':second.nominal_failure,
            'scope':'identical arrived history before future onset; no claim of inevitable task failure'}


def passive_processing_pause(episode,begin=0.,end=1.):
    """Separate synthetic service-pause challenge, identical across all policies.

    Only the passive processing channel pauses. An explicitly paid fresh query
    still uses its original declared channel and latency. This is a controlled
    information intervention, not a measured camera outage or an IID main test.
    """
    if begin<0 or end<=begin:
        raise ValueError('Invalid processing pause')
    obs=tuple(o for o in episode.observations
              if not ('-stream-' in o.capture_id and begin<=o.captured_at<end))
    return replace(episode,observations=obs)
