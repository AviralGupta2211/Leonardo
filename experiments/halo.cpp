// CPU reference, sharing the double-precision path evaluator with Prism.
#include "halo_cpu.h"
#include <atomic>
#include <iostream>
#include <chrono>
#include <thread>
#include <vector>

namespace {
using namespace halo_cpu;
using Clock = std::chrono::steady_clock;
template<class F>
void rows(int n,int h,F f) {
    std::vector<std::thread> pool;
    std::atomic<int> next{0};
    for(int k=0;k<n;k++) pool.emplace_back([&](){
        for(;;) {
            int y=next.fetch_add(1,std::memory_order_relaxed);
            if(y>=h) break;
            f(y);
        }
    });
    for(auto& t:pool)t.join();
}
bool change(Value a,Value b) {
    if(a.path!=b.path) return true;
    V e=a.color-b.color;
    return std::max(peak(e),peak(-e))>0.03;
}
void draw(const Scene& s,int threads,int grid) {
    const auto start=Clock::now();
    int w=s.w, h=s.h;
    std::vector<unsigned char> out(w*h*3);
    std::vector<Value> pilot;
    if(grid==0) {
        pilot.resize(w*h);
        rows(threads,h,[&](int y){
            for(int x=0;x<w;x++)pilot[y*w+x]=s.sample(x+.5,y+.5);
        });
    }
    std::atomic<long long> rays{0};
    rows(threads,h,[&](int y){
        int cost=0;
        for(int x=0;x<w;x++) {
            int i=y*w+x;
            V v{};
            int k=grid;
            if(k==0) {
                auto c=pilot[i];
                v=c.color;
                ++cost;
                if ((x && change(c,pilot[i-1])) || (x+1<w && change(c,pilot[i+1])) ||
                    (y && change(c,pilot[i-w])) || (y+1<h && change(c,pilot[i+w]))) k=4;
            }
            if(k>0) {
                v={};
                for(int j=0;j<k;j++)for(int a=0;a<k;a++)
                    v=v+s.sample(x+(a+.5)/k,y+(j+.5)/k).color;
                v=v/(k*k);
                cost+=k*k;
            }
            out[3*i]=encode(v.x);out[3*i+1]=encode(v.y);out[3*i+2]=encode(v.z);
        }
        rays+=cost;
    });
    double elapsed=std::chrono::duration<double>(Clock::now()-start).count();
    std::cout.write(reinterpret_cast<char*>(out.data()),out.size());
    if(!std::cout) throw std::runtime_error("Cannot write frame");
    std::cerr<<"{\"wall_s\":"<<elapsed<<",\"primary\":"<<rays.load()<<"}\n";
}
} // namespace

int main(int argc,char** argv) {
    try {
        if(argc!=5) throw std::invalid_argument("width height threads grid");
        int w=std::stoi(argv[1]),h=std::stoi(argv[2]),n=std::stoi(argv[3]),k=std::stoi(argv[4]);
        if(w<1 || h<1 || w>3840 || h>2160 || n<1 || n>64 || k<0 || k>16)
            throw std::invalid_argument("Bad parameters");
        draw(halo_cpu::Scene(w,h,std::cin),n,k);
    } catch(const std::exception& e) {
        std::cerr<<e.what()<<"\n";
        return 1;
    }
}
