"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useRef, useState } from "react";

import { AuthCard, CodeField, GoldButton, Notice, PasswordField, TextField } from "@/components/investor/AuthParts";
import { HONEYPOT_FIELD } from "@/lib/honeypot";
import { sessionPost } from "@/lib/investor/client";
import { markInvestorSignedIn } from "@/lib/investor/guard";
import { normalizeUsername, validTotp, validUsername } from "@/lib/investor/validate";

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
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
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
    if (!validTotp(totp)) {
      setError("Enter the six-digit code from your authenticator app.");
      return;
    }
    setBusy(true);
    setError(null);
    const res = await sessionPost("", { username: name, password, totp, [HONEYPOT_FIELD]: trap.current });
    if (res.ok) {
      markInvestorSignedIn();
      setPassword("");
      window.location.replace("/investor/portal");
      return;
    }
    setBusy(false);
    setTotp("");
    setError(typeof res.data.detail === "string" ? res.data.detail : "Sign-in failed. Please try again.");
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
        <CodeField value={totp} onChange={setTotp} />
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
