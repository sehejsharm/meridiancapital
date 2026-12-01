/**
 * At most one call of `run` out at a time.
 *
 * A poll that fires again while its last request is still out (a slow link, a
 * request longer than the interval) is dropped instead of stacking a second
 * request behind the first; a slow answer can then also never land after a
 * newer one. A call made with `again` set while one is out is not dropped: the
 * call in flight may predate what the caller just did (a control action), so
 * one more run follows it.
 */
export function singleFlight(run: () => Promise<void>): (again?: boolean) => Promise<void> {
  let out = false;
  let queued = false;
  const call = async (again = false): Promise<void> => {
    if (out) {
      if (again) queued = true;
      return;
    }
    out = true;
    try {
      await run();
    } finally {
      out = false;
      if (queued) {
        queued = false;
        void call();
      }
    }
  };
  return call;
}
