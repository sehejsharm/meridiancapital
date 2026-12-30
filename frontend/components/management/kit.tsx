"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";

import { money, pnlClass, signedMoney, signedPercent } from "@/lib/format";
import { FitMoney } from "@/components/FitMoney";
import { useRollIn } from "@/lib/management";
import { sensitive } from "@/lib/presentation";

/**
 * The control center's instruments: panels with a faceplate scale, dense read-outs, status
 * lights, segmented switches, sheets for the owner's forms. Built on the desk's own finish
 * (globals.css styles every "rounded + border-hairline + bg-surface" panel once).
 */

export function Panel({
  title,
  kicker,
  action,
  children,
  className = "",
  bodyClass = "p-4 sm:p-5",
  index = 0,
}: {
  title?: ReactNode;
  kicker?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
  bodyClass?: string;
  /** Position in the page, for the staggered entrance. */
  index?: number;
}) {
  return (
    <section
      className={`mc-rise relative min-w-0 rounded-xl border border-hairline bg-surface [overflow-wrap:anywhere] ${className}`}
      style={{ ["--i" as string]: index }}
    >
      <div className="mc-scale pointer-events-none absolute inset-x-6 top-0 h-1.5 opacity-60" aria-hidden="true" />
      {(title || action) && (
        <header className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 border-b border-hairline px-4 py-3 sm:px-5">
          <div className="min-w-0">
            {title && <h2 className="text-gold text-2xs font-semibold uppercase tracking-[0.22em]">{title}</h2>}
            {kicker && <p className="mt-1 text-2xs text-ink-muted">{kicker}</p>}
          </div>
          {action && <div className="flex min-w-0 flex-wrap items-center gap-2">{action}</div>}
        </header>
      )}
      <div className={bodyClass}>{children}</div>
    </section>
  );
}

/** A labelled figure: the instrument read-out. */
export function Readout({
  label,
  value,
  sub,
  tone = "text-ink",
  size = "md",
}: {
  label: ReactNode;
  value: ReactNode;
  sub?: ReactNode;
  tone?: string;
  size?: "sm" | "md" | "lg";
}) {
  const sizes = { sm: "text-sm", md: "text-lg sm:text-xl", lg: "text-2xl sm:text-3xl" };
  return (
    <div className="min-w-0">
      {/* A long label wraps onto a second line rather than being cut ("PERFORMANCE CRYSTALLIZ…"), and so does the line
          under the figure ("₹375.34 profit, ₹1,62…"). */}
      <div className="break-words text-2xs uppercase tracking-[0.16em] text-ink-muted">{label}</div>
      <div className={`mt-1 truncate font-semibold tabular-nums tracking-tight ${sizes[size]} ${tone}`}>{value}</div>
      {sub && <div className="mt-0.5 break-words text-2xs tabular-nums text-ink-muted">{sub}</div>}
    </div>
  );
}

/** A signed P&L in rupees with its return beside it, coloured by sign. */
export function PnlPair({ pnl, ret, compact = false }: { pnl: number | null; ret: number | null; compact?: boolean }) {
  return (
    <span className={`tabular-nums ${pnl !== null && Math.abs(pnl) >= 0.005 ? pnlClass(pnl, 0.005) : pnlClass(ret)}`}>
      {(pnl !== null || ret === null) && signedMoney(pnl)}
      {ret !== null && (
        <span className={pnl === null ? "" : `${compact ? "ml-1" : "ml-1.5"} text-[0.85em]`}>{signedPercent(ret, 2)}</span>
      )}
    </span>
  );
}

/** A money figure that rolls up from zero when it first appears. */
export function RollMoney({ value, signed = false, fit = false }: { value: number | null; signed?: boolean; fit?: boolean }) {
  const shown = useRollIn(value);
  // fit: never cut off in a narrow cell; steps down to lakhs or crores instead (FitMoney).
  if (fit) return <FitMoney value={shown} signed={signed} />;
  return <>{signed ? signedMoney(shown) : money(shown)}</>;
}

const LIGHT_TONE = {
  good: "text-good",
  warning: "text-warning",
  critical: "text-critical",
  brand: "text-brand",
  muted: "text-ink-muted",
} as const;
export type LightTone = keyof typeof LIGHT_TONE;

/** A status light; `live` spreads a ring from it. Always paired with words, never colour alone. */
export function Light({ tone, live = false }: { tone: LightTone; live?: boolean }) {
  return (
    <span className={`relative inline-flex h-2 w-2 shrink-0 ${LIGHT_TONE[tone]}`} aria-hidden="true">
      <span className={`h-2 w-2 rounded-full bg-current ${live ? "mc-ping" : ""}`} />
    </span>
  );
}

