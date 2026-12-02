"use client";

/**
 * Accounts and security on the Admin page: desk roles (owner only), authenticator
 * codes (each account's own, and the owner's per-account requirement), and the
 * audit log's hash chain (verify, export). The control plane enforces every rule
 * (app/rbac.py, app/totp.py); this only decides what to show.
 */

import { useCallback, useEffect, useState } from "react";

import { QrCode } from "@/components/investor/AuthParts";
import { Badge, Button, Card } from "@/components/ui";
import { adminError } from "@/lib/admin";
import type { OperatorRow, RoleInfo } from "@/lib/audit";
import { apiDelete, apiGet, apiPost } from "@/lib/client-api";

const INPUT =
  "mt-1 block w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs normal-case tracking-normal text-ink outline-none focus:border-brand";

type Act = (fn: () => Promise<unknown>, done: string) => Promise<boolean>;

/** Role and authenticator controls on one operator's row (the owner's view). */
export function OperatorSecurity({ row, roles, busy, act }: { row: OperatorRow; roles: RoleInfo[]; busy: boolean; act: Act }) {
  const path = `/operators/${encodeURIComponent(row.name)}`;
  const assignable = roles.filter((r) => r.assignable);
  const [role, setRole] = useState(row.role);
  useEffect(() => setRole(row.role), [row.role]);
  return (
    <div className="mt-2.5 flex flex-wrap items-end gap-2">
      <label className="text-2xs uppercase tracking-[0.12em] text-ink-muted">
        Desk role
        <select
          value={role}
          disabled={busy || !assignable.length}
          onChange={(e) => setRole(e.target.value)}
          className="mt-1 block rounded-md border border-hairline bg-surface-raised px-2 py-1.5 text-xs normal-case tracking-normal text-ink outline-none focus:border-brand"
        >
          {assignable.map((r) => (
            <option key={r.role} value={r.role}>
              {r.label}
            </option>
          ))}
        </select>
      </label>
      {role !== row.role && (
        <Button
          variant="primary"
          disabled={busy}
          onClick={() => void act(() => apiPost(`${path}/role`, { role }), `${row.name} is now ${roleLabel(roles, role)}.`)}
        >
          Change role
        </Button>
      )}
      <Button
        disabled={busy}
        onClick={() =>
          void act(
            () => apiPost(`${path}/totp/required`, { required: !row.totp_required }),
            row.totp_required
              ? `${row.name} no longer needs an authenticator.`
              : `${row.name} must set up an authenticator at their next sign-in (their password still works).`,
          )
        }
      >
        {row.totp_required ? "Stop requiring authenticator" : "Require authenticator"}
      </Button>
      {row.totp_enabled && (
        <Button
          variant="ghost"
          disabled={busy}
          onClick={() => void act(() => apiDelete(`${path}/totp`), `${row.name}'s authenticator was removed.`)}
        >
          Reset authenticator
        </Button>
      )}
    </div>
  );
}

export function roleLabel(roles: RoleInfo[], role: string): string {
  return roles.find((r) => r.role === role)?.label ?? role;
}

/** Security badges for an account row. */
export function SecurityBadges({ row }: { row: OperatorRow }) {
  return (
    <>
      {row.totp_enabled ? <Badge tone="good">authenticator</Badge> : row.totp_required ? <Badge tone="warning">authenticator required</Badge> : null}
    </>
  );
}

/** What each role may do, for the owner deciding who holds which (D6). */
export function RolesCard({ roles }: { roles: RoleInfo[] }) {
  if (!roles.length) return null;
  return (
    <Card title="Desk roles" subtitle="Only you change roles. Accounts from before roles are Traders: nothing changed for them.">
      <ul className="space-y-2.5">
        {roles.map((r) => (
          <li key={r.role}>
            <p className="text-xs font-semibold text-ink">{r.label}</p>
            <p className="text-2xs leading-relaxed text-ink-secondary">{r.summary}</p>
          </li>
        ))}
      </ul>
    </Card>
  );
}

