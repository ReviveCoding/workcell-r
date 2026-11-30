"""Create RGB-D associations from actual TUM timestamp files and image paths."""
from __future__ import annotations
import argparse
from bisect import bisect_left,bisect_right
from dataclasses import dataclass
import hashlib
import json
import math
from pathlib import Path


@dataclass(frozen=True)
class TimedImage:
    timestamp:float
    timestamp_text:str
    relative_path:str


def sha(path):
    digest=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):digest.update(block)
    return digest.hexdigest()


def read_timestamp_file(path):
    path=Path(path);rows=[]
    for number,line in enumerate(path.read_text().splitlines(),1):
        stripped=line.strip()
        if not stripped or stripped.startswith('#'):continue
        values=stripped.split()
        if len(values)!=2:raise ValueError(f'{path.name}:{number}: expected timestamp and relative image filename')
        timestamp=float(values[0]);relative=Path(values[1])
        if not math.isfinite(timestamp) or relative.is_absolute() or '..' in relative.parts:
            raise ValueError('Invalid timestamp or path escapes the dataset')
        if rows and timestamp<=rows[-1].timestamp:raise ValueError('Timestamp files must be strictly increasing')
        rows.append(TimedImage(timestamp,values[0],values[1]))
    if not rows:raise ValueError('Empty timestamp file')
    return rows


def associate_images(rgb,depth,*,max_difference_s=.02,clip_s=None):
    if not math.isfinite(max_difference_s) or max_difference_s<=0:
        raise ValueError('Positive finite association tolerance required')
    if clip_s is not None and (not math.isfinite(clip_s) or clip_s<=0):
        raise ValueError('Positive finite clip length required')
    depth_times=[d.timestamp for d in depth];candidates=[]
    for i,image in enumerate(rgb):
        start=bisect_left(depth_times,image.timestamp-max_difference_s)
        end=bisect_right(depth_times,image.timestamp+max_difference_s)
        for j in range(start,end):
            distance=abs(image.timestamp-depth[j].timestamp)
            if distance<max_difference_s:candidates.append((distance,image.timestamp,depth[j].timestamp,i,j))
    used_rgb=set();used_depth=set();matches=[]
    for _,_,_,i,j in sorted(candidates):
        if i not in used_rgb and j not in used_depth:
            used_rgb.add(i);used_depth.add(j);matches.append((rgb[i],depth[j]))
    matches.sort(key=lambda pair:pair[0].timestamp)
    if not matches:raise ValueError('No RGB-D timestamp matches within tolerance')
    if clip_s is not None:
        origin=matches[0][0].timestamp;matches=[pair for pair in matches if pair[0].timestamp-origin<=clip_s]
    releases=[max(a.timestamp,b.timestamp) for a,b in matches]
    if any(a>b for a,b in zip(releases,releases[1:])):
        raise ValueError('Greedy matching produced nonmonotone release times; inspect actual timestamp metadata')
    return matches


def build_associations(dataset,output,*,max_difference_s=.02,clip_s=20.,hash_images=True):
    dataset=Path(dataset).resolve();output=Path(output)
    rgb_path=dataset/'rgb.txt';depth_path=dataset/'depth.txt'
    rgb=read_timestamp_file(rgb_path);depth=read_timestamp_file(depth_path)
    matches=associate_images(rgb,depth,max_difference_s=max_difference_s,clip_s=clip_s)
    image_manifest={}
    for pair in matches:
        for image in pair:
            path=(dataset/image.relative_path).resolve()
            if not path.is_relative_to(dataset):raise ValueError('Image symlink escapes the supplied dataset')
            if not path.is_file() or path.stat().st_size==0:
                raise FileNotFoundError('Actual associated image missing or empty: '+str(path))
            record={'bytes':path.stat().st_size}
            if hash_images:record['sha256']=sha(path)
            image_manifest[image.relative_path]=record
    content=''.join(f'{rgb.timestamp_text} {rgb.relative_path} {depth.timestamp_text} {depth.relative_path}\n'
                    for rgb,depth in matches)
    encoded=content.encode()
    if output.exists() and output.read_bytes()!=encoded:
        raise FileExistsError('Preserve the existing different association file; choose a new output path')
    output.parent.mkdir(parents=True,exist_ok=True)
    if not output.exists():output.write_bytes(encoded)
    receipt={'status':'ASSOCIATIONS_FROM_ACTUAL_TIMESTAMP_FILES','dataset':str(dataset),
        'source_timestamp_files':{str(rgb_path):sha(rgb_path),str(depth_path):sha(depth_path)},
        'output':str(output.resolve()),'output_sha256':hashlib.sha256(encoded).hexdigest(),
        'matched_pairs':len(matches),'rgb_entries':len(rgb),'depth_entries':len(depth),
        'max_difference_s':max_difference_s,'clip_s':clip_s,'listed_image_files_verified':True,
        'image_decode_validated':False,
        'image_content_hashes_included':bool(hash_images),'images':image_manifest,
        'algorithm':'greedy globally sorted absolute timestamp difference, strict tolerance, unique RGB/depth, monotone release check',
        'no_invented_image_rows':True,'source_scope':'TUM-style timestamp association; no GT is read'}
    receipt_path=output.with_suffix(output.suffix+'.receipt.json')
    receipt_path.write_text(json.dumps(receipt,indent=2)+'\n')
    return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--dataset',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--max-difference',type=float,default=.02);p.add_argument('--clip-seconds',type=float,default=20.)
    a=p.parse_args();result=build_associations(a.dataset,a.output,max_difference_s=a.max_difference,clip_s=a.clip_seconds)
    print(json.dumps({k:v for k,v in result.items() if k!='images'},indent=2))
