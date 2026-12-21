# Depth-zero spherical control for lathe_path

At the first surface, add the unoccluded proxy integral once per light.
Subtract a power-weighted estimate of that same integral using the existing
light and BSDF directions **before visibility**. Leave the entire original
path contribution intact. The correction has zero conditional mean with
exact integration and the specified sampling law, even in full shadow.

## Fixed measure and response

Condition on the camera hit, oriented normal, view, evaluated material,
offset origin, lights and control coefficients. Use the local $N=+Z$ frame,
outward unit vectors $v,\ell$, $w=v_z>0$, $\mu=\ell_z$ and solid angle
$d\omega$. Below the horizon the response and proxy vanish. For $\mu>0$,
let $h=(v+\ell)/\|v+\ell\|$, $a=\mathrm{rough}^2$ and

$$
D=\frac{a^2}{\pi(1-h_z^2+a^2h_z^2)^2},\quad
L(x)=\sqrt{a^2+(1-a^2)x^2},\quad G_1(x)=\frac{2x}{x+L(x)}.
$$

With base RGB $b$ and metal fraction $m$, the path uses
$F_0=0.04(1-m)+mb$, $k_d=0.96(1-m)b$ and
$F=F_0+(1-F_0)(1-\ell\cdot h)^5$. Its BRDF times cosine is

$$
T=k_d\mu/\pi + F\,\frac{D\mu}{2[\mu L(w)+w L(\mu)]}.
$$

This specular term uses height-correlated Smith geometry. The visible-normal
density $D G_1(w)(v\cdot h)/w$ times the reflection Jacobian
$1/(4v\cdot h)$ gives $p_r=D/[2(w+L(w))]$. With bars denoting RGB means,

$$
s=\bar F_0+(1-\bar F_0)(1-w)^5,\qquad
\rho=\mathrm{clamp}\left(\frac{s}{s+\bar k_d+10^{-8}},0.08,0.98\right),
\qquad p=(1-\rho)\mu/\pi+\rho p_r .
$$

Use this **mixture** PDF for either selected branch and for evaluating the
competing BSDF density at a light draw. Reflections below the horizon are
null outcomes. The upper-hemisphere density can integrate to less than one.

The unit response in `experiments/flux_eval.metal` uses separable Smith and
unit Fresnel, without diffuse,

$$
U=\frac{D G_1(w)G_1(\mu)}{4w}=p_r G_1(\mu).
$$

Use the expression on the right at grazing incidence. A frozen coefficient
$k_j$ can be scalar or RGB, e.g. $F_0$. All colors multiply componentwise.
Using directional Schlick, correlated geometry or visibility in the
subtraction alone would change the integral being estimated.

## Draws and cancellation

From the same epsilon-offset origin as `lathe_path.metal`, use each light's
axis $A_j$, $r_j=\min(0.999999,R_j/d_j)$ and full cap
$C_j=\{\ell:A_j\cdot\ell>\sqrt{1-r_j^2}\}$. Assume an exterior origin.
Then $\Omega_j=2\pi r_j^2/(1+\sqrt{1-r_j^2})$ and the light PDF is
$q_j=1/\Omega_j$ inside the cap and zero outside. Draw one $X_j$ per
light and **one shared** $Y$ from the BSDF. There is no light-selection
probability. A cap wholly below the horizon can be skipped. A clipped cap
keeps its full sampling area.

For emitter radiance $E_j$, define $K_j=E_j k_j$,
$I_j=\int_{C_j} U\,d\omega$ and $H_j=K_j U\,\mathbf{1}_{C_j}$.
On the cap the power weights and corresponding sample multipliers are

$$
w_{Lj}=\frac{1}{1+(p\Omega_j)^2},\qquad
w_{Bj}=\frac{(p\Omega_j)^2}{1+(p\Omega_j)^2},\qquad
M_{Lj}=\Omega_j w_{Lj},\quad
M_{Bj}=\frac{p\Omega_j^2}{1+(p\Omega_j)^2}.
$$

The last expression extends $w_{Bj}/p$ by zero at $p=0$. For the original
path result $P$, return the signed linear estimate

$$
P' = P+\sum_j\left[K_j\widehat I_j -
 H_j(X_j)M_{Lj}(X_j)-H_j(Y)M_{Bj}(Y)\right].
$$

For each light, multiplying the two subtractions by their respective
sampling densities gives

$$
\mathbb E[H_j(X_j)M_{Lj}(X_j)+H_j(Y)M_{Bj}(Y)\mid\text{vertex}]
=\int_{C_j}K_j U (w_{Lj}+w_{Bj})\,d\omega=K_j I_j.
$$

