# GGX slope mass by boundary flux

`experiments.flux_boundary.mass(v, axis, radius, rough, order=16)` returns
the probability mass of slopes that reflect the view into the visible part
of the spherical light. Both directions are unit vectors pointing away from
the surface, $N=(0,0,1)$, $w=v_z>0$, $r=R/d\in[0,1]$ and
$a=\mathrm{rough}^2$ with roughness in $[0.1,1]$. The light satisfies
$\ell\cdot\mathrm{axis}\ge c=\sqrt{1-r^2}$ and $\ell_z>0$.

This quantity omits masking, shadowing, Fresnel and radiance. Even for the
entire upper hemisphere the mass can be less than one. Slopes reflecting
below the horizon stay outside the integral.

## Exact change of variables

Write $b=v+\ell$, $m=b_{xy}/b_z$. Since $b_z>0$, the half vector is
$h=(m_x,m_y,1)/\sqrt{1+|m|^2}$ and the inverse is
$\ell=2(v\cdot h)h-v$. The map is one-to-one and preserves orientation.
Indeed $d\omega_\ell=4(v\cdot h)d\omega_h$ and
$d\omega_h=h_z^3\,d^2m$, so

$$
\frac{d^2m}{d\omega_\ell}=\frac{1+v\cdot\ell}{(w+\ell_z)^3}>0.
$$

The planar divergence of $F=m/[2\pi(a^2+|m|^2)]$ is the normalized GGX
slope density $a^2/[\pi(a^2+|m|^2)^2]$. Green's theorem gives the mass
for the positively oriented boundary. Put $H=(b_x,b_y,a b_z)$. Then

$$
M=\frac1{2\pi}\oint\frac{m_x\,dm_y-m_y\,dm_x}{a^2+|m|^2}
 =\frac1{2\pi}\oint\frac{H_x\,dH_y-H_y\,dH_x}{H\cdot H}.
$$

Any smooth positive rescaling of $H$ cancels. This avoids large slope
coordinates at grazing angles. There is no singularity or winding correction
at $m=0$.

## Oriented arcs

Rotate about $N$ so the axis is $(s,0,z)$ with $s\ge0$ and the rotated
view is $(x,y,w)$. At a pole choose $y=0$. The rim runs in increasing $t$,

$$
\ell(t)=(cs-rz\cos t,-r\sin t,cz+rs\cos t).
$$

For $r=0$ or $z\le-r$ the area vanishes. For $z\ge r$ use the whole rim.
Otherwise take $-T\le t\le T$ and close the contour on the horizon with
$\ell=(\cos u,\sin u,0)$, $-\beta\le u\le\beta$. With
$\delta=\sqrt{r^2-z^2}=\sqrt{s^2-c^2}$,

$$
(\cos T,\sin T)=\frac{(-cz,\delta)}{rs},\qquad
(\cos\beta,\sin\beta)=\frac{(c,\delta)}{s}.
$$

The rim ends at azimuth $-\beta$. Both arcs keep the visible patch on
their left. Near a pole the second expression for $\delta$ uses the
better resolved components. When $v$ and $\ell$ almost cancel, the
implementation recovers one component of $b$ from
$(\ell-v)\cdot b=0$.

## Horizon primitive

Set $p=\sqrt{x^2+y^2}$, $L=\operatorname{hypot}(1-p,aw)$,
$U=\operatorname{hypot}(1+p,aw)$ and use $1-p=w^2/(1+p)$. Along the
horizon $D=H\cdot H=1+p^2+a^2w^2+2(x\cos u+y\sin u)$. The numerator
per radian is $[D+(1-a^2)w^2]/2$. Integrating $1/D$ by the tangent
half-angle substitution yields the horizon contribution to $2\pi M$,

$$
\beta+\frac{(1-a^2)w^2}{LU}
\operatorname{atan2}\left(LU\sin\beta,\,
L^2\cos\beta+2(p\cos\beta+x)\right).
$$

