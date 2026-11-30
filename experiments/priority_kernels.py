"""Bounded, per-snapshot vectorization. No inputs or permissions survive a snapshot."""
from collections import OrderedDict
import numpy as np
from workcell_r_v12.geometry import refine_distance_lower
from workcell_r_v12.state_bounds import TightenedStateBounds

class Prepared:
    def __init__(self, state):
        if not isinstance(state,TightenedStateBounds) or not state.valid:
            raise ValueError("Expected valid tightened packet bounds")
        self.state=state
        obs=[p.observation for p in state.packets]
        self.pos=np.stack([o.position for o in obs])
        self.caps=np.array([o.captured_at for o in obs])
        self.err=np.array([o.error_radius for o in obs])
        self.vc=np.array([b.center for b in state.velocity_balls]).reshape((-1,3))
        self.va=np.array([b.at for b in state.velocity_balls])
        self.vr=np.array([b.radius for b in state.velocity_balls])
        self.velocity=np.zeros(3)
        if len(self.vr):
            self.velocity=self.vc[np.argmin(self.vr)].copy()
            speed=np.linalg.norm(self.velocity)
            if speed>state.speed_bound:self.velocity*=state.speed_bound/speed
        self.cached_sets=OrderedDict()
        self.cached_distance=OrderedDict()

    def __getattr__(self,name):return getattr(self.state,name)

    @staticmethod
    def remember(cache,key,value):
        if len(cache)>=32:cache.popitem(last=False)
        cache[key]=value
        return value

    def forecast(self, when):
        ts=np.atleast_1d(np.asarray(when,float))
        return self.latest.position+(ts-self.latest.captured_at)[:,None]*self.velocity

    def centers_radii(self, when):
        ts=np.ascontiguousarray(np.atleast_1d(when),dtype=float)
        if np.min(ts)<self.now-1e-10: raise ValueError("Past evidence requested")
        key=ts.tobytes()
        if key in self.cached_sets:return self.cached_sets[key]
        age=ts-self.caps[:,None]
        centers=np.broadcast_to(self.pos[:,None,:],(len(self.pos),len(ts),3))
        radii=self.err[:,None]+self.speed_bound*age
        if len(self.va):
            h=ts-self.va[:,None]
            centers=np.concatenate((centers,self.latest.position+h[:,:,None]*self.vc[:,None,:]))
            radii=np.concatenate((radii,self.latest.error_radius+self.vr[:,None]*h+.5*self.acceleration_bound*h**2))
        centers.setflags(write=False);radii.setflags(write=False)
        return self.remember(self.cached_sets,key,(centers,radii))

    def distance_lower(self, robot, when):
        p=np.ascontiguousarray(np.atleast_2d(robot),dtype=float)
        t=np.ascontiguousarray(np.atleast_1d(when),dtype=float)
        key=(p.shape,p.tobytes(),t.tobytes())
        if key in self.cached_distance:return self.cached_distance[key]
        c,r=self.centers_radii(t)
        result,_=refine_distance_lower(p,c,r,self.slab_bound,blocking_distance=self.blocking_distance,
                max_sweeps=self.max_sweeps,max_points=self.max_refined_points)
        result.setflags(write=False)
        return self.remember(self.cached_distance,key,result)
