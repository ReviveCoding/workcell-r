"""Generate a checked source patch for the pinned ORB-SLAM3 producer.

This does not assert successful native compilation or race/lock validation.
The patch captures under Tracking::Track's existing map update lock, then hands
off an immutable value. A separate build/stress qualification is still needed.
"""
from __future__ import annotations
import argparse
import difflib
import hashlib
import json
from pathlib import Path

COMMIT='4452a3c4ab75b1cde34e5505a36ec3f9edcdc4c4'
BLOBS={
    'src/Tracking.cc':'5191451a8152ed10c382cc7fe474c487ef713f35',
    'include/Tracking.h':'863c98e4f29cbb1df25856d78f17bc4428c220ce',
    'src/System.cc':'60d9c5185a01f68baea1b7b60873aee7e684cccd',
    'include/System.h':'872c86e734d8c0e72044421de70e5c74bc03502e',
}


def replace_once(text,old,new):
    if text.count(old)!=1: raise ValueError('Expected exact unique upstream anchor: '+old[:100])
    return text.replace(old,new,1)


def patched_sources(source):
    source=Path(source);original={};modified={}
    for name,expected in BLOBS.items():
        b=(source/name).read_bytes()
        actual=hashlib.sha1(b'blob '+str(len(b)).encode()+b'\0'+b).hexdigest()
        if actual!=expected:raise ValueError('Pinned upstream blob mismatch: '+name)
        original[name]=b.decode();modified[name]=b.decode()
    modified['include/Tracking.h']=replace_once(modified['include/Tracking.h'],
        '#include <mutex>', '#include <mutex>\n#include "WorkcellPublication.h"')
    modified['include/System.h']=replace_once(modified['include/System.h'],
        '#include<string>', '#include<string>\n#include <mutex>\n#include "WorkcellPublication.h"')
    modified['include/Tracking.h']=replace_once(modified['include/Tracking.h'],'    ~Tracking();',
        '''    ~Tracking();
    WorkcellPublication GetWorkcellPublication();
    std::mutex mWorkcellPublicationMutex;
    WorkcellPublication mWorkcellPublication;
''')
    modified['include/System.h']=replace_once(modified['include/System.h'],'    bool MapChanged();',
        '''    bool MapChanged();
    // Use only this entry point for the single RGB-D tracking input stream.
    WorkcellPublication TrackRGBDWorkcell(const cv::Mat &im, const cv::Mat &depthmap,
                                         const double &timestamp);
''')
    modified['include/System.h']=replace_once(modified['include/System.h'],'    std::mutex mMutexState;',
        '    std::mutex mMutexState;\n    std::mutex mWorkcellInputMutex;')
    modified['src/Tracking.cc']=replace_once(modified['src/Tracking.cc'],'void Tracking::Track()\n{',
        '''WorkcellPublication Tracking::GetWorkcellPublication()
{
    std::unique_lock<std::mutex> snapshot_lock(mWorkcellPublicationMutex);
    return mWorkcellPublication;
}

void Tracking::Track()
{
    // Keep the request identity before CreateMapInAtlas can replace mCurrentFrame.
    const WorkcellFrameIdentity workcell_input{mCurrentFrame.mnId,mCurrentFrame.mTimeStamp};
    // Every input invalidates the previous publication before any early return.
    {
        std::unique_lock<std::mutex> snapshot_lock(mWorkcellPublicationMutex);
        const auto sequence=mWorkcellPublication.sequence+1;
        mWorkcellPublication=WorkcellPublication();
        mWorkcellPublication.sequence=sequence;
        mWorkcellPublication.frame_id=workcell_input.frame_id;
        mWorkcellPublication.captured_at=workcell_input.captured_at;
        mWorkcellPublication.tracking_state=mState;
    }''')
    lock='    unique_lock<mutex> lock(pCurrentMap->mMutexMapUpdate);'
    modified['src/Tracking.cc']=replace_once(modified['src/Tracking.cc'],lock,lock+'''

    // Declared AFTER lock: scope exit executes before the map lock is released,
    // including early returns. No later Atlas snapshot is mixed with this pose.
    auto workcell_publish=[&]() {
        WorkcellPublication value;
        value.frame_id=workcell_input.frame_id;
        value.captured_at=workcell_input.captured_at;
        value.frame_replaced=mbCreatedMap;
        // Default Frame() leaves identity fields uninitialized; never read them
        // after CreateMapInAtlas. A reset publishes the request as invalid.
        value.frame_identity_matches=WorkcellIdentityMatches(workcell_input,value.frame_replaced,[&]() {
            return WorkcellFrameIdentity{mCurrentFrame.mnId,mCurrentFrame.mTimeStamp};
        });
        value.tracking_state=mState;
        value.map_id=static_cast<long>(pCurrentMap->GetId());
        value.map_revision=static_cast<long>(pCurrentMap->GetMapChangeIndex());
        value.snapshot_under_map_lock=lock.owns_lock();
        value.source_map_is_current=(pCurrentMap==mpAtlas->GetCurrentMap());
        value.pose_valid=(value.frame_identity_matches && !value.frame_replaced
            && value.snapshot_under_map_lock && value.source_map_is_current
            && mState==OK && mCurrentFrame.isSet()
            && mCurrentFrame.mpReferenceKF
            && mCurrentFrame.mpReferenceKF->GetMap()==pCurrentMap);
        if(value.pose_valid) {
            auto matrix=mCurrentFrame.GetPose().inverse().matrix();
            for(int r=0;r<4;++r)for(int c=0;c<4;++c)value.world_from_camera[4*r+c]=matrix(r,c);
        }
        std::unique_lock<std::mutex> snapshot_lock(mWorkcellPublicationMutex);
        value.sequence=mWorkcellPublication.sequence;
        mWorkcellPublication=value;
    };
    WorkcellScopeExit<decltype(workcell_publish)> workcell_scope(workcell_publish);
''')
    modified['src/System.cc']=replace_once(modified['src/System.cc'],'bool System::MapChanged()\n{',
        '''WorkcellPublication System::TrackRGBDWorkcell(const cv::Mat &im, const cv::Mat &depthmap,
                                                 const double &timestamp)
{
    std::unique_lock<std::mutex> input_lock(mWorkcellInputMutex);
    TrackRGBD(im,depthmap,timestamp);
    return mpTracker->GetWorkcellPublication();
}

bool System::MapChanged()
{''')
    # Track owns its mutex to scope exit throughout this pinned implementation.
    body=modified['src/Tracking.cc'].split('void Tracking::Track()\n{',1)[1].split('void Tracking::StereoInitialization()',1)[0]
    if 'lock.unlock(' in body:raise ValueError('Producer scope changed: explicit map unlock')
    return original,modified