The nonnegative sine selects the continuous angle even when the interval
straddles the minimum of $D$. For the full upper hemisphere the mass is
$(1+k/\sqrt{k^2+4a^2})/2$ with $k=(1-a^2)w$.

## Rim quadrature

The geometry is exact. Only the rim integral uses numerical quadrature.
Split at multiples of $\pi/2$. For a piece $[t_0,t_0+2\eta]$, use a
homogeneous quadratic Bézier curve with controls

$$
P=H(t_0),\quad Q=\cos\eta\,P+\sin\eta\,H'(t_0),\quad
R=H(t_0+2\eta).
$$

In the parameter $u\in[0,1]$ the curve is
$(1-u)^2P+2u(1-u)Q+u^2R$. This is the rational circle representation
with its common denominator dropped. Divide the three controls by
$|P|,\sqrt{|P||R|},|R|$ respectively. This rescales $u/(1-u)$ by
$\sqrt{|P|/|R|}$ and multiplies the curve by a common positive factor.
It places more samples near a small endpoint.

With $t=2u-1$ write the resulting polynomial as $A+Bt+Ct^2$. Its
numerator is quadratic and the denominator has unit endpoint values,

$$
D(t)=d_0+(1-d_0)t^2+d_1t(1-t^2)-d_4t^2(1-t^2),
\quad d_0=A\cdot A,\quad d_1=2A\cdot B,\quad d_4=C\cdot C.
$$

To avoid missing a narrow peak between nodes, check the denominator
before sampling. Its constant Chebyshev coefficient is
$K=(1+d_0)/2-d_4/8$. The other terms are
$(1-d_0)T_2/2+d_1(T_1-T_3)/4+d_4T_4/8$.
On the Bernstein ellipse of parameter $\rho=2.5$,
$|T_j|\le(\rho^j+\rho^{-j})/2$. Rounding the bounds upward gives the
acceptance test

$$
1.65|d_0-1|+2.33|d_1|+2.45d_4\le K.
$$

This keeps denominator zeros away from the integration interval. On failure
bisect by de Casteljau subdivision and rebalance each child. On success
apply Gauss–Legendre on $[-1,1]$ with the requested order, combining
opposite nodes algebraically. The cached `gauss_legendre(order)` helper
exposes ordinary node and weight pairs for reuse.

## Checks and limits

Run `python -m pytest -q tests/test_flux_boundary.py`. The tests include

- A separate two-dimensional light-space integral using
  $D_{\rm GGX}(h)h_z/[4(v\cdot h)]$ against $d\ell_z\,d\phi$, checking
  convergence at two orders for whole, clipped, nearly hidden and small caps.
- The centered disk CDF $q^2/(a^2+q^2)$, $q=r/(1+c)$, and the displaced
  circular disk for a polar light. For the latter, set $b=a(w+c)$ and
  integrate the circular rim to get
  $[1+(r^2-p^2-b^2)/\sqrt{((r-p)^2+b^2)((r+p)^2+b^2)}]/2$.
- Hemisphere partitions, symmetry, rotations, tangencies, empty regions,
  near-pole clipping, grazing glints and Gauss polynomial moments. A vertical
  rim with $v=(-c,0,r)$ and axis $(1,0,0)$ has $H_x=0$ along the rim,
  isolating the horizon contribution.

All 33 focused tests passed. The largest absolute difference between order
16 boundary flux and the 48 by 48 light-space rule in the six comparison
cases was $3.17\times10^{-13}$ (rounded up). This measures agreement on
those cases. The light-space rule also has quadrature and rounding error.

Order is per accepted piece. Work increases near sharp glints. The ellipse
check controls pole proximity without certifying an absolute error for
every input. Unit lengths are assumed. Binary64 precision limits the
resolution of nearly coincident directions, and signed arc cancellation
can cost relative accuracy for very small masses. The result is clamped
to $[0,1]$ after summing. Lower orders trade accuracy for speed.
