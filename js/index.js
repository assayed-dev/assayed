// Wilson score confidence intervals for measured success rates.

// Inverse of the standard normal cumulative distribution function.
// Acklam's rational approximation (relative error below 1.2e-9), ample for
// confidence levels.
/**
 * @param {number} p
 * @returns {number}
 */
function inverseNormalCdf(p) {
  const a = [-3.969683028665376e1, 2.209460984245205e2, -2.759285104469687e2,
    1.38357751867269e2, -3.066479806614716e1, 2.506628277459239];
  const b = [-5.447609879822406e1, 1.615858368580409e2, -1.556989798598866e2,
    6.680131188771972e1, -1.328068155288572e1];
  const c = [-7.784894002430293e-3, -3.223964580411365e-1, -2.400758277161838,
    -2.549732539343734, 4.374664141464968, 2.938163982698783];
  const d = [7.784695709041462e-3, 3.224671290700398e-1, 2.445134137142996,
    3.754408661907416];
  const pLow = 0.02425;
  let x;
  if (p < pLow) {
    const q = Math.sqrt(-2 * Math.log(p));
    x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
      ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  } else if (p <= 1 - pLow) {
    const q = p - 0.5;
    const r = q * q;
    x = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q /
      (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1);
  } else {
    const q = Math.sqrt(-2 * Math.log(1 - p));
    x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) /
      ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1);
  }
  return x;
}


/**
 * Return the Wilson score interval [low, high] for a binomial proportion.
 * @param {number} successes integer, 0 <= successes <= trials
 * @param {number} trials integer, at least 1
 * @param {{confidence?: number}} [options] two-sided confidence level, strictly between 0 and 1 (default 0.95)
 * @returns {[number, number]}
 */
export function wilsonInterval(successes, trials, { confidence = 0.95 } = {}) {
  if (!Number.isInteger(successes) || !Number.isInteger(trials)) {
    throw new TypeError("successes and trials must be integers");
  }
  if (trials < 1) throw new RangeError("trials must be at least 1");
  if (successes < 0 || successes > trials) {
    throw new RangeError("successes must be between 0 and trials");
  }
  if (!(confidence > 0 && confidence < 1)) {
    throw new RangeError("confidence must be strictly between 0 and 1");
  }
  const z = inverseNormalCdf(0.5 + confidence / 2);
  const n = trials;
  const p = successes / n;
  const z2 = z * z;
  const denominator = 1 + z2 / n;
  const centre = (p + z2 / (2 * n)) / denominator;
  const halfWidth = (z * Math.sqrt((p * (1 - p)) / n + z2 / (4 * n * n))) / denominator;
  const low = successes === 0 ? 0 : Math.max(0, centre - halfWidth);
  const high = successes === trials ? 1 : Math.min(1, centre + halfWidth);
  return [low, high];
}
