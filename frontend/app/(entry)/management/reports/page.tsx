"use client";

import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { Button } from "@/components/ui";
import { PageHead } from "@/components/management/Frame";
import { Blank, BooksMissing, ErrorLine, Loading, Panel, PnlPair, Readout, SelectInput, TextInput } from "@/components/management/kit";
import { fetchAlgos } from "@/lib/algos";
import { money, signedMoney, signedPercent, pnlClass } from "@/lib/format";
import { fundPaths, periodLabel, readFeeBooks, readFunds, readNavRows } from "@/lib/fund";
import { daysBefore } from "@/lib/fundMath";
import { istToday } from "@/lib/istDay";
import { csvLine, downloadText, useFundData } from "@/lib/management";
import type { Algo } from "@/lib/types";

const LINK =
  "inline-flex min-h-[38px] items-center justify-center gap-1.5 rounded-lg border border-hairline bg-surface-raised px-3.5 text-2xs font-semibold uppercase tracking-[0.12em] text-ink transition-colors hover:border-brand/60 hover:text-brand";

export default function ReportsPage() {
  const today = istToday();
  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead kicker="Paper trail" title="Reports" sub="Period reports for the firm, each fund and each algorithm, and every investor's monthly statement." />
      <TradingReports today={today} />
      <FundReports today={today} />
      <Statements today={today} />
    </div>
  );
}

/** The desk's own period report (the same payload as /reports), firm-wide or for one algorithm. */
function TradingReports({ today }: { today: string }) {
  const [algos, setAlgos] = useState<Algo[]>([]);
  const [algoId, setAlgoId] = useState("");
  const [start, setStart] = useState(daysBefore(today, 30));
  const [end, setEnd] = useState(today);
  useEffect(() => {
    void fetchAlgos()
      .then((l) => setAlgos(l.algos))
      .catch(() => setAlgos([]));
  }, []);
  const query = useMemo(() => {
    const p = new URLSearchParams({ start, end });
    if (algoId) p.set("algo_id", algoId);
    return p.toString();
  }, [start, end, algoId]);
  return (
    <Panel title="Trading period report" kicker="Every trade, charge and session for the period, firm-wide or for one algorithm" index={1}>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <SelectInput
          label="Scope"
          value={algoId}
          onChange={setAlgoId}
          options={[{ value: "", label: "The firm (all algorithms)" }, ...algos.map((a) => ({ value: a.id, label: a.display_name || a.name }))]}
        />
        <TextInput label="From" type="date" value={start} onChange={setStart} />
        <TextInput label="To" type="date" value={end} onChange={setEnd} />
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-2">
        <a href={`/api/proxy/reports.pdf?${query}`} className={LINK}>
          PDF ↓
        </a>
        <a href={`/api/proxy/reports.csv?${query}`} className={LINK}>
          CSV ↓
        </a>
        <Link href="/reports" className="ml-auto text-2xs uppercase tracking-[0.14em] text-ink-muted hover:text-brand">
          Open on the desk →
        </Link>
      </div>
    </Panel>
  );
}

