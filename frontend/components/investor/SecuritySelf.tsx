"use client";

import { useEffect, useState } from "react";

import { Notice, PasswordField } from "@/components/investor/AuthParts";
import { investorSignOut, notReady, portalGet } from "@/lib/investor/client";
import { normalizeTotp, passwordIssues, validTotp } from "@/lib/investor/validate";

type Event = { ts_ms: number; kind: string; ok: boolean; ip: string; device: string; new_device: boolean };
type Security = {
  recovery_codes_left: number;
  password_changed_ms: number | null;
  history: Event[];
  alerts: Event[];
  reset_request: { status: string; created_ms: number } | null;
};

function when(ms: number): string {
  return new Date(ms).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

async function post(body: Record<string, unknown>): Promise<{ ok: boolean; data: Record<string, unknown> }> {
  try {
    const res = await fetch("/api/investor/session/security", { method: "POST", credentials: "same-origin",
      headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    return { ok: res.ok, data: (await res.json().catch(() => ({}))) as Record<string, unknown> };
  } catch {
    return { ok: false, data: { detail: "The portal could not be reached. Please try again." } };
  }
}

const field = "block min-h-[44px] w-full rounded-lg border border-hairline bg-plane/60 px-3 text-[16px] text-ink outline-none focus:border-brand";
const button = "inline-flex min-h-[42px] items-center justify-center rounded-lg border border-hairline bg-surface-raised px-4 text-2xs font-semibold uppercase tracking-[0.14em] text-ink transition-colors hover:border-brand/60 hover:text-brand disabled:opacity-60";

/** The partner's own security: sign-in history and alerts, password, recovery codes, authenticator reset. */
export function SecuritySelf({ username }: { username: string | null }) {
  const [sec, setSec] = useState<Security | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const [open, setOpen] = useState<"password" | "codes" | null>(null);
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [totp, setTotp] = useState("");
  const [msg, setMsg] = useState<{ tone: "error" | "good" | "info"; text: string } | null>(null);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);

  const load = () =>
    portalGet("/security")
      .then((v) => setSec(v as Security))
      .catch((e) => {
        if (notReady(e)) setUnavailable(true);
      });
  useEffect(() => {
    void load();
  }, []);

  if (unavailable) return null;

  const changePassword = async () => {
    const issues = passwordIssues(next, username ?? "");
    if (issues.length) return setMsg({ tone: "error", text: `New password: ${issues.join("; ")}.` });
    if (!validTotp(totp)) return setMsg({ tone: "error", text: "Enter the six-digit code from your authenticator app." });
    setBusy(true);
    const r = await post({ action: "password", current, new: next, totp });
    setBusy(false);
    setCurrent("");
    setTotp("");
    if (!r.ok) return setMsg({ tone: "error", text: String(r.data.detail ?? "The password was not changed.") });
    setNext("");
    setMsg({ tone: "good", text: "Your password is changed. You are signed out everywhere; sign in again with the new one." });
    window.setTimeout(() => void investorSignOut("signedout"), 2500);
  };

  const newCodes = async () => {
    if (!validTotp(totp)) return setMsg({ tone: "error", text: "Enter the six-digit code from your authenticator app." });
    setBusy(true);
    const r = await post({ action: "recovery-codes", password: current, totp });
    setBusy(false);
    setCurrent("");
    setTotp("");
    if (!r.ok || !Array.isArray(r.data.codes)) return setMsg({ tone: "error", text: String(r.data.detail ?? "No codes were issued.") });
    setCodes(r.data.codes as string[]);
    setOpen(null);
    setMsg(null);
    void load();
  };

  const askReset = async () => {
    setBusy(true);
    const r = await post({ action: "reset-request" });
    setBusy(false);
    setMsg(r.ok ? { tone: "info", text: "Meridian has your request. Your relationship manager will confirm it with you and give you a one-time code to set up a new authenticator." }
      : { tone: "error", text: String(r.data.detail ?? "The request could not be sent.") });
    void load();
  };

  return (
    <div className="mt-6 space-y-4" data-testid="partner-security">
      {msg && <Notice tone={msg.tone}>{msg.text}</Notice>}
      {codes && (
        <div className="rounded-xl border border-brand/40 bg-brand-dim p-4">
          <p className="text-sm font-medium text-ink">Your recovery codes</p>
          <p className="mt-1 text-xs text-ink-secondary">Each works once in place of an authenticator code. Keep them somewhere safe and offline: they will not be shown again.</p>
          <ul className="mt-3 grid grid-cols-2 gap-2 font-mono text-sm text-ink">
            {codes.map((c) => <li key={c}>{c}</li>)}
          </ul>
          <button type="button" className={`${button} mt-3`} onClick={() => setCodes(null)}>I have saved them</button>
        </div>
      )}
      {sec && sec.alerts.length > 0 && (
        <div className="rounded-xl border border-warning/40 bg-warning/5 p-3">
          <p className="text-2xs font-semibold uppercase tracking-[0.12em] text-warning">Sign-in alerts</p>
          <ul className="mt-2 space-y-1 text-xs text-ink-secondary">
            {sec.alerts.slice(0, 5).map((a) => (
              <li key={`${a.ts_ms}-${a.kind}`}>
                {when(a.ts_ms)} · {a.ok ? (a.kind === "recovery_code" ? "signed in with a recovery code" : "signed in from a new device") : "a failed sign-in attempt"} · {a.device}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-2xs text-ink-muted">Not you? Change your password now and tell your relationship manager.</p>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        <button type="button" className={button} onClick={() => { setOpen(open === "password" ? null : "password"); setMsg(null); }}>Change password</button>
        <button type="button" className={button} onClick={() => { setOpen(open === "codes" ? null : "codes"); setMsg(null); }}>
          {sec && sec.recovery_codes_left > 0 ? `Recovery codes (${sec.recovery_codes_left} left)` : "Get recovery codes"}
        </button>
        <button type="button" className={button} disabled={busy || sec?.reset_request?.status === "pending"} onClick={() => void askReset()}>
          {sec?.reset_request?.status === "pending" ? "Authenticator reset requested" : "New phone? Reset authenticator"}
        </button>
      </div>
      {open && (
        <div className="space-y-3 rounded-xl border border-hairline p-4">
          <PasswordField label={open === "password" ? "Current password" : "Password"} name="current" value={current} onChange={setCurrent} autoComplete="current-password" />
          {open === "password" && <PasswordField label="New password (12+ characters)" name="new-password" value={next} onChange={setNext} autoComplete="new-password" />}
          <label className="block text-xs text-ink-muted">
            Code from your authenticator
            <input className={`${field} mt-1.5 font-mono`} inputMode="numeric" autoComplete="one-time-code" maxLength={7} value={totp}
              onChange={(e) => setTotp(normalizeTotp(e.target.value))} />
          </label>
          <button type="button" className={button} disabled={busy} onClick={() => void (open === "password" ? changePassword() : newCodes())}>
            {busy ? "Working…" : open === "password" ? "Change password" : "Issue ten new codes"}
          </button>
          {open === "codes" && <p className="text-2xs text-ink-muted">New codes replace any you have now.</p>}
        </div>
      )}
      {sec && (
        <details className="rounded-xl border border-hairline p-3">
          <summary className="cursor-pointer text-xs text-ink">Recent sign-ins</summary>
          <ul className="mt-2 divide-y divide-hairline text-xs">
            {sec.history.length === 0 && <li className="py-2 text-ink-muted">No sign-ins recorded yet.</li>}
            {sec.history.slice(0, 12).map((h) => (
              <li key={`${h.ts_ms}-${h.kind}-${h.ok}`} className="flex flex-wrap justify-between gap-2 py-2">
                <span className="text-ink-secondary">{when(h.ts_ms)} · {h.device}</span>
                <span className={h.ok ? "text-ink-muted" : "text-warning"}>{h.ok ? (h.kind === "recovery_code" ? "recovery code" : "signed in") : "failed"}</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </div>
  );
}
