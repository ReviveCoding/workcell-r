#pragma once
#include <array>
#include <cstdint>
#include <utility>
namespace ORB_SLAM3 {
// Filled by Tracking while its existing source Map update mutex is still held.
// Copying this value after TrackRGBD does not re-read mutable Atlas metadata.
struct WorkcellPublication {
    std::uint64_t sequence=0,frame_id=0;
    double captured_at=0;
    int tracking_state=0;
    long map_id=-1,map_revision=-1;
    bool snapshot_under_map_lock=false,pose_valid=false;
    std::array<double,16> world_from_camera{{1,0,0,0,0,1,0,0,0,0,1,0,0,0,0,1}};
};
template<class F> struct WorkcellScopeExit {
    F f;
    explicit WorkcellScopeExit(F callback):f(std::move(callback)){}
    ~WorkcellScopeExit(){f();}
    WorkcellScopeExit(const WorkcellScopeExit&)=delete;
};
}
