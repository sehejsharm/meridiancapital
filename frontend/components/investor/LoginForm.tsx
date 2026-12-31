"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { AuthCard, CodeField, GoldButton, Notice, PasswordField, TextField } from "@/components/investor/AuthParts";
import { HONEYPOT_FIELD } from "@/lib/honeypot";
import { sessionPost } from "@/lib/investor/client";
import { markInvestorSignedIn } from "@/lib/investor/guard";
import { INVESTOR_RETURN_PATH, allowedReturn } from "@/lib/returnPath";
import { normalizeRecoveryCode, normalizeUsername, validTotp, validUsername } from "@/lib/investor/validate";
import { wakeDoor } from "@/lib/wakeDoor";

const ARRIVALS: Record<string, string> = {
  expired: "For your security your session has ended. Please sign in again.",
  away: "You were signed out because the portal was left in the background. Please sign in again.",
  signedout: "You have signed out. Thank you.",
  activated: "Your account is ready. Sign in with your new username, password and authenticator code.",
};

/** Username, password and the authenticator's six digits. */
export function LoginForm() {
  const params = useSearchParams();
  const arrival = Object.keys(ARRIVALS).find((k) => params.get(k) === "1");
  useEffect(() => wakeDoor("/investor/portal"), []);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [recovery, setRecovery] = useState<string | null>(null);
  const [resetNote, setResetNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const trap = useRef("");

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    const name = normalizeUsername(username);
    if (!validUsername(name) || !password) {
      setError("Enter your username and password.");
      return;
    }
    const second = recovery !== null ? normalizeRecoveryCode(recovery) : totp;
    if (recovery !== null && !second) {
      setError("Enter one of your recovery codes (eight letters and digits, like ABCD-EFGH).");
      return;
    }
    if (recovery === null && !validTotp(totp)) {
      setError("Enter the six-digit code from your authenticator app.");
      return;
    }
    setBusy(true);
    setError(null);
    const res = await sessionPost("", { username: name, password, totp: second, [HONEYPOT_FIELD]: trap.current });
    if (res.ok) {
      markInvestorSignedIn();
      setPassword("");
      // Back to where the session ended (an allow-listed portal section only), else the portal.
      window.location.replace(allowedReturn(params.get("next"), "investor") ?? INVESTOR_RETURN_PATH);
      return;
    }
    setBusy(false);
    setTotp("");
    setError(typeof res.data.detail === "string" ? res.data.detail : "Sign-in failed. Please try again.");
  };

  // Lost the authenticator: ask Meridian for a reset with username and password. The answer is
  // the same either way (nothing to probe); the owner approves it and hands over a new code.
  const askReset = async () => {
    const name = normalizeUsername(username);
    if (!validUsername(name) || !password) {
      setError("Enter your username and password first, then ask for a reset.");
      return;
    }
    setError(null);
    try {
      await fetch("/api/investor/session/security", { method: "POST", headers: { "Content-Type": "application/json" }, credentials: "same-origin",
        body: JSON.stringify({ action: "reset-request", username: name, password }) });
    } catch {
      /* the same message either way */
    }
    setResetNote("If those details are right, Meridian has your request. Your relationship manager will confirm who you are and give you a one-time code to set up a new authenticator.");
  };

  return (
    <AuthCard
      eyebrow="Partners"
      title="Partner sign-in"
      footer={
        <>
          First time here?{" "}
          <Link href="/investor/activate" className="font-semibold text-brand hover:text-brand-bright">
            Activate your account
          </Link>
          <span className="mx-2 text-ink-muted/50">·</span>
          <Link href="/investor" className="hover:text-ink">
            Back
          </Link>
        </>
      }
    >
      <form onSubmit={submit} className="space-y-5" noValidate>
        {arrival && !error && <Notice tone={arrival === "activated" ? "good" : "info"}>{ARRIVALS[arrival]}</Notice>}
        {error && <Notice tone="error">{error}</Notice>}
        <TextField
          label="Username"
          name="username"
          value={username}
          onChange={(e) => setUsername(e.target.value)}
          autoComplete="username"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          maxLength={32}
          required
          autoFocus
        />
        <PasswordField label="Password" name="password" value={password} onChange={setPassword} autoComplete="current-password" />
        {recovery === null ? (
          <CodeField value={totp} onChange={setTotp} />
        ) : (
          <TextField label="Recovery code" name="recovery" value={recovery} onChange={(e) => setRecovery(e.target.value.toUpperCase().slice(0, 9))}
            autoComplete="one-time-code" autoCapitalize="characters" autoCorrect="off" spellCheck={false} maxLength={9} placeholder="ABCD-EFGH" />
        )}
        <div className="flex flex-wrap justify-between gap-2 text-2xs">
          <button type="button" className="text-brand hover:text-brand-bright" onClick={() => { setRecovery(recovery === null ? "" : null); setError(null); }}>
            {recovery === null ? "Use a recovery code instead" : "Use my authenticator app"}
          </button>
          <button type="button" className="text-ink-muted hover:text-ink" onClick={() => void askReset()}>
            Lost your authenticator?
          </button>
        </div>
        {resetNote && <Notice tone="info">{resetNote}</Notice>}
        {/* For bots only: people never see it, password managers do not fill it. */}
        <input
          type="text"
          name={HONEYPOT_FIELD}
          tabIndex={-1}
          autoComplete="off"
          aria-hidden="true"
          className="absolute -left-[9999px] h-px w-px opacity-0"
          onChange={(e) => {
            trap.current = e.target.value;
          }}
        />
        <GoldButton busy={busy}>{busy ? "Signing in" : "Sign in"}</GoldButton>
        <p className="text-center text-2xs leading-relaxed text-ink-muted">
          Sessions end when you close the browser, leave the page for 30 seconds, or after 30 minutes.
        </p>
      </form>
    </AuthCard>
  );
}
