#ifndef LEONARDO_TILT_TRACK_H
#define LEONARDO_TILT_TRACK_H
#include "tilt.h"
#include "tilt_transfer.h"

namespace tilt {
inline Scene make_scene(int track,int index,int count) {
    if(index<0 || index>=count || track<0 || track>2)
        throw std::invalid_argument("invalid trajectory");
    if(track==1) return transfer(index,count);
    double t=(index+.5)/count, a=6.283185307179586*t;
    double x=std::cos(a),y=std::sin(a),s=std::sin(3*a);
    Scene scene{
        {.35*std::sin(2*a),.44*x,.15*y},
        track==2 ? unit({1,.2*x,.08+.3*y}) : unit({.4*x,.28*s,1}),
        {{1.8*y,.6*std::cos(2*a),4.8},{1.15,.12*x,-.33*y},{-.18*y,.8+.2*s,.29}},
        {
           {{-.44+1.05*x,.22*y,1.5},{.165*x,.165*y,.024},{-.46*y,.46*x,.17}},
           {{.52*s,.65*x,2.3},{.53,.12,.15},{-.02,.11,-.06*x}}
        }
    };
    return scene;
}
} // namespace tilt
#endif
