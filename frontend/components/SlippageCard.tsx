"use client";

import { useMemo } from "react";

import { MoreRows, useGrowing } from "@/components/GrowingList";
import { Badge, Card, Empty } from "@/components/ui";
import { dateTimeLabel, pnlClass, signedMoney } from "@/lib/format";
import { FROM_MD, useMediaQuery } from "@/lib/useMediaQuery";
import { SLIP_GROUPS, SLIP_LABEL, ageText, contractName, groupLine, perUnit, type SlippageReport } from "@/lib/slippage";

// The page lists the newest fills (the server sends as many, and how many there are); the CSV and PDF carry every one.
const SHOWN = 100;
const NO_FILLS: SlippageReport["rows"] = [];

/** Every real fill against the price the program acted on, from its own SLIPPAGE lines. */
export function SlippageCard({ slip }: { slip?: SlippageReport | null }) {
  const wide = useMediaQuery(FROM_MD);
  const newest = useMemo(() => (slip?.rows ?? NO_FILLS).slice(0, SHOWN), [slip]);
  const list = useGrowing(newest, wide);
  if (!slip) return null; // a server from before the slippage report
  const s = slip.summary;
  const limit = `₹${s.limit_per_unit.toFixed(2)}`;
  const rows = list.rows;
  const fills = slip.rows_total ?? slip.rows.length;
  return (
    <Card
      title="Slippage on real fills"
      subtitle={`Each fill against the price the program acted on. Negative is worse. Your ceiling: ${limit} a unit.`}
      action={
        s.all.fills ? (
          <Badge tone={s.all.over_limit ? "critical" : "good"}>
            {s.all.over_limit ? `${s.all.over_limit} worse than ${limit}` : `all within ${limit}`}
          </Badge>
        ) : undefined
      }
    >
      {!s.all.fills ? (
        <Empty>
          No real fill with a measured slippage in this period. From v22 the program logs one for every real fill; earlier programs
          logged only the entry&apos;s prices. Paper fills are not real fills and are not counted.
        </Empty>
      ) : (
        <>
          <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
            {SLIP_GROUPS.map(({ key, label, note }) => {
              const g = s[key];
              return (
                <div key={key} className="min-w-0 rounded-lg border border-hairline bg-surface-raised p-3">
                  <dt className="text-ink-muted">
                    {label} <span className="text-2xs">({note})</span>
                  </dt>
                  <dd className={`mt-1 text-base font-semibold tabular-nums ${pnlClass(g.average_per_unit)}`}>
                    {g.fills ? `${perUnit(g.average_per_unit)} on average` : "—"}
                  </dd>
                  <dd className="text-2xs text-ink-muted">{groupLine(g, s.limit_per_unit)}</dd>
                  {g.fills > 0 && (
                    <dd className={`text-2xs tabular-nums ${pnlClass(g.total_rupees)}`}>{signedMoney(g.total_rupees)} in all</dd>
                  )}
                </div>
              );
            })}
          </dl>

          {/* A phone gets one card per fill: the table is wider than the screen. */}
          {!wide && (
          <ul className="mt-4 space-y-2">
            {rows.map((r, i) => (
              <li key={`${r.ts}-${i}`} className="rounded-lg border border-hairline bg-surface-raised p-3 text-xs">
                <div className="flex items-center justify-between gap-3">
                  <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
                    <Badge tone={r.over_limit ? "critical" : "neutral"}>{SLIP_LABEL[r.type]}</Badge>
                    {r.reason && <span className="text-ink-secondary">{r.reason}</span>}
                  </div>
                  <span className={`shrink-0 whitespace-nowrap font-semibold tabular-nums ${pnlClass(r.per_unit)}`}>
                    {perUnit(r.per_unit)}
                  </span>
                </div>
                <div className="mt-1.5 flex flex-wrap gap-x-3 gap-y-1 text-2xs tabular-nums text-ink-muted">
                  <span>{dateTimeLabel(r.ts)}</span>
                  <span className="break-all">{contractName(r)}</span>
                  <span>
                    {r.reference} {r.ref.toFixed(2)} → fill {r.fill.toFixed(2)}
                  </span>
                  {r.rupees !== null && <span className={pnlClass(r.rupees)}>{signedMoney(r.rupees)}</span>}
                  {ageText(r.age_sec) && <span>{ageText(r.age_sec)}</span>}
                </div>
              </li>
            ))}
          </ul>
          )}
          {wide && (
            <table className="mt-4 w-full text-xs">
              <thead>
                <tr className="border-b border-hairline text-left text-2xs uppercase tracking-[0.12em] text-ink-muted">
                  <th className="py-2 pr-3 font-medium">Time</th>
                  <th className="py-2 pr-3 font-medium">Fill</th>
                  <th className="py-2 pr-3 font-medium">Contract</th>
                  <th className="py-2 pr-3 text-right font-medium">Per unit</th>
                  <th className="py-2 pr-3 text-right font-medium">Rupees</th>
                  <th className="hidden py-2 pr-3 font-medium lg:table-cell">Against</th>
                  <th className="py-2 pr-3 text-right font-medium">Reference</th>
                  <th className="py-2 pr-3 text-right font-medium">Fill price</th>
                  <th className="hidden py-2 text-right font-medium lg:table-cell">Price age</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline">
                {rows.map((r, i) => (
                  <tr key={`${r.ts}-${i}`}>
                    <td className="whitespace-nowrap py-2 pr-3 text-ink-secondary">{dateTimeLabel(r.ts)}</td>
                    <td className="py-2 pr-3">
                      <Badge tone={r.over_limit ? "critical" : "neutral"}>{SLIP_LABEL[r.type]}</Badge>
                      {r.reason && <span className="ml-1.5 text-2xs text-ink-muted">{r.reason}</span>}
                    </td>
                    <td className="break-all py-2 pr-3 font-mono text-2xs text-ink">{contractName(r)}</td>
                    <td className={`whitespace-nowrap py-2 pr-3 text-right font-medium tabular-nums ${pnlClass(r.per_unit)}`}>
                      {signedMoney(r.per_unit)}
                    </td>
                    <td className={`whitespace-nowrap py-2 pr-3 text-right tabular-nums ${pnlClass(r.rupees)}`}>
                      {r.rupees === null ? "—" : signedMoney(r.rupees)}
                    </td>
                    <td className="hidden py-2 pr-3 text-ink-secondary lg:table-cell">{r.reference}</td>
                    <td className="py-2 pr-3 text-right tabular-nums text-ink-secondary">{r.ref.toFixed(2)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums text-ink-secondary">{r.fill.toFixed(2)}</td>
                    <td className="hidden py-2 text-right tabular-nums text-ink-muted lg:table-cell">
                      {r.age_sec === null ? "—" : `${r.age_sec.toFixed(1)} s`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <MoreRows list={list} />
          <p className="mt-3 text-2xs leading-relaxed text-ink-muted">
            {fills > SHOWN ? `The newest ${SHOWN} of ${fills} fills; ` : ""}
            The CSV and PDF downloads above carry every fill in a SLIPPAGE section.
            {s.from_entry_lines > 0 &&
              ` ${s.from_entry_lines} entr${s.from_entry_lines === 1 ? "y was" : "ies were"} read from the entry line of a program before v22, which logged no exit prices.`}
          </p>
        </>
      )}
    </Card>
  );
}
