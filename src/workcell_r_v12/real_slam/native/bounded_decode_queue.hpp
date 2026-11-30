#pragma once
#include <algorithm>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <deque>
#include <exception>
#include <functional>
#include <limits>
#include <mutex>
#include <stdexcept>
#include <string>
#include <thread>
#include <utility>
#include <vector>

namespace workcell {
using Clock=std::chrono::steady_clock;
inline double since(Clock::time_point t) { return std::chrono::duration<double>(Clock::now()-t).count(); }
struct SensorInput { int index; double captured,release; std::string rgb,depth; };
struct QueueConfig { std::string policy="fresh_gap"; size_t capacity=3; double freshness=.2,gap=.1,unstable_gap=.05; bool async=true; };
struct Drop { int index; double at; std::string reason; };

inline size_t choose(const std::vector<double>& captures,double now,double last,
                     const QueueConfig& cfg,bool unstable=false) {
    if(captures.empty()) throw std::invalid_argument("empty ready candidates");
    if(cfg.policy=="fifo") return 0;
    if(cfg.policy=="latest" || !std::isfinite(last)) return captures.size()-1;
    const double limit=unstable?cfg.unstable_gap:cfg.gap;
    size_t chosen=0;bool found=false;
    for(size_t i=0;i<captures.size();++i) if(captures[i]-last<=limit+1e-12) { chosen=i;found=true; }
    if(found && now-captures[chosen]<=cfg.freshness) return chosen;
    return captures.size()-1;
}

template<class Payload> class DecodeQueue {
public:
    struct Decoded { SensorInput sensor; Payload payload; double decode_start,decode_end; };
    using Decoder=std::function<Payload(const SensorInput&)>;
    DecodeQueue(std::vector<SensorInput> inputs,Decoder decoder,QueueConfig cfg,Clock::time_point origin)
      : inputs_(std::move(inputs)),decoder_(std::move(decoder)),cfg_(cfg),origin_(origin) {
        if(inputs_.empty()||cfg_.capacity<1 || !std::isfinite(cfg_.freshness) || !std::isfinite(cfg_.gap)
           || !std::isfinite(cfg_.unstable_gap) || cfg_.freshness<=0 || cfg_.gap<=0 || cfg_.unstable_gap<=0)
            throw std::invalid_argument("invalid queue configuration");
        if(cfg_.policy!="fifo" && cfg_.policy!="latest" && cfg_.policy!="fresh_gap")
            throw std::invalid_argument("unknown policy");
        for(size_t i=0;i<inputs_.size();++i) {
            auto& x=inputs_[i];
            if(!std::isfinite(x.captured)||!std::isfinite(x.release)||x.release<x.captured-1e-9 ||
               (i && (x.index<=inputs_[i-1].index || x.captured<=inputs_[i-1].captured || x.release<inputs_[i-1].release)))
                throw std::invalid_argument("noncausal sensor inputs");
        }
        if(cfg_.async) worker_=std::thread([this]{run();});
    }
    ~DecodeQueue() { {std::lock_guard<std::mutex> g(mu_);stop_=true;} cv_.notify_all();if(worker_.joinable())worker_.join(); }
    DecodeQueue(const DecodeQueue&)=delete; DecodeQueue& operator=(const DecodeQueue&)=delete;

    bool next(Decoded& output,bool unstable=false) {
        if(!cfg_.async) return next_sync(output,unstable);
        std::unique_lock<std::mutex> lk(mu_);
        cv_.wait(lk,[&]{return !ready_.empty()||done_||error_;});
        if(error_) std::rethrow_exception(error_);
        if(ready_.empty()) return false;
        double now=since(origin_);std::vector<double> captures;
        for(auto& x:ready_) captures.push_back(x.sensor.captured);
        size_t j=choose(captures,now,last_,cfg_,unstable);
        for(size_t i=0;i<j;++i){ drops_.push_back({ready_.front().sensor.index,now,"superseded_decoded"});ready_.pop_front(); }
        output=std::move(ready_.front());ready_.pop_front();
        if(output.sensor.captured<=last_) throw std::logic_error("old frame reinsertion");
        last_=output.sensor.captured;unstable_=unstable;
        lk.unlock();cv_.notify_all();return true;
    }
    std::vector<Drop> drops() const {std::lock_guard<std::mutex> g(mu_);return drops_;}
    size_t high_water() const {std::lock_guard<std::mutex> g(mu_);return high_water_;}

private:
    size_t select_released(double now,bool unstable) {
        size_t end=next_;
        while(end<inputs_.size()&&inputs_[end].release<=now+1e-12) ++end;
        if(end==next_) throw std::logic_error("decode before sensor release");
        std::vector<double> captures;for(size_t k=next_;k<end;++k)captures.push_back(inputs_[k].captured);
        size_t chosen=next_+choose(captures,now,last_,cfg_,unstable);
        for(size_t k=next_;k<chosen;++k)drops_.push_back({inputs_[k].index,now,"superseded_released_input"});
        next_=chosen+1;return chosen;
    }
    bool next_sync(Decoded& output,bool unstable) {
        if(next_==inputs_.size()) return false;
        const auto release=origin_+std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(inputs_[next_].release));
        std::this_thread::sleep_until(release);
        size_t selected=select_released(since(origin_),unstable);
        output.sensor=inputs_[selected];output.decode_start=since(origin_);
        output.payload=decoder_(output.sensor);output.decode_end=since(origin_);
        if(output.sensor.captured<=last_)throw std::logic_error("old frame reinsertion");
        last_=output.sensor.captured;high_water_=1;return true;
    }
    void run() {
        try {
            while(true) {
                std::unique_lock<std::mutex> lk(mu_);
                cv_.wait(lk,[&]{return stop_||ready_.size()<cfg_.capacity;});
                if(stop_)return;
                if(next_==inputs_.size()){done_=true;lk.unlock();cv_.notify_all();return;}
                auto release=origin_+std::chrono::duration_cast<Clock::duration>(std::chrono::duration<double>(inputs_[next_].release));
                cv_.wait_until(lk,release,[&]{return stop_;});
                if(stop_)return;
                size_t selected=select_released(since(origin_),unstable_);
                auto sensor=inputs_[selected];lk.unlock();
                const double started=since(origin_);
                Payload payload=decoder_(sensor);
                const double ended=since(origin_);
                lk.lock();if(stop_)return;
                ready_.push_back({sensor,std::move(payload),started,ended});
                high_water_=std::max(high_water_,ready_.size());
                if(high_water_>cfg_.capacity)throw std::logic_error("decoded capacity exceeded");
                lk.unlock();cv_.notify_all();
            }
        } catch(...) {std::lock_guard<std::mutex> g(mu_);error_=std::current_exception();done_=true;cv_.notify_all();}
    }
    std::vector<SensorInput> inputs_;Decoder decoder_;QueueConfig cfg_;Clock::time_point origin_;
    size_t next_=0,high_water_=0;std::deque<Decoded>ready_;std::vector<Drop>drops_;
    double last_=-std::numeric_limits<double>::infinity();bool done_=false,stop_=false,unstable_=false;
    mutable std::mutex mu_;std::condition_variable cv_;std::exception_ptr error_;std::thread worker_;
};
}