interface TotpState {
  enabled: boolean;
  required: boolean;
  recovery_left: number;
  restricted?: boolean;
}

/** The signed-in account's own authenticator: set up, recovery codes, turn off. */
export function MyAuthenticator({ restricted }: { restricted?: boolean }) {
  const [state, setState] = useState<TotpState | null>(null);
  const [setup, setSetup] = useState<{ otpauth: string; secret: string } | null>(null);
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const load = useCallback(async () => {
    try {
      setState(await apiGet<TotpState>("/auth/totp"));
    } catch (e) {
      setMsg({ ok: false, text: adminError(e, "authenticator settings") });
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);

  const run = async (fn: () => Promise<void>) => {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setMsg({ ok: false, text: adminError(e, "the authenticator") });
    } finally {
      setBusy(false);
    }
  };

  const subtitle = restricted
    ? "The owner requires an authenticator for this account. Set it up to use the desk."
    : "A 6-digit code from an app on your phone, asked after your password when you sign in.";

  return (
    <Card title="My authenticator" subtitle={subtitle}>
      {codes && (
        <div className="mb-4 rounded-lg border border-warning/40 bg-warning/10 px-4 py-3">
          <p className="text-xs font-semibold text-warning">Recovery codes: write these down now. They are shown once.</p>
          <p className="mt-1 text-2xs text-ink-secondary">Each one signs you in once if your phone is lost.</p>
          <ul className="mt-2 grid grid-cols-2 gap-1 font-mono text-xs text-ink sm:grid-cols-5">
            {codes.map((c) => (
              <li key={c}>{c}</li>
            ))}
          </ul>
          <div className="mt-3">
            <Button onClick={() => setCodes(null)}>I have written them down</Button>
          </div>
        </div>
      )}

      {!state ? (
        <p className="text-xs text-ink-muted">Reading…</p>
      ) : state.enabled ? (
        <div className="space-y-3">
          <p className="text-xs text-ink">
            On. {state.recovery_left} recovery code{state.recovery_left === 1 ? "" : "s"} left.
            {state.required ? " The owner requires it for this account." : ""}
          </p>
          <form
            className="grid grid-cols-1 gap-2 sm:grid-cols-3"
            onSubmit={(e) => {
              e.preventDefault();
              void run(async () => {
                const r = await apiPost<{ recovery_codes: string[] }>("/auth/totp/recovery-codes", { code: code.trim() });
                setCodes(r.recovery_codes);
                setCode("");
                await load();
              });
            }}
          >
            <label className="text-2xs uppercase tracking-[0.12em] text-ink-muted">
              Current code
              <input value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" autoComplete="one-time-code" maxLength={20} className={INPUT} />
            </label>
            {!state.required && (
              <label className="text-2xs uppercase tracking-[0.12em] text-ink-muted">
                Password (to turn it off)
                <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" className={INPUT} />
              </label>
            )}
            <div className="flex flex-wrap items-end gap-2">
              <Button type="submit" disabled={busy || code.trim().length < 6}>
                New recovery codes
              </Button>
              {!state.required && (
                <Button
                  variant="ghost"
                  disabled={busy || code.trim().length < 6 || !password}
                  onClick={() =>
                    void run(async () => {
                      await apiDelete("/auth/totp", { password, code: code.trim() });
                      setPassword("");
                      setCode("");
                      setMsg({ ok: true, text: "Authenticator turned off." });
                      await load();
                    })
                  }
                >
                  Turn off
                </Button>
              )}
            </div>
          </form>
        </div>
      ) : setup ? (
        <div className="space-y-3">
          <p className="text-xs text-ink-secondary">
            Scan this with your authenticator app (or type the key by hand), then enter the 6-digit code it shows.
          </p>
          <QrCode text={setup.otpauth} label="QR code to add the Meridian desk to your authenticator app" />
          <p className="break-all text-center font-mono text-2xs text-ink-muted">{setup.secret}</p>
          <form
            className="flex flex-wrap items-end gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              void run(async () => {
                const r = await apiPost<{ recovery_codes: string[] }>("/auth/totp/confirm", { code: code.trim() });
                setCodes(r.recovery_codes);
                setSetup(null);
                setCode("");
                setMsg({ ok: true, text: "Authenticator on. You will be asked for a code when you sign in." });
                await load();
                if (restricted) window.location.reload();
              });
            }}
          >
            <label className="min-w-0 flex-1 text-2xs uppercase tracking-[0.12em] text-ink-muted">
              Code from the app
              <input value={code} onChange={(e) => setCode(e.target.value)} inputMode="numeric" autoComplete="one-time-code" maxLength={8} className={INPUT} />
            </label>
            <Button type="submit" variant="primary" disabled={busy || code.trim().length !== 6}>
              Confirm
            </Button>
          </form>
        </div>
      ) : (
        <Button
          variant="primary"
          disabled={busy}
          onClick={() =>
            void run(async () => {
              setSetup(await apiPost<{ otpauth: string; secret: string }>("/auth/totp/enroll"));
            })
          }
        >
          Set up an authenticator
        </Button>
      )}
      {msg && <p className={msg.ok ? "mt-3 text-2xs text-profit" : "mt-3 text-2xs text-critical"}>{msg.text}</p>}
    </Card>
  );
}

