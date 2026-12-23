/** Return the Wilson score interval [low, high] for a binomial proportion. */
export declare function wilsonInterval(
  successes: number,
  trials: number,
  options?: { confidence?: number },
): [low: number, high: number];
