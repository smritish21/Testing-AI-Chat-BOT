"""Reliability statistics."""
from __future__ import annotations

from math import comb, sqrt


def pass_hat_k(n: int, c: int, k: int) -> float:
    """Unbiased estimate of the chance that ALL of k fresh runs succeed, from c successes in n runs
    (the pass^k metric from tau-bench). pass^1 is the plain success rate."""
    if k > n:
        raise ValueError(f"need at least k={k} runs, got n={n}")
    return comb(c, k) / comb(n, k)


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% confidence interval for a success rate (ABC R.10: report statistical significance)."""
    if n == 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z**2 / n
    centre = (p + z**2 / (2 * n)) / denom
    half = z * sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))
