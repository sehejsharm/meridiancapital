"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useState } from "react";

import { AuditChain, MyAuthenticator, OperatorSecurity, RolesCard, SecurityBadges } from "@/components/admin/Security";
import { Badge, Button, Card, Empty, Skeleton } from "@/components/ui";
import { adminError, fetchMe } from "@/lib/admin";
import { fetchAlgos } from "@/lib/algos";
import {
  auditBullets,
  auditQuery,
  auditTime,
  normalizeAuditPage,
  type AuditFilters,
  type AuditRow,
  type Me,
  type MyAccess,
  type OperatorRow,
  type RoleInfo,
} from "@/lib/audit";
import { apiDelete, apiGet, apiPatch, apiPost } from "@/lib/client-api";
import { maskMoneyText } from "@/lib/presentation";
import type { Algo } from "@/lib/types";

/**
 * Admin. The owner manages operators and reads the activity log; an operator
 * sees the activity log only, read-only. The control plane enforces the same
 * split ("owner only"): this page only decides what to show.
 */
export default function AdminPage() {
  const [me, setMe] = useState<(Me & { legacy?: boolean }) | null>(null);
  const [meError, setMeError] = useState<string | null>(null);
  const [tab, setTab] = useState<"operators" | "activity">("activity");
  // This account's desk role (app/rbac.py). A server from before roles has no /rbac: nothing extra shows.
  const [access, setAccess] = useState<MyAccess | null>(null);

  useEffect(() => {
    fetchMe()
      .then((m) => {
        setMe(m);
        if (m.role === "owner") setTab("operators");
      })
      .catch((e) => setMeError(adminError(e, "accounts")));
    apiGet<MyAccess>("/rbac")
      .then(setAccess)
      .catch(() => setAccess(null));
  }, []);

  const owner = me?.role === "owner";
  const can = (perm: string) => owner || Boolean(access?.can.includes(perm));

  if (access?.restricted) {
    return (
      <div className="space-y-6">
        <div>
          <p className="text-2xs font-semibold uppercase tracking-[0.24em] text-brand">Before you start</p>
          <h1 className="mt-2 text-2xl font-semibold text-ink">Set up your authenticator</h1>
        </div>
        <MyAuthenticator restricted />
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="text-2xs font-semibold uppercase tracking-[0.24em] text-brand">
            {owner ? "Owner" : me ? "Operator" : "Admin"}
          </p>
          <h1 className="mt-2 text-2xl font-semibold text-ink">{owner ? "Admin" : "Activity log"}</h1>
        </div>
        <Link
          href="/operator"
          className="inline-flex min-h-[40px] items-center rounded-md border border-hairline bg-surface-raised px-3 text-xs font-semibold uppercase tracking-[0.1em] text-ink transition-colors hover:border-brand/50"
        >
          ← Algorithms
        </Link>
      </div>

      {meError && (
        <div role="alert" className="rounded-lg border border-critical/40 bg-critical/10 px-4 py-3 text-xs text-critical">
          {meError}
        </div>
      )}
      {me?.legacy && (
        <div className="rounded-lg border border-warning/40 bg-warning/10 px-4 py-3 text-xs text-warning">
          This server predates named operators. Update the VM (git pull and install.sh) to manage operators; the
          activity log below is its older, unfiltered form.
        </div>
      )}

      {owner && (
        <div className="flex w-fit rounded-md border border-hairline p-0.5 text-2xs" role="tablist">
          {(["operators", "activity"] as const).map((t) => (
            <button
              key={t}
              type="button"
              role="tab"
              aria-selected={tab === t}
              onClick={() => setTab(t)}
              className={`rounded px-3 py-1.5 uppercase tracking-[0.1em] transition-colors touch:min-h-[40px] ${
                tab === t ? "bg-brand-dim text-brand" : "text-ink-muted hover:text-ink"
              }`}
            >
              {t === "operators" ? "Operators" : "Activity log"}
            </button>
          ))}
        </div>
      )}

      {me && (owner && tab === "operators" ? <Operators /> : <Activity owner={owner} />)}
      {me && !me.legacy && tab === "activity" && (
        <AuditChain canVerify={can("audit.verify")} canExport={can("audit.export")} />
      )}
      {me && !me.legacy && <ChangeMyPassword owner={(me.account ?? me.role) === "owner"} />}
      {me && !me.legacy && access && <MyAuthenticator />}
      {!me && !meError && <Skeleton rows={4} className="rounded-xl border border-hairline bg-surface p-5" />}
    </div>
  );
}

// ── operators ────────────────────────────────────────────────────────────────

const INPUT =
  "mt-1 block w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs normal-case tracking-normal text-ink outline-none focus:border-brand";

function Operators() {
  const [rows, setRows] = useState<OperatorRow[] | null>(null);
  const [roles, setRoles] = useState<RoleInfo[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      const body = await apiGet<{ operators?: OperatorRow[]; roles?: RoleInfo[] }>("/operators");
      setRows(body.operators ?? []);
      setRoles(body.roles ?? []);
      setError(null);
    } catch (e) {
      setError(adminError(e, "operators"));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const act = useCallback(
    async (fn: () => Promise<unknown>, done: string) => {
      setBusy(true);
      setError(null);
      setNotice(null);
      try {
        await fn();
        setNotice(done);
        await load();
        return true;
      } catch (e) {
        setError(adminError(e, "operators"));
        return false;
      } finally {
        setBusy(false);
      }
    },
    [load],
  );

  const owner = rows?.find((r) => r.role === "owner") ?? null;

  return (
    <div className="space-y-5">
      {error && (
        <div role="alert" className="rounded-lg border border-critical/40 bg-critical/10 px-4 py-3 text-xs text-critical">
          {error}
        </div>
      )}
      {notice && (
        <div role="status" className="rounded-lg border border-good/40 bg-good/10 px-4 py-3 text-xs text-good">
          {notice}
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <Card title="Operators" subtitle={rows ? `${rows.length} account${rows.length === 1 ? "" : "s"}` : "Reading…"}>
          {!rows ? (
            error ? <Empty>Unavailable.</Empty> : <Skeleton rows={3} />
          ) : !rows.length ? (
            <Empty>No operators yet.</Empty>
          ) : (
            <ul className="divide-y divide-hairline">
              {rows.map((r) => (
                <OperatorItem key={r.name} row={r} roles={roles} busy={busy} act={act} />
              ))}
            </ul>
          )}
        </Card>

        <div className="space-y-5">
          <AddOperator roles={roles} busy={busy} act={act} />
          <OwnerName current={owner?.display_name ?? ""} busy={busy} act={act} />
          <RolesCard roles={roles} />
        </div>
      </div>
    </div>
  );
}

type Act = (fn: () => Promise<unknown>, done: string) => Promise<boolean>;

function OperatorItem({ row, roles, busy, act }: { row: OperatorRow; roles: RoleInfo[]; busy: boolean; act: Act }) {
  const [resetting, setResetting] = useState(false);
  const [password, setPassword] = useState("");
  const [deleting, setDeleting] = useState(false);
  const path = `/operators/${encodeURIComponent(row.name)}`;
  const isOwner = row.role === "owner";

  return (
    <li className="py-3 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-sm font-medium text-ink [overflow-wrap:anywhere]">
            {row.display_name || row.name}
            <span className="ml-2 font-mono text-2xs font-normal text-ink-muted">{row.name}</span>
          </p>
          <p className="mt-0.5 text-2xs text-ink-muted">
            {row.last_login ? `last sign-in ${auditTime(row.last_login)}` : "never signed in"}
            {row.created_at ? ` · added ${auditTime(row.created_at)}` : ""}
          </p>
        </div>
        <span className="flex flex-wrap gap-1.5">
          <Badge tone={isOwner ? "brand" : "neutral"}>{row.role_label ?? row.role}</Badge>
          <SecurityBadges row={row} />
          {row.disabled && <Badge tone="warning">disabled</Badge>}
        </span>
      </div>

      {!isOwner && (
        <div className="mt-2.5 flex flex-wrap items-center gap-2">
          <Button disabled={busy} onClick={() => setResetting((v) => !v)}>
            {resetting ? "Cancel" : "Reset password"}
          </Button>
          {row.disabled ? (
            <Button disabled={busy} onClick={() => void act(() => apiPost(`${path}/enable`), `${row.name} can sign in again.`)}>
              Enable
            </Button>
          ) : (
            <Button disabled={busy} onClick={() => void act(() => apiPost(`${path}/disable`), `${row.name} is disabled.`)}>
              Disable
            </Button>
          )}
          {deleting ? (
            <>
              <Button
                variant="danger"
                disabled={busy}
                onClick={() => void act(() => apiDelete(path), `${row.name} was deleted.`)}
              >
                Really delete
              </Button>
              <Button variant="ghost" disabled={busy} onClick={() => setDeleting(false)}>
                Keep
              </Button>
            </>
          ) : (
            <Button variant="ghost" disabled={busy} onClick={() => setDeleting(true)}>
              Delete
            </Button>
          )}
        </div>
      )}
      {!isOwner && roles.length > 0 && <OperatorSecurity row={row} roles={roles} busy={busy} act={act} />}
      {isOwner && (
        <p className="mt-2 text-2xs text-ink-muted">
          Sign-in name <span className="font-mono text-ink">{row.name}</span>. Change the owner&apos;s password under Change my
          password below.
        </p>
      )}

      {resetting && (
        <form
          className="mt-3 flex flex-wrap items-end gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            const ok = await act(() => apiPost(`${path}/password`, { password }), `${row.name}'s password was reset.`);
            if (ok) {
              setPassword("");
              setResetting(false);
            }
          }}
        >
          <label className="min-w-0 flex-1 text-2xs uppercase tracking-[0.12em] text-ink-muted">
            New password
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete="new-password"
              minLength={8}
              maxLength={512}
              className={INPUT}
            />
          </label>
          <Button type="submit" variant="primary" disabled={busy || password.length < 8}>
            Set
          </Button>
        </form>
      )}
    </li>
  );
}

function AddOperator({ roles, busy, act }: { roles: RoleInfo[]; busy: boolean; act: Act }) {
  const [name, setName] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [password, setPassword] = useState("");
  // Trader unless chosen: what an operator account could always do.
  const [role, setRole] = useState("trader");
  const assignable = roles.filter((r) => r.assignable);

  return (
    <Card title="Add an operator" subtitle="They sign in with this name and password; the owner's actions stay owner-only.">
      <form
        className="space-y-2.5"
        onSubmit={async (e) => {
          e.preventDefault();
          const clean = name.trim().toLowerCase();
          const ok = await act(
            () =>
              apiPost("/operators", {
                name: clean,
                display_name: displayName.trim() || undefined,
                password,
                ...(assignable.length ? { role } : {}),
              }),
            `${clean} was added.`,
          );
          if (ok) {
            setName("");
            setDisplayName("");
            setPassword("");
          }
        }}
      >
        <label className="block text-2xs uppercase tracking-[0.12em] text-ink-muted">
          Sign-in name
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            maxLength={64}
            placeholder="e.g. arjun"
            className={INPUT}
          />
        </label>
        <label className="block text-2xs uppercase tracking-[0.12em] text-ink-muted">
          Display name
          <input value={displayName} onChange={(e) => setDisplayName(e.target.value)} maxLength={80} placeholder="Arjun" className={INPUT} />
        </label>
        <label className="block text-2xs uppercase tracking-[0.12em] text-ink-muted">
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password"
            minLength={8}
            maxLength={512}
            className={INPUT}
          />
        </label>
        {assignable.length > 0 && (
          <label className="block text-2xs uppercase tracking-[0.12em] text-ink-muted">
            Desk role
            <select value={role} onChange={(e) => setRole(e.target.value)} className={INPUT}>
              {assignable.map((r) => (
                <option key={r.role} value={r.role}>
                  {r.label}
                </option>
              ))}
            </select>
          </label>
        )}
        <Button type="submit" variant="primary" disabled={busy || !name.trim() || password.length < 8}>
          Add operator
        </Button>
      </form>
    </Card>
  );
}

function OwnerName({ current, busy, act }: { current: string; busy: boolean; act: Act }) {
  const [value, setValue] = useState(current);
  useEffect(() => setValue(current), [current]);
  return (
    <Card title="Your display name" subtitle="How you appear in the activity log and the picker.">
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void act(() => apiPatch("/operators/me", { display_name: value.trim() }), "Display name saved.");
        }}
      >
        <label className="min-w-0 flex-1 text-2xs uppercase tracking-[0.12em] text-ink-muted">
          Display name
          <input value={value} onChange={(e) => setValue(e.target.value)} maxLength={80} className={INPUT} />
        </label>
        <Button type="submit" disabled={busy || !value.trim()}>
          Save
        </Button>
      </form>
    </Card>
  );
}