def generate(source,out):
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    original,modified=patched_sources(source)
    header=(Path(__file__).parent/'native/WorkcellPublication.h').read_text()
    modified['include/WorkcellPublication.h']=header;original['include/WorkcellPublication.h']=''
    diffs=[]
    for name,text in modified.items():
        p=out/'patched'/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(text)
        diffs.extend(difflib.unified_diff(original[name].splitlines(True),text.splitlines(True),
            fromfile='a/'+name if original[name] else '/dev/null',tofile='b/'+name))
    patch=''.join(diffs);(out/'atomic_publication.patch').write_text(patch)
    receipt={'upstream_commit':COMMIT,'upstream_blob_matches':BLOBS,
        'patch_sha256':hashlib.sha256(patch.encode()).hexdigest(),
        'source_patch_status':'EXACT_PINNED_SOURCE_TRANSFORMATION_PASS',
        'native_compilation':'NOT_RUN_DEPENDENCIES_UNAVAILABLE',
        'runtime_atomic_qualification':False,
        'capture_scope':'existing Tracking::Track source-map update mutex; immutable handoff mutex',
        'early_return_before_map_lock':'invalid publication with immutable input capture, never stale previous success',
        'reset_semantics':'request identity survives frame replacement; replaced frame identity is never read; pose invalidated',
        'coordinate_epoch_semantics':'not separately relaxed; map revision remains revocation condition',
        'qualification_required':['compile on pinned complete ORB tree','lock-order review of all map writers',
            'concurrent map-change/reset stress with packet consistency assertions','native multiscene quality/latency study']}
    (out/'patch_verification.json').write_text(json.dumps(receipt,indent=2)+'\n')
    return receipt


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--source',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args();print(json.dumps(generate(a.source,a.out),indent=2))
