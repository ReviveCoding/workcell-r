#include "bounded_decode_queue.hpp"
#include "WorkcellPublication.h"
#include <atomic>
#include <cassert>
#include <iostream>
#include <set>
int main() {
    int runs=0,total=0;
    for(bool async:{false,true})for(auto policy:{"fifo","latest","fresh_gap"}) {
        std::vector<workcell::SensorInput> inputs;
        for(int i=0;i<45;++i)inputs.push_back({i,i*.002,i*.002+.0005,"",""});
        auto origin=workcell::Clock::now();std::atomic<int> decoded{0};
        workcell::QueueConfig cfg;cfg.async=async;cfg.policy=policy;cfg.capacity=2;cfg.gap=.006;
        workcell::DecodeQueue<int> q(inputs,[&](const workcell::SensorInput& f){
            assert(workcell::since(origin)+1e-7>=f.release);
            std::this_thread::sleep_for(std::chrono::microseconds(500));++decoded;return f.index;
        },cfg,origin);
        workcell::DecodeQueue<int>::Decoded item;int previous=-1;std::set<int>seen;int processed=0;
        while(q.next(item)) {
            assert(item.sensor.index>previous);assert(item.payload==item.sensor.index);
            assert(item.decode_start+1e-7>=item.sensor.release);assert(item.decode_end>=item.decode_start);
            previous=item.sensor.index;seen.insert(previous);++processed;
            std::this_thread::sleep_for(std::chrono::microseconds(3500));
        }
        for(auto& drop:q.drops()){assert(drop.at+1e-7>=inputs[drop.index].release);assert(seen.insert(drop.index).second);}
        assert(seen.size()==inputs.size());assert(q.high_water()<=cfg.capacity);assert(processed<=decoded);
        ++runs;total+=processed;
    }
    // A producer scope-exit records before the source mutex is destroyed.
    bool held=false,published=false;
    struct Lock {bool& x;explicit Lock(bool& y):x(y){x=true;}~Lock(){x=false;}};
    {Lock lock(held);auto cb=[&]{assert(held);published=true;};ORB_SLAM3::WorkcellScopeExit<decltype(cb)> finally(cb);}
    assert(published&&!held);
    // Synthetic writer/producer/consumer stress of the same two-lock handoff.
    // This is not an audit of ORB's many map-writer call sites.
    std::mutex source_mutex,publication_mutex;std::atomic<bool> finished{false};
    long generation=0;ORB_SLAM3::WorkcellPublication publication;int consistent_reads=0;
    std::thread writer([&]{for(long i=1;i<=10000;++i){std::lock_guard<std::mutex> lock(source_mutex);generation=i;}});
    std::thread producer([&]{for(int i=0;i<10000;++i){
        std::unique_lock<std::mutex> lock(source_mutex);
        auto cb=[&]{ORB_SLAM3::WorkcellPublication value;value.map_id=generation;value.map_revision=2*generation;
            value.world_from_camera[3]=3*generation;value.snapshot_under_map_lock=lock.owns_lock();
            std::lock_guard<std::mutex> copy_lock(publication_mutex);publication=value;};
        ORB_SLAM3::WorkcellScopeExit<decltype(cb)> finally(cb);
    }finished=true;});
    do {std::lock_guard<std::mutex> lock(publication_mutex);auto value=publication;
        if(value.snapshot_under_map_lock){assert(value.map_revision==2*value.map_id);assert(value.world_from_camera[3]==3*value.map_id);++consistent_reads;}
    }while(!finished);
    writer.join();producer.join();assert(consistent_reads>0);
    // Decoder exceptions propagate to the consumer and the worker joins.
    bool propagated=false;
    try {workcell::DecodeQueue<int> q({{0,0,0,"",""}},[](const workcell::SensorInput&)->int{throw std::runtime_error("decode failure");},{},workcell::Clock::now());workcell::DecodeQueue<int>::Decoded item;q.next(item);}
    catch(const std::runtime_error&){propagated=true;}assert(propagated);
    std::cout<<"{\"status\":\"PASS\",\"queue_configurations\":"<<runs<<",\"processed\":"<<total
        <<",\"producer_scope_order\":true,\"synthetic_consistent_packet_reads\":"<<consistent_reads
        <<",\"actual_ORB_map_writer_qualification\":false,\"exception_propagation\":true}\n";
}