function ChangeMyPassword({ owner }: { owner: boolean }) {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [again, setAgain] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const mismatch = again.length > 0 && again !== next;
  const tooShort = next.length > 0 && next.length < 8;
  return (
    <Card
      title="Change my password"
      subtitle={owner ? "Your PIN for signing in. You stay signed in on this device." : "You will sign in again with the new one."}
    >
      <form
        className="grid grid-cols-1 gap-3 sm:grid-cols-3"
        onSubmit={async (e) => {
          e.preventDefault();
          if (mismatch || tooShort || !current || !next) return;
          setBusy(true);
          setMsg(null);
          try {
            const r = await apiPost<{ ok: boolean; signed_out?: boolean }>("/operators/me/password", { current, new: next });
            setCurrent("");
            setNext("");
            setAgain("");
            if (r.signed_out) {
              window.location.href = "/login";
              return;
            }
            setMsg({ ok: true, text: "Password changed. Use the new one next time you sign in." });
          } catch (err) {
            setMsg({ ok: false, text: adminError(err, "changing your password") });
          } finally {
            setBusy(false);
          }
        }}
      >
        <label className="text-2xs uppercase tracking-[0.12em] text-ink-muted">
          Current
          <input type="password" autoComplete="current-password" value={current} onChange={(e) => setCurrent(e.target.value)} className={INPUT} />
        </label>
        <label className="text-2xs uppercase tracking-[0.12em] text-ink-muted">
          New (8+ characters)
          <input type="password" autoComplete="new-password" value={next} onChange={(e) => setNext(e.target.value)} className={INPUT} />
        </label>
        <label className="text-2xs uppercase tracking-[0.12em] text-ink-muted">
          New again
          <input type="password" autoComplete="new-password" value={again} onChange={(e) => setAgain(e.target.value)} className={INPUT} />
        </label>
        <div className="flex flex-wrap items-center gap-3 sm:col-span-3">
          <Button type="submit" variant="primary" disabled={busy || !current || !next || mismatch || tooShort}>
            {busy ? "Saving…" : "Change password"}
          </Button>
          {tooShort && <span className="text-2xs text-warning">At least 8 characters.</span>}
          {mismatch && <span className="text-2xs text-warning">The two new passwords differ.</span>}
          {msg && <span className={msg.ok ? "text-2xs text-profit" : "text-2xs text-critical"}>{msg.text}</span>}
        </div>
      </form>
    </Card>
  );
}

