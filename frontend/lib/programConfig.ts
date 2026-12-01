import { MASK, presenting } from "./presentation.ts";
import type { ProgramConfigReport, ProgramConfigRow, TuningKind } from "@/lib/types";

/**
 * How a strategy parameter reads on the desk, whichever engine it belongs to.
 * A missing take-profit (`null`) is "none" — the program runs without one —
 * not a blank that could be mistaken for "not loaded".
 */
export function formatParam(kind: TuningKind, value: number | string | null | undefined): string {
  if (value === null) return "none";
  if (value === undefined || value === "") return "—";
  if (kind === "time") return String(value);
  const n = Number(value);
  if (!Number.isFinite(n)) return String(value);
  if (kind === "pct") {
    const p = Math.round(n * 1000) / 10;
    return `${Number.isInteger(p) ? p.toFixed(0) : p.toFixed(1)}%`;
  }
  if (kind === "money") return presenting() ? MASK : `₹${n.toLocaleString("en-IN")}`;
  return String(n);
}

/** One line naming the settings an upload added or changed that the table has no row for, or null. */
export function unlistedSummary(report: ProgramConfigReport): string | null {
  const u = report.unlisted ?? [];
  if (!u.length) return null;
  const v = (x: number | boolean | null) => (x === null ? "none" : String(x));
  const items = u.map((x) => (x.change === "new" ? `${x.key} = ${v(x.value)} (new)` : `${x.key} ${v(x.was)} → ${v(x.value)}`));
  return `New or changed in this upload and not in the table above: ${items.join("; ")}.`;
}

/** What the program is using: its startup log if it has started, else its code. */
export function effectiveValue(row: ProgramConfigRow): number | string | null | undefined {
  if (row.running_known) return row.running;
  if (row.code_known) return row.code;
  return undefined;
}

/**
 * The "Running" cell of a parameter row. A value the program printed at startup shows as logged; one it did
 * not print shows the value in its uploaded code, marked "from code" — never a bare "not logged", which read as
 * "unknown" for a value the desk does know. Making the program print every parameter is a program change.
 */
export function runningCell(row: ProgramConfigRow): { text: string; fromCode: boolean } {
  if (row.running_known) return { text: formatParam(row.kind, row.running), fromCode: false };
  if (row.code_known) return { text: formatParam(row.kind, row.code), fromCode: true };
  return { text: "—", fromCode: false };
}

/** One line for the deck and the page: is the live program running what the desk holds? */
export function driftSummary(report: ProgramConfigReport): string | null {
  if (!report.drift.length) return null;
  const parts = report.rows
    .filter((r) => r.drift)
    .map((r) => `${r.label} ${formatParam(r.kind, r.running)} running vs ${formatParam(r.kind, r.code)} in its code`);
  return `${report.name}: ${parts.join("; ")}`;
}

/** The parameters a program runs that differ from the built-in engine's form. */
export function builtinDifferences(report: ProgramConfigReport): string[] {
  return report.rows
    .filter((r) => r.differs_from_builtin)
    .map((r) => `${r.label}: ${formatParam(r.kind, effectiveValue(r))} (built-in ${formatParam(r.kind, r.builtin)})`);
}
