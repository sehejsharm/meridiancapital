/** Saved views (shapes and small helpers; pure, so it is tested). Kept per operator on the server. */
export type FilterValue = string | boolean | string[];
export type ViewFilters = Record<string, FilterValue>;
export type ViewPage = "blotter" | "journal" | "reports";

export interface SavedView {
  id: number;
  operator: string;
  page: ViewPage;
  name: string;
  filters: ViewFilters;
  created_ts: number;
  updated_ts: number;
}

/** Filters as the server keeps them: empty values left out, so two equal views compare equal. */
export function compact(f: Record<string, unknown>): ViewFilters {
  const out: ViewFilters = {};
  for (const [k, v] of Object.entries(f)) {
    if (v === undefined || v === null || v === "" || (Array.isArray(v) && v.length === 0)) continue;
    if (typeof v === "string" || typeof v === "boolean") out[k] = v;
    else if (Array.isArray(v) && v.every((x) => typeof x === "string")) out[k] = v as string[];
  }
  return out;
}

export function sameFilters(a: Record<string, unknown>, b: Record<string, unknown>): boolean {
  const x = compact(a);
  const y = compact(b);
  const keys = new Set([...Object.keys(x), ...Object.keys(y)]);
  for (const k of keys) {
    const u = x[k];
    const v = y[k];
    if (Array.isArray(u) && Array.isArray(v)) {
      if (u.length !== v.length || u.some((e, i) => e !== v[i])) return false;
    } else if (u !== v) return false;
  }
  return true;
}

/** Which saved view the current filters are, if any. */
export function matchingView(views: SavedView[], current: Record<string, unknown>): SavedView | null {
  return views.find((v) => sameFilters(v.filters, current)) ?? null;
}
