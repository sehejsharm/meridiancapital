"use client";

import { PageHead } from "@/components/management/Frame";
import { Blank, BooksMissing, Chip, ErrorLine, Loading, Panel } from "@/components/management/kit";
import { apiPost } from "@/lib/client-api";
import { fundPaths } from "@/lib/fund";
import { istToday } from "@/lib/istDay";
import { useAction, useFundData, useMgmtRole } from "@/lib/management";

type RoleRow = { subject: string; displayName: string; role: string; fixed: boolean; grantedBy: string | null; grantedAt: string | null; disabled: boolean };
type Roles = { rows: RoleRow[]; available: { role: string; label: string }[] };
type AuditEntry = { ts: string; actor: string; action: string; detail: string };
type SecurityRequest = { id: string; investorId: string; investorName: string; status: string; createdMs: number | null; decidedBy: string | null };

const s = (v: unknown) => (typeof v === "string" ? v : v === null || v === undefined ? "" : String(v));
const rows = (raw: unknown, key: string) => {
  const o = raw && typeof raw === "object" ? (raw as Record<string, unknown>)[key] : null;
  return Array.isArray(o) ? (o as Record<string, unknown>[]) : [];
};

function readRoles(raw: unknown): Roles {
  return {
    rows: rows(raw, "roles").map((r) => ({
      subject: s(r.subject), displayName: s(r.display_name) || s(r.subject), role: s(r.role), fixed: Boolean(r.fixed),
      grantedBy: r.granted_by ? s(r.granted_by) : null, grantedAt: r.granted_ts ? s(r.granted_ts) : null, disabled: Boolean(r.disabled),
    })),
    available: rows(raw, "available").map((r) => ({ role: s(r.role), label: s(r.label) })),
  };
}
function readAudit(raw: unknown): AuditEntry[] {
  return rows(raw, "entries").map((r) => ({ ts: s(r.ts), actor: s(r.actor), action: s(r.action), detail: s(r.detail) }));
}
function readRequests(raw: unknown): SecurityRequest[] {
  return rows(raw, "requests").map((r) => ({
    id: s(r.id), investorId: s(r.investor_id), investorName: s(r.investor_name), status: s(r.status),
    createdMs: typeof r.created_ms === "number" ? r.created_ms : null, decidedBy: r.decided_by ? s(r.decided_by) : null,
  }));
}

const WHAT: Record<string, string> = {
  owner: "Everything, including roles and hard purge",
  fund_admin: "The books: funds, investors, flows, fees, invites, partner security",
  compliance: "KYC checklist and overrides, letters and their approval, the audit trail",
  read_only: "Reads the control center (the default for a desk operator)",
  auditor: "Reads the control center and its audit trail",
  none: "No access to the control center",
};

/**
 * Management roles (the owner's screen): which desk account holds which role in the control
 * center. Separate from the trading desk's own owner/operator login; partners never hold one.
 * The control plane enforces the role on every /api/fund call.
 */