interface ChainResult {
  ok: boolean;
  checked: number;
  unsealed: number;
  head: { id: number; hash: string };
  pruned_through: number;
  problems: { id: number; kind: string; detail: string }[];
  retention_days: number | null;
}

/** The audit log's hash chain: verify it, and download it (owner, auditor). */
export function AuditChain({ canVerify, canExport }: { canVerify: boolean; canExport: boolean }) {
  const [result, setResult] = useState<ChainResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  if (!canVerify && !canExport) return null;
  return (
    <Card title="Audit log integrity" subtitle="Every entry is hash-chained: an edited, removed or cut-off entry shows here.">
      <div className="flex flex-wrap items-center gap-2">
        {canVerify && (
          <Button
            disabled={busy}
            onClick={async () => {
              setBusy(true);
              setError(null);
              try {
                setResult(await apiGet<ChainResult>("/audit/verify"));
              } catch (e) {
                setError(adminError(e, "audit verification"));
              } finally {
                setBusy(false);
              }
            }}
          >
            {busy ? "Checking…" : "Verify the chain"}
          </Button>
        )}
        {canExport && (
          <a
            href="/api/proxy/audit.csv"
            className="inline-flex min-h-[36px] items-center rounded-md border border-hairline bg-surface-raised px-3 text-xs font-semibold uppercase tracking-[0.1em] text-ink transition-colors hover:border-brand/50"
          >
            Download CSV
          </a>
        )}
      </div>
      {error && <p className="mt-3 text-2xs text-critical">{error}</p>}
      {result && (
        <div className="mt-3 space-y-1.5 text-xs">
          <p className={result.ok ? "font-semibold text-profit" : "font-semibold text-critical"}>
            {result.ok ? `Intact: ${result.checked.toLocaleString("en-IN")} entries verified.` : "Broken: the log was changed."}
          </p>
          <p className="break-all font-mono text-2xs text-ink-muted">
            Head #{result.head.id} {result.head.hash}
          </p>
          <p className="text-2xs text-ink-muted">
            Retention: {result.retention_days ? `${result.retention_days} days` : "keep everything"}
            {result.pruned_through ? ` · entries up to #${result.pruned_through} removed by retention` : ""}
          </p>
          {result.problems.length > 0 && (
            <ul className="list-disc space-y-0.5 pl-4 text-2xs text-critical">
              {result.problems.map((p) => (
                <li key={`${p.id}-${p.kind}`}>
                  #{p.id} {p.kind}: {p.detail}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Card>
  );
}
