"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { useIsOwner } from "@/components/OwnerAccess";
import { Button } from "@/components/ui";
import { PageHead } from "@/components/management/Frame";
import { InvestorForm, TxnForm } from "@/components/management/forms";
import { Blank, BooksMissing, Chip, ErrorLine, Loading, Panel, PnlPair, Readout, ReadOnlyNote, Segmented } from "@/components/management/kit";
import { money } from "@/lib/format";
import { INVESTOR_STATUSES, STATUS_TONE, checklistProgress, fundPaths, readFunds, readInvestors, type Investor } from "@/lib/fund";
import { useFundData } from "@/lib/management";

type Filter = "all" | (typeof INVESTOR_STATUSES)[number];
type SortKey = "name" | "value" | "committed" | "pnl";

const SORTS: Record<SortKey, (a: Investor, b: Investor) => number> = {
  name: (a, b) => a.name.localeCompare(b.name),
  value: (a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity),
  committed: (a, b) => (b.committed ?? -Infinity) - (a.committed ?? -Infinity),
  pnl: (a, b) => (b.pnl ?? -Infinity) - (a.pnl ?? -Infinity),
};

export default function InvestorsPage() {
  const owner = useIsOwner();
  const router = useRouter();
  const investors = useFundData(fundPaths.investors, readInvestors, 60_000);
  const funds = useFundData(fundPaths.funds, readFunds);
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<SortKey>("value");
  const [sheet, setSheet] = useState<"add" | "txn" | null>(null);

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (investors.data ?? [])
      .filter((i) => filter === "all" || i.status === filter)
      .filter((i) => !q || i.name.toLowerCase().includes(q) || i.type.toLowerCase().includes(q))
      .sort(SORTS[sort]);
  }, [investors.data, filter, query, sort]);

  const totals = useMemo(() => {
    const list = investors.data ?? [];
    const s = (k: keyof Investor) => list.reduce((acc, i) => acc + ((i[k] as number | null) ?? 0), 0);
    const by: Record<string, number> = {};
    for (const i of list) by[i.status] = (by[i.status] ?? 0) + 1;
    return { committed: s("committed"), contributed: s("contributed"), value: s("value"), pnl: s("pnl"), fees: s("mgmtFeesPaid") + s("perfFeesPaid"), by, n: list.length };
  }, [investors.data]);

  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead
        kicker="CRM and capital"
        title="Investors"
        sub="Every capital account: commitments, calls, contributions, value, fees and onboarding."
        actions={
          owner ? (
            <>
              <Button onClick={() => setSheet("txn")} disabled={!investors.data?.length || !funds.data?.length}>
                Record transaction
              </Button>
              <Button variant="primary" onClick={() => setSheet("add")}>
                + Add investor
              </Button>
            </>
          ) : (
            <ReadOnlyNote />
          )
        }
      />

      {investors.missing ? (
        <BooksMissing />
      ) : !investors.data ? (
        investors.error ? <ErrorLine>{investors.error}</ErrorLine> : <Panel><Loading rows={5} /></Panel>
      ) : (
        <>
          <Panel index={1} bodyClass="grid grid-cols-2 gap-4 p-4 sm:grid-cols-3 sm:p-5 lg:grid-cols-6">
            <Readout label="Investors" value={totals.n} size="sm" sub={INVESTOR_STATUSES.map((s) => `${totals.by[s] ?? 0} ${s}`).slice(1, 3).join(" · ")} />
            <Readout label="Committed" value={money(totals.committed)} size="sm" />
            <Readout label="Contributed" value={money(totals.contributed)} size="sm" />
            <Readout label="Value" value={money(totals.value)} size="sm" tone="text-brand" />
            <Readout label="P&L" value={<PnlPair pnl={totals.pnl} ret={null} />} size="sm" />
            <Readout label="Fees paid" value={money(totals.fees)} size="sm" />
          </Panel>

          <Panel
            index={2}
            bodyClass="p-0"
            title="Capital accounts"
            action={
              <Segmented
                label="Status"
                size="xs"
                value={filter}
                onChange={setFilter}
                options={[{ value: "all" as Filter, label: "All" }, ...INVESTOR_STATUSES.map((s) => ({ value: s as Filter, label: s }))]}
              />
            }
          >
            <div className="flex flex-wrap items-center gap-2 border-b border-hairline px-4 py-2.5 sm:px-5">
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search by name or type"
                aria-label="Search investors"
                className="min-h-[36px] min-w-0 flex-1 rounded-md border border-hairline bg-surface-raised px-3 text-xs text-ink outline-none focus:border-brand"
              />
              <Segmented
                label="Sort by"
                size="xs"
                value={sort}
                onChange={setSort}
                options={[
                  { value: "value", label: "Value" },
                  { value: "committed", label: "Committed" },
                  { value: "pnl", label: "P&L" },
                  { value: "name", label: "Name" },
                ]}
              />
            </div>
            {!rows.length ? (
              <div className="p-5">
                <Blank>{investors.data.length ? "No investor matches." : "No investors yet."}</Blank>
              </div>
            ) : (
              <table className="w-full table-fixed text-left text-xs">
                <thead className="text-[0.625rem] uppercase tracking-[0.12em] text-ink-muted">
                  <tr className="border-b border-hairline">
                    <th className="w-[38%] px-4 py-2.5 font-medium sm:w-[26%] sm:px-5 lg:w-[22%]">Investor</th>
                    <th className="hidden px-3 py-2.5 text-right font-medium md:table-cell">Committed</th>
                    <th className="hidden px-3 py-2.5 text-right font-medium xl:table-cell">Called</th>
                    <th className="hidden px-3 py-2.5 text-right font-medium lg:table-cell">Contributed</th>
                    <th className="px-3 py-2.5 text-right font-medium">Value</th>
                    <th className="px-3 py-2.5 text-right font-medium sm:px-3">P&amp;L</th>
                    <th className="hidden px-4 py-2.5 text-right font-medium sm:table-cell sm:px-5">Fees paid</th>
                  </tr>
                </thead>
                <tbody>
                  {rows.map((i) => {
                    const prog = checklistProgress(i.checklist);
                    return (
                      <tr
                        key={i.id}
                        onClick={() => router.push(`/management/investors/${encodeURIComponent(i.id)}`)}
                        className="cursor-pointer border-b border-hairline/50 tabular-nums transition-colors last:border-0 hover:bg-surface-raised/50"
                      >
                        <td className="px-4 py-3 sm:px-5">
                          <Link href={`/management/investors/${encodeURIComponent(i.id)}`} className="block truncate font-semibold text-ink hover:text-brand" onClick={(e) => e.stopPropagation()}>
                            {i.name}
                          </Link>
                          <span className="mt-1 flex flex-wrap items-center gap-1">
                            {i.isTest && <Chip tone="warning">TEST</Chip>}
                            <Chip tone={STATUS_TONE[i.status] ?? "neutral"}>{i.status}</Chip>
                            {i.feeExempt && <Chip tone="brand">fee exempt</Chip>}
                            {i.status === "onboarding" && (
                              <span className="text-[0.625rem] text-ink-muted">
                                KYC {prog.done}/{prog.total}
                              </span>
                            )}
                          </span>
                        </td>
                        <td className="hidden truncate px-3 py-3 text-right text-ink-secondary md:table-cell">{money(i.committed)}</td>
                        <td className="hidden truncate px-3 py-3 text-right text-ink-secondary xl:table-cell">{money(i.called)}</td>
                        <td className="hidden truncate px-3 py-3 text-right text-ink-secondary lg:table-cell">{money(i.contributed)}</td>
                        <td className="truncate px-3 py-3 text-right font-semibold text-ink">{money(i.value)}</td>
                        <td className="px-3 py-3 text-right">
                          <span className="block truncate">
                            <PnlPair pnl={i.pnl} ret={null} />
                          </span>
                          <span className="block text-[0.625rem]">
                            <PnlPair pnl={null} ret={i.pnlPct} />
                          </span>
                        </td>
                        <td className="hidden truncate px-4 py-3 text-right text-ink-secondary sm:table-cell sm:px-5">
                          {money((i.mgmtFeesPaid ?? 0) + (i.perfFeesPaid ?? 0))}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            )}
          </Panel>
        </>
      )}

      {sheet === "add" && (
        <InvestorForm
          onClose={() => setSheet(null)}
          onSaved={(newId) => {
            setSheet(null);
            if (newId) router.push(`/management/investors/${encodeURIComponent(newId)}`);
            else void investors.reload();
          }}
        />
      )}
      {sheet === "txn" && investors.data && funds.data && (
        <TxnForm
          investors={investors.data}
          funds={funds.data}
          onClose={() => setSheet(null)}
          onSaved={() => {
            setSheet(null);
            void investors.reload();
          }}
        />
      )}
    </div>
  );
}