This uses the conditional marginal laws only. Correlation across lights
or between techniques can change variance. An overlapping cap contributes
its own subtraction for the same $Y$, even when another light is nearer.
The proof never assumes that the path's shadow query and nearest-emitter
logic agree. For a single light with a common visibility mask $V$, the
direct part alone has integrand $E_jVT$, and the sampled residual has
integrand $E_jVT-H_j$ on the cap. Hence a blocked sample can be negative.

## Placement and failure modes

1. Only at `bounce == 0` on a surface, freeze coefficients and eligibility
   before drawing directions. Compute the credits with the same view, axis,
   radius and roughness used by the sampled proxy. Preserve the original
   dimension assignments for every light and both BSDF random inputs.
2. Form both kinds of subtractions before shadow or continuation queries.
   For $Y$, test the forward ray against **every** enabled cap, without a
   geometry or nearest-hit distance. Use the incoming path weight (one here).
   Apply the BSDF correction before throughput update or early termination.
3. Run the usual visibility, direct addition, throughput and continuation
   logic. Retain the original next-hit emission MIS. Camera misses, camera
   light hits, sky and later vertices need no extra correction. Never clamp
   a negative sample or feed the residual back into the path weight.

Gating the BSDF debit on a visible hit leaves the error
$\int_{C_j}(1-V)K_jU w_{Bj}\,d\omega$. Gating both debits replaces
$w_{Bj}$ there by one. Dropping the BSDF debit entirely loses its whole
weighted integral. A deterministic per-vertex gate multiplying all three
terms is valid. Fitting or switching the coefficient using the current
draws can correlate it with the error and invalidate cancellation.

The loop intersects at depths 0 through 4, with scattering at 0 through 3.
At depth 4 light or sky can still be returned, but a surface stops before
sampling. Never add the full credit where a required draw is absent.
A variant with only a light draw needs a fresh partition (light weight one
for the proxy) or a disabled control. The identity preserves the existing
truncated estimator, including its small-throughput cutoff. It does not
recover missing bounces or correct unrelated bias.

With numerical flux the conditional mean shift is exactly
$\sum_j K_j(\widehat I_j-I_j)$ under the ideal sampling law. The angular
integration in `flux_eval` still requires finite height quadrature and uses
floating point and an output clamp. This systematic error survives averaging.
For unsupported inputs, disable the entire correction or define a consistent
proxy on both sides (the documented perceptual roughness range is 0.1 to 1).
Use identical cap support even near the radius clamp, where the original
next-hit code uses the physical sphere. Finite random shifts, floating-point
cap tests and nonlinear output processing are outside this identity.

## Scalar checks

`experiments/balance_identity.py` integrates in polar angle around the emitter
axis with the $\sin\theta$ Jacobian, splitting azimuth at quadrants and blocker
edges. The synthetic study uses XZ caps fully above or centered on the horizon.
`flux_boundary.gauss_legendre` supplies nodes only. The credit comes separately
from `flux_reference.integrate`, which integrates rings about the surface normal.
For each technique with sample value $Z$ and density $f$, the variance is
$\int f Z^2\,d\omega-(\int f Z\,d\omega)^2$. The study adds those variances
for independent draws, retaining zero outcomes outside the cap. A second
check at normal incidence integrates the uniform sampler coordinates directly,
including cosine and visible-normal branches mixed before centering.

For the red channel use $v=(-0.8,0,0.6)$, $A=(0.8,0,0.6)$, $r=0.55$,
roughness 0.5, base $(0.82,0.42,0.2)$, metal 0.85, radiance 1.7 and
$k=F_{0,r}=0.703$. The partial blocker covers azimuth 0.1 to 1.2 radians
from the uphill tangent toward $+Y$. Orders 20 and 28 agree within
$10^{-11}$ on the partial-case means and variances.

| Blocker | Direct integral | Original mean | Controlled mean | Original variance | Controlled variance |
|---|---:|---:|---:|---:|---:|
| Partial | 0.643883 | 0.643883 | 0.643883 | 0.181782 | 0.091724 |
| Full | 0 | 0 | 0 | 0 | 0.158453 |

In partial shadow, gating just the BSDF subtraction adds 0.068128 to the
mean. Gating just the light subtraction adds 0.090411. Gating both adds
0.158539, and omitting the entire BSDF subtraction adds 0.324795.
These are synthetic direct-light moments. The full path shares $Y$ with
indirect illumination, so its covariance, variance reduction and runtime
require separate evaluation.

Run `python -m pytest -q tests/test_balance_identity.py` from the repository root.
