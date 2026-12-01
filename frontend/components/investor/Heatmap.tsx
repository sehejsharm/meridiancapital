"use client";

import type { MonthlyRow } from "@/lib/investor/data";
import { monthShort, signedPct } from "@/lib/investor/format";

/** A cell's tint: deeper the further the month moved. Literal classes, so Tailwind keeps them. */
function tint(v: number | null): string {
  if (v === null) return "bg-transparent text-ink-muted/40 border-hairline/60 border-dashed";
  const a = Math.abs(v);
  if (a < 0.05) return "bg-surface-raised text-ink-secondary border-hairline";
  if (v > 0) {
    if (a < 1) return "bg-profit/10 text-profit border-profit/20";
    if (a < 2.5) return "bg-profit/20 text-profit border-profit/30";
    if (a < 5) return "bg-profit/35 text-ink border-profit/40";
    return "bg-profit/55 text-ink border-profit/60";
  }
  if (a < 1) return "bg-loss/10 text-loss border-loss/20";
  if (a < 2.5) return "bg-loss/20 text-loss border-loss/30";
  if (a < 5) return "bg-loss/35 text-ink border-loss/40";
  return "bg-loss/55 text-ink border-loss/60";
}

function cellText(v: number | null): string {
  return v === null ? "·" : signedPct(v, 1);
}

/**
 * Monthly net returns: years down, months across, the year compounded at the end.
 * On a phone each year folds into a card of four months a row.
 */
export function Heatmap({ rows }: { rows: MonthlyRow[] }) {
  if (!rows.length) {
    return <p className="text-xs text-ink-muted">Monthly returns appear after the first month of figures.</p>;
  }
  return (
    <div>
      {/* Wide screens */}
      <div className="hidden sm:block" role="table" aria-label="Monthly net returns">
        <div role="row" className="grid grid-cols-[3.25rem_repeat(12,minmax(0,1fr))_4.25rem] gap-1.5 pb-2 text-[10px] uppercase tracking-[0.14em] text-ink-muted">
          <span role="columnheader" />
          {Array.from({ length: 12 }, (_, m) => (
            <span role="columnheader" key={m} className="text-center">
              {monthShort(m)}
            </span>
          ))}
          <span role="columnheader" className="text-right">
            Year
          </span>
        </div>
        {rows.map((r, ri) => (
          <div role="row" key={r.year} className="grid grid-cols-[3.25rem_repeat(12,minmax(0,1fr))_4.25rem] gap-1.5 py-0.5">
            <span role="rowheader" className="flex items-center text-xs text-ink-secondary tnum">
              {r.year}
            </span>
            {r.months.map((v, m) => (
              <span
                role="cell"
                key={m}
                title={v === null ? undefined : `${monthShort(m)} ${r.year}: ${signedPct(v, 2)}`}
                className={`inv-cell flex h-10 items-center justify-center rounded-md border text-[11px] tnum lg:text-xs ${tint(v)}`}
                style={{ animationDelay: `${200 + ri * 120 + m * 35}ms` }}
              >
                {cellText(v)}
              </span>
            ))}
            <span role="cell" className={`flex items-center justify-end text-sm font-medium tnum ${r.total === null ? "text-ink-muted" : r.total >= 0 ? "text-profit" : "text-loss"}`}>
              {r.total === null ? "—" : signedPct(r.total, 1)}
            </span>
          </div>
        ))}
      </div>

      {/* Phones */}
      <div className="space-y-4 sm:hidden">
        {rows.map((r) => (
          <div key={r.year}>
            <div className="mb-2 flex items-baseline justify-between">
              <span className="text-sm text-ink-secondary tnum">{r.year}</span>
              <span className={`text-sm font-medium tnum ${r.total === null ? "text-ink-muted" : r.total >= 0 ? "text-profit" : "text-loss"}`}>
                {r.total === null ? "—" : signedPct(r.total, 1)}
              </span>
            </div>
            <div className="grid grid-cols-4 gap-1.5">
              {r.months.map((v, m) => (
                <span key={m} className={`flex flex-col items-center justify-center rounded-md border py-1.5 ${tint(v)}`}>
                  <span className="text-[9px] uppercase tracking-[0.12em] opacity-70">{monthShort(m)}</span>
                  <span className="text-xs tnum">{cellText(v)}</span>
                </span>
              ))}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
