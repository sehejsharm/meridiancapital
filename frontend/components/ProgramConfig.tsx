"use client";

import { memo } from "react";

import { Badge, Card } from "@/components/ui";
import { apiGet } from "@/lib/client-api";
import { builtinDifferences, driftSummary, effectiveValue, formatParam, runningCell, unlistedSummary } from "@/lib/programConfig";
import { versionName } from "@/lib/programVersion";
import { recordedAt } from "@/lib/recorded";
import type { ProgramConfigReport } from "@/lib/types";
import { useResource, type Resource } from "@/lib/useResource";

export interface ProgramConfigs {
  programs: ProgramConfigReport[];
  builtin: { name: string; version: string };
}

function codeName(code: NonNullable<ProgramConfigReport["code"]>): string {
  return versionName({ ...code, version: code.version ?? 0 });
}

const loadConfigs = () => apiGet<ProgramConfigs>("/tuning/programs");

/** Every uploaded program's configuration, re-read once a minute, with its loading and error states. */
export function useProgramConfigsResource(): Resource<ProgramConfigs> {
  return useResource("program-configs", loadConfigs, { pollMs: 60_000 });
}

/** The same, as the data alone (null until read): for panels that show nothing until there is something. */
export function useProgramConfigs(): ProgramConfigs | null {
  return useProgramConfigsResource().data ?? null;
}

/**
 * The deck's alarm: a program running different numbers from its own code —
 * started from an older upload, or the code changed since. Loud on purpose:
 * the desk's record of the strategy no longer describes the live process.
 */
function ConfigDriftNoticePanel() {
  const data = useProgramConfigs();
  const drifted = (data?.programs ?? []).filter((p) => p.drift.length);
  if (!drifted.length) return null;
  return (
    <div role="alert" className="rounded-lg border border-critical/60 bg-critical/15 px-4 py-3 text-xs text-critical">
      <strong className="font-semibold">Running configuration does not match the uploaded code.</strong>{" "}
      {drifted.map((p) => driftSummary(p)).join(" · ")}. Restart the program between sessions to run its
      current code, or upload the version that is running.{" "}
      <a href="/strategy" className="underline underline-offset-2">Compare on Strategy</a>
    </div>
  );
}

/**
 * One uploaded program: what it logged at startup and what its code says, and,
 * while the built-in engine is on the desk, how that compares with its form.
 */
export function ProgramConfigCard({
  report,
  builtin,
  showBuiltin = true,
}: {
  report: ProgramConfigReport;
  builtin: ProgramConfigs["builtin"];
  showBuiltin?: boolean;
}) {
  const diffs = builtinDifferences(report);
  const stopped = report.running_now === false;
  return (
    <Card
      title={`${report.name} — what it is running`}
      subtitle={
        report.running && stopped
          ? `Not running. Left: what it ran at its last start, ${recordedAt(report.running.logged_ts)} IST. Its next start runs the code${
              report.code ? ` (${codeName(report.code)})` : ""
            }.`
          : report.running
          ? `As it logged at its last startup, ${recordedAt(report.running.logged_ts)} IST${
              report.code ? ` · code ${codeName(report.code)}` : ""
            }`
          : `It has not started yet: these are the constants in its code${report.code ? ` (${codeName(report.code)})` : ""}`
      }
      action={
        report.drift.length ? (
          <Badge tone="critical">Drift: {report.drift.length}</Badge>
        ) : stopped ? (
          <Badge tone="neutral">Not running</Badge>
        ) : (
          <Badge tone="good">Runs its code</Badge>
        )
      }
    >
      <p className="mb-3 text-2xs leading-relaxed text-ink-muted">
        {showBuiltin ? (
          <>
            This program carries its own parameters in its code and never reads the form below, which belongs to
            the built-in engine ({builtin.name} · {builtin.version}).
            {diffs.length
              ? ` It differs from that form on ${diffs.length} value${diffs.length === 1 ? "" : "s"}: ${diffs.join("; ")}.`
              : " Every value it reports matches that form."}
          </>
        ) : (
          "This program carries its own parameters in its code. To change one, edit the code and upload it again."
        )}
      </p>
      <div>
        <table className="w-full text-xs">
          <thead>
            <tr className="border-b border-hairline text-left text-2xs uppercase tracking-[0.12em] text-ink-muted">
              <th className="py-1.5 pr-3 font-medium">Parameter</th>
              <th className="py-1.5 pr-3 text-right font-medium">{stopped ? "Last start" : "Running"}</th>
              <th className="py-1.5 pr-3 text-right font-medium">In its code</th>
              {showBuiltin && <th className="py-1.5 text-right font-medium">Built-in form</th>}
            </tr>
          </thead>
          <tbody>
            {report.rows.map((r) => (
              <tr key={r.key} className={`border-b border-hairline last:border-0 ${r.drift ? "bg-critical/10" : ""}`}>
                <td className="py-1.5 pr-3 text-ink">
                  {r.label}
                  {r.drift && <span className="ml-2"><Badge tone="critical">drift</Badge></span>}
                </td>
                <td className="py-1.5 pr-3 text-right tabular-nums text-ink">
                  <RunningCell row={r} />
                </td>
                <td className="py-1.5 pr-3 text-right tabular-nums text-ink-secondary">
                  {r.code_known ? formatParam(r.kind, r.code) : "—"}
                </td>
                {showBuiltin && (
                  <td
                    className={`py-1.5 text-right tabular-nums ${r.differs_from_builtin ? "text-warning" : "text-ink-muted"}`}
                    title={r.differs_from_builtin ? `The program uses ${formatParam(r.kind, effectiveValue(r))}` : undefined}
                  >
                    {r.builtin_known ? formatParam(r.kind, r.builtin) : "—"}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
        {report.drift.length > 0 && (
          <p role="alert" className="mt-3 rounded-md border border-critical/50 bg-critical/10 px-3 py-2 text-2xs leading-relaxed text-critical">
            Drift since its last start — {driftSummary(report)}. The running process uses the logged values until it
            is restarted.
          </p>
        )}
        {report.rows.some((r) => !r.running_known && r.code_known) && (
          <p className="mt-3 text-2xs leading-relaxed text-ink-muted">
            &ldquo;from code&rdquo;: the program did not print this setting at startup, so the value shown is the one in
            its uploaded code{report.code ? ` (${codeName(report.code)})` : ""}.
          </p>
        )}
        {unlistedSummary(report) && (
          <p className="mt-3 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-2xs leading-relaxed text-warning">
            {unlistedSummary(report)} Their meaning is in the program&apos;s change log.
          </p>
        )}
      </div>
    </Card>
  );
}

function RunningCell({ row }: { row: ProgramConfigReport["rows"][number] }) {
  const cell = runningCell(row);
  if (!cell.fromCode) return <>{cell.text}</>;
  return (
    <span title="Not printed by the program at startup: the value in its uploaded code">
      {cell.text}
      <span className="ml-1.5 rounded bg-surface-raised px-1 py-0.5 text-2xs font-normal text-ink-muted">from code</span>
    </span>
  );
}

/** Memoised: the deck redraws with every engine tick, and nothing this panel shows comes from it. */
export const ConfigDriftNotice = memo(ConfigDriftNoticePanel);