// ── activity log ─────────────────────────────────────────────────────────────

const PAGE = 50;

function Activity({ owner }: { owner: boolean }) {
  const [filters, setFilters] = useState<AuditFilters>({});
  const [rows, setRows] = useState<AuditRow[] | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [algos, setAlgos] = useState<Algo[]>([]);
  const [operators, setOperators] = useState<OperatorRow[]>([]);

  useEffect(() => {
    fetchAlgos()
      .then((l) => setAlgos(l.algos))
      .catch(() => setAlgos([]));
    if (owner) {
      apiGet<{ operators?: OperatorRow[] }>("/operators")
        .then((b) => setOperators(b.operators ?? []))
        .catch(() => setOperators([]));
    }
  }, [owner]);

  useEffect(() => {
    let cancelled = false;
    setRows(null);
    setError(null);
    apiGet<unknown>(auditQuery(filters, PAGE))
      .then((body) => {
        if (cancelled) return;
        const page = normalizeAuditPage(body);
        setRows(page.rows);
        setNext(page.next_before_id);
      })
      .catch((e) => !cancelled && setError(adminError(e, "the activity log")));
    return () => {
      cancelled = true;
    };
  }, [filters]);

  const more = useCallback(async () => {
    if (next == null) return;
    setLoadingMore(true);
    try {
      const page = normalizeAuditPage(await apiGet<unknown>(auditQuery(filters, PAGE, next)));
      setRows((r) => [...(r ?? []), ...page.rows]);
      setNext(page.next_before_id);
    } catch (e) {
      setError(adminError(e, "the activity log"));
    } finally {
      setLoadingMore(false);
    }
  }, [filters, next]);

  const algoNames = useMemo(() => {
    const m: Record<string, string> = {};
    for (const a of algos) m[a.id] = a.display_name || a.name;
    return m;
  }, [algos]);

  // Actions offered in the filter: the ones seen so far, plus the current choice.
  const actions = useMemo(() => {
    const seen = new Set((rows ?? []).map((r) => r.action));
    if (filters.action) seen.add(filters.action);
    return [...seen].sort();
  }, [rows, filters.action]);

  const actors = useMemo(() => {
    const seen = new Set([...(rows ?? []).map((r) => r.actor), ...operators.map((o) => o.name)]);
    if (filters.actor) seen.add(filters.actor);
    return [...seen].sort();
  }, [rows, operators, filters.actor]);

  const set = (key: keyof AuditFilters, value: string) => setFilters((f) => ({ ...f, [key]: value || undefined }));

  return (
    <Card title="Activity log" subtitle="Every sign-in, start, stop, upload and setting change, newest first. Times are IST.">
      <div className="mb-4 grid grid-cols-1 gap-2.5 sm:grid-cols-3">
        <FilterSelect label="Operator" value={filters.actor ?? ""} options={actors} onChange={(v) => set("actor", v)} />
        <FilterSelect label="Action" value={filters.action ?? ""} options={actions} onChange={(v) => set("action", v)} />
        <FilterSelect
          label="Algorithm"
          value={filters.algo_id ?? ""}
          options={algos.map((a) => a.id)}
          names={algoNames}
          onChange={(v) => set("algo_id", v)}
        />
      </div>

      {error && (
        <p role="alert" className="mb-3 rounded-md border border-critical/40 bg-critical/10 px-3 py-2 text-xs text-critical">
          {error}
        </p>
      )}

      {!rows ? (
        error ? null : <Skeleton rows={6} />
      ) : !rows.length ? (
        <Empty>Nothing recorded{filters.actor || filters.action || filters.algo_id ? " for these filters" : ""}.</Empty>
      ) : (
        <>
          {/* Phones: one entry per row, nothing scrolled sideways. */}
          <ul className="divide-y divide-hairline lg:hidden">
            {rows.map((r) => (
              <li key={`${r.id}-${r.ts}`} className="py-3 first:pt-0">
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="font-mono text-2xs text-brand">{r.action}</span>
                  <span className="text-2xs tabular-nums text-ink-muted">{auditTime(r.ts)}</span>
                </div>
                <p className="mt-1 text-xs text-ink">
                  {r.actor}
                  {r.algo_id && <span className="text-ink-muted"> · {algoNames[r.algo_id] ?? r.algo_id}</span>}
                </p>
                <Detail row={r} />
              </li>
            ))}
          </ul>

          <table className="hidden w-full text-xs lg:table">
            <thead>
              <tr className="border-b border-hairline text-left text-2xs uppercase tracking-[0.12em] text-ink-muted">
                <th className="py-2 pr-3 font-medium">Time (IST)</th>
                <th className="py-2 pr-3 font-medium">Operator</th>
                <th className="py-2 pr-3 font-medium">Action</th>
                <th className="py-2 pr-3 font-medium">Algorithm</th>
                <th className="py-2 font-medium">Detail</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-hairline">
              {rows.map((r) => (
                <tr key={`${r.id}-${r.ts}`} className="align-top">
                  <td className="whitespace-nowrap py-2.5 pr-3 tabular-nums text-ink-secondary">{auditTime(r.ts)}</td>
                  <td className="py-2.5 pr-3 text-ink">{r.actor}</td>
                  <td className="py-2.5 pr-3 font-mono text-2xs text-brand">{r.action}</td>
                  <td className="py-2.5 pr-3 text-ink-secondary">{r.algo_id ? algoNames[r.algo_id] ?? r.algo_id : "—"}</td>
                  <td className="py-2.5">
                    <Detail row={r} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {next != null && (
            <div className="mt-4 flex justify-center">
              <Button disabled={loadingMore} onClick={() => void more()}>
                {loadingMore ? "Loading…" : "Load more"}
              </Button>
            </div>
          )}
        </>
      )}
    </Card>
  );
}

function Detail({ row }: { row: AuditRow }) {
  const bullets = auditBullets(row);
  if (bullets) {
    return (
      <ul className="mt-1 list-disc space-y-0.5 pl-4 text-2xs text-ink-secondary lg:mt-0">
        {bullets.map((b, i) => (
          <li key={i} className="[overflow-wrap:anywhere]">
            {maskMoneyText(b)}
          </li>
        ))}
      </ul>
    );
  }
  return (
    <p className="mt-1 text-2xs text-ink-secondary [overflow-wrap:anywhere] lg:mt-0">
      {row.detail ? maskMoneyText(row.detail) : "—"}
      {row.ip && <span className="text-ink-muted"> · {row.ip}</span>}
    </p>
  );
}

function FilterSelect({
  label,
  value,
  options,
  names,
  onChange,
}: {
  label: string;
  value: string;
  options: string[];
  names?: Record<string, string>;
  onChange: (value: string) => void;
}) {
  return (
    <label className="block text-2xs uppercase tracking-[0.12em] text-ink-muted">
      {label}
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="mt-1 block w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs normal-case tracking-normal text-ink outline-none focus:border-brand"
      >
        <option value="">All</option>
        {options.map((o) => (
          <option key={o} value={o}>
            {names?.[o] ?? o}
          </option>
        ))}
      </select>
    </label>
  );
}
