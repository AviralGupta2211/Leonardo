// CPU study of direct irradiance only. One row printed as JSON per invocation.
#include "tilt_flux.h"
#include "tilt_track.h"
#include "tilt_rays.h"
#include "tilt_policy.h"
#include <chrono>
#include <iostream>
#include <iomanip>
#include <numeric>
#include <random>
#include <string>

namespace {
using Clock=std::chrono::steady_clock;
using Numbers=std::vector<double>;
using tilt::rays::Sampler;
using tilt::Scene;

struct Forecast {
    double mean,mse;
};

// The prior uses a deterministic grid, never a future random sample.
// Local disagreement among four phase-shifted subgrids indicates uncertainty.
Forecast predict(const Sampler& s) {
    std::array<double,4> sums{};
    double square=0;
    for(int y=0;y<4;++y)
        for(int x=0;x<4;++x) {
            double f=s((x+.5)/4,(y+.5)/4);
            sums[(x%2)+2*(y%2)]+=.25*f;
            square+=f*f/16;
        }
    double mean=std::accumulate(sums.begin(),sums.end(),0.)*.25;
    double energy=0;
    for(double x:sums) energy+=(x-mean)*(x-mean);
    // A weak variance term tempers overconfidence in four similar subgrids.
    return {mean,energy/12+.015625*std::max(0.,square-mean*mean)+1.e-14};
}

double uniform(std::mt19937_64& rng) {
    return (rng()>>11)*0x1p-53;
}
double fresh(const Sampler& s,std::mt19937_64& rng,int w,int h) {
    double total=0;
    for(int y=0;y<h;++y)
        for(int x=0;x<w;++x) {
            double u=(x+uniform(rng))/w;
            double v=(y+uniform(rng))/h;
            total+=s(u,v);
        }
    return total/(w*h);
}

struct Stats {
    double mse=0,bias=0,mean_se=0,p99=0,peak=0,negative=0;
    Stats(const Numbers& estimates,const Numbers& truth) {
        const auto n=estimates.size();
        Numbers e(n);
        for(size_t i=0;i<n;++i) {
            double d=estimates[i]-truth[i%truth.size()];
            e[i]=std::abs(d);
            mse+=d*d/n;
            bias+=d/n;
            if(estimates[i]<0) negative+=1./n;
        }
        peak=*std::max_element(e.begin(),e.end());
        size_t k=size_t(.99*(n-1));
        std::nth_element(e.begin(),e.begin()+k,e.end());
        p99=e[k];
        size_t repeats=n/truth.size();
        if(repeats>1) {
            // Variation of the signed error of a whole trajectory across replays.
            double ss=0;
            for(size_t r=0;r<repeats;++r) {
                double sum=0;
                for(size_t j=0;j<truth.size();++j)
                    sum+=(estimates[r*truth.size()+j]-truth[j])/truth.size();
                ss+=(sum-bias)*(sum-bias);
            }
            mean_se=std::sqrt(ss/(repeats*(repeats-1)));
        }
    }
    void print() const {
        std::cout<<"\"rmse\":"<<std::sqrt(mse)<<",\"mean_error\":"<<bias
                 <<",\"trajectory_mean_se\":"<<mean_se<<",\"p99_abs\":"<<p99
                 <<",\"max_abs\":"<<peak<<",\"negative_fraction\":"<<negative;
    }
};

double since(Clock::time_point start) {
    return std::chrono::duration<double>(Clock::now()-start).count();
}

void study(int track,int n,int repeats,int side,int order) {
    std::vector<Scene> scenes;
    for(int i=0;i<n;++i) scenes.push_back(tilt::make_scene(track,i,n));
    Numbers truth(n),control(n),coarse(n),mse(n),cost(n,1);
    std::vector<Sampler> rays;
    auto start=Clock::now();
    for(const auto& s:scenes) rays.emplace_back(s);
    double preparation=since(start);
    start=Clock::now();
    for(int i=0;i<n;++i) {
        auto p=predict(rays[i]);
        coarse[i]=p.mean;
        mse[i]=p.mse;
    }
    double forecasting=since(start);
    start=Clock::now();
    Numbers adaptive=tilt::policy::allocate(mse,cost,.25,.05);
    double allocation=since(start);
    start=Clock::now();
    for(int i=0;i<n;++i) truth[i]=tilt::flux(scenes[i]);
    double cold=since(start);
    start=Clock::now();
    for(int i=0;i<n;++i) control[i]=tilt::rays::midpoint(scenes[i],side);
    double control_time=since(start);
    Stats midpoint(control,truth);
    if(side>=256 && midpoint.peak>.005)
        throw std::runtime_error("fine ray check failed");
    double pbar=std::accumulate(adaptive.begin(),adaptive.end(),0.)/n;
    if(std::abs(pbar-.25)>1.e-10) throw std::runtime_error("budget mismatch");
    std::cout<<std::setprecision(14)<<"{\"track\":"<<track<<",\"count\":"<<n
             <<",\"repeats\":"<<repeats<<",\"order\":"<<order<<",\"side\":"<<side
             <<",\"preparation_s\":"<<preparation<<",\"forecast_s\":"<<forecasting
             <<",\"allocation_s\":"<<allocation<<",\"cold_flux_s\":"<<cold
             <<",\"midpoint_s\":"<<control_time<<",\"min_probability\":"
             <<*std::min_element(adaptive.begin(),adaptive.end())<<",\"max_probability\":"
             <<*std::max_element(adaptive.begin(),adaptive.end())<<",\"mean_probability\":"<<pbar
             <<",\"min_truth\":"<<*std::min_element(truth.begin(),truth.end())
             <<",\"max_truth\":"<<*std::max_element(truth.begin(),truth.end())
             <<",\"grid_errors\":{";
    midpoint.print();
    std::cout<<"},\"prior_errors\":{";
    Stats(coarse,truth).print();
    std::cout<<"},\"methods\":{";
    // A fresh call is always a stratified estimate using its own random stream.
    // Methods receive separate streams. No choice can depend on the new sample.
    std::array<const char*,5> labels{"fixed","adaptive","equal_rays","full_rays","angular"};
    for(int run=0;run<5;++run) {
        int method=(order+run)%5;
        Numbers results(size_t(repeats)*n);
        std::uint64_t key=42000+track*10000+order*100+method*2;
        std::mt19937_64 gates(key),fresh_rng(key+1);
        size_t accepted=0;
        start=Clock::now();
        for(int r=0;r<repeats;++r) {
            for(int i=0;i<n;++i) {
                double value;
                if(method<=1) {
                    double chance=method==0?.25:adaptive[i];
                    double draw=uniform(gates);
                    value=tilt::policy::estimate(coarse[i],chance,draw,[&](){
                        ++accepted;
                        return fresh(rays[i],fresh_rng,8,8);
                    });
                } else if(method<=3) {
                    value=fresh(rays[i],fresh_rng,method==2?4:8,8);
                } else {
                    value=tilt::flux(scenes[i]);
                }
                results[size_t(r)*n+i]=value;
            }
        }
        double measure=since(start);
        double setup=method==4?0:preparation;
        if(method<=1) setup+=forecasting;
        if(method==1) setup+=allocation;
        double calls=accepted/double(results.size());
        double rays_used=(method<=1)?16+64*calls:(method==2?32:method==3?64:0);
        // One amortized replay plus the measured cost of a single full setup.
        if(run>0) std::cout<<',';
        std::cout<<'"'<<labels[method]<<"\":{\"timed_s\":"<<measure
                 <<",\"one_pass_with_setup_s\":"<<measure/repeats+setup
                 <<",\"mean_rays_per_point\":"<<rays_used<<",";
        Stats(results,truth).print();
        std::cout<<'}';
    }
    std::cout<<"}}\n";
}
int number(const char* s,int lo,int hi) {
    std::size_t count;
    int v=std::stoi(s,&count);
    if(v<lo||v>hi||count!=std::string(s).size()) throw std::invalid_argument("out of range");
    return v;
}
} // namespace

int main(int argc,char** argv) try {
    if(argc!=6) throw std::invalid_argument("use track count repeats reference_side order");
    study(number(argv[1],0,2),number(argv[2],4,1024),number(argv[3],2,2048),
          number(argv[4],2,1024),number(argv[5],0,4));
    return 0;
} catch(const std::exception& e) {
    std::cerr<<e.what()<<'\n';
    return 1;
}
