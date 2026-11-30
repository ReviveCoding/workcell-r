#include "WorkcellPublication.h"
#include <atomic>
#include <cassert>
#include <mutex>
#include <stdexcept>
#include <thread>
using namespace ORB_SLAM3;
int main() {
    const WorkcellFrameIdentity request{369,1305031102.125};
    int identity_reads=0;
    auto identity=[&](){++identity_reads;return request;};
    assert(WorkcellIdentityMatches(request,false,identity));
    assert(identity_reads==1);
    assert(!WorkcellIdentityMatches(request,false,[](){return WorkcellFrameIdentity{370,1305031102.125};}));
    assert(!WorkcellIdentityMatches(request,false,[](){return WorkcellFrameIdentity{369,1305031102.25};}));
    assert(!WorkcellIdentityMatches(request,true,[&]()->WorkcellFrameIdentity {
        ++identity_reads;throw std::runtime_error("default frame identity must not be read");
    }));
    assert(identity_reads==1);
    std::mutex source_lock,publication_lock;
    long revision=0;
    WorkcellPublication published;
    std::atomic<bool> done{false};
    std::thread reader([&](){
        while(!done.load()) {
            std::lock_guard<std::mutex> guard(publication_lock);
            if(published.sequence) {
                assert(published.map_revision>=0);
                assert(published.map_id==published.map_revision/5);
                assert(published.captured_at==request.captured_at);
                assert(published.frame_id==request.frame_id);
                assert(published.snapshot_under_map_lock);
                if(published.frame_replaced)assert(!published.pose_valid);
            }
        }
    });
    std::thread writer([&](){
        for(int i=0;i<10000;++i) {
            std::lock_guard<std::mutex> guard(source_lock);++revision;
        }
    });
    for(int i=0;i<10000;++i) {
        std::unique_lock<std::mutex> guard(source_lock);
        auto publish=[&](){
            assert(guard.owns_lock());
            WorkcellPublication value;
            value.sequence=i+1;value.frame_id=request.frame_id;value.captured_at=request.captured_at;
            value.map_revision=revision;value.map_id=revision/5;
            value.snapshot_under_map_lock=true;value.frame_replaced=(i%7==0);
            value.pose_valid=!value.frame_replaced;value.frame_identity_matches=!value.frame_replaced;
            std::lock_guard<std::mutex> handoff(publication_lock);published=value;
        };
        WorkcellScopeExit<decltype(publish)> exit(publish);
    }
    writer.join();done.store(true);reader.join();
}
