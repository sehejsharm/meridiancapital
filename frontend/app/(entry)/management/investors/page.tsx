"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { useIsOwner } from "@/components/OwnerAccess";
import { Button } from "@/components/ui";
import { PageHead } from "@/components/management/Frame";
import { InvestorForm, TxnForm } from "@/components/management/forms";
import { Blank, BooksMissing, Chip, ErrorLine, Loading, Panel, PnlPair, Readout, ReadOnlyNote, Segmented } from "@/components/management/kit";
import { FitMoney } from "@/components/FitMoney";
import { money, percent, pnlClass } from "@/lib/format";
import { payoutParts, sumPartnerMoney } from "@/lib/partnerMoney";
import { INVESTOR_STATUSES, STATUS_TONE, checklistProgress, fundPaths, readFunds, readInvestors, type Investor } from "@/lib/fund";
import { useFundData } from "@/lib/management";

type Filter = "all" | (typeof INVESTOR_STATUSES)[number];
type SortKey = "name" | "value" | "given" | "pnl";

const SORTS: Record<SortKey, (a: Investor, b: Investor) => number> = {
  name: (a, b) => a.name.localeCompare(b.name),
  value: (a, b) => (b.value ?? -Infinity) - (a.value ?? -Infinity),
  given: (a, b) => (b.money.given ?? -Infinity) - (a.money.given ?? -Infinity),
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
    const by: Record<string, number> = {};
    for (const i of list) by[i.status] = (by[i.status] ?? 0) + 1;
    // Test records are listed, and are in no total (as everywhere else in the books).
    const m = sumPartnerMoney(list.filter((i) => !i.isTest && i.accounts.length).map((i) => i.money));
    return { m, by, n: list.length };
  }, [investors.data]);

  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead
        kicker="CRM and capital"
        title="Investors"
        sub="Every capital account: what they gave, what they took out, what is there now and how much of it is profit."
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
            <Readout label="Capital given" value={<FitMoney value={totals.m.given} />} size="sm" />
            <Readout label="Taken out" value={<FitMoney value={totals.m.takenOut} />} size="sm" sub={payoutParts(totals.m.takenProfit, totals.m.takenCapital, money) ?? undefined} />
            <Readout label="In the fund now" value={<FitMoney value={totals.m.now} />} size="sm" tone="text-brand" />
            <Readout label="Over the capital" value={<FitMoney value={totals.m.over} signed />} size="sm" tone={pnlClass(totals.m.over, 0.005)} />
            <Readout label="Profit so far" value={<FitMoney value={totals.m.profit} signed />} size="sm" tone={pnlClass(totals.m.profit, 0.005)} sub="after charges and fees" />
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
                  { value: "value", label: "In the fund" },
                  { value: "given", label: "Capital given" },
                  { value: "pnl", label: "Profit" },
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
                    <th className="w-[34%] px-4 py-2.5 font-medium sm:w-[26%] sm:px-5 lg:w-[22%]">Investor</th>
                    <th className="hidden px-3 py-2.5 text-right font-medium md:table-cell">Capital given</th>
                    <th className="hidden px-3 py-2.5 text-right font-medium lg:table-cell">Taken out</th>
                    <th className="px-3 py-2.5 text-right font-medium">In the fund now</th>
                    <th className="hidden px-3 py-2.5 text-right font-medium sm:table-cell">Over the capital</th>
                    <th className="px-3 py-2.5 text-right font-medium">Profit so far</th>
                    <th className="hidden px-4 py-2.5 text-right font-medium sm:table-cell sm:px-5">Owns</th>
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
                          <Link href={`/management/investors/${encodeURIComponent(i.id)}`} className="block font-semibold text-ink [overflow-wrap:anywhere] hover:text-brand" onClick={(e) => e.stopPropagation()}>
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
                          {i.money.owns !== null && <span className="mt-1 block text-[0.625rem] text-ink-muted sm:hidden">owns {percent(i.money.owns, 2)}</span>}
                        </td>
                        <td className="hidden px-3 py-3 text-right text-ink-secondary md:table-cell"><FitMoney value={i.money.given} /></td>
                        <td className="hidden px-3 py-3 text-right text-ink-secondary lg:table-cell"><FitMoney value={i.money.takenOut} /></td>
                        <td className="px-3 py-3 text-right font-semibold text-ink"><FitMoney value={i.money.now} /></td>
                        <td className={`hidden px-3 py-3 text-right sm:table-cell ${pnlClass(i.money.over, 0.005)}`}><FitMoney value={i.money.over} signed /></td>
                        <td className={`px-3 py-3 text-right ${pnlClass(i.money.profit, 0.005)}`}>
                          <FitMoney value={i.money.profit} signed />
                          <span className="block text-[0.625rem]">
                            <PnlPair pnl={null} ret={i.pnlPct} />
                          </span>
                        </td>
                        <td className="hidden px-4 py-3 text-right font-semibold text-brand sm:table-cell sm:px-5" title="of the partners' capital in the fund">
                          {i.accounts.length > 1 ? `${i.accounts.length} funds` : percent(i.money.owns, 2)}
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
