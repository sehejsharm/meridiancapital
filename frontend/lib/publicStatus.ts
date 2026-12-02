/**
 * The public status page's data: three coarse words and whether the market is open.
 *
 * The control plane answers /api/public/status with up / degraded / down for the API, the
 * feed and the last backup (backend/app/public_status.py). Whatever it sends, only those
 * keys and those three words ever reach the page or the public JSON: anything else is
 * dropped here, so a later change on the server cannot leak a figure through this page.
 * Pure: the tests import it.
 */

export type Level = "up" | "degraded" | "down";
export const LEVELS: readonly Level[] = ["up", "degraded", "down"];
export const COMPONENTS = ["api", "feed", "backup"] as const;
export type Component = (typeof COMPONENTS)[number];

export interface PublicStatus {
  status: Level;
  components: Record<Component, Level>;
  marketOpen: boolean;
  /** False when the control plane could not be reached (or refused): everything reads down. */
  reached: boolean;
}

export const LABELS: Record<Component, string> = {
  api: "Control plane",
  feed: "Market data feed",
  backup: "Last backup",
};

export const LEVEL_TEXT: Record<Level, string> = {
  up: "Operational",
  degraded: "Degraded",
  down: "Down",
};

function level(value: unknown): Level {
  return typeof value === "string" && (LEVELS as readonly string[]).includes(value) ? (value as Level) : "down";
}

export function worst(levels: Level[]): Level {
  return levels.reduce<Level>((a, b) => (LEVELS.indexOf(b) > LEVELS.indexOf(a) ? b : a), "up");
}

/** The control plane could not be reached: the API is down and nothing else can be known. */
export function unreachable(): PublicStatus {
  return { status: "down", components: { api: "down", feed: "down", backup: "down" }, marketOpen: false, reached: false };
}

/** Only the whitelisted keys and words; an unknown word reads as down, never as up. */
export function normaliseStatus(raw: unknown): PublicStatus {
  if (!raw || typeof raw !== "object") return unreachable();
  const r = raw as { components?: Record<string, unknown>; market_open?: unknown };
  const c = r.components && typeof r.components === "object" ? r.components : {};
  const components = { api: level(c.api), feed: level(c.feed), backup: level(c.backup) };
  return { status: worst(Object.values(components)), components, marketOpen: r.market_open === true, reached: true };
}

/** What the public JSON carries: the same words, nothing more. */
export function publicJson(s: PublicStatus): { status: Level; components: Record<Component, Level>; market_open: boolean } {
  return { status: s.status, components: { ...s.components }, market_open: s.marketOpen };
}

export function headline(s: PublicStatus): string {
  if (!s.reached) return "The trading desk cannot be reached";
  if (s.status === "up") return "All systems operational";
  if (s.status === "degraded") return "Some systems are degraded";
  return "A system is down";
}

/** The feed outside market hours has nothing to judge. */
export function componentText(name: Component, s: PublicStatus): string {
  if (name === "feed" && s.reached && !s.marketOpen) return "Market closed";
  return LEVEL_TEXT[s.components[name]];
}

/**
 * At most `perMin` requests a minute per caller, in this server instance's memory: a flood from one
 * address is answered here and never reaches the control plane. Bounded memory.
 */
export class RateWindow {
  private readonly hits = new Map<string, number[]>();
  private readonly perMin: number;
  private readonly maxTracked: number;

  constructor(perMin = 30, maxTracked = 5000) {
    this.perMin = perMin;
    this.maxTracked = maxTracked;
  }

  /** Records a request; returns seconds to wait if it is over the limit, else null. */
  over(key: string, now = Date.now()): number | null {
    const recent = (this.hits.get(key) ?? []).filter((t) => now - t < 60_000);
    if (recent.length >= this.perMin) {
      this.hits.set(key, recent);
      return Math.max(1, Math.ceil((recent[0] + 60_000 - now) / 1000));
    }
    recent.push(now);
    this.hits.delete(key);
    this.hits.set(key, recent);
    while (this.hits.size > this.maxTracked) {
      const oldest = this.hits.keys().next().value;
      if (oldest === undefined) break;
      this.hits.delete(oldest);
    }
    return null;
  }

  get size(): number {
    return this.hits.size;
  }
}

/** One upstream read per `ttlMs`, whoever asks; concurrent askers share the read in flight. */
export class TtlCache<T> {
  private value: T | null = null;
  private at = Number.NEGATIVE_INFINITY;
  private pending: Promise<T> | null = null;
  private readonly ttlMs: number;

  constructor(ttlMs = 15_000) {
    this.ttlMs = ttlMs;
  }

  async get(load: () => Promise<T>, now = Date.now()): Promise<T> {
    if (this.value !== null && now - this.at < this.ttlMs) return this.value;
    if (this.pending) return this.pending;
    this.pending = load()
      .then((v) => {
        this.value = v;
        this.at = Date.now();
        return v;
      })
      .finally(() => {
        this.pending = null;
      });
    return this.pending;
  }
}