export function Segmented<T extends string>({
  options,
  value,
  onChange,
  label,
  size = "sm",
}: {
  options: { value: T; label: ReactNode }[];
  value: T;
  onChange: (v: T) => void;
  label: string;
  size?: "sm" | "xs";
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex max-w-full flex-wrap gap-0.5 rounded-lg border border-hairline bg-surface-raised p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={`rounded-md font-semibold uppercase tracking-[0.12em] transition-colors touch:min-h-[36px] ${
            size === "xs" ? "px-2 py-1 text-[0.625rem]" : "px-2.5 py-1.5 text-2xs"
          } ${value === o.value ? "nav-active" : "text-ink-muted hover:text-ink"}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

const CHIP_TONE = {
  neutral: "border-hairline text-ink-secondary",
  brand: "border-brand/40 bg-brand-dim text-brand",
  good: "border-good/40 text-good",
  warning: "border-warning/50 text-warning",
  critical: "border-critical/50 text-critical",
} as const;

export function Chip({ children, tone = "neutral" }: { children: ReactNode; tone?: keyof typeof CHIP_TONE }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-[0.625rem] font-semibold uppercase tracking-[0.12em] ${CHIP_TONE[tone]}`}
    >
      {children}
    </span>
  );
}

export function ErrorLine({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <p role="alert" className="rounded-lg border border-critical/40 bg-critical/10 px-3 py-2 text-xs text-critical">
      {children}
    </p>
  );
}

/** Loading bars inside a panel: never a confident zero before the figure is read. */
export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div aria-busy="true" aria-label="Loading" className="space-y-2.5">
      {Array.from({ length: rows }, (_, i) => (
        <div key={i} className="mc-sweep h-3.5 rounded bg-surface-raised" style={{ width: `${94 - i * 13}%` }} />
      ))}
    </div>
  );
}

export function Blank({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-[6rem] items-center justify-center rounded-lg border border-dashed border-hairline px-4 py-6 text-center text-xs text-ink-muted">
      {children}
    </div>
  );
}

/** The VM predates the fund books: say what to do, calmly. Never a crash. */
export function BooksMissing({ compact = false }: { compact?: boolean }) {
  return (
    <div
      className={`mc-rise relative overflow-hidden rounded-xl border border-hairline bg-surface ${compact ? "px-5 py-6" : "px-6 py-10 sm:py-14"}`}
      role="status"
    >
      <div className="mx-auto flex max-w-lg flex-col items-center text-center">
        {!compact && (
          <div className="relative h-28 w-28" aria-hidden="true">
            <div className="absolute inset-0 rounded-full border border-brand/25" />
            <div className="absolute inset-4 rounded-full border border-brand/20" />
            <div className="absolute inset-8 rounded-full border border-brand/15" />
            <div className="mc-radar absolute inset-0 rounded-full" />
            <div className="absolute left-1/2 top-1/2 h-1.5 w-1.5 -translate-x-1/2 -translate-y-1/2 rounded-full bg-brand" />
          </div>
        )}
        <p className="mt-5 text-2xs font-semibold uppercase tracking-[0.24em] text-brand">Fund books not found</p>
        <h2 className="mt-2 text-lg font-light text-ink sm:text-xl">This server does not have the fund books yet — update the VM</h2>
        <p className="mt-2 text-xs leading-relaxed text-ink-secondary">
          The dashboard is newer than the control plane. Outside market hours, on the VM:
        </p>
        <code className="mt-3 block w-full rounded-lg border border-hairline bg-surface-raised px-3 py-2 text-left font-mono text-2xs text-ink [overflow-wrap:anywhere]">
          cd ~/meridiancapital &amp;&amp; git pull &amp;&amp; sudo bash backend/deploy/install.sh
        </code>
        <p className="mt-3 text-2xs text-ink-muted">Everything else on the desk keeps working meanwhile.</p>
      </div>
    </div>
  );
}

