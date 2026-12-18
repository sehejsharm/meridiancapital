"use client";

import Link from "next/link";
import { useMemo, useRef, useState } from "react";

import { AuthCard, CodeField, GoldButton, Notice, PasswordField, QrCode, StrengthMeter, TextField } from "@/components/investor/AuthParts";
import { HONEYPOT_FIELD } from "@/lib/honeypot";
import { sessionPost } from "@/lib/investor/client";
import { markInvestorSignedIn } from "@/lib/investor/guard";
import {
  PASSWORD_MIN,
  groupSecret,
  normalizeInviteCode,
  normalizeUsername,
  parseOtpauth,
  passwordIssues,
  validInviteCode,
  validTotp,
  validUsername,
} from "@/lib/investor/validate";

type Step = "code" | "account" | "enrol" | "confirm" | "done";
const STEPS: [Step, string][] = [
  ["code", "Invite"],
  ["account", "Account"],
  // Short enough for a phone's four columns ("AUTHENTICAT…" was cut); the step itself explains it.
  ["enrol", "2-step"],
  ["confirm", "Confirm"],
];

/**
 * Invite code → username and password → authenticator enrolment (a QR code drawn
 * in the page) → the first code → done. Nothing is stored in the browser on the
 * way; the enrolment link lives only in this page's memory and is dropped when done.
 */
