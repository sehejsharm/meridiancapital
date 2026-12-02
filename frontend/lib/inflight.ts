/**
 * The dashboard's shared read cache, part one: one request per URL at a time.
 *
 * Two panels asking for the same endpoint at the same moment (the deck and the Kelly card both read
 * the trade list; a page polling what the shell already asked for) used to send two requests. Now
 * the second caller is handed the first one's promise: one request travels, both get its answer.
 * Part two is lib/etagCache.ts (the last answer per URL, so an unchanged poll costs a 304).
 * Only reads are shared; a POST is never folded into another. Pure: the tests import it.
 */
export class InFlight {
  private readonly pending = new Map<string, Promise<unknown>>();

  /** `run()` unless a call for `key` is already out, in which case its promise. */
  run<T>(key: string, run: () => Promise<T>): Promise<T> {
    const out = this.pending.get(key);
    if (out) return out as Promise<T>;
    const p = run().finally(() => {
      if (this.pending.get(key) === p) this.pending.delete(key);
    });
    this.pending.set(key, p);
    return p;
  }

  get size(): number {
    return this.pending.size;
  }
}
