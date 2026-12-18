"use client";

import { useMemo, useState, type InputHTMLAttributes, type ReactNode } from "react";

import { encodeQr, qrPath } from "@/lib/investor/qr";
import { PASSWORD_MIN, passwordStrength } from "@/lib/investor/validate";

/** The frosted card the partner sign-in and activation sit in. */
export function AuthCard({ eyebrow, title, children, footer }: { eyebrow: string; title: string; children: ReactNode; footer?: ReactNode }) {
  return (
    <div className="inv-panel inv-rise mt-8 w-full max-w-md rounded-2xl border border-hairline px-5 py-7 sm:mt-10 sm:px-9 sm:py-9" style={{ animationDelay: "900ms" }}>
      <p className="text-gold text-2xs font-semibold uppercase tracking-[0.3em]">{eyebrow}</p>
      <h2 className="mt-3 text-2xl font-light tracking-[0.04em] text-ink">{title}</h2>
      <div className="mt-6">{children}</div>
      {footer && <div className="mt-7 border-t border-hairline pt-5 text-center text-xs text-ink-muted">{footer}</div>}
    </div>
  );
}

export function TextField({
  label,
  hint,
  error,
  right,
  ...input
}: { label: string; hint?: ReactNode; error?: string | null; right?: ReactNode } & InputHTMLAttributes<HTMLInputElement>) {
  return (
    <label className="block">
      <span className="text-2xs font-semibold uppercase tracking-[0.18em] text-ink-secondary">{label}</span>
      <span className="relative mt-1.5 block">
        <input
          {...input}
          className={`block min-h-[48px] w-full rounded-lg border bg-plane/60 px-3.5 text-[16px] text-ink outline-none transition-colors placeholder:text-ink-muted/60 focus:border-brand focus:bg-plane/80 ${error ? "border-loss/60" : "border-hairline"} ${right ? "pr-16" : ""} ${input.className ?? ""}`}
        />
        {right && <span className="absolute inset-y-0 right-1.5 flex items-center">{right}</span>}
      </span>
      {error ? <span className="mt-1.5 block text-xs text-loss">{error}</span> : hint ? <span className="mt-1.5 block text-xs text-ink-muted">{hint}</span> : null}
    </label>
  );
}

/** A password field with a show / hide switch. */
export function PasswordField(props: { label: string; value: string; onChange: (v: string) => void; autoComplete: string; hint?: ReactNode; error?: string | null; name: string }) {
  const [shown, setShown] = useState(false);
  return (
    <TextField
      label={props.label}
      name={props.name}
      type={shown ? "text" : "password"}
      value={props.value}
      onChange={(e) => props.onChange(e.target.value)}
      autoComplete={props.autoComplete}
      autoCapitalize="none"
      autoCorrect="off"
      spellCheck={false}
      maxLength={256}
      required
      hint={props.hint}
      error={props.error}
      right={
        <button
          type="button"
          onClick={() => setShown((s) => !s)}
          className="min-h-[36px] rounded-md px-2 text-2xs font-semibold uppercase tracking-[0.12em] text-ink-muted hover:text-brand"
          aria-label={shown ? "Hide password" : "Show password"}
        >
          {shown ? "Hide" : "Show"}
        </button>
      }
    />
  );
}

/** Six digits from an authenticator app, in six quiet boxes that are really one field. */
export function CodeField({ value, onChange, label = "Authenticator code", autoFocus = false }: { value: string; onChange: (v: string) => void; label?: string; autoFocus?: boolean }) {
  const [focused, setFocused] = useState(false);
  return (
    <label className="block">
      <span className="text-2xs font-semibold uppercase tracking-[0.18em] text-ink-secondary">{label}</span>
      <span className="relative mt-1.5 block">
        <span className="pointer-events-none grid grid-cols-6 gap-2" aria-hidden="true">
          {Array.from({ length: 6 }, (_, i) => {
            const active = focused && (i === Math.min(value.length, 5));
            return (
              <span
                key={i}
                className={`flex h-12 items-center justify-center rounded-lg border bg-plane/60 text-xl font-light text-ink tnum transition-colors sm:h-14 ${active ? "border-brand shadow-[0_0_0_3px_rgba(212,175,55,0.15)]" : value[i] ? "border-brand/40" : "border-hairline"}`}
              >
                {value[i] ?? ""}
              </span>
            );
          })}
        </span>
        <input
          name="totp"
          value={value}
          onChange={(e) => onChange(e.target.value.replace(/\D/g, "").slice(0, 6))}
          onFocus={() => setFocused(true)}
          onBlur={() => setFocused(false)}
          inputMode="numeric"
          autoComplete="one-time-code"
          pattern="[0-9]{6}"
          maxLength={6}
          required
          autoFocus={autoFocus}
          aria-label={label}
          className="absolute inset-0 h-full w-full cursor-text rounded-lg bg-transparent text-transparent caret-transparent opacity-0 outline-none"
        />
      </span>
    </label>
  );
}

