#include "tilt_policy.h"

#include <iostream>
#include <limits>
#include <stdexcept>
#include <vector>

namespace {
using tilt::policy::allocate;
using tilt::policy::estimate;
using Vec = std::vector<double>;

void check(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

void near(double actual, double expected) {
    check(std::abs(actual - expected) <= 2e-13, "unexpected value");
}

template<class F>
void rejects(F run) {
    try {
        run();
    } catch (const std::invalid_argument&) {
        return;
    }
    throw std::runtime_error("accepted malformed input");
}

void test_estimate() {
    // Enumerate independent uniform draws and a two-point fresh distribution.
    for (int selected = 1; selected <= 16; ++selected) {
        const double p = selected / 16.0;
        for (double prior : {-2., 0., 4.}) {
            double total = 0;
            for (double value : {0., 1.5}) {
                for (int j = 0; j < 16; ++j) {
                    int calls = 0;
                    const double result = estimate(prior, p, j / 16.0, [&] {
                        ++calls;
                        return value;
                    });
                    check(calls == (j < selected), "wrong selection or call count");
                    if (j >= selected) check(result == prior, "changed skipped prior");
                    total += result;
                }
            }
            near(total / 32, 0.75);
        }
    }
    check(estimate(1e30, 1, std::nextafter(1., 0.), [] { return 1.; }) == 1,
          "p=1 must return fresh exactly");
    near(estimate(3, 0.25, 0, [] { return 1.; }), -5);
    const double big = std::numeric_limits<double>::max();
    check(estimate(big, 0.5, 0, [] { return 0.; }) == -big, "intermediate overflow");
    try {
        estimate(0, 0.5, 0, [=] { return big; });
        throw std::runtime_error("accepted overflowing estimate");
    } catch (const std::overflow_error&) {
    }
}

void test_allocation() {
    const Vec cost{1, 4, 1, 2};
    // Scale 1/2 with scores 1, 1/2, 10, 1/16 clips at both bounds.
    const Vec mse{1, 1, 100, 1./128};
    const auto p = allocate(mse, cost, 2.75/8, 0.125);
    near(p.at(0), 0.5);
    near(p.at(1), 0.25);
    check(p.at(2) == 1 && p.at(3) == 0.125, "failed to clip");
    check(allocate(mse, cost, 1, 0.1) == Vec(4, 1), "full budget");
    check(allocate(mse, cost, 0.2, 0.2) == Vec(4, 0.2), "floor budget");
    check(allocate({1}, {2}, 1, 1) == Vec{1}, "unit floor");
    check(allocate(Vec(4, 0), cost, 0.37, 0.1) == Vec(4, 0.37), "all-zero tie");
    check(allocate({1, 0, 0}, {2, 1, 5}, 0.625, 0.125) == Vec{1, 0.5, 0.5},
          "surplus tie");
    auto mixed = allocate({1, 0, 0}, {2, 1, 5}, 0.25, 0.125);
    near(mixed.at(0), 0.625);
    check(mixed.at(1) == 0.125 && mixed.at(2) == 0.125, "zero floor");

    const auto equal = allocate({1, 1}, {1, 1}, 0.4, 0.01);
    const auto risk = allocate({4, 1}, {1, 1}, 0.4, 0.01);
    const auto costly = allocate({1, 1}, {4, 1}, 0.4, 0.01);
    near(equal.at(0), 0.4);
    near(risk.at(0), 2 * risk.at(1));
    near(costly.at(1), 2 * costly.at(0));
    check(risk[0] > equal[0] && costly[0] < equal[0], "wrong sensitivity");

    const double big = std::numeric_limits<double>::max();
    const double tiny = std::numeric_limits<double>::denorm_min();
    auto extreme = allocate({tiny, big, big}, {big, big, tiny}, 0.25, 0.1);
    near(extreme.at(0), 0.1);
    near(extreme.at(1), 0.4);
    near(extreme.at(2), 1);
}

void test_budget() {
    const Vec cost{0.01, 3, 2, 17, 5, 0.5};
    const Vec mse{0, 1e-30, 4, 0, 1e30, 0.7};
    Vec previous(cost.size(), 0);
    for (int k = 1; k <= 100; ++k) {
        const double fraction = k / 100.;
        const auto p = allocate(mse, cost, fraction, 0.01);
        check(p.size() == cost.size(), "wrong length");
        double spent = 0, full = 0;
        for (std::size_t i = 0; i < cost.size(); ++i) {
            check(p[i] >= 0.01 && p[i] <= 1, "out of bounds");
            check(p[i] >= previous[i], "probability fell with increasing budget");
            spent += p[i] * cost[i];
            full += cost[i];
        }
        near(spent / full, fraction);
        previous = p;
    }
}

void test_validation() {
    const double inf = std::numeric_limits<double>::infinity();
    const double nan = std::numeric_limits<double>::quiet_NaN();
    rejects([] { allocate({}, {}, 0.5, 0.1); });
    rejects([] { allocate({1}, {1, 1}, 0.5, 0.1); });
    rejects([] { allocate({1}, {1}, 0.2, 0.3); });
    int calls = 0;
    auto fresh = [&] { ++calls; return 1.; };
    for (double x : {-1., -inf, inf, nan}) {
        rejects([&] { allocate({0, x}, {1, 2}, 1, 0.1); });
        rejects([&] { estimate(0, 0.5, x, fresh); });
    }
    for (double x : {0., -1., -inf, inf, nan}) {
        rejects([&] { allocate({0}, {x}, 0.5, 0.5); });
        rejects([&] { allocate({1}, {1}, 0.5, x); });
        rejects([&] { estimate(0, x, 0, fresh); });
    }
    for (double x : {0., 1.1, -inf, inf, nan})
        rejects([&] { allocate({1}, {1}, x, 0.1); });
    rejects([&] { estimate(0, 1.1, 0, fresh); });
    rejects([&] { estimate(0, 1, 1, fresh); });
    for (double x : {-inf, inf, nan}) {
        rejects([&] { estimate(x, 0.1, 0.9, fresh); });
        rejects([&] { estimate(0, 1, 0, [=] { return x; }); });
    }
    check(calls == 0, "called fresh on invalid arguments");
}
} // namespace

int main() {
    test_estimate();
    test_allocation();
    test_budget();
    test_validation();
    std::cout << "tilt_policy tests passed\n";
}
