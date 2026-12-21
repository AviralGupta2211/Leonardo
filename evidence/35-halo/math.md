# Lambertian integral for a cap with foreground occluders

[The C++17 header](../../experiments/halo_integral.h) exports
`halo::irradiance(V normal, Cap light, const Cap* blockers, int count)`.
Supply a unit normal, unit cap axes and cosines of angular radii in
$[0,1]$. The caller determines which opaque caps are in front of the emitter.
There is no depth ordering inside the integral. The count must be 0 through
16 and the pointer can be null for zero blockers. Invalid counts or a null
pointer with positive count throw `std::invalid_argument`. Vector lengths
and cosine ranges are caller preconditions.

For unit radiance, the result is

$$
I = \frac{1}{\pi}\int_{L\setminus\bigcup_i B_i}
       \max(0,n\cdot w)\,d\Omega.
$$

A fully visible upper hemisphere gives 1. A cap of cosine $c$ and axis $a$
wholly above the horizon with no blockers gives $(1-c^2)(n\cdot a)$.

## Oriented boundary

Write every constraint as $a\cdot w\ge c$. Use $(n,0)$ for the horizon,
the light as supplied, and $(-a_i,-c_i)$ for each blocker. Including the
blocker boundary has no effect on area. The intersection $D$ of these
constraints can have holes or several components. The sphere's outward
normal is $w$, so the vector area identity gives

$$
I = \frac{n}{\pi}\cdot\int_D w\,d\Omega
  = \frac{n}{2\pi}\cdot\oint_{\partial D} w\times dw.
$$

On each boundary let $u,v,a$ be a right-handed orthonormal frame and
$r=\sqrt{1-c^2}$. Increasing $t$ keeps the allowed side on the left along

$$
w(t)=ca+r(u\cos t+v\sin t).
$$

The blocker sign reversal thus subtracts holes. Since
$w\times w'=r^2a-cr(u\cos t+v\sin t)$, each visible arc contributes the
difference of the following primitive at its endpoints, divided by $2\pi$.

$$
F(t)=r^2(n\cdot a)t-cr(n\cdot u)\sin t
                      +cr(n\cdot v)(\cos t-1).
$$

Summing arcs needs no loop assembly. A full circle contributes
$r^2(n\cdot a)$ directly.

## Finding visible arcs

For a second constraint $(b,d)$ set $s=a\cdot b$ and $k=d-cs$.
On the first circle the allowed angles satisfy

$$
r[(b\cdot u)\cos t+(b\cdot v)\sin t]\ge k.
$$

The discriminant $\Delta=r^2(1-s^2)-k^2$ is unchanged on exchanging the
two constraints. For $\Delta>0$, the excluded interval is centered opposite
the projection of $b$ with half-width
$\operatorname{atan2}(\sqrt{\Delta},-k)$. A pair shares one discriminant.
Cuts that wrap around zero shorten the parameter range from both ends.
Sorting the remaining cuts by start angle and integrating the gaps counts
the union once, including where three or more caps overlap.

For $\Delta\le 0$ each circle is wholly accepted or wholly rejected up
to contact. A positive $k$ rejects that circle. If both circles are rejected
the intersection has zero area. If only one is rejected its inequality is
redundant. With parallel axes the stricter constraint wins, with one owner
for an exact duplicate. Opposing axes leave a band only if $c+d<0$.
An edge hidden collectively by several cuts may still bound a constraint
needed on other circles. Only pairwise implication allows dropping it.
Zero-radius caps have zero area.

The implementation culls lights and blockers below the horizon and checks
for disjointness or full coverage before computing angular intervals.
For $m\le18$ retained constraints there are at most $m(m-1)/2$ pairs and
$m-1$ stored cuts per circle. Sorting gives $O(m^2\log m)$ worst-case work
with fixed stack storage.

## Precision and checks

The boundary formula is analytic. Computation uses floating point and
clamps the final sum to $[0,1]$. Near parallel or antiparallel axes, a chord
calculation retains separation lost by subtracting a dot product from one.
Near tangency the code recomputes the discriminant with compensated sums
and products to reduce disagreement among multiple contacts. Compile with
ordinary floating-point semantics. Reassociation under fast math can defeat
the compensation. Cancellation can limit relative accuracy for a tiny
visible remainder.

[The native test](../../experiments/halo_integral_test.cpp) independently
integrates by latitude in a frame with $n=(0,0,1)$. At each height $z$ it
splits the azimuth at all cap crossings, classifies midpoint directions
against the original caps and sums the visible sector widths $W(z)$. It
computes $\int_0^1 zW(z)\,dz/\pi$ by Gauss–Legendre quadrature split at cap
extrema and pair intersection heights. A sine substitution smooths the
ends of each interval. Orders 48 and 96 are compared, doubling up to 1536
if the difference exceeds $10^{-13}$. Both successive-order agreement and
agreement with the header are required within $5\times10^{-13}$ absolute.

The Apple Clang 15.0.0 C++17 `-O2` run gave **721 slice comparisons** with
maximum absolute difference **6.62565223e-15**. These include seven fixed
scenes and 714 seeded random scenes, 42 per blocker count. Each also checks
reversed blocker order and a rigid rotation. Separate tests cover analytic
values, horizon cases, opposite axes, nesting, tangency, duplicate caps,
invalid counts and pointers, and 1,024 seeded configurations of clustered
and multiply tangent caps. The observed differences describe these tests
only. Quadrature agreement is not a certified error bound.

Run `PYTHONPATH=src pytest -q tests/test_halo_integral.py` from the repository
root. The wrapper skips compilation if `c++` is unavailable.
