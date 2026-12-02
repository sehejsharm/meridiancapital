/**
 * The activity log and operator accounts as the dashboard reads them. Pure:
 * the tests import it (only `import type` may use the `@/` alias here).
 */

export type Role = "owner" | "operator";

export interface Me {
  operator: string;
  display_name: string;
  /** What the dashboard shows: "owner" for the PIN account and for a Founder (every owner power). */
  role: Role;
  /** Which account it is: the PIN account ("owner") or an operator account, a Founder included. */
  account?: Role;
  desk_role?: string;
}

export interface OperatorRow {
  name: string;
  display_name: string;
  /** The desk role: "owner", or an operator account's admin / trader / risk / ops / auditor. */
  role: string;
  role_label?: string;
  /** "owner" (the PIN account) or "operator" (an account the owner created). */
  account?: Role;
  disabled: boolean;
  created_at: string | null;
  last_login: string | null;
  totp_enabled?: boolean;
  totp_required?: boolean;
}

/** A desk role as the control plane describes it (GET /api/rbac, GET /api/operators). */
export interface RoleInfo {
  role: string;
  label: string;
  summary: string;
  can: string[];
  assignable: boolean;
}

/** This account's desk role and what it may do (GET /api/rbac). */
export interface MyAccess {
  role: string;
  role_label: string;
  can: string[];
  restricted: boolean;
  roles: RoleInfo[];
}

export interface AuditRow {
  id: number;
  ts: string;
  actor: string;
  action: string;
  detail: string | null;
  ip: string | null;
  algo_id: string | null;
}

export interface AuditPage {
  rows: AuditRow[];
  next_before_id: number | null;
}

export interface AuditFilters {
  actor?: string;
  action?: string;
  algo_id?: string;
}

/** The control plane joins an update's change bullets with " • ". */
export const BULLET_SEPARATOR = " • ";

/** An "algo.updated" entry's changes as a list; null for any other entry. */
export function auditBullets(row: Pick<AuditRow, "action" | "detail">): string[] | null {
  if (row.action !== "algo.updated" || !row.detail) return null;
  const parts = row.detail.split(BULLET_SEPARATOR).map((p) => p.trim()).filter(Boolean);
  return parts.length ? parts : null;
}

/** The query string for one page of the log. */
export function auditQuery(filters: AuditFilters, limit: number, beforeId?: number | null): string {
  const q = new URLSearchParams();
  q.set("limit", String(limit));
  if (filters.actor) q.set("actor", filters.actor);
  if (filters.action) q.set("action", filters.action);
  if (filters.algo_id) q.set("algo_id", filters.algo_id);
  if (beforeId != null) q.set("before_id", String(beforeId));
  return `/audit?${q.toString()}`;
}

/**
 * One page from either shape: the new {rows, next_before_id}, or a control
 * plane from before named operators, which answered {entries} (newest first,
 * no paging and no algorithm column).
 */
export function normalizeAuditPage(body: unknown): AuditPage {
  const b = (body ?? {}) as { rows?: unknown; entries?: unknown; next_before_id?: unknown };
  const raw = Array.isArray(b.rows) ? b.rows : Array.isArray(b.entries) ? b.entries : [];
  const rows = raw
    .filter((r): r is Record<string, unknown> => !!r && typeof r === "object")
    .map((r) => ({
      id: Number(r.id) || 0,
      ts: typeof r.ts === "string" ? r.ts : "",
      actor: typeof r.actor === "string" ? r.actor : "—",
      action: typeof r.action === "string" ? r.action : "—",
      detail: typeof r.detail === "string" ? r.detail : null,
      ip: typeof r.ip === "string" ? r.ip : null,
      algo_id: typeof r.algo_id === "string" && r.algo_id ? r.algo_id : null,
    }));
  const next = typeof b.next_before_id === "number" ? b.next_before_id : null;
  return { rows, next_before_id: next };
}

/** "30 Nov 2026, 10:12:05" from the log's IST timestamp, never re-zoned. */
export function auditTime(ts: string): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)/.exec(ts);
  if (!m) return ts || "—";
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  return `${m[3]} ${months[Number(m[2]) - 1] ?? m[2]} ${m[1]}, ${m[4]}`;
}
