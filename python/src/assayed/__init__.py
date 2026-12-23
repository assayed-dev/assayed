"""Wilson score confidence intervals for measured success rates."""

from math import sqrt
from statistics import NormalDist

__all__ = ["wilson_interval", "__version__"]
__version__ = "0.1.0"


def wilson_interval(successes: int, trials: int, confidence: float = 0.95) -> tuple[float, float]:
    """Return the Wilson score interval (low, high) for a binomial proportion.

    successes: number of successful trials, 0 <= successes <= trials.
    trials: number of trials, at least 1.
    confidence: two-sided confidence level, strictly between 0 and 1.

    The Wilson interval (Wilson, 1927) stays inside [0, 1] and behaves well
    for small samples and for rates near 0 or 1, where the normal
    approximation interval does not.
    """
    if isinstance(successes, bool) or isinstance(trials, bool):
        raise TypeError("successes and trials must be integers")
    if not isinstance(successes, int) or not isinstance(trials, int):
        raise TypeError("successes and trials must be integers")
    if trials < 1:
        raise ValueError("trials must be at least 1")
    if not 0 <= successes <= trials:
        raise ValueError("successes must be between 0 and trials")
    if not 0 < confidence < 1:
        raise ValueError("confidence must be strictly between 0 and 1")

    z = NormalDist().inv_cdf(0.5 + confidence / 2)
    n = trials
    p = successes / n
    z2 = z * z
    denominator = 1 + z2 / n
    centre = (p + z2 / (2 * n)) / denominator
    half_width = z * sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominator

    low = 0.0 if successes == 0 else max(0.0, centre - half_width)
    high = 1.0 if successes == trials else min(1.0, centre + half_width)
    return low, high
