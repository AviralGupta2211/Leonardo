"""Exact scalar oracle for finite opaque trajectories. Run once per color channel.

Fix the untruncated sequence of sampled directions. D and G include the material
and cosine, and P is the original mixture density even when a count is exhausted.
The coefficient of x**d y**g in the product of (D*x + G*y)/P collects histories
with d diffuse and g glossy events. Counts only increase, so terms exceeding the
limits can be dropped after every multiplication.

At depth k a lamp hit or sky miss receives all extensions of the eligible k-1
prefix. Shading another surface requires eligibility through k. Its local direct
term includes the full response toward the light, with its own visibility and MIS
factors. All terms for a fixed geometric path share the same future proposals and
lighting. The polynomial identity is deterministic. The conditional interpretation
below additionally assumes a factorized sampling law. Neither establishes that any
specific renderer implements this model.

The two-state recurrence uses nonnegative products and additions. Subtracting rejected
energy from a large total can erase a small survivor. Even the nonnegative form can
underflow or overflow in finite precision. Fractions here preserve exact inputs at
greater cost and do not model GPU rounding. No epsilon culls a nonzero history.
"""

import json
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from math import prod
from typing import NamedTuple

ZERO = Fraction(0)
ONE = Fraction(1)
MAX_DEPTH = 3
Counts = tuple[int, int]


def _value(value: float | Fraction) -> Fraction:
    if type(value) not in (int, float, Fraction) or not 0 <= value < float("inf"):
        raise ValueError("Expected a finite nonnegative scalar")
    return Fraction(value)


@dataclass(frozen=True)
class Step:
    """Two complete cosine-weighted responses and the marginal density at one direction.

    A blocked connection to the intended endpoint has D = G = 0. A shadow on a
    separately sampled light instead zeros only that direct lighting term.
    """

    diffuse: Fraction
    glossy: Fraction
    pdf: Fraction

    def __post_init__(self):
        for name in ("diffuse", "glossy", "pdf"):
            object.__setattr__(self, name, _value(getattr(self, name)))
        if not self.pdf:
            raise ValueError("A sampled direction must have positive mixture density")

    @property
    def total(self) -> Fraction:
        return (self.diffuse + self.glossy) / self.pdf


@dataclass(frozen=True)
class Material:
    """Independent per-channel weights multiplying the two cosine-weighted shapes."""

    diffuse_albedo: Fraction
    glossy_albedo: Fraction

    def __post_init__(self):
        object.__setattr__(self, "diffuse_albedo", _value(self.diffuse_albedo))
        object.__setattr__(self, "glossy_albedo", _value(self.glossy_albedo))

    def response(self, diffuse_cos, glossy_cos, pdf) -> Step:
        """Apply both tints once. The supplied original PDF may depend on the material."""
        return Step(
            self.diffuse_albedo * _value(diffuse_cos), self.glossy_albedo * _value(glossy_cos), pdf
        )


@dataclass(frozen=True)
class Prefix:
    """Nonzero eligible (diffuse, glossy) coefficients and the pre-cut terminal weight."""

    coefficients: dict[Counts, Fraction]
    terminal: Fraction

    @property
    def surface(self) -> Fraction:
        return sum(self.coefficients.values(), ZERO)

    def arrive(self, step: Step) -> Fraction:
        """Weight for a lamp or sky on the next ray, even from the last shaded surface."""
        return self.surface * step.total


def _root(steps):
    if len(steps) > MAX_DEPTH:
        raise ValueError("At most three surface steps")
    return Prefix({(0, 0): ONE}, ONE)


def polynomial(steps: Sequence[Step], *, diffuse_limit=1, glossy_limit=2) -> list[Prefix]:
    """Multiply a sparse count polynomial, discarding out-of-budget monomials."""
    if any(type(n) is not int or n < 0 for n in (diffuse_limit, glossy_limit)):
        raise ValueError("Expected nonnegative integer count limits")
    out = [_root(steps)]
    for step in steps:
        current = out[-1]
        terms = {}
        for (d, g), weight in current.coefficients.items():
            for i, j, response in ((1, 0, step.diffuse), (0, 1, step.glossy)):
                key = d + i, g + j
                if response and key[0] <= diffuse_limit and key[1] <= glossy_limit:
                    terms[key] = terms.get(key, ZERO) + weight * response / step.pdf
        out.append(Prefix(terms, current.arrive(step)))
    return out


def brute_force(steps: Sequence[Step]) -> list[Prefix]:
    """Re-expand each prefix independently, including its final unrestricted light event."""
    out = [_root(steps)]
    for k in range(1, len(steps) + 1):
        path = steps[:k]
        denominator = prod(s.pdf for s in path)
        terms, terminal = {}, ZERO
        for labels in product("DG", repeat=k):
            before = labels[:-1]
            if before.count("D") > 1 or before.count("G") > 2:
                continue
            weight = (
                prod(
                    s.diffuse if label == "D" else s.glossy
                    for s, label in zip(path, labels, strict=True)
                )
                / denominator
            )
            terminal += weight
            d, g = labels.count("D"), labels.count("G")
            if d <= 1 and g <= 2 and weight:
                terms[d, g] = terms.get((d, g), ZERO) + weight
        out.append(Prefix(terms, terminal))
    return out


def opaque(steps: Sequence[Step]) -> list[Prefix]:
    """Keep only U_k for (0, k) and V_k for (1, k-1), starting at U=1 and V=0.

    V can extend only by glossy scattering. U can supply either lobe, but its
    glossy extension survives as a new surface only through depth two.
    """
    out = [_root(steps)]
    pure, one_diffuse = ONE, ZERO
    for k, step in enumerate(steps, 1):
        d, g = step.diffuse / step.pdf, step.glossy / step.pdf
        terminal = (pure + one_diffuse) * (d + g)
        one_diffuse = one_diffuse * g + pure * d
        pure = pure * g if k <= 2 else ZERO
        terms = {}
        if pure:
            terms[0, k] = pure
        if one_diffuse:
            terms[1, k - 1] = one_diffuse
        out.append(Prefix(terms, terminal))
    return out


