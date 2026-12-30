"use client";

import Link from "next/link";
import { useState } from "react";

import { useIsOwner } from "@/components/OwnerAccess";
import { Button } from "@/components/ui";
import { PageHead } from "@/components/management/Frame";
import { FundForm } from "@/components/management/forms";
import { Blank, BooksMissing, Chip, ErrorLine, Loading, Panel, PnlPair, ReadOnlyNote } from "@/components/management/kit";
import { FundCard } from "@/components/management/overview";
import { dayLabel, money, pnlClass, signedPercent } from "@/lib/format";
import { feeTermsLabel, fundPaths, paperOnly, readFunds } from "@/lib/fund";
import { feeRate } from "@/lib/fundMath";
import { useFundData } from "@/lib/management";

export default function FundsPage() {
  const owner = useIsOwner();
  const funds = useFundData(fundPaths.funds, readFunds, 60_000);
  const [creating, setCreating] = useState(false);

  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead
        kicker="Vehicles"
        title="Funds"
        sub="Each pooled vehicle, its fee terms and the algorithms whose accounts make up its NAV."
        actions={owner ? <Button variant="primary" onClick={() => setCreating(true)}>+ New fund</Button> : <ReadOnlyNote />}
      />
      {funds.missing ? (
        <BooksMissing />
      ) : !funds.data ? (
        funds.error ? <ErrorLine>{funds.error}</ErrorLine> : <Panel><Loading rows={4} /></Panel>
      ) : !funds.data.length ? (
        <Blank>No funds yet.{owner ? " Create the first with “New fund”." : ""}</Blank>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
            {funds.data.map((f, i) => (
              <FundCard key={f.id} fund={f} i={i} />
            ))}
          </div>
          <Panel title="Terms and figures" kicker="Every fund side by side" index={4} bodyClass="p-0">
            <table className="w-full table-fixed text-left text-xs">
              <thead className="text-[0.625rem] uppercase tracking-[0.14em] text-ink-muted">
                <tr className="border-b border-hairline">
                  <th className="w-[34%] px-4 py-2.5 font-medium sm:w-auto">Fund</th>
                  <th className="hidden px-3 py-2.5 font-medium md:table-cell">Terms</th>
                  <th className="hidden px-3 py-2.5 font-medium lg:table-cell">Hurdle · HWM</th>
                  <th className="px-3 py-2.5 text-right font-medium">NAV</th>
                  <th className="hidden px-3 py-2.5 text-right font-medium sm:table-cell">Committed</th>
                  <th className="px-3 py-2.5 text-right font-medium">ITD</th>
                  <th className="hidden px-4 py-2.5 text-right font-medium md:table-cell">Today</th>
                </tr>
              </thead>
              <tbody>
                {funds.data.map((f) => (
                  <tr key={f.id} className="border-b border-hairline/60 last:border-0 hover:bg-surface-raised/50">
                    <td className="px-4 py-3">
                      <Link href={`/management/funds/${encodeURIComponent(f.id)}`} className="block min-w-0">
                        <span className="block font-semibold text-ink [overflow-wrap:anywhere] hover:text-brand">{f.name}</span>
                        <span className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[0.625rem] text-ink-muted">
                          {f.isTest && <Chip tone="warning">TEST</Chip>}
                          <Chip tone={f.status === "active" ? "good" : "neutral"}>{f.status}</Chip>
                          {paperOnly(f) && <Chip tone="warning">on paper</Chip>}
                          {f.inception && <span>since {dayLabel(f.inception)}</span>}
                        </span>
                      </Link>
                    </td>
                    <td className="hidden px-3 py-3 tabular-nums text-ink md:table-cell">
                      {feeTermsLabel(f.terms)}
                      <span className="block text-[0.625rem] text-ink-muted">{f.terms.crystallization} · on {f.terms.mgmtFeeBasis === "nav" ? "NAV" : "commitment"}</span>
                    </td>
                    <td className="hidden px-3 py-3 tabular-nums text-ink-secondary lg:table-cell">
                      {feeRate(f.terms.hurdle)} · {f.terms.hwm ? "HWM on" : "no HWM"}
                    </td>
                    <td className="px-3 py-3 text-right tabular-nums text-ink">{money(f.nav)}</td>
                    <td className="hidden px-3 py-3 text-right tabular-nums text-ink-secondary sm:table-cell">{money(f.committed)}</td>
                    <td className={`px-3 py-3 text-right tabular-nums ${pnlClass(f.periods.itd.ret)}`}>{signedPercent(f.periods.itd.ret, 2)}</td>
                    <td className="hidden px-4 py-3 text-right md:table-cell">
                      <PnlPair pnl={f.periods.day.pnl} ret={null} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        </>
      )}
      {creating && (
        <FundForm
          onClose={() => setCreating(false)}
          onSaved={() => {
            setCreating(false);
            void funds.reload();
          }}
        />
      )}
    </div>
  );
}
