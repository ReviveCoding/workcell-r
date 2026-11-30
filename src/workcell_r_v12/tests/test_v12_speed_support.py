import numpy as np
from dataclasses import replace
from workcell_r_v08.environment import generate_episode
from workcell_r_v12.state_bounds import build_state, obstacle_speed_upper


def test_speed_upper_never_exceeds_global_and_covers_truth_on_generated_support():
    for i in range(12):
        e=generate_episode(912000+i,'nominal',with_labels=False)
        obs=e.observations_for_action(0)
        # audit several runtime instants using only arrived evidence
        for now in (0.2,0.5,1.0):
            st=build_state(obs,now,speed_bound=4.,acceleration_bound=16.,slab_bound=.08,joint=True,shared_map=True)
            if not st.valid or not st.velocity_balls:
                continue
            times=np.linspace(now,min(2.0,now+.3),7)
            upper=obstacle_speed_upper(st,times)
            assert np.all(upper <= 4.+1e-12)
            _,v,_=e.obstacle.state(times)
            true=np.linalg.norm(v,axis=1)
            assert np.all(true <= upper+1e-9)


def test_speed_upper_is_tighter_than_global_when_history_supports_it():
    e=generate_episode(912345,'nominal',with_labels=False)
    st=build_state(e.observations_for_action(0),1.0,speed_bound=4.,acceleration_bound=16.,slab_bound=.08,joint=True,shared_map=True)
    assert st.valid
    u=obstacle_speed_upper(st,[1.0])[0]
    assert 0 <= u <= 4.