export function Notice({ tone, children }: { tone: "info" | "error" | "good"; children: ReactNode }) {
  const cls = tone === "error" ? "border-loss/40 bg-loss/10 text-loss" : tone === "good" ? "border-profit/40 bg-profit/10 text-profit" : "border-brand/30 bg-brand-dim text-ink-secondary";
  return (
    <p role={tone === "error" ? "alert" : "status"} className={`rounded-lg border px-3.5 py-2.5 text-xs leading-relaxed ${cls}`}>
      {children}
    </p>
  );
}

export function GoldButton({ children, busy, disabled, type = "submit", onClick }: { children: ReactNode; busy?: boolean; disabled?: boolean; type?: "submit" | "button"; onClick?: () => void }) {
  return (
    <button
      type={type}
      onClick={onClick}
      disabled={disabled || busy}
      className="btn-gold inline-flex min-h-[50px] w-full items-center justify-center gap-2 rounded-lg px-5 text-xs font-semibold uppercase tracking-[0.2em] text-[color:var(--plane)] transition-opacity disabled:cursor-not-allowed disabled:opacity-50"
    >
      {busy && <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current border-t-transparent" aria-hidden="true" />}
      {children}
    </button>
  );
}

/** The strength meter: four bars that fill and warm from muted to gold. */
export function StrengthMeter({ password, username }: { password: string; username: string }) {
  const s = passwordStrength(password, username);
  const colours = ["bg-loss", "bg-loss", "bg-warning", "bg-brand", "bg-profit"];
  return (
    <div className="mt-2" aria-live="polite">
      <div className="grid grid-cols-4 gap-1.5" aria-hidden="true">
        {[1, 2, 3, 4].map((i) => (
          <span key={i} className={`h-1 rounded-full transition-colors duration-500 ${password && s.score >= i ? colours[s.score] : password && i === 1 ? "bg-loss/70" : "bg-hairline"}`} />
        ))}
      </div>
      <p className="mt-1.5 flex justify-between text-2xs uppercase tracking-[0.14em] text-ink-muted">
        <span>{password ? s.label : "Strength"}</span>
        {/* Long enough or not, never the exact length: a count on screen tells an onlooker how long it is. */}
        <span>{password ? (password.length >= PASSWORD_MIN ? "Long enough" : `Too short · ${PASSWORD_MIN} or more`) : `${PASSWORD_MIN} or more`}</span>
      </p>
    </div>
  );
}

/**
 * The enrolment link as a QR code, drawn here (lib/investor/qr.ts): the link holds
 * the partner's authenticator secret and is never sent to any other service.
 * Dark on white whatever the theme, which every camera reads.
 */
export function QrCode({ text, label }: { text: string; label: string }) {
  const qr = useMemo(() => {
    try {
      return encodeQr(text, "M");
    } catch {
      return null;
    }
  }, [text]);
  if (!qr) return null;
  const box = qr.size + 8;
  return (
    <div className="mx-auto w-full max-w-[240px] rounded-2xl border border-brand/40 bg-white p-3 shadow-[0_20px_60px_-30px_rgba(212,175,55,0.6)]">
      <svg viewBox={`0 0 ${box} ${box}`} className="block h-auto w-full" role="img" aria-label={label} shapeRendering="crispEdges">
        <rect width={box} height={box} fill="#ffffff" />
        <path d={qrPath(qr)} fill="#0a0a0a" />
      </svg>
    </div>
  );
}
