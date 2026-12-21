# Issue 66 · What `diskLobe` integrates

**The planar integral is exact.** The shader's angular approximation can fail even
for an unoccluded, small light. At an 80° view, two light axes each 5° from
the mirror give the same estimate, yet the GGX responses differ by 38.3×.
The distinction matters when diagnosing a highlight that moves or changes
brightness near a silhouette.

## Derivation by boundary flux

Let the disk have center $(d,0)$ and radius $r$, with $r,d\ge0$ and $a>0$.
The planar density and a vector field with that divergence are

$$
K(x)=\frac{a^2}{\pi(a^2+|x|^2)^2},\qquad
F(x)=\frac{x}{2\pi(a^2+|x|^2)}.
$$

Indeed, differentiating gives $\nabla\cdot F=(2/B-2|x|^2/B^2)/(2\pi)$
with $B=a^2+|x|^2$. On the circle $x=(d,0)+r(\cos t,\sin t)$ the outward
normal is $(\cos t,\sin t)$. The divergence theorem gives

$$
I=\int_{\rm disk}K\,dA
=\frac1{2\pi}\int_0^{2\pi}\frac{r^2+rd\cos t}{A+C\cos t}\,dt
=\frac12+\frac{u}{4\pi}\int_0^{2\pi}\frac{dt}{A+C\cos t},
$$

where $A=a^2+r^2+d^2$, $C=2rd$ and $u=r^2-d^2-a^2$.
Since $A>|C|$, substituting $z=\tan(t/2)$ on the two semicircles gives
$\int_{-\infty}^{\infty}2\,dz/[(A+C)+(A-C)z^2]=2\pi/\sqrt{A^2-C^2}$.
Define $v=4r^2a^2$ and $T=\sqrt{A^2-C^2}=\sqrt{u^2+v}$. Thus

$$
I=\tfrac12(1+u/T)
=\frac{v}{2T(T-u)}\quad\text{when }u<0.
$$

The last form uses $(T+u)(T-u)=v$ to avoid cancellation. For
$(r,d,a)=(10^{-10},2,0.02)$ the direct sum rounds to zero in binary64,
while the rationalized form retains about $2.50\times10^{-25}$.
At $d=0$ the answer is $r^2/(r^2+a^2)$, tending to one as the disk grows.
As $a\to0^+$ with $r>0$, the mass tends to one inside, zero outside and
one half on the rim. Zero width itself is outside the formula's domain.

### Independent planar check

`planar_reference` casts rays from the peak. Between radial distances $p,q$
the mass per unit azimuth is $[P(q)-P(p)]/(2\pi)$ with
$P(s)=s^2/(a^2+s^2)$, by integrating $sK(s)$. The code pairs opposite
rays inside the disk. Outside it, the two intersections have product
$d^2-r^2$. Substituting $\sin\phi=(r/d)\cos t$ for ray azimuth gives
half-chord $h=r\sin t$, midpoint $m=\sqrt{d^2-r^2+h^2}$ and
$|d\phi/dt|=h/m$. Factoring $q^2-p^2=4mh$ avoids subtracting close CDFs.
Gauss–Legendre integration over angle with smaller panels near tangency
completes the check independently of the boundary formula.

The 84 combinations in `test_planar_mass` span $r=10^{-9}$ to $0.75$,
$d/r=0$ to $10$ including $1\pm10^{-6}$, and $a/r=10^{-6}$ to $10$.
Maximum absolute and relative discrepancies were $1.06\times10^{-11}$
and $7.19\times10^{-11}$ (rounded up). Doubling the angular order from
24 to 48 changed the reference by less than $10^{-15}$ relative on this grid.
These are binary64 checks of the transcribed algebra. Metal float rounding,
fast math and underflow were not measured.

## Spherical light comparison

Consider a surface point outside a sphere of radius $R$ at center distance
$D_c$. Assume uniform unit emitted radiance, no intervening objects, unit
Fresnel and single scattering. This isolates direct specular response before
tone mapping. For unit normal $N$, outgoing view $V$, mirror $M$, light
axis $B$ and cap half-angle $\beta$, the shader uses

$$
r=R/D_c=\sin\beta,\quad d=|B-M|=2\sin(\delta/2),\quad
\delta=\angle(B,M),\quad \alpha=\mathrm{rough}^2,\quad a=2\alpha.
$$

All examples are below the radius clamp. The one sampled light ray gates
the entire specular term. With uniform projected disk sampling, its density
is $(B\cdot L)/(\pi r^2)$ per steradian on the cap. The expected shader
value is therefore $I$ times the integral of this density over the visible
cap $S=\{L:B\cdot L\ge\cos\beta,\ N\cdot L>0\}$. This accounts for the
horizon test even when the center is below the horizon.

There is a second, independent approximation in the recorded Disk diffuse
term. For light direction $L$, the shader uses $r^2 (N\cdot L)_+$ with the
projected samples above. The inverse-density weight should also divide by
$B\cdot L$. For an unblocked normal-facing light the expected value of the
recorded term is
$2[1-(1-r^2)^{3/2}]/3$, from integrating $\sqrt{1-t}$ over $t\in[0,r^2]$.
The physical diffuse result is $r^2$. For $r=0.8$ the recorded model gives
0.52267 instead of 0.64, an 18.33% underestimate. Repeating samples will
preserve that bias. Path samples uniform solid angle with explicit weights.

For the reference let $H=(V+L)/|V+L|$, $\mu_X=N\cdot X$ and use isotropic
GGX with separable Smith masking and shadowing. The incident cosine cancels
the BRDF's $\mu_L$ denominator, giving