/** A fund's period, summed from its daily NAV rows; downloads of the rows themselves. */
function FundReports({ today }: { today: string }) {
  const funds = useFundData(fundPaths.funds, readFunds);
  const [fundId, setFundId] = useState("");
  const [start, setStart] = useState(`${today.slice(0, 7)}-01`);
  const [end, setEnd] = useState(today);
  useEffect(() => {
    if (!fundId && funds.data?.length) setFundId(funds.data[0].id);
  }, [funds.data, fundId]);
  // A day before the start, so the period's first day has an opening NAV.
  const nav = useFundData(fundId ? fundPaths.nav(fundId, daysBefore(start, 7), end) : null, readNavRows);
  const fees = useFundData(fundId ? fundPaths.fees(fundId) : null, readFeeBooks);
  const fund = funds.data?.find((f) => f.id === fundId) ?? null;
  const book = fees.data?.find((b) => b.fundId === fundId) ?? fees.data?.[0] ?? null;

  const summary = useMemo(() => {
    const rows = nav.data ?? [];
    const before = rows.filter((r) => r.date < start);
    const inside = rows.filter((r) => r.date >= start && r.date <= end);
    if (!inside.length) return null;
    const sum = (k: "flows" | "grossPnl" | "mgmtFee" | "perfFeeCrystallized") => inside.reduce((a, r) => a + (r[k] ?? 0), 0);
    const net = inside.reduce((acc, r) => acc * (1 + (r.netReturn ?? 0)), 1) - 1;
    return {
      opening: before.length ? before[before.length - 1].nav : inside[0].nav,
      closing: inside[inside.length - 1].nav,
      flows: sum("flows"),
      gross: sum("grossPnl"),
      mgmt: sum("mgmtFee"),
      perf: sum("perfFeeCrystallized"),
      net,
      days: inside.length,
    };
  }, [nav.data, start, end]);

  if (funds.missing) return <BooksMissing compact />;
  const slug = (fund?.name ?? "fund").replace(/\W+/g, "_");
  const navCsv = () =>
    downloadText(
      `${slug}_nav_${start}_${end}.csv`,
      [
        csvLine(["date", "nav", "flows", "gross_pnl", "mgmt_fee", "perf_fee_accrued", "perf_fee_crystallized", "net_return_pct"]),
        ...(nav.data ?? [])
          .filter((r) => r.date >= start && r.date <= end)
          .map((r) => csvLine([r.date, r.nav, r.flows, r.grossPnl, r.mgmtFee, r.perfFeeAccrued, r.perfFeeCrystallized, r.netReturn === null ? null : Math.round(r.netReturn * 1e8) / 1e6])),
      ].join("\n"),
    );
  const feeCsv = () =>
    downloadText(
      `${slug}_fees.csv`,
      [
        csvLine(["investor_id", "investor", "fee_exempt", "mgmt_fee_itd", "perf_fee_crystallized_itd", "perf_fee_accrued", "hwm"]),
        ...(book?.investors ?? []).map((r) => csvLine([r.investorId, r.name, r.feeExempt ? "yes" : "no", r.mgmtItd, r.perfCrystallizedItd, r.perfAccrued, r.hwm])),
        "",
        csvLine(["crystallized_on", "investor_id", "investor", "amount", "reason"]),
        ...(book?.crystallizations ?? []).map((c) => csvLine([c.date, c.investorId, c.name, c.amount, c.reason])),
      ].join("\n"),
    );

  return (
    <Panel title="Fund period report" kicker="Opening and closing NAV, flows, gross P&L and fees, from the daily books" index={2}>
      {!funds.data ? (
        funds.error ? <ErrorLine>{funds.error}</ErrorLine> : <Loading rows={3} />
      ) : !funds.data.length ? (
        <Blank>No funds yet.</Blank>
      ) : (
        <>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <SelectInput label="Fund" value={fundId} onChange={setFundId} options={funds.data.map((f) => ({ value: f.id, label: f.name }))} />
            <TextInput label="From" type="date" value={start} onChange={setStart} />
            <TextInput label="To" type="date" value={end} onChange={setEnd} />
          </div>
          <div className="mt-4">
            {!nav.data ? (
              nav.error ? <ErrorLine>{nav.error}</ErrorLine> : <Loading rows={2} />
            ) : !summary ? (
              <Blank>No NAV days in this period.</Blank>
            ) : (
              <div className="grid grid-cols-2 gap-4 rounded-lg border border-hairline p-4 sm:grid-cols-4">
                <Readout label="Opening NAV" value={money(summary.opening)} size="sm" />
                <Readout label="Closing NAV" value={money(summary.closing)} size="sm" />
                <Readout label="Net flows" value={signedMoney(summary.flows)} size="sm" />
                <Readout label="Gross P&L" value={<PnlPair pnl={summary.gross} ret={null} />} size="sm" />
                <Readout label="Management fees" value={money(summary.mgmt)} size="sm" />
                <Readout label="Performance crystallized" value={money(summary.perf)} size="sm" />
                <Readout label="Net return" value={signedPercent(summary.net, 2)} tone={pnlClass(summary.net)} size="sm" />
                <Readout label="Days" value={summary.days} size="sm" />
              </div>
            )}
          </div>
          <div className="mt-4 flex flex-wrap gap-2">
            <Button onClick={navCsv} disabled={!summary}>
              Daily NAV CSV ↓
            </Button>
            <Button onClick={feeCsv} disabled={!book}>
              Fees ledger CSV ↓
            </Button>
          </div>
        </>
      )}
    </Panel>
  );
}

