/**
 * Loaded into the build that the browser tests run against (NODE_OPTIONS="--require ./e2e/older-build.cjs"): its
 * clock is ten days slow, so that build is as old as a release usually is when somebody opens the desk. A page that
 * writes today's date into its HTML then finds another one in the browser. React reports that (#418, a hydration
 * mismatch) and the suite fails on any page error. With a build of the same day nothing was ever seen.
 */
const TEN_DAYS = 10 * 24 * 3600 * 1000;
const Real = Date;
const now = Real.now;
const then = () => now() - TEN_DAYS;

Real.now = then;
globalThis.Date = new Proxy(Real, {
  construct: (target, args, as) => Reflect.construct(target, args.length ? args : [then()], as),
  apply: () => new Real(then()).toString(),
});
