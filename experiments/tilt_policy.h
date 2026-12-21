#ifndef LEONARDO_TILT_POLICY_H
#define LEONARDO_TILT_POLICY_H

#include <algorithm>
#include <cmath>
#include <cstddef>
#include <limits>
#include <stdexcept>
#include <vector>

namespace tilt::policy {

inline std::vector<double> allocate(const std::vector<double>& mse,
                                    const std::vector<double>& cost,
                                    double fraction, double floor) {
    if (mse.empty() || mse.size() != cost.size())
        throw std::invalid_argument("expected matching nonempty mse and cost vectors");
    if (!(0 < floor && floor <= fraction && fraction <= 1))
        throw std::invalid_argument("expected 0 < floor <= fraction <= 1");

    const std::size_t n = mse.size();
    double max_cost = 0;
    bool all_zero = true;
    for (std::size_t i = 0; i < n; ++i) {
        if (!std::isfinite(mse[i]) || mse[i] < 0 ||
            !std::isfinite(cost[i]) || cost[i] <= 0)
            throw std::invalid_argument("expected finite mse >= 0 and finite cost > 0");
        max_cost = std::max(max_cost, cost[i]);
        if (mse[i] > 0) all_zero = false;
    }

    std::vector<double> p(n, fraction);
    if (all_zero || fraction == floor || fraction == 1) return p;

    // Normalize costs before summing. Bisect log2(scale) so even extreme
    // finite mse/cost ratios need never be formed directly.
    std::vector<double> weight(n), log_score(n);
    // Compensate rounding when many costs contribute to the budget.
    struct Sum {
        double value = 0, correction = 0;
        void add(double term) {
            const double adjusted = term - correction;
            const double next = value + adjusted;
            correction = (next - value) - adjusted;
            value = next;
        }
    };
    Sum positive_cost, zero_cost;
    double lo = std::numeric_limits<double>::infinity(), hi = -lo;
    const double log_floor = std::log2(floor);
    for (std::size_t i = 0; i < n; ++i) {
        weight[i] = cost[i] / max_cost;
        if (mse[i] == 0) {
            zero_cost.add(weight[i]);
            p[i] = floor;
            continue;
        }
        positive_cost.add(weight[i]);
        log_score[i] = 0.5 * (std::log2(mse[i]) - std::log2(cost[i]));
        lo = std::min(lo, log_floor - log_score[i]);
        hi = std::max(hi, -log_score[i]);
    }

    // Zeros stay at the floor until all positive scores saturate.
    // Give tied zeros equal probabilities to spend any remaining budget.
    if (zero_cost.value > 0) {
        const double tie = fraction - (1 - fraction) * positive_cost.value / zero_cost.value;
        if (tie >= floor) {
            for (std::size_t i = 0; i < n; ++i) p[i] = mse[i] == 0 ? tie : 1;
            return p;
        }
    }

    for (int step = 0; step < 64; ++step) {
        const double mid = lo + (hi - lo) * 0.5;
        Sum excess;
        for (std::size_t i = 0; i < n; ++i) {
            if (mse[i] > 0) {
                const double x = mid + log_score[i];
                p[i] = x >= 0 ? 1 : std::max(floor, std::exp2(x));
            }
            excess.add(weight[i] * (p[i] - fraction));
        }
        if (excess.value == 0 || mid == lo || mid == hi) break;
        if (excess.value < 0) lo = mid;
        else hi = mid;
    }
    return p;
}

// The caller supplies a uniform draw in [0,1) independent of fresh().
// The prior and p must be fixed before drawing.
template<class F>
inline double estimate(double prior, double p, double draw, F fresh) {
    if (!std::isfinite(prior) || !(0 < p && p <= 1) || !(0 <= draw && draw < 1))
        throw std::invalid_argument("expected finite prior, p in (0,1], draw in [0,1)");
    if (draw >= p) return prior;
    const double value = fresh();
    if (!std::isfinite(value)) throw std::invalid_argument("expected finite fresh value");
    if (p == 1) return value;
    double result = prior + (value - prior) / p;
    // The correction alone can overflow even if the sum is representable.
    if (!std::isfinite(result)) result = std::fma(p, prior, value - prior) / p;
    if (!std::isfinite(result)) throw std::overflow_error("nonfinite residual estimate");
    return result;
}

} // namespace tilt::policy
#endif