/** A sheet for an owner's form: bottom sheet on a phone, a dialog on wider screens. */
export function Sheet({ title, onClose, children, wide = false }: { title: string; onClose: () => void; children: ReactNode; wide?: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    window.addEventListener("keydown", onKey);
    box.current?.querySelector<HTMLElement>("input, select, textarea, button")?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div
      className="fixed inset-0 z-40 flex items-end justify-center bg-black/70 p-3 backdrop-blur-sm sm:items-center sm:p-6"
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div
        ref={box}
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={`mc-rise max-h-[88vh] w-full overflow-y-auto rounded-xl border border-hairline bg-surface shadow-2xl ${wide ? "max-w-2xl" : "max-w-md"}`}
      >
        <div className="flex items-center justify-between gap-3 border-b border-hairline px-5 py-3.5">
          <h2 className="text-gold text-2xs font-semibold uppercase tracking-[0.22em]">{title}</h2>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="-mr-2 inline-flex h-9 w-9 items-center justify-center rounded-md text-ink-muted hover:text-ink"
          >
            ✕
          </button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

const INPUT =
  "mt-1 block w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-sm normal-case tracking-normal text-ink outline-none transition-colors focus:border-brand touch:min-h-[44px]";

export function FieldLabel({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="block min-w-0 text-2xs uppercase tracking-[0.14em] text-ink-muted">
      {label}
      {children}
      {hint && <span className="mt-1 block normal-case tracking-normal text-ink-muted">{hint}</span>}
    </label>
  );
}

export function TextInput({
  label,
  value,
  onChange,
  type = "text",
  placeholder,
  hint,
  required,
  step,
  min,
  maxLength = 200,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  type?: "text" | "number" | "date" | "month" | "email";
  placeholder?: string;
  hint?: string;
  required?: boolean;
  step?: string;
  min?: string;
  maxLength?: number;
}) {
  return (
    <FieldLabel label={label} hint={hint}>
      <input
        type={type}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        required={required}
        step={step}
        min={min}
        maxLength={type === "text" || type === "email" ? maxLength : undefined}
        inputMode={type === "number" ? "decimal" : undefined}
        className={`${INPUT} tabular-nums`}
      />
    </FieldLabel>
  );
}

export function SelectInput({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
}) {
  return (
    <FieldLabel label={label}>
      <select value={value} onChange={(e) => onChange(e.target.value)} className={INPUT}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </FieldLabel>
  );
}

export function TextArea({ label, value, onChange, rows = 5, maxLength = 20000 }: { label: string; value: string; onChange: (v: string) => void; rows?: number; maxLength?: number }) {
  return (
    <FieldLabel label={label}>
      <textarea value={value} onChange={(e) => onChange(e.target.value)} rows={rows} maxLength={maxLength} className={`${INPUT} leading-relaxed`} />
    </FieldLabel>
  );
}

export function Toggle({ label, checked, onChange, hint }: { label: string; checked: boolean; onChange: (v: boolean) => void; hint?: string }) {
  return (
    <label className="flex cursor-pointer items-start gap-3 py-1">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="peer sr-only" />
      <span
        className={`relative mt-0.5 inline-flex h-5 w-9 shrink-0 rounded-full border transition-colors peer-focus-visible:ring-2 peer-focus-visible:ring-brand ${
          checked ? "border-brand/70 bg-brand/40" : "border-hairline bg-surface-raised"
        }`}
        aria-hidden="true"
      >
        <span className={`absolute top-0.5 h-3.5 w-3.5 rounded-full bg-ink transition-all ${checked ? "left-[1.125rem]" : "left-0.5"}`} />
      </span>
      <span className="min-w-0">
        <span className="block text-xs text-ink">{label}</span>
        {hint && <span className="block text-2xs text-ink-muted">{hint}</span>}
      </span>
    </label>
  );
}

/** Copies the text; shows it masked while presenting (an invite code is a credential). */
export function CopyButton({ text, label = "Copy" }: { text: string; label?: string }) {
  const [done, setDone] = useState(false);
  return (
    <button
      type="button"
      onClick={() => {
        void navigator.clipboard
          ?.writeText(text)
          .then(() => {
            setDone(true);
            window.setTimeout(() => setDone(false), 1600);
          })
          .catch(() => undefined);
      }}
      className="inline-flex min-h-[36px] items-center gap-1.5 rounded-md border border-hairline bg-surface-raised px-3 text-2xs font-semibold uppercase tracking-[0.12em] text-ink transition-colors hover:border-brand/60"
    >
      {done ? "Copied ✓" : label}
    </button>
  );
}

/** The owner's word for an operator: read-only here. */
export function ReadOnlyNote() {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full border border-hairline px-2.5 py-1 text-[0.625rem] uppercase tracking-[0.14em] text-ink-muted">
      <svg viewBox="0 0 16 16" className="h-3 w-3" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
        <rect x="3" y="7" width="10" height="7" rx="1.5" />
        <path d="M5.5 7V5a2.5 2.5 0 0 1 5 0v2" />
      </svg>
      Read-only
    </span>
  );
}

/** Contact details and similar private text: masked while presenting. */
export function Private({ text }: { text: string | null }) {
  return <>{text ? sensitive(text) : "—"}</>;
}

/** A thin progress bar with a light sweeping along it. */
export function Progress({ ratio, tone = "bg-brand", label }: { ratio: number; tone?: string; label?: string }) {
  const r = Math.max(0, Math.min(1, ratio));
  return (
    <div
      className="mc-sweep h-1.5 w-full rounded-full bg-surface-raised"
      role="progressbar"
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={Math.round(r * 100)}
      aria-label={label}
    >
      <div className={`mc-grow h-full rounded-full ${tone}`} style={{ width: `${r * 100}%` }} />
    </div>
  );
}
