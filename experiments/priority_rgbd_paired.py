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
            by={}
            for arm in ('previous','keyframes'):
                by[arm]={r['capture']:(np.array(r['pose']),r['source']) for r in rows
                         if r['policy']==arm and r['scene']==scene and r['gap']==gap and r['pose'] is not None}
            shared=sorted(set(by['previous'])&set(by['keyframes']))
            measures={k:grade([(t,*m[t]) for t in shared],gt,gap,shared[0]) for k,m in by.items()}
            result[f'{scene}_{gap}']=dict(shared_poses=len(shared),shared_gt=measures['previous']['scored_poses'],
                 paired_translation_rmse_m={k:v['translation_rmse_m'] for k,v in measures.items()})
    (out/'paired.json').write_text(json.dumps(result,indent=2));print(json.dumps(result))
if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]))
