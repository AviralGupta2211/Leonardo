# Tilted emitters, moving occluders and directional light

## Problem and scope

A single receiver point $x$ with unit normal $n$ sees a two-sided parallelogram emitter through zero to four opaque parallelograms. At each time, solve direct irradiance
$E=\int_D T(r)(n\cdot r)\,d\omega$, where $r$ points from the receiver into the visible part $D$ of the emitter on the positive receiver hemisphere. In UV coordinates the integrand includes area, both cosines, visibility and inverse squared distance. The receiver cosine is clipped and the emitter cosine is absolute. No BRDF, multiple scattering, camera film, animation encoding or learning cost occurs in this integral.

The angular solver requires all vertices above the receiver in world z by more than $10^{-7}$, all blocker vertices strictly below the emitter's lowest corner, coordinates bounded by 100 in magnitude and nondegenerate cones. Quad axes are half-edges. It rejects near-zero areas and plane offsets. The moment path rejects near-antipodal edges. These are floating-point experiments on well-separated scenes. The checks do not guarantee good conditioning for all possible inputs. Enumerating blocker subsets costs exponentially more as blockers are added.

Three trajectories change source, geometry and receiver. The first has two tilted blockers. Another coding agent authored the second independently with rolling panels and four blockers. The third grazes the receiver horizon. They are open development data. The trajectory definitions, including the independently authored one, were available during method development. The sealed evaluation remains separate.

## From visibility to integrals

Project directions to the plane $z=1$ with the receiver at the origin. Projective edges become straight lines. Orient each convex polygon, clip the source at $n\cdot r=0$, then subtract occluded intersections recursively in increasing index order. This enumerates inclusion and exclusion exactly once per subset. Our depth restriction lets the projection establish blocking without sorting by depth along each ray. A second implementation intersects 3D ray segments with the true planes, using dual bases for skew panels.

For a visible polygon, let each spherical edge have oriented unit endpoints $u,v$, length $\theta=\operatorname{atan2}(\|u\times v\|,u\cdot v)$, inward unit conormal $m=(u\times v)/\|u\times v\|$ and arc integral $L=(u+v)\tan(\theta/2)$. Integration of vector area gives the first moment $A=\int r\,d\omega=\frac12\sum m\theta$. Unit emission contributes $n\cdot A$. The [implementation](../../experiments/tilt_flux.h) uses unnormalized endpoints for this pass. Reversing a panel's vertex order leaves its visibility unchanged.

For directional radiance, use [higher moments](../../experiments/tilt_moment.h) on the same clipped domains. For a degree $k$ homogeneous polynomial $F$ in the ambient coordinates, restricting the ordinary Laplacian to the sphere gives $\Delta_S F=\Delta F-k(k+1)F$. The surface divergence theorem therefore gives

$$
\int_D F\,d\omega =
\frac{\int_D \Delta F\,d\omega+\sum_e\int_e m\cdot\nabla F\,ds}{k(k+1)} .
$$

The plus sign uses the inward conormal. For $F=(n\cdot r)(a\cdot r)$, the area term is $2(n\cdot a)\Omega$, using the signed spherical triangle fan area $\Omega$. The boundary term on an edge is $(n\cdot m)(a\cdot L)+(a\cdot m)(n\cdot L)$. Adding a third factor $b\cdot r$ makes the area term a contraction with $A$. The boundary integrals then need $\int_e rr^T ds$. In the arc bisector frame $h=(u+v)/\|u+v\|$, $t=m\times h$, this is $((\theta+\sin\theta)hh^T+(\theta-\sin\theta)tt^T)/2$. Summing each of the three coordinate-square profiles recovers the unit-emission result. Tests also use a cube solid angle identity and independent weighted ray quadrature on clipped, blocked and signed cases.

These are established mathematical identities. The experimental contribution here is the combination of bounded visibility clipping, a texture predictor in those moments, and a measured correction choice. No priority claim is made.

## Two independent bets

