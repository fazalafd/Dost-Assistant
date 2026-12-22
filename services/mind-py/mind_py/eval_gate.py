"""Offline skill-evolution holdout gate using paired permutation testing (p < 0.05)."""
from __future__ import annotations

import itertools
import random
from typing import Any


def paired_permutation_gate(
    baseline_scores: list[float],
    evolved_scores: list[float],
    alpha: float = 0.05,
    max_exact_n: int = 12,
    permutations: int = 2000,
    seed: int = 42,
) -> dict[str, Any]:
    """
    Checks whether an evolved SKILL.md achieves a statistically significant
    positive improvement over baseline on a fresh held-out dataset.
    """
    if len(baseline_scores) != len(evolved_scores) or len(baseline_scores) == 0:
        raise ValueError("baseline_scores and evolved_scores must be equal-length and non-empty")

    diffs = [float(e) - float(b) for b, e in zip(baseline_scores, evolved_scores)]
    n = len(diffs)
    observed = sum(diffs) / n

    if observed <= 0:
        return {
            "improved": False,
            "mean_gain": round(observed, 4),
            "p_value": 1.0,
            "n": n,
            "method": "non_positive",
        }

    # Exact sign-flip permutation test for small holdouts; seeded MC otherwise
    if n <= max_exact_n:
        exceed = 0
        total = 0
        for signs in itertools.product((-1.0, 1.0), repeat=n):
            stat = sum(s * d for s, d in zip(signs, diffs)) / n
            if stat >= observed - 1e-12:
                exceed += 1
            total += 1
        p_value = exceed / total
        method = "exact"
    else:
        rng = random.Random(seed)
        exceed = 0
        for _ in range(permutations):
            stat = sum((1.0 if rng.random() >= 0.5 else -1.0) * d for d in diffs) / n
            if stat >= observed - 1e-12:
                exceed += 1
        p_value = (exceed + 1) / (permutations + 1)
        method = "monte_carlo"

    return {
        "improved": bool(p_value < alpha),
        "mean_gain": round(observed, 4),
        "p_value": round(p_value, 4),
        "n": n,
        "method": method,
    }