export function ActivateFlow() {
  const [step, setStep] = useState<Step>("code");
  const [code, setCode] = useState("");
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [uri, setUri] = useState<string | null>(null);
  const [totp, setTotp] = useState("");
  const [signedIn, setSignedIn] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showKey, setShowKey] = useState(false);
  const trap = useRef("");

  const name = normalizeUsername(username);
  const issues = useMemo(() => passwordIssues(password, name), [password, name]);
  const otp = uri ? parseOtpauth(uri) : null;
  const index = STEPS.findIndex(([s]) => s === step);

  const go = (next: Step) => {
    setError(null);
    setStep(next);
  };

  const submitCode = (e: React.FormEvent) => {
    e.preventDefault();
    const c = normalizeInviteCode(code);
    if (!validInviteCode(c)) {
      setError("Enter the invite code exactly as it was given to you.");
      return;
    }
    setCode(c);
    go("account");
  };

  const submitAccount = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    if (!validUsername(name)) {
      setError("Choose a username of 3 to 32 letters, digits, dots, dashes or underscores, starting with a letter or digit.");
      return;
    }
    if (issues.length) {
      setError(`Your password needs: ${issues.join("; ").toLowerCase()}.`);
      return;
    }
    if (password !== again) {
      setError("The two passwords do not match.");
      return;
    }
    setBusy(true);
    setError(null);
    const res = await sessionPost("/activate", { code, username: name, password, [HONEYPOT_FIELD]: trap.current });
    setBusy(false);
    if (res.ok && typeof res.data.otpauth_uri === "string") {
      setUri(res.data.otpauth_uri);
      setPassword("");
      setAgain("");
      go("enrol");
      return;
    }
    const detail = typeof res.data.detail === "string" ? res.data.detail : "Activation failed. Please try again.";
    setError(detail);
    if (/invite code/i.test(detail)) setStep("code");
  };

  const submitConfirm = async (e: React.FormEvent) => {
    e.preventDefault();
    if (busy) return;
    if (!validTotp(totp)) {
      setError("Enter the six-digit code your authenticator app shows for Meridian Capital.");
      return;
    }
    setBusy(true);
    setError(null);
    const res = await sessionPost("/confirm", { code, totp });
    setBusy(false);
    if (res.ok) {
      setUri(null);
      setCode("");
      if (res.data.signed_in === true) {
        markInvestorSignedIn();
        setSignedIn(true);
      }
      go("done");
      return;
    }
    setTotp("");
    const detail = typeof res.data.detail === "string" ? res.data.detail : "That code did not match. Please try the next one.";
    setError(detail);
    if (/invite code/i.test(detail)) setStep("code");
    else if (/username is taken/i.test(detail)) setStep("account");
  };

  return (
    <AuthCard
      eyebrow="Partners"
      title={step === "done" ? "You're all set" : "Activate your account"}
      footer={
        step === "done" ? undefined : (
          <>
            Already activated?{" "}
            <Link href="/investor/login" className="font-semibold text-brand hover:text-brand-bright">
              Partner sign-in
            </Link>
          </>
        )
      }
    >
      {step !== "done" && (
        <ol className="mb-6 grid grid-cols-4 gap-2" aria-label="Activation steps">
          {STEPS.map(([s, label], i) => (
            <li key={s} className="min-w-0" aria-current={i === index ? "step" : undefined}>
              <span className={`block h-0.5 rounded-full transition-colors duration-700 ${i <= index ? "bg-brand" : "bg-hairline"}`} />
              <span title={label} className={`mt-1.5 block truncate text-[10px] uppercase tracking-[0.14em] ${i === index ? "text-brand" : "text-ink-muted"}`}>{label}</span>
            </li>
          ))}
        </ol>
      )}

      {error && (
        <div className="mb-5">
          <Notice tone="error">{error}</Notice>
        </div>
      )}

      {step === "code" && (
        <form onSubmit={submitCode} className="space-y-5" noValidate>
          <p className="text-sm leading-relaxed text-ink-secondary">
            Meridian sends each partner a one-time invite code. It is valid for 72 hours and can be used once.
          </p>
          <TextField
            label="Invite code"
            name="invite"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            autoComplete="off"
            autoCapitalize="characters"
            autoCorrect="off"
            spellCheck={false}
            maxLength={80}
            placeholder="XXXX-XXXX-XXXX"
            className="tracking-[0.18em]"
            required
            autoFocus
          />
          <GoldButton>Continue</GoldButton>
        </form>
      )}

      {step === "account" && (
        <form onSubmit={submitAccount} className="space-y-5" noValidate>
          <TextField
            label="Choose a username"
            name="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            maxLength={32}
            hint="3 to 32 characters: letters, digits, dots, dashes or underscores."
            required
            autoFocus
          />
          <div>
            <PasswordField
              label="Choose a password"
              name="new-password"
              value={password}
              onChange={setPassword}
              autoComplete="new-password"
              hint={`At least ${PASSWORD_MIN} characters. A few unrelated words make a strong, memorable password.`}
            />
            <StrengthMeter password={password} username={name} />
            {password && issues.length > 0 && (
              <ul className="mt-2 space-y-0.5 text-xs text-ink-muted">
                {issues.map((i) => (
                  <li key={i}>· {i}</li>
                ))}
              </ul>
            )}
          </div>
          <PasswordField
            label="Repeat the password"
            name="repeat-password"
            value={again}
            onChange={setAgain}
            autoComplete="new-password"
            error={again && again !== password ? "The passwords do not match yet." : null}
          />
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
          <GoldButton busy={busy} disabled={!name || issues.length > 0 || password !== again}>
            {busy ? "Creating your account" : "Continue"}
          </GoldButton>
          <button type="button" onClick={() => go("code")} className="block w-full text-center text-2xs uppercase tracking-[0.14em] text-ink-muted hover:text-ink">
            ← Change invite code
          </button>
        </form>
      )}

      {step === "enrol" && uri && (
        <div className="space-y-5">
          <p className="text-sm leading-relaxed text-ink-secondary">
            Two-step sign-in is required. Open an authenticator app (Google Authenticator, Microsoft Authenticator, 1Password or
            similar) and scan this code.
          </p>
          <QrCode text={uri} label="QR code to add Meridian Capital to your authenticator app" />
          {otp && (
            <div className="text-center">
              <button type="button" onClick={() => setShowKey((s) => !s)} className="text-2xs uppercase tracking-[0.14em] text-brand hover:text-brand-bright">
                {showKey ? "Hide the key" : "Can't scan? Enter a key instead"}
              </button>
              {showKey && (
                <p className="mt-3 rounded-lg border border-hairline bg-plane/60 px-3 py-3 font-mono text-sm tracking-[0.12em] text-ink select-all [overflow-wrap:anywhere]">
                  {groupSecret(otp.secret)}
                </p>
              )}
            </div>
          )}
          <Notice tone="info">Keep this private. Anyone who sees this code or key can generate your sign-in codes.</Notice>
          <GoldButton type="button" onClick={() => go("confirm")}>
            I've added it
          </GoldButton>
        </div>
      )}

      {step === "confirm" && (
        <form onSubmit={submitConfirm} className="space-y-5" noValidate>
          <p className="text-sm leading-relaxed text-ink-secondary">Enter the six-digit code your authenticator now shows for Meridian Capital.</p>
          <CodeField value={totp} onChange={setTotp} autoFocus />
          <GoldButton busy={busy}>{busy ? "Confirming" : "Confirm"}</GoldButton>
          {uri && (
            <button type="button" onClick={() => go("enrol")} className="block w-full text-center text-2xs uppercase tracking-[0.14em] text-ink-muted hover:text-ink">
              ← Show the QR code again
            </button>
          )}
        </form>
      )}

      {step === "done" && (
        <div className="space-y-6 text-center">
          <div className="mx-auto flex h-16 w-16 items-center justify-center rounded-full border border-brand/50 bg-brand-dim text-2xl text-brand shadow-[0_0_40px_-8px_rgba(212,175,55,0.6)]" aria-hidden="true">
            ✓
          </div>
          <p className="text-sm leading-relaxed text-ink-secondary">
            Your account is active and protected by two-step sign-in. Each time you sign in you will need your username, password
            and a code from your authenticator app.
          </p>
          {signedIn ? (
            <GoldButton type="button" onClick={() => window.location.replace("/investor/portal")}>
              Enter your portal
            </GoldButton>
          ) : (
            <GoldButton type="button" onClick={() => window.location.replace("/investor/login?activated=1")}>
              Continue to sign-in
            </GoldButton>
          )}
        </div>
      )}
    </AuthCard>
  );
}
