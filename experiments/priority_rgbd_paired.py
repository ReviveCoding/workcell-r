"""Score paired poses on identical timestamps and compare coverage separately."""
from pathlib import Path
import gzip,json,sys
import numpy as np
from priority_rgbd import grade

def main(out,datasets):
    with gzip.open(out/'poses.json.gz','rt') as f:rows=json.load(f)
    result={}
    for scene,dirname in [('fr1_xyz','rgbd_dataset_freiburg1_xyz'),('fr2_desk','rgbd_dataset_freiburg2_desk')]:
        gt=datasets/dirname/'groundtruth.txt'
        for gap in (0.,.5,2.):
            arms=('previous','keyframes')
            segment=[r for r in rows if r['scene']==scene and r['gap']==gap and r['policy'] in arms]
            # Use the same timestamp denominator even if a policy emitted no rows.
            frames=len({r['capture'] for r in segment})
            by={arm:{r['capture']:(np.array(r['pose']),r['source']) for r in segment
                     if r['policy']==arm and r['pose'] is not None} for arm in arms}
            shared=sorted(set(by['previous'])&set(by['keyframes']))
            measures={k:grade([(t,*m[t]) for t in shared],gt,gap,shared[0])
                      for k,m in by.items()} if shared else {}
            result[f'{scene}_{gap}']=dict(
                input_frames=frames, poses={k:len(m) for k,m in by.items()},
                output_rate={k:len(m)/frames if frames else None for k,m in by.items()},
                shared_poses=len(shared), shared_gt=measures['previous']['scored_poses'] if shared else 0,
                paired_translation_rmse_m={k:measures[k]['translation_rmse_m'] if shared else None
                                           for k in arms})
    (out/'paired.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]))