**Gate whole estimates.** Compute a 4 by 4 deterministic pilot $M$ for each point, splitting it into four interleaved subgrids. Use one twelfth of the sum of squared deviations among their means plus one sixty-fourth of the population variance across the 16 samples and a small floor. This is a proxy $s$, with no optimality guarantee. Fix $p$ before sampling. Compute $M+B(X-M)/p$, with independent Bernoulli gate $B$ of probability $p$ and a fresh jittered 8 by 8 estimate $X$. Conditional expectation is $E$ for unbiased $X$. Conditional variance is $\operatorname{Var}(X)/p+(1/p-1)(E-M)^2$. The minimum of a proxy objective $\sum s_i/p_i$ subject to expected cost has $p_i$ proportional to $\sqrt{s_i/c_i}$ subject to clipping. Costs are uniform here, probabilities lie between 0.05 and 1, and bisection targets a mean of 0.25 over the whole trajectory. This is an offline allocation. Charge the pilot even when the gate stays closed. Fixed 0.25 and adaptive sampling both expect 32 rays. Ordinary controls use 32 or 64. Distinct pseudorandom streams drive the gate and fresh rays. Rejected gates never sample the correction. We keep negative estimates, which can be severe in dark regions.

**Integrate a predictor, then sample the signed residual.** For a texture $T$ and a fixed predictor $q$, compute the exact angular integral of $q$ and sample $(T-q)$ times physical visibility and weight on an equal-area jittered UV grid. Linearity preserves expectation in exact arithmetic. Compare a center sample, four piecewise constants and one or two angular degrees. For a UV light center $c$ relative to the receiver and half-edges $U,V$, let $s=\|c\|/(c\cdot(U\times V))$, $P=s(V\times c)/2$, $Q=s(c\times U)/2$, $D=s(U\times V)$. For a direction hitting the source, $u-1/2=P\cdot r/(D\cdot r)$ and analogously for $v$ using $Q$. At the center $D\cdot r=1$. Estimate a gradient vector $g=T_u P+T_v Q$ and mixed derivative $T_{uv}$ by differences at the four quarter points. With the center as the fifth sample, the quadratic predictor is

$$
q(r)=T_c+(g\cdot r)(2-D\cdot r)+T_{uv}(P\cdot r)(Q\cdot r).
$$

This expands the reciprocal about one and keeps the leading mixed term. The affine control keeps only $T_c+g\cdot r$. A poor approximation can increase variance. None of the signed estimates is clamped. A separate midpoint integrator tests the panel boundaries by scalar triple products. The change between 192 and 384 samples per axis estimates grid sensitivity without bounding its error.

## Measurement and replay

[Uniform receipts](uniform.json) contain five rotated method orders per track, 96 poses, 512 repeats, independent 512 by 512 midpoint checks, trajectory means, standard errors, negative rates, absolute tails and measured work. One-pass timing divides the repeated kernel cost by repetitions and adds a full measured setup, forecast and allocation where applicable. Cold angular calls are also measured. The angular row compares with itself by construction. Use the separate grid gap to test accuracy. The uniform and textured clocks exclude scene generation and the reference integral from method timings.

[Texture receipts](textured.json) cover three fields, three tracks, 32 poses and 128 repeats. Times include fresh fitting, angular work and stratified correction, excluding reference generation, buffer allocation and statistics. The fixed method order and short timings make these exploratory CPU measurements. Each method gets its own fixed random seed. Compare within-pose standard deviation to isolate sampling variance from finite reference error. One point is one scalar light interaction. Timing ratios here cannot represent render or delivery speed.

The recorded batch used Apple clang 15.0.0 (clang-1500.1.0.2.5), arm64. Use Python 3.11+, pytest and C++17 from the repository root. Supply a fresh destination.

~~~sh
D="$HOME/leonardo-tilt"
mkdir "$D"
for name in study texture; do
  c++ -O3 -std=c++17 -Wall -Wextra -Werror "experiments/tilt_$name.cpp" -o "$D/tilt_$name"
done
python -m experiments.tilt_series "$D" "$D/full"
python -m pytest -q tests/test_tilt*.py
~~~

The outputs depend on compiler, hardware, scheduling and floating-point evaluation. No production paths change. Revert the integration commit to remove this study. Preserve the separate output directory for comparison.
