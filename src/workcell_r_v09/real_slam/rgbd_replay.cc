#include <System.h>
#include <opencv2/opencv.hpp>
#include <Eigen/Core>
#include <chrono>
#include <thread>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <sstream>
#include <vector>
#include <algorithm>
#include <stdexcept>

// Instrumented offline RGB-D replay. Source sensor timestamps determine release
// times; actual image decoding, tracking and snapshot time determine availability.
// No ground-truth file is opened by this executable.
using Clock = std::chrono::steady_clock;
struct FrameInput { double rgb, depth; std::string rgbfile, depthfile; };
double seconds(Clock::time_point a, Clock::time_point b) {
    return std::chrono::duration<double>(b-a).count();
}
int main(int argc,char**argv) {
    if(argc!=8) {
        std::cerr << "usage: rgbd_replay vocabulary settings dataset associations output fifo|latest max_frames\n";
        return 2;
    }
    std::vector<FrameInput> input;
    std::ifstream associations(argv[4]);
    std::string line;
    while(std::getline(associations,line)) {
        if(line.empty() || line[0]=='#') continue;
        std::istringstream s(line); FrameInput f;
        if(!(s>>f.rgb>>f.rgbfile>>f.depth>>f.depthfile)) throw std::runtime_error("bad association row");
        input.push_back(f);
    }
    if(input.empty()) throw std::runtime_error("no RGB-D frames");
    int cap=std::stoi(argv[7]); if(cap>0 && cap<int(input.size())) input.resize(cap);
    std::string policy=argv[6];
    if(policy!="fifo" && policy!="latest") throw std::runtime_error("unknown queue policy");
    cv::setNumThreads(1); cv::setRNGSeed(20261126); Eigen::setNbThreads(1);
    auto init_start=Clock::now();
    ORB_SLAM3::System slam(argv[1],argv[2],ORB_SLAM3::System::RGBD,false);
    const double init_seconds=seconds(init_start,Clock::now());
    const std::string out=argv[5];
    std::ofstream rows(out+"/online.csv"), poses(out+"/online_valid_tum.txt"), dropped(out+"/dropped.csv");
    rows<<std::setprecision(17);poses<<std::setprecision(17);dropped<<std::setprecision(17);
    rows<<"input_index,rgb_timestamp,depth_timestamp,release_s,selection_s,start_s,decode_seconds,tracking_seconds,availability_s,age_s,state,map_id_before,map_revision_before,map_id_after,map_revision_after,big_change_index,map_keyframes,tx,ty,tz,qx,qy,qz,qw\n";
    dropped<<"input_index,rgb_timestamp,release_s,drop_decision_s\n";
    const double origin=input.front().rgb;
    auto release=[&](int i){return std::max(input[i].rgb,input[i].depth)-origin;};
    for(size_t i=1;i<input.size();++i) if(release(i)<release(i-1)) throw std::runtime_error("nonmonotone release");
    auto clock_start=Clock::now();
    int processed=0,valid=0,drop_count=0;
    for(int i=0;i<int(input.size());) {
        const auto scheduled=clock_start+std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(release(i)));
        if(Clock::now()<scheduled)std::this_thread::sleep_until(scheduled);
        double now=seconds(clock_start,Clock::now());
        if(policy=="latest") {
            while(i+1<int(input.size()) && release(i+1)<=now) {
                dropped<<i<<","<<input[i].rgb<<","<<release(i)<<","<<now<<"\n";
                ++i;++drop_count;
            }
        }
        const auto start=Clock::now();
        const auto& f=input[i];
        cv::Mat rgb=cv::imread(std::string(argv[3])+"/"+f.rgbfile,cv::IMREAD_UNCHANGED);
        cv::Mat depth=cv::imread(std::string(argv[3])+"/"+f.depthfile,cv::IMREAD_UNCHANGED);
        if(rgb.empty() || depth.empty())throw std::runtime_error("image decode failed");
        auto decoded=Clock::now();
        auto before=slam.WorkcellMapSnapshot();
        auto track_start=Clock::now();
        Sophus::SE3f tcw=slam.TrackRGBD(rgb,depth,f.rgb);
        auto tracked=Clock::now();
        int state=slam.GetTrackingState();
        auto after=slam.WorkcellMapSnapshot();
        auto available=Clock::now();
        auto twc=tcw.inverse();
        auto t=twc.translation();auto q=twc.unit_quaternion();
        rows<<i<<","<<f.rgb<<","<<f.depth<<","<<release(i)<<","<<now<<","<<seconds(clock_start,start)
            <<","<<seconds(start,decoded)<<","<<seconds(track_start,tracked)<<","<<seconds(clock_start,available)
            <<","<<seconds(clock_start,available)-(f.rgb-origin)<<","<<state
            <<","<<before[0]<<","<<before[1]<<","<<after[0]<<","<<after[1]<<","<<after[2]<<","<<after[3]
            <<","<<t.x()<<","<<t.y()<<","<<t.z()<<","<<q.x()<<","<<q.y()<<","<<q.z()<<","<<q.w()<<"\n";
        if(state==2) {
            poses<<f.rgb<<" "<<t.x()<<" "<<t.y()<<" "<<t.z()<<" "<<q.x()<<" "<<q.y()<<" "<<q.z()<<" "<<q.w()<<"\n";
            ++valid;
        }
        ++processed;++i;
        if(processed%100==0)std::cout<<"WORKCELL_PROGRESS processed="<<processed<<" dropped="<<drop_count<<std::endl;
    }
    rows.close();poses.close();dropped.close();
    const auto drain_end=Clock::now();
    slam.Shutdown();
    slam.SaveTrajectoryTUM(out+"/final_tum.txt");
    slam.SaveKeyFrameTrajectoryTUM(out+"/keyframes_tum.txt");
    std::ofstream summary(out+"/run.json");summary<<std::setprecision(17);
    summary<<"{\"input_frames\":"<<input.size()<<",\"processed\":"<<processed<<",\"valid\":"<<valid
           <<",\"dropped\":"<<drop_count<<",\"startup_seconds\":"<<init_seconds
           <<",\"capture_origin\":"<<origin<<",\"capture_span_seconds\":"<<(input.back().rgb-origin)
           <<",\"last_sensor_release_seconds\":"<<release(input.size()-1)
           <<",\"replay_until_last_result_seconds\":"<<seconds(clock_start,drain_end)
           <<",\"shutdown_seconds\":"<<seconds(drain_end,Clock::now())
           <<",\"queue_policy\":\""<<policy<<"\",\"viewer\":false,\"ground_truth_read\":false}\n";
    return 0;
}