/** GET /fund/statements?period → who gets a statement this month, and why the others do not. */
function readRoster(raw: unknown): { included: { id: string; name: string; status: string; note: string | null }[]; excluded: { id: string; name: string; reason: string; isTest: boolean }[] } {
  const o = raw && typeof raw === "object" ? (raw as Record<string, unknown>) : {};
  const rows = (k: string) => (Array.isArray(o[k]) ? (o[k] as Record<string, unknown>[]) : []);
  return {
    included: rows("included").map((r) => ({ id: String(r.investor_id ?? ""), name: String(r.name ?? ""), status: String(r.status ?? ""), note: typeof r.note === "string" ? r.note : null })),
    excluded: rows("excluded").map((r) => ({ id: String(r.investor_id ?? ""), name: String(r.name ?? ""), reason: String(r.reason ?? ""), isTest: Boolean(r.is_test) })),
  };
}

function Statements({ today }: { today: string }) {
  const [period, setPeriod] = useState(today.slice(0, 7));
  const roster = useFundData(fundPaths.statementsRoster(period), readRoster);
  const [q, setQ] = useState("");
  if (roster.missing) return null;
  const match = (name: string) => !q || name.toLowerCase().includes(q.toLowerCase());
  const list = (roster.data?.included ?? []).filter((i) => match(i.name));
  const left = (roster.data?.excluded ?? []).filter((i) => match(i.name));
  return (
    <Panel title="Investor statements" kicker={`Monthly PDF for every investor with a capital account · ${periodLabel(period)}`} index={3}>
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <TextInput label="Month" type="month" value={period} onChange={(v) => v && setPeriod(v)} />
        <TextInput label="Find" value={q} onChange={setQ} placeholder="Investor name" />
      </div>
      <div className="mt-4">
        {!roster.data ? (
          roster.error ? <ErrorLine>{roster.error}</ErrorLine> : <Loading rows={3} />
        ) : !list.length ? (
          <Blank>No investor with a capital account matches.</Blank>
        ) : (
          <ul className="grid grid-cols-1 gap-1.5 sm:grid-cols-2 xl:grid-cols-3">
            {list.map((i) => (
              <li key={i.id}>
                <a
                  href={fundPaths.statementHref(i.id, period)}
                  className="flex min-h-[42px] items-center justify-between gap-2 rounded-lg border border-hairline px-3 text-xs text-ink transition-colors hover:border-brand/50 hover:text-brand"
                >
                  <span className="min-w-0">
                    <span className="block truncate">{i.name}</span>
                    <span className="block truncate text-[0.625rem] text-ink-muted">{i.status}{i.note ? ` · ${i.note}` : ""}</span>
                  </span>
                  <span className="shrink-0 text-[0.625rem] font-semibold uppercase tracking-[0.14em] text-ink-muted">PDF ↓</span>
                </a>
              </li>
            ))}
          </ul>
        )}
        {left.length > 0 && (
          <details className="mt-4 rounded-lg border border-hairline p-3 text-xs">
            <summary className="cursor-pointer text-ink-secondary">No statement this month ({left.length})</summary>
            <ul className="mt-2 divide-y divide-hairline/60">
              {left.map((i) => (
                <li key={i.id} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
                  <span className="text-ink">
                    {i.name}
                    {i.isTest && <span className="ml-1.5 rounded border border-warning/50 px-1 text-[0.625rem] font-semibold uppercase text-warning">Test</span>}
                  </span>
                  <span className="text-ink-muted">{i.reason}</span>
                </li>
              ))}
            </ul>
          </details>
        )}
      </div>
    </Panel>
  );
}