export default function RolesPage() {
  const role = useMgmtRole();
  const canRoles = role?.can.has("roles") ?? false;
  const canAudit = role?.can.has("audit") ?? false;
  const roles = useFundData(canRoles ? fundPaths.roles : null, readRoles);
  const audit = useFundData(canAudit ? fundPaths.audit : null, readAudit);
  const requests = useFundData(fundPaths.securityRequests, readRequests);
  const act = useAction();

  if (roles.missing) return <BooksMissing />;
  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead kicker="Governance" title="Roles and audit" sub={role ? `You are signed in as ${role.subject} · ${role.label}` : "Who can do what in the control center."} />

      <Panel title="Management roles" kicker="Owner, Fund admin, Compliance, Read-only, Auditor" index={1}>
        {!role ? (
          <Loading rows={3} />
        ) : !canRoles ? (
          <Blank>Only the owner can see and change roles.</Blank>
        ) : !roles.data ? (
          roles.error ? <ErrorLine>{roles.error}</ErrorLine> : <Loading rows={3} />
        ) : (
          <ul className="divide-y divide-hairline/60">
            {roles.data.rows.map((r) => (
              <li key={r.subject} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="min-w-0">
                  <p className="text-sm text-ink">
                    {r.displayName} <span className="text-2xs text-ink-muted">({r.subject})</span>
                    {r.disabled && <span className="ml-2"><Chip tone="warning">disabled</Chip></span>}
                  </p>
                  <p className="text-2xs text-ink-muted">
                    {WHAT[r.role] ?? r.role}
                    {r.grantedBy ? ` · set by ${r.grantedBy}${r.grantedAt ? ` on ${r.grantedAt.slice(0, 10)}` : ""}` : r.fixed ? " · the PIN account, always Owner" : " · default"}
                  </p>
                </div>
                {r.fixed ? (
                  <Chip tone="brand">Owner</Chip>
                ) : (
                  <select
                    value={r.role}
                    disabled={act.busy}
                    aria-label={`Role for ${r.subject}`}
                    onChange={(e) => {
                      const next = e.target.value;
                      void act.run("the role", () => apiPost(fundPaths.role(r.subject), { role: next })).then((x) => {
                        if (x !== null) void roles.reload();
                      });
                    }}
                    className="min-h-[36px] rounded-md border border-hairline bg-surface-raised px-2 text-xs text-ink outline-none focus:border-brand"
                  >
                    {roles.data!.available.map((a) => (
                      <option key={a.role} value={a.role}>{a.label}</option>
                    ))}
                  </select>
                )}
              </li>
            ))}
          </ul>
        )}
        <p className="mt-3 text-2xs text-ink-muted">
          Desk accounts are created on the Controls page. A role here only affects the control center; partners sign in to their own portal and never hold one.
        </p>
        <ErrorLine>{act.error}</ErrorLine>
      </Panel>

      <Panel title="Partner security requests" kicker="Authenticator resets asked for by partners" index={2}>
        {!requests.data ? (
          requests.error ? <ErrorLine>{requests.error}</ErrorLine> : <Loading rows={2} />
        ) : !requests.data.length ? (
          <Blank>No requests.</Blank>
        ) : (
          <ul className="divide-y divide-hairline/60 text-xs">
            {requests.data.slice(0, 30).map((r) => (
              <li key={r.id} className="flex flex-wrap justify-between gap-2 py-2">
                <a href={`/management/investors/${encodeURIComponent(r.investorId)}`} className="text-ink hover:text-brand">{r.investorName || `Investor ${r.investorId}`}</a>
                <span className={r.status === "pending" ? "text-warning" : "text-ink-muted"}>
                  {r.status}{r.decidedBy ? ` by ${r.decidedBy}` : ""}{r.createdMs ? ` · ${istToday(new Date(r.createdMs))}` : ""}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      {canAudit && (
        <Panel title="Audit trail" kicker="Every write in the control center and every partner sign-in event: who, what, when" index={3}>
          {!audit.data ? (
            audit.error ? <ErrorLine>{audit.error}</ErrorLine> : <Loading rows={4} />
          ) : !audit.data.length ? (
            <Blank>Nothing recorded yet.</Blank>
          ) : (
            <ul className="max-h-[32rem] divide-y divide-hairline/60 overflow-y-auto text-xs">
              {audit.data.map((e, i) => (
                <li key={`${e.ts}-${i}`} className="py-2">
                  <p className="flex flex-wrap justify-between gap-2">
                    <span className="text-ink">{e.action.replace(/^fund\./, "")}</span>
                    <span className="tabular-nums text-ink-muted">{e.ts.replace("T", " ").slice(0, 19)} · {e.actor}</span>
                  </p>
                  <p className="break-words text-ink-secondary">{e.detail}</p>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      )}
    </div>
  );
}
