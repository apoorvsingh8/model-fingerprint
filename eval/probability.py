"""Compare censored token probabilities on a common byte partition.

Pooling all unshared and unreported outcomes into OTHER gives a coarsening
lower bound on Jensen-Shannon divergence only for compatible partitions.
The caller verifies vocabulary compatibility and matching prompt, prefix,
and sampling parameters. The result measures neither identity nor confidence.
"""

import math


def _distribution(rows):
    if rows is None:
        return {}
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("invalid input")

    probabilities = {}
    for row in rows:
        if not isinstance(row, tuple) or len(row) != 2:
            raise ValueError("invalid input")
        token, logp = row
        if (
            not isinstance(token, bytes)
            or not 1 <= len(token) <= 4096
            or token in probabilities
            or not isinstance(logp, float)
            or not math.isfinite(logp)
            or logp > 0.0
        ):
            raise ValueError("invalid input")
        probabilities[token] = math.exp(logp)

    total = math.fsum(probabilities.values())
    if total > 1.0 + 1e-6:
        raise ValueError("invalid input")
    if total > 1.0:
        return {token: p / total for token, p in probabilities.items()}
    return probabilities


def _js_twice(p, q):
    """Twice the category contribution in bits, deferring the half weight."""
    if p == q:
        return 0.0
    if p == 0.0 or q == 0.0:
        return max(p, q)

    total = p + q
    delta = abs(p - q) / total
    if delta < 0.01:
        # (1+d) ln(1+d) + (1-d) ln(1-d) has only even powers.
        square = delta * delta
        factor = 1.0 + square * (
            1.0 / 6.0 + square * (1.0 / 15.0 + square / 28.0)
        )
        return total * (0.5 / math.log(2.0) * square * factor)

    return math.fsum((
        p * math.log2((2.0 * p) / total),
        q * math.log2((2.0 * q) / total),
    ))


def compare(left, right, *, compatible):
    """Return the coarsened divergence and shared masses when informative."""
    if type(compatible) is not bool:
        raise ValueError("invalid input")
    left_probs = _distribution(left)
    right_probs = _distribution(right)
    if not compatible:
        return None

    shared = left_probs.keys() & right_probs.keys()
    if not shared:
        return None

    left_values = [left_probs[token] for token in shared]
    right_values = [right_probs[token] for token in shared]
    left_mass = min(1.0, math.fsum(left_values))
    right_mass = min(1.0, math.fsum(right_values))
    if left_mass == 0.0 or right_mass == 0.0:
        return None

    # Sum the complement directly to retain small tails near unit mass.
    left_other = max(0.0, -math.fsum([-1.0, *left_values]))
    right_other = max(0.0, -math.fsum([-1.0, *right_values]))
    if len(shared) == 1 and left_other == right_other == 0.0:
        return None

    terms = [_js_twice(left_other, right_other)]
    terms.extend(_js_twice(p, q) for p, q in zip(left_values, right_values))
    return {
        "js_bits": min(1.0, max(0.0, 0.5 * math.fsum(terms))),
        "shared": len(shared),
        "left_mass": left_mass,
        "right_mass": right_mass,
    }
