// Low rank approximation for the parallel rectangle case. See evidence/26-shadows.
#ifndef LEONARDO_IRRADIANCE_MODES_H
#define LEONARDO_IRRADIANCE_MODES_H

#include "shadow_area.h"
#include <limits>
#include <utility>

namespace modes {
constexpr int cap = 24;
constexpr double goal = 1e-5;

inline double transform(double x) { return 1 - 2/(x*x+1.5); }

// Coordinates are relative to a receiver and divided by light height.
// One shared rank per frame preserves the bound through inclusion-exclusion.
inline int choose_rank(const Shot& s, Rect v) {
    auto bound = [sH=s.height](double a, double b, double c, double d) {
        double distance = std::max(std::abs(a-d), std::abs(b-c))/sH;
        // Allow roundoff at the closed boundary when reconstructing a view
        // from pixels. Rank selection still uses the actual larger distance.
        if (!std::isfinite(distance) || distance > 2+32*std::numeric_limits<double>::epsilon())
            throw std::domain_error("Outside certified receiver domain");
        return std::max(1./3, std::abs(transform(distance)));
    };
    const Rect& l = s.light;
    double q = bound(l.x0,l.x1,v.x0,v.x1)*bound(l.y0,l.y1,v.y0,v.y1);
    double power = q;
    for (int n = 1; n <= cap; ++n) {
        if (power*((n+1)+n*q) <= goal) return n;
        power *= q;
    }
    throw std::domain_error("No valid rank");
}

// M_n = integral r(t)^n / (t^2 + 3/2)^2 dt, r = 1 - 2/(t^2+3/2).
// Integrate the derivative of t*r^n / (t^2+3/2)^2 to advance in n.
inline void moments(double lo, double hi, int rank, double* target, int stride) {
    const double alpha = std::sqrt(1.5);
    const double a = 1/(lo*lo+1.5), b = 1/(hi*hi+1.5);
    double left = lo*a*a, right = hi*b*b;
    const double r0 = 1-2*a, r1 = 1-2*b;
    double prior = 0;
    double m = (hi*b-lo*a+std::atan2(alpha*(hi-lo),1.5+lo*hi)/alpha)/3;
    for (int n=0; n<rank; ++n) {
        target[n*stride] = m;
        double next = (0.5*n*prior + n*m - (right-left))/(3+1.5*n);
        prior = m;
        m = next;
        left *= r0;
        right *= r1;
    }
}

struct Table {
    std::vector<double> values;
    int begin, end;
};

inline Table build(const Shot& s, Rect v, int count, unsigned mask, bool y, int rank) {
    auto low = [y](Rect r){return y?r.y0:r.x0;};
    auto high = [y](Rect r){return y?r.y1:r.x1;};
    Table table{std::vector<double>(rank*count),count,0};
    for (int i=0; i<count; ++i) {
        double p = shadow::center(low(v),high(v),i,count);
        double l=(low(s.light)-p)/s.height, h=(high(s.light)-p)/s.height;
        for (unsigned j=0; j<s.blocks.size(); ++j) {
            if (!(mask&(1U<<j))) continue;
            const Block& block=s.blocks[j];
            l=std::max(l,(low(block.bounds)-p)/block.z);
            h=std::min(h,(high(block.bounds)-p)/block.z);
            if (h<=l) break;
        }
        if (l<h) {
            table.begin=std::min(table.begin,i);
            table.end=i+1;
            moments(l,h,rank,table.values.data()+i,count);
        }
    }
    return table;
}

struct Term {
    Table x,y;
    double coefficient;
};

inline int integrate(const Shot& s, Rect v, int w, int h, std::vector<double>& out) {
    shadow::check(s,v,w,h);
    int rank=choose_rank(s,v);
    std::vector<Term> terms;
    bool empty[64]={};
    for (unsigned mask=0; mask<(1U<<s.blocks.size()); ++mask) {
        double factor=4;
        for (unsigned m=mask;m;m&=m-1) {
            factor=-factor;
            if (empty[mask^(m&-m)]) {
                empty[mask]=true;
                break;
            }
        }
        if (empty[mask]) continue;
        auto xs=build(s,v,w,mask,false,rank);
        if (xs.begin>=xs.end) {
            empty[mask]=true;
            continue;
        }
        auto ys=build(s,v,h,mask,true,rank);
        if (ys.begin>=ys.end) {
            empty[mask]=true;
            continue;
        }
        terms.push_back({std::move(xs),std::move(ys),factor});
    }
    out.resize(static_cast<size_t>(w)*h);
    for (int j=0;j<h;++j) {
        double *row=out.data()+j*w;
        std::fill(row,row+w,0.);
        for (const Term& term:terms) {
            if (j<term.y.begin || j>=term.y.end) continue;
            for (int n=0;n<rank;++n) {
                const double* x=term.x.values.data()+n*w;
                const double scale=term.coefficient*(n+1)*term.y.values[j+n*h];
                for (int i=term.x.begin;i<term.x.end;++i) row[i]+=scale*x[i];
            }
        }
        for (int i=0;i<w;++i) row[i]=std::max(row[i],0.);
    }
    return rank;
}
} // namespace modes
#endif