$$
J=\int_S \frac{D(H)G_1(\mu_V)G_1(\mu_L)}{4\mu_V}\,d\omega_L,
\qquad D(H)=\frac{\alpha^2}{\pi[1-\mu_H^2+\alpha^2\mu_H^2]^2},
\qquad G_1(m)=\frac{2m}{m+\sqrt{m^2+\alpha^2(1-m^2)}}.
$$

`sphere_reference` integrates in polar rings about $B$ using
$d\omega=\sin\theta\,d\theta\,d\phi$. It splits at horizon tangency and
clips each ring in azimuth. For coplanar cases it folds symmetric halves
and clusters nodes toward the normal-facing meridian. The unmasked column
sets both $G_1$ factors to one and keeps horizon clipping. Orders 48 and 96
agree within $10^{-9}$ relative for both integrals and acceptance on these
cases. Other configurations can require further refinement, especially
a narrow peak away from the quadrature nodes.

### Analytic cross-check at normal view

When $V=N$, write $x=2L_{xy}/(1+L_z)$, taking $N$ along $+z$.
This is twice the half-vector slope. With $b=|x|^2/4$,
$L=(x,1-b)/(1+b)$, $d\omega=d^2x/(1+b)^2$ and $\mu_H^2=1/(1+b)$.
Substitution gives $D(H)d\omega/4=K(x)d^2x$ for $a=2\alpha$.
For a fully above-horizon cap the inequality $B\cdot L\ge\cos\beta$
becomes a disk by completing the square. Its exact radius and offset are

$$
r_* = \frac{2\sin\beta}{\cos\delta+\cos\beta},\qquad
d_* = \frac{2\sin\delta}{\cos\delta+\cos\beta}.
$$

All six normal-view unmasked integrals agree with this transformed disk to
$10^{-9}$ relative. For the centered roughness-one case $D=1/\pi$ and the
masked integral also simplifies to $1-c-\log(2/(1+c))$, $c=\cos\beta$.

### Results and failure modes

Angles are degrees. View and axis tilts are measured from $N$. Axis azimuth
is measured from the mirror meridian and is zero except for **across**
(5.077183°). Error is $(\text{estimate}-J)/J$. The JSON includes signed
differences in radiance units and the raw disk value.

| Case | View | Axis tilt | r | rough | Expected shader | Unmasked | GGX J | Error |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| tiny | 0 | 0 | 1e-6 | .1 | 2.50e-9 | 2.50e-9 | 2.50e-9 | ≈0% |
| narrow | 0 | 0 | .03 | .1 | .692308 | .692404 | .692404 | −0.014% |
| rim | 0 | 30 | .5 | .1 | .161979 | .491341 | .491341 | −67.0% |
| wide cap | 0 | 0 | .8 | .5 | .719101 | .800000 | .795920 | −9.65% |
| off axis | 0 | 55 | .25 | .5 | .013840 | .015454 | .014998 | −7.72% |
| rough | 0 | 0 | .8 | 1 | .137931 | .200000 | .176856 | −22.0% |
| oblique | 60 | 60 | .05 | .3 | .071633 | .130210 | .128645 | −44.3% |
| grazing | 85 | 85 | .01 | .3 | .003077 | .029852 | .020127 | −84.7% |
| along | 80 | 75 | .02 | .3 | .008061 | .042427 | .038895 | −79.3% |
| across | 80 | 80 | .02 | .3 | .008061 | .001143 | .001015 | +694% |
| above | 85 | 86 | .12 | .5 | .046059 | .188687 | .048592 | −5.21% |
| horizon | 85 | 90 | .12 | .5 | .025804 | .099683 | .018758 | +37.6% |
| below | 85 | 94 | .12 | .5 | .007006 | .031600 | .002824 | +148% |

* **Curvature and rim placement.** Small angles near normal incidence make
  $r_*,d_*$ close to the shader inputs. At the true rim $\delta=\beta=30°$,
  $r_*=d_*$, but the shader has $d=0.517638>r=0.5$. That displacement is
  almost a full width $a=0.02$. As width shrinks, the estimate tends to zero
  while the unmasked reference tends to one half.
* **Grazing anisotropy.** Linearizing $L=2(V\cdot H)H-V$ about $H=N$
  maps a unit half-vector tilt to angular displacement 2 in the view plane
  and $2\mu_V$ across it. A circular lobe misses that compression and the
  associated peak height. For a vanishing centered cap at fixed positive
  $\mu_V$, $J/I\to G_1(\mu_V)^2/\mu_V$. Shrinking the light alone cannot
  remove the bias. The +694% example has a signed error of only +0.00705
  in unit-radiance terms.
* **Horizon and masking.** Above, horizon and below accept about 84.75%,
  50% and 15.25% of projected samples. Multiplying by that fraction cannot
  track which part of the lobe remains visible or how strongly Smith
  suppresses it. The small error for **above** includes compensating effects.

These are selected diagnostic cases. They do not bound scene error or
measure material Fresnel, external occlusion, multiple scattering, indirect
light, sampling variance or rendered image quality.

## Reproduce from the repository root

```sh
VENV=/Users/aviral/Documents/Codex/Leonardo/.venv/bin
"$VENV/python" -B experiments/lathe_disc.py
"$VENV/python" -B -m pytest -q -p no:cacheprovider tests/test_lathe_disc.py
"$VENV/ruff" check --no-cache experiments/lathe_disc.py tests/test_lathe_disc.py
```
