#include <System.h>
#include <opencv2/opencv.hpp>
#include <Eigen/Core>
#include <Eigen/Geometry>
#include "bounded_decode_queue.hpp"
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>

// Requires the pinned-source Workcell publication patch. No GT is read.
// Native qualification remains separate from the producer's lock-scope field.
struct Images { cv::Mat rgb,depth; };
int main(int argc,char**argv) {
    if(argc!=12) {
        std::cerr<<"usage: rgbd_replay_v11 vocabulary settings dataset associations output fifo|latest|fresh_gap sync|async capacity max_frames binary_sha256 patch_sha256\n";
        return 2;
    }
    std::vector<workcell::SensorInput> inputs;std::vector<double> rgb_times,depth_times;
    std::ifstream source(argv[4]);std::string line;double origin=0;
    if(!source)throw std::runtime_error("association file missing");
    while(std::getline(source,line)) {
        if(line.empty()||line[0]=='#')continue;
        double rgb,depth;std::string rgbfile,depthfile;std::istringstream row(line);
        if(!(row>>rgb>>rgbfile>>depth>>depthfile))throw std::runtime_error("bad association row");
        if(inputs.empty())origin=rgb;
        int i=static_cast<int>(inputs.size());inputs.push_back({i,rgb-origin,std::max(rgb,depth)-origin,rgbfile,depthfile});
        rgb_times.push_back(rgb);depth_times.push_back(depth);
    }
    int max_frames=std::stoi(argv[9]);if(max_frames>0&&max_frames<int(inputs.size()))inputs.resize(max_frames);
    workcell::QueueConfig cfg;cfg.policy=argv[6];std::string mode=argv[7];
    if(mode!="sync"&&mode!="async")throw std::runtime_error("unknown decode mode");
    cfg.async=mode=="async";cfg.capacity=std::stoul(argv[8]);
    cv::setNumThreads(1);cv::setRNGSeed(20261127);Eigen::setNbThreads(1);
    auto init=workcell::Clock::now();ORB_SLAM3::System slam(argv[1],argv[2],ORB_SLAM3::System::RGBD,false);
    double startup=workcell::since(init);
    const std::string output=argv[5],dataset=argv[3];
    std::ofstream rows(output+"/online.csv"),packets(output+"/producer_packets.jsonl"),drops(output+"/dropped.csv");
    if(!rows||!packets||!drops)throw std::runtime_error("output directory missing");
    rows<<std::setprecision(17);packets<<std::setprecision(17);drops<<std::setprecision(17);
    rows<<"input_index,rgb_timestamp,depth_timestamp,release_s,decode_start_s,decode_end_s,decode_seconds,tracking_start_s,tracking_seconds,availability_s,age_s,capture_gap_s,state,map_id,map_revision,snapshot_under_map_lock,pose_valid,tx,ty,tz,qx,qy,qz,qw,producer_sequence,producer_frame_id,producer_captured_at,frame_replaced,frame_identity_matches,source_map_is_current\n";
    drops<<"input_index,drop_decision_s,reason\n";
    auto start=workcell::Clock::now();
    workcell::DecodeQueue<Images> queue(inputs,[&](const workcell::SensorInput& f){
        Images images{cv::imread(dataset+"/"+f.rgb,cv::IMREAD_UNCHANGED),cv::imread(dataset+"/"+f.depth,cv::IMREAD_UNCHANGED)};
        if(images.rgb.empty()||images.depth.empty())throw std::runtime_error("RGB-D decode failed");return images;
    },cfg,start);
    workcell::DecodeQueue<Images>::Decoded frame;int processed=0,valid=0;bool unstable=true;double last=-1;
    std::uint64_t previous_sequence=0;
    while(queue.next(frame,unstable)) {
        int i=frame.sensor.index;double before=workcell::since(start);
        auto packet=slam.TrackRGBDWorkcell(frame.payload.rgb,frame.payload.depth,rgb_times[i]);
        double available=workcell::since(start);unstable=packet.tracking_state!=2||!packet.pose_valid;
        if(std::abs(packet.captured_at-rgb_times[i])>1e-7)throw std::runtime_error("producer capture mismatch");
        if(packet.sequence<=previous_sequence)throw std::runtime_error("producer sequence mismatch");
        if(packet.pose_valid && (!packet.frame_identity_matches || packet.frame_replaced || !packet.source_map_is_current || !packet.snapshot_under_map_lock))
            throw std::runtime_error("producer valid pose identity/map inconsistency");
        previous_sequence=packet.sequence;
        Eigen::Matrix3d r;for(int a=0;a<3;++a)for(int b=0;b<3;++b)r(a,b)=packet.world_from_camera[4*a+b];
        Eigen::Quaterniond q(r);double gap=last<0?0:frame.sensor.captured-last;last=frame.sensor.captured;
        rows<<i<<","<<rgb_times[i]<<","<<depth_times[i]<<","<<frame.sensor.release<<","<<frame.decode_start<<","<<frame.decode_end
            <<","<<frame.decode_end-frame.decode_start<<","<<before<<","<<available-before<<","<<available
            <<","<<available-frame.sensor.captured<<","<<gap<<","<<packet.tracking_state<<","<<packet.map_id<<","<<packet.map_revision
            <<","<<packet.snapshot_under_map_lock<<","<<packet.pose_valid<<","<<packet.world_from_camera[3]<<","<<packet.world_from_camera[7]
            <<","<<packet.world_from_camera[11]<<","<<q.x()<<","<<q.y()<<","<<q.z()<<","<<q.w()<<","<<packet.sequence<<","<<packet.frame_id
            <<","<<packet.captured_at<<","<<packet.frame_replaced<<","<<packet.frame_identity_matches
            <<","<<packet.source_map_is_current<<"\n";
        packets<<"{\"source_id\":\"rgbd:"<<i<<"\",\"captured_at\":"<<frame.sensor.captured<<",\"available_at\":"<<available
            <<",\"tracking_state\":"<<packet.tracking_state<<",\"map_id\":"<<packet.map_id<<",\"map_revision\":"<<packet.map_revision
            <<",\"snapshot_under_map_lock\":"<<(packet.snapshot_under_map_lock?"true":"false")
            <<",\"pose_valid\":"<<(packet.pose_valid?"true":"false")<<",\"binary_sha256\":\""<<argv[10]
            <<"\",\"patch_sha256\":\""<<argv[11]<<"\",\"world_from_camera\":[";
        for(size_t k=0;k<16;++k)packets<<(k?",":"")<<packet.world_from_camera[k];
        packets<<"],\"producer_sequence\":"<<packet.sequence<<",\"producer_frame_id\":"<<packet.frame_id
            <<",\"producer_captured_at\":"<<packet.captured_at<<",\"frame_replaced\":"<<(packet.frame_replaced?"true":"false")
            <<",\"frame_identity_matches\":"<<(packet.frame_identity_matches?"true":"false")
            <<",\"source_map_is_current\":"<<(packet.source_map_is_current?"true":"false")<<"}\n";
        ++processed;valid+=packet.pose_valid;
    }
    for(const auto& drop:queue.drops())drops<<drop.index<<","<<drop.at<<","<<drop.reason<<"\n";
    auto drain=workcell::since(start);slam.Shutdown();slam.SaveTrajectoryTUM(output+"/final_tum.txt");
    slam.SaveKeyFrameTrajectoryTUM(output+"/keyframes_tum.txt");
    std::ofstream summary(output+"/run.json");summary<<std::setprecision(17)
        <<"{\"input_frames\":"<<inputs.size()<<",\"processed\":"<<processed<<",\"valid\":"<<valid
        <<",\"dropped\":"<<queue.drops().size()<<",\"decoded_queue_high_water\":"<<queue.high_water()
        <<",\"startup_seconds\":"<<startup<<",\"capture_origin\":"<<origin<<",\"until_last_publication_s\":"<<drain
        <<",\"queue_policy\":\""<<cfg.policy<<"\",\"decode_mode\":\""<<mode
        <<"\",\"ground_truth_read\":false,\"viewer\":false,\"native_atomic_qualification_supplied\":false}\n";
}