def conditional(
    steps: Sequence[Step],
    joint_pdf: Sequence[tuple[Fraction, Fraction]],
    *,
    carry_mixture: bool = False,
) -> list[Prefix]:
    """Average a sampled-label estimator over its conditional label histories.

    Inputs are joint densities m_l = Pr(propose l) * p_l(direction), summing to P.
    Assume each proposal is drawn afresh given the earlier directions and material
    state, with no feedback from the earlier labels. Then the joint path density
    is a product of m_l factors, and the marginal is a product of P factors.
    Conditioning on directions gives the product of m_l / P over the chosen labels.
    For a supported response F_l the joint estimator uses F_l / m_l. Multiplication
    by its posterior gives F_l / P. Taking products and summing permitted histories
    gives exactly the count polynomial. A terminal hit tests only the earlier labels.

    carry_mixture deliberately substitutes (D+G)/P for F_l/m_l. Its expected term
    for l is m_l*(D+G)/P**2. Truncating by label then generally changes the sum.
    The joint estimator needs per-lobe support. The polynomial needs only total support.
    """
    root = _root(steps)
    if len(steps) != len(joint_pdf):
        raise ValueError("One proposal pair per step is required")
    pairs = []
    for s, (md, mg) in zip(steps, joint_pdf, strict=True):
        md, mg = _value(md), _value(mg)
        if md + mg != s.pdf:
            raise ValueError("Joint densities must sum to the original mixture PDF")
        if not carry_mixture and ((s.diffuse and not md) or (s.glossy and not mg)):
            raise ValueError("Missing proposal support for a nonzero response")
        pairs.append((md, mg))

    # Average complete label sequences, marginalizing even the unused suffix at a cutoff.
    terms = [{} for _ in steps]
    terminal = [ZERO for _ in steps]
    for word in product((0, 1), repeat=len(steps)):
        mass = prod(pairs[i][label] / steps[i].pdf for i, label in enumerate(word))
        if not mass:
            continue
        d = g = 0
        weight = mass
        for i, label in enumerate(word):
            s = steps[i]
            chosen = (s.diffuse, s.glossy)[label]
            weight *= s.total if carry_mixture else chosen / pairs[i][label]
            terminal[i] += weight
            d += 1 - label
            g += label
            if d > 1 or g > 2 or not weight:
                break
            terms[i][d, g] = terms[i].get((d, g), ZERO) + weight
    return [root] + [Prefix(c, t) for c, t in zip(terms, terminal, strict=True)]


class Lighting(NamedTuple):
    """Local direct, terminal lamp and terminal sky terms in one channel."""

    direct: Fraction = ZERO
    lamp: Fraction = ZERO
    sky: Fraction = ZERO


def radiance(prefixes: Sequence[Prefix], lights: Sequence[Lighting]) -> Lighting:
    """Weight illumination at each depth, including depth zero.

    Direct includes both local lobes toward the sampled light. Supply visibility,
    intensities, light sampling factors and MIS in the lighting terms. Zero any
    blocked or inapplicable term, and end a path at its miss. The three totals
    stay separate so a terminal error cannot hide behind a direct contribution.
    """
    direct = lamp = sky = ZERO
    for prefix, light in zip(prefixes, lights, strict=True):
        direct += prefix.surface * _value(light.direct)
        lamp += prefix.terminal * _value(light.lamp)
        sky += prefix.terminal * _value(light.sky)
    return Lighting(direct, lamp, sky)


def counterexamples() -> list[dict]:
    """One possible direction, two equally probable proposals, three identical steps."""
    examples = []
    for d in (Fraction(1, 4), Fraction(3, 4)):
        steps = [Step(d, 1 - d, 1)] * 3
        pairs = [(Fraction(1, 2), Fraction(1, 2))] * 3
        exact = brute_force(steps)
        wrong = conditional(steps, pairs, carry_mixture=True)
        examples.append(
            {
                "D": str(d),
                "G": str(1 - d),
                "P": "1",
                "proposal_posterior": ["1/2", "1/2"],
                "surface_2": str(exact[2].surface),
                "carried_surface_2": str(wrong[2].surface),
                "terminal_3": str(exact[3].terminal),
                "carried_terminal_3": str(wrong[3].terminal),
            }
        )
    return examples


def summary() -> dict:
    """Run a finite deterministic cross-check. Only the reported cases are tested."""
    choices = (
        Step(1, 0, 1),
        Step(0, 1, 1),
        Step(0, 0, 1),
        Step(Fraction(2, 7), Fraction(1, 6), Fraction(5, 7)),
        Step(1, Fraction(1, 2**90), 1),
    )
    checked = 0
    for path in product(choices, repeat=MAX_DEPTH):
        pairs = [(s.pdf / 3, s.pdf * 2 / 3) for s in path]
        if not polynomial(path) == brute_force(path) == opaque(path) == conditional(path, pairs):
            raise ArithmeticError("Disagreement on a finite trajectory")
        checked += 1
    return {
        "schema": "lobe-oracle/1",
        "limits": {"total": MAX_DEPTH, "diffuse": 1, "glossy": 2},
        "trajectories": checked,
        "prefix_checks": checked * (MAX_DEPTH + 1),
        "counterexamples": counterexamples(),
    }


if __name__ == "__main__":
    print(json.dumps(summary(), sort_keys=True, separators=(",", ":"), allow_nan=False))
