from __future__ import annotations
import numpy as np
from .planning import phase_nominal_robot,duration_for

DEFAULT_PROFILES=tuple((d,u) for d in (.6,.8) for u in (.6,.8,1.0,1.2,1.6))

def enumerate_candidates(now,dwell,config,*,profiles=DEFAULT_PROFILES,grid=.1):
    out=[]
    earliest=now+config.planning_budget_s
    for p in profiles:
        dur=duration_for(p,dwell,config); latest=config.task_deadline-dur
        if latest<earliest-1e-12: continue
        times=list(np.arange(earliest,latest+1e-12,grid))
        if not times or abs(times[-1]-latest)>1e-9: times.append(latest)
        for release in times:
            out.append({'release_at':float(release),'profile':tuple(map(float,p)),'duration':float(dur),
                        'plan':phase_nominal_robot(release,dwell,config.horizon,config.home_z,config.nominal_amax,*p)})
    return out
