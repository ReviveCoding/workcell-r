"""Paired feature tracking across registered TUM clips. No truth enters the tracker."""
import argparse,json,sys
from collections import deque
from pathlib import Path
import numpy as np
from scipy.spatial.transform import Rotation

def camera(path):
    import re
    rows={}
    for line in path.read_text().splitlines():
        m=re.match(r'\s*(?:Camera1|Camera|RGBD)\.(\w+):\s*([-+0-9.eE]+)',line)
        if m:rows[m[1]]=float(m[2])
    K=np.array([[rows['fx'],0.,rows['cx']],[0.,rows['fy'],rows['cy']],[0.,0.,1.]])
    D=np.array([rows.get(k,0.) for k in ('k1','k2','p1','p2','k3')])
    if 'DepthMapFactor' not in rows:raise ValueError('Missing calibrated depth scale')
    return K,D,rows['DepthMapFactor']

def track(frames,K,D,strategy,blackout):
    import cv2
    matcher=cv2.BFMatcher(cv2.NORM_HAMMING);previous=None;keys=deque(maxlen=3)
    outputs=[]
    for frame in frames:
        t,uv,xyz,desc=frame
        if 10.<=t-frames[0][0]<10.+blackout:
            outputs.append((t,None,'blackout'));continue
        if previous is None:pose=np.eye(4);source='origin'
        else:
            pose=None;source='untracked'
            options=[previous]
            if strategy=='keyframes':
                options += [k for k in reversed(keys) if k[0][0]!=previous[0][0] and t-k[0][0]<=3.5]
            for ref,world in options:
                rt,_,points,src=ref
                if desc is None or src is None or len(desc)<2:continue
                knn=matcher.knnMatch(src,desc,k=2)
                pairs=[(p[0].queryIdx,p[0].trainIdx) for p in knn if len(p)==2 and p[0].distance<.75*p[1].distance
                       and np.isfinite(points[p[0].queryIdx]).all()]
                if len(pairs)<12:continue
                a,b=np.asarray(pairs).T
                cv2.setRNGSeed(1612)
                ok,rvec,tvec,inl=cv2.solvePnPRansac(points[a],uv[b],K,D,iterationsCount=100,
                       reprojectionError=3.,confidence=.99,flags=cv2.SOLVEPNP_EPNP)
                if not ok or inl is None or len(inl)<12 or len(inl)<.4*len(pairs):continue
                T=np.eye(4);T[:3,:3]=cv2.Rodrigues(rvec)[0];T[:3,3]=tvec[:,0]
                pose=world@np.linalg.inv(T);source='previous' if rt==previous[0][0] else 'keyframe'
                break
        outputs.append((t,pose,source))
        if pose is not None:
            previous=(frame,pose)
            if not keys or t-keys[-1][0][0]>=.6:keys.append(previous)
    return outputs

def grade(data,truth,gap,origin):
    gt=np.loadtxt(truth);rows=[];wrong=0;anchor=None;rec=None
    for t,T,source in data:
        if T is None:continue
        i=int(np.argmin(np.abs(gt[:,0]-t)))
        if abs(gt[i,0]-t)>.02:continue
        G=np.eye(4);G[:3,3]=gt[i,1:4];G[:3,:3]=Rotation.from_quat(gt[i,4:8]).as_matrix()
        if anchor is None:anchor=G@np.linalg.inv(T)
        aligned=anchor@T
        err=float(np.linalg.norm(aligned[:3,3]-G[:3,3]));rows.append(err)
        if gap and rec is None and t-origin>=10.+gap:rec=float(t-origin-(10.+gap))
    avail=sum(T is not None for _,T,_ in data)
    return dict(input_frames=len(data),delivered=sum(s!='blackout' for _,_,s in data),poses=avail,
             scored_poses=len(rows),keyframe_rescues=sum(s=='keyframe' for _,_,s in data),
             translation_rmse_m=float(np.sqrt(np.mean(np.square(rows)))) if rows else None,
             translation_p95_m=float(np.percentile(rows,95)) if rows else None,
             first_scored_recovery_s=rec,workcell_frame_evidence=None)

def main(peer,dataset,out):
    import cv2
    cv2.setNumThreads(1)
    sys.path.insert(0,str(peer/'src'))
    from workcell_r_v12.real_slam.associations import build_associations
    out.mkdir(parents=True,exist_ok=False);summary={};raw=[]
    for name,folder,settings in [('fr1_xyz','rgbd_dataset_freiburg1_xyz','TUM1.yaml'),
                                 ('fr2_desk','rgbd_dataset_freiburg2_desk','TUM2.yaml')]:
        seq=dataset/folder
        K,D,scale=camera(peer/'src/workcell_r_v12/real_slam/inputs'/settings)
        assoc=out/(name+'.txt')
        receipt=build_associations(seq,assoc)
        grid=assoc.read_text().splitlines();frames=[];last=-1e10
        orb=cv2.ORB_create(nfeatures=1000)
        for line in grid:
            cap,rgb,dc,depth=line.split();t=float(cap)
            if t-last<.095:continue
            last=t
            color=cv2.imread(str(seq/rgb),cv2.IMREAD_GRAYSCALE)
            dep=cv2.imread(str(seq/depth),cv2.IMREAD_UNCHANGED)
            if color is None or dep is None or color.shape!=dep.shape:raise ValueError('Invalid RGB-D pair')
            kp,des=orb.detectAndCompute(color,None);uv=np.array([p.pt for p in kp],dtype=float).reshape(-1,2)
            norm=cv2.undistortPoints(uv[:,None,:],K,D).reshape(-1,2)
            x,y=np.rint(uv).astype(int).T
            z=dep[y,x].astype(float)/scale;z[(z<.15)|(z>6.)]=np.nan
            pts=np.column_stack((z*norm[:,0],z*norm[:,1],z))
            frames.append((t,uv,pts,des))
        res={};origin=frames[0][0]
        for gap in (0.,.5,2.):
            for strat in ('previous','keyframes'):
                data=track(frames,K,D,strat,gap)
                res[f'{strat}_{gap}']=grade(data,seq/'groundtruth.txt',gap,origin)
                raw+= [dict(scene=name,policy=strat,gap=gap,capture=t,source=s,pose=p.tolist() if p is not None else None) for t,p,s in data]
        summary[name]=dict(pairs=receipt['matched_pairs'],rgb_entries=receipt['rgb_entries'],depth_entries=receipt['depth_entries'],
                           max_difference_s=receipt['max_difference_s'],tracking=res)
    (out/'summary.json').write_text(json.dumps(summary,indent=2,allow_nan=False))
    import gzip
    with gzip.open(out/'poses.json.gz','wt') as f:json.dump(raw,f,allow_nan=False)
    print(json.dumps({k:(v['pairs'],v['tracking']['keyframes_0.0']) for k,v in summary.items()}),flush=True)
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    for name in ('peer','dataset','out'):parser.add_argument(name,type=Path)
    a=parser.parse_args();main(a.peer.resolve(),a.dataset.resolve(),a.out.resolve())
