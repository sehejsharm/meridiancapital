"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { useIsOwner } from "@/components/OwnerAccess";
import { Button } from "@/components/ui";
import { PageHead } from "@/components/management/Frame";
import { CapitalMeter, FeeBar, SERIES, TimeChart } from "@/components/management/charts";
import { CrystallizeForm, FundForm, LinkAlgoForm, TxnForm, unlinkAlgo } from "@/components/management/forms";
import { Blank, BooksMissing, Chip, ErrorLine, Light, Loading, Panel, Readout, ReadOnlyNote, Segmented } from "@/components/management/kit";
import { useAlgoFleet } from "@/components/management/overview";
import { dayLabel, money, pnlClass, signedMoney, signedPercent } from "@/lib/format";
import { PartnersPanel } from "@/components/management/partners";
import { CRYSTALLIZATION_REASON, feeTermsLabel, fundPaths, paperOnly, readFeeBooks, readFundDetail, readFunds, readNavRows, type FeeBook, type NavRow } from "@/lib/fund";
import { compactMoney, feeRate, rangeStart } from "@/lib/fundMath";
import { istToday } from "@/lib/istDay";
import { csvLine, downloadText, useAction, useFundData, useMgmtRole } from "@/lib/management";
import { apiDelete } from "@/lib/client-api";
import { sensitive } from "@/lib/presentation";

type Range = "1M" | "3M" | "YTD" | "1Y" | "ALL";

export default function FundDetailPage() {
  const params = useParams<{ id: string }>();
  const id = decodeURIComponent(String(params?.id ?? ""));
  const isOwner = useIsOwner();
  const role = useMgmtRole();
  const owner = role ? role.can.has("books") : isOwner;
  const router = useRouter();
  const funds = useFundData(fundPaths.funds, readFunds, 60_000);
  const [range, setRange] = useState<Range>("1Y");
  const navPath = useMemo(() => fundPaths.nav(id, rangeStart(range, istToday())), [id, range]);
  const nav = useFundData(navPath, readNavRows);
  const fees = useFundData(fundPaths.fees(id), readFeeBooks);
  // Who has what in it: on the fund's own answer, not on the list of funds.
  const detail = useFundData(fundPaths.fund(id), readFundDetail, 60_000);
  const { algos, fleet } = useAlgoFleet();
  const [sheet, setSheet] = useState<"edit" | "crystallize" | "link" | "fee" | null>(null);
  const unlink = useAction();

  const fund = funds.data?.find((f) => f.id === id) ?? null;
  const taken = useMemo(() => new Set((funds.data ?? []).filter((f) => f.id !== id).flatMap((f) => f.algoIds)), [funds.data, id]);

  if (funds.missing) return <BooksMissing />;
  if (!funds.data) return funds.error ? <ErrorLine>{funds.error}</ErrorLine> : <Panel><Loading rows={5} /></Panel>;
  if (!fund) {
    return (
      <Blank>
        No fund with this id. <Link href="/management/funds" className="ml-1 text-brand">All funds →</Link>
      </Blank>
    );
  }

  const reloadAll = () => {
    setSheet(null);
    void funds.reload();
    void nav.reload();
    void fees.reload();
    void detail.reload();
  };
  const partners = detail.data?.partners ?? null;

  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead
        kicker="Fund"
        title={fund.name}
        sub={
          <span className="mt-1 flex flex-wrap items-center gap-1.5">
            {fund.isTest && <Chip tone="warning">TEST · not in any total</Chip>}
            <Chip tone={fund.status === "active" ? "good" : "neutral"}>{fund.status}</Chip>
            {paperOnly(fund) && <Chip tone="warning">on paper · no real money in it</Chip>}
            <Chip tone="brand">{feeTermsLabel(fund.terms)}</Chip>
            <Chip>hurdle {feeRate(fund.terms.hurdle)}</Chip>
            <Chip>{fund.terms.hwm ? "high-water mark" : "no HWM"}</Chip>
            <Chip>{fund.terms.crystallization} crystallization</Chip>
            <Chip>mgmt on {fund.terms.mgmtFeeBasis === "nav" ? "NAV" : "commitment"}</Chip>
            {fund.inception && <span className="text-2xs text-ink-muted">since {dayLabel(fund.inception)}</span>}
          </span>
        }
        actions={
          owner ? (
            <>
              <Button onClick={() => setSheet("edit")}>Edit terms</Button>
              <Button variant="primary" onClick={() => setSheet("crystallize")}>Crystallize</Button>
              <Button
                variant="danger"
                onClick={() => {
                  const reason = window.prompt(`Delete ${fund.name}? It leaves every list and total; the record is kept. Give a reason:`);
                  if (!reason || reason.trim().length < 3) return;
                  void apiDelete(fundPaths.fund(fund.id), { reason }).then(() => router.push("/management/funds"), (e: unknown) => window.alert(e instanceof Error ? e.message : "not deleted"));
                }}
              >
                Delete
              </Button>
              {isOwner && (
                <Button
                  variant="danger"
                  onClick={() => {
                    if (window.prompt(`Purge ${fund.name} for good? Only a test fund, or one no money moved through, can be purged. Type PURGE to confirm.`) !== "PURGE") return;
                    void apiDelete(fundPaths.purgeFund(fund.id)).then(() => router.push("/management/funds"), (e: unknown) => window.alert(e instanceof Error ? e.message : "not purged"));
                  }}
                >
                  Purge
                </Button>
              )}
            </>
          ) : (
            <ReadOnlyNote />
          )
        }
      />

      <Panel index={1} bodyClass="grid grid-cols-2 gap-x-4 gap-y-4 p-4 sm:grid-cols-4 sm:p-5 lg:grid-cols-7">
        <Readout label="NAV" value={money(fund.nav)} size="sm" />
        <Readout label="Today" value={signedMoney(fund.periods.day.pnl)} tone={pnlClass(fund.periods.day.pnl)} size="sm" sub={signedPercent(fund.periods.day.ret, 2)} />
        <Readout label="MTD" value={signedPercent(fund.periods.mtd.ret, 2)} tone={pnlClass(fund.periods.mtd.ret)} size="sm" sub={signedMoney(fund.periods.mtd.pnl)} />
        <Readout label="YTD" value={signedPercent(fund.periods.ytd.ret, 2)} tone={pnlClass(fund.periods.ytd.ret)} size="sm" sub={signedMoney(fund.periods.ytd.pnl)} />
        <Readout label="ITD" value={signedPercent(fund.periods.itd.ret, 2)} tone={pnlClass(fund.periods.itd.ret)} size="sm" sub={signedMoney(fund.periods.itd.pnl)} />
        <Readout label="Investors" value={fund.investorCount ?? "—"} size="sm" />
        <Readout label="Algorithms" value={fund.algoIds.length} size="sm" />
      </Panel>

      {partners && <PartnersPanel partners={partners} title="Partners: who has what" index={2} />}

      <Panel
        title="NAV"
        kicker="Daily close: the real money in the fund's algorithm accounts, carried over holidays"
        index={2}
        action={
          <Segmented label="Range" size="xs" value={range} onChange={setRange} options={(["1M", "3M", "YTD", "1Y", "ALL"] as Range[]).map((r) => ({ value: r, label: r === "ALL" ? "All" : r }))} />
        }
      >
        {nav.data ? (
          <TimeChart
            key={range}
            dates={nav.data.map((r) => r.date)}
            series={[{ id: "nav", name: fund.name, color: SERIES[0], values: nav.data.map((r) => r.nav) }]}
            mode="area"
            format={(v) => compactMoney(v)}
            tipFormat={(v) => money(v)}
            height={240}
            label={`${fund.name} NAV by day`}
          />
        ) : nav.error ? (
          <Blank>{nav.error}</Blank>
        ) : (
          <Loading rows={4} />
        )}
      </Panel>

      <div className="grid grid-cols-1 gap-4 sm:gap-5 lg:grid-cols-2">
        <Panel title="Capital" kicker="Commitments, calls and contributions into this fund" index={3}>
          <CapitalMeter committed={fund.committed} called={fund.called} contributed={fund.contributed} uncalled={fund.uncalled} format={(v) => money(v)} />
        </Panel>
        <Panel title="Fees" kicker="Accrued and collected, by type" index={4}>
          <div className="space-y-5">
            <FeeBar label="Management" accrued={fund.fees.mgmtAccrued} collected={fund.fees.mgmtCollected} format={(v) => money(v)} />
            <FeeBar label="Performance" accrued={fund.fees.perfAccrued} collected={fund.fees.perfCollected} format={(v) => money(v)} />
          </div>
        </Panel>
      </div>

      <Panel
        title="Linked algorithms"
        kicker="One algorithm, one Angel account; an algorithm belongs to at most one fund"
        index={5}
        action={owner ? <Button onClick={() => setSheet("link")} disabled={!algos}>+ Link</Button> : null}
      >
        {!fund.algoIds.length ? (
          <Blank>No algorithm linked: this fund&apos;s NAV has nothing to sum.</Blank>
        ) : (
          <ul className="divide-y divide-hairline">
            {fund.algoIds.map((aid) => {
              const a = algos?.find((x) => x.id === aid);
              const fa = fleet?.algos.find((x) => x.algo_id === aid);
              const running = fa?.running ?? a?.runtime.running ?? false;
              const live = running && (fa?.mode ?? a?.runtime.mode) === "live";
              const paper = fund.paperAlgoIds.includes(aid);
              return (
                <li key={aid} className="flex flex-wrap items-center justify-between gap-3 py-2.5">
                  <div className="flex min-w-0 items-center gap-2.5">
                    <Light tone={live ? "critical" : running ? "good" : "muted"} live={running} />
                    <div className="min-w-0">
                      <p className="truncate text-xs font-semibold text-ink">{a?.display_name || a?.name || aid}</p>
                      <p className="truncate text-[0.625rem] text-ink-muted">
                        {live ? "Running on real money" : running ? "Running on paper" : "Stopped"}
                        {paper ? " · only ever on paper: not in the NAV" : ""}
                        {a?.angel_account_label ? ` · ${sensitive(a.angel_account_label)}` : ""}
                      </p>
                    </div>
                  </div>
                  {owner && (
                    <button
                      type="button"
                      disabled={unlink.busy}
                      onClick={() => {
                        if (!window.confirm(`Unlink ${a?.display_name || aid} from ${fund.name}? Its account stops counting in this fund's NAV from the next close.`)) return;
                        void unlink.run("the unlink", () => unlinkAlgo(fund.id, aid)).then(() => void funds.reload());
                      }}
                      className="min-h-[36px] rounded-md px-2 text-2xs uppercase tracking-[0.12em] text-ink-muted transition-colors hover:text-critical"
                    >
                      Unlink
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        )}
        <div className="mt-2">
          <ErrorLine>{unlink.error}</ErrorLine>
        </div>
      </Panel>

      <NavTable rows={nav.data} fundName={fund.name} />
      <FeeLedger book={fees.data?.find((b) => b.fundId === id) ?? fees.data?.[0] ?? null} loaded={Boolean(fees.data)} error={fees.error} onPay={owner ? () => setSheet("fee") : undefined} />

      {sheet === "edit" && <FundForm fund={fund} onClose={() => setSheet(null)} onSaved={reloadAll} />}
      {sheet === "crystallize" && <CrystallizeForm fund={fund} onClose={() => setSheet(null)} onSaved={reloadAll} />}
      {sheet === "fee" && <TxnForm investors={[]} funds={[fund]} initialType="fee_payment" onClose={() => setSheet(null)} onSaved={reloadAll} />}
      {sheet === "link" && algos && <LinkAlgoForm fund={fund} algos={algos} taken={taken} onClose={() => setSheet(null)} onSaved={reloadAll} />}
    </div>
  );
}

function NavTable({ rows, fundName }: { rows: NavRow[] | null; fundName: string }) {
  const [all, setAll] = useState(false);
  const newest = rows ? [...rows].reverse() : [];
  const shown = all ? newest : newest.slice(0, 20);
  const csv = () =>
    downloadText(
      `${fundName.replace(/\W+/g, "_")}_nav.csv`,
      [
        csvLine(["date", "nav", "flows", "gross_pnl", "mgmt_fee", "perf_fee_accrued", "perf_fee_crystallized", "net_return_pct"]),
        ...(rows ?? []).map((r) =>
          csvLine([r.date, r.nav, r.flows, r.grossPnl, r.mgmtFee, r.perfFeeAccrued, r.perfFeeCrystallized, r.netReturn === null ? null : Math.round(r.netReturn * 1e8) / 1e6]),
        ),
      ].join("\n"),
    );
  return (
    <Panel title="Daily NAV" kicker="Flows are effective at the start of their day; gross P&L excludes them" index={6} bodyClass="p-0" action={rows?.length ? <Button onClick={csv}>CSV</Button> : null}>
      {!rows ? (
        <div className="p-5">
          <Loading rows={4} />
        </div>
      ) : !rows.length ? (
        <div className="p-5">
          <Blank>No days in this range.</Blank>
        </div>
      ) : (
        <>
          <table className="w-full table-fixed text-left text-xs">
            <thead className="text-[0.625rem] uppercase tracking-[0.12em] text-ink-muted">
              <tr className="border-b border-hairline">
                <th className="px-4 py-2.5 font-medium">Date</th>
                <th className="px-3 py-2.5 text-right font-medium">NAV</th>
                <th className="hidden px-3 py-2.5 text-right font-medium md:table-cell">Flows</th>
                <th className="hidden px-3 py-2.5 text-right font-medium sm:table-cell">Gross P&amp;L</th>
                <th className="hidden px-3 py-2.5 text-right font-medium lg:table-cell">Mgmt fee</th>
                <th className="hidden px-3 py-2.5 text-right font-medium xl:table-cell">Perf accrued</th>
                <th className="hidden px-3 py-2.5 text-right font-medium xl:table-cell">Crystallized</th>
                <th className="px-4 py-2.5 text-right font-medium">Net</th>
              </tr>
            </thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.date} className="border-b border-hairline/50 tabular-nums last:border-0">
                  <td className="px-4 py-2 text-ink-secondary">{dayLabel(r.date)}</td>
                  <td className="truncate px-3 py-2 text-right text-ink">{money(r.nav)}</td>
                  <td className="hidden truncate px-3 py-2 text-right text-ink-secondary md:table-cell">{r.flows ? signedMoney(r.flows) : "—"}</td>
                  <td className={`hidden truncate px-3 py-2 text-right sm:table-cell ${pnlClass(r.grossPnl)}`}>{signedMoney(r.grossPnl)}</td>
                  <td className="hidden truncate px-3 py-2 text-right text-ink-secondary lg:table-cell">{money(r.mgmtFee)}</td>
                  <td className="hidden truncate px-3 py-2 text-right text-ink-secondary xl:table-cell">{money(r.perfFeeAccrued)}</td>
                  <td className="hidden truncate px-3 py-2 text-right text-ink-secondary xl:table-cell">{r.perfFeeCrystallized ? money(r.perfFeeCrystallized) : "—"}</td>
                  <td className={`px-4 py-2 text-right ${pnlClass(r.netReturn)}`}>{signedPercent(r.netReturn, 2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {newest.length > 20 && (
            <div className="border-t border-hairline px-4 py-2.5 text-center">
              <button type="button" onClick={() => setAll((v) => !v)} className="min-h-[36px] text-2xs uppercase tracking-[0.14em] text-brand">
                {all ? "Show the latest 20" : `Show all ${newest.length} days`}
              </button>
            </div>
          )}
        </>
      )}
    </Panel>
  );
}

function FeeLedger({ book, loaded, error, onPay }: { book: FeeBook | null; loaded: boolean; error: string | null; onPay?: () => void }) {
  return (
    <Panel
      title="Fees ledger"
      kicker="Management fee is taken daily; performance fee accrues against each investor's high-water mark until crystallized"
      index={7}
      bodyClass="p-0"
      action={onPay ? <Button onClick={onPay}>Record fee payment</Button> : null}
    >
      {error ? (
        <div className="p-5">
          <Blank>{error}</Blank>
        </div>
      ) : !loaded ? (
        <div className="p-5">
          <Loading rows={3} />
        </div>
      ) : !book ? (
        <div className="p-5">
          <Blank>No fees booked yet.</Blank>
        </div>
      ) : (
        <>
          <div className="grid grid-cols-2 gap-4 border-b border-hairline px-4 py-3 sm:grid-cols-4 sm:px-5">
            <Readout label="Management, ITD" value={money(book.fees.mgmtCollected)} size="sm" sub={`YTD ${money(book.fees.mgmtYtd)}`} />
            <Readout label="Performance crystallized" value={money(book.fees.perfCollected)} size="sm" sub={`accrued ${money(book.fees.perfAccrued)}`} />
            <Readout label="Manager balance" value={money(book.fees.managerBalance)} size="sm" sub="held in the fund" />
            <Readout label="Paid out" value={money(book.fees.paidOut)} size="sm" />
          </div>
          {book.investors.length ? (
            <table className="w-full table-fixed text-left text-xs">
              <thead className="text-[0.625rem] uppercase tracking-[0.12em] text-ink-muted">
                <tr className="border-b border-hairline">
                  <th className="px-4 py-2.5 font-medium sm:px-5">Investor</th>
                  <th className="px-3 py-2.5 text-right font-medium">Mgmt ITD</th>
                  <th className="hidden px-3 py-2.5 text-right font-medium sm:table-cell">Perf crystallized</th>
                  <th className="px-3 py-2.5 text-right font-medium">Perf accrued</th>
                  <th className="hidden px-4 py-2.5 text-right font-medium sm:px-5 md:table-cell">HWM</th>
                </tr>
              </thead>
              <tbody>
                {book.investors.map((r) => (
                  <tr key={r.investorId} className="border-b border-hairline/50 tabular-nums last:border-0">
                    <td className="px-4 py-2.5 sm:px-5">
                      <Link href={`/management/investors/${encodeURIComponent(r.investorId)}`} className="block truncate text-ink hover:text-brand">
                        {r.name}
                      </Link>
                      {r.feeExempt && <span className="text-[0.625rem] text-brand">fee exempt</span>}
                    </td>
                    <td className="truncate px-3 py-2.5 text-right text-ink-secondary">{money(r.mgmtItd)}</td>
                    <td className="hidden truncate px-3 py-2.5 text-right text-ink-secondary sm:table-cell">{money(r.perfCrystallizedItd)}</td>
                    <td className="truncate px-3 py-2.5 text-right text-ink">{money(r.perfAccrued)}</td>
                    <td className="hidden truncate px-4 py-2.5 text-right text-ink-secondary sm:px-5 md:table-cell">{money(r.hwm)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : null}
          <div className="border-t border-hairline px-4 py-3 sm:px-5">
            <p className="mb-2 text-[0.625rem] uppercase tracking-[0.16em] text-ink-muted">Crystallizations</p>
            {!book.crystallizations.length ? (
              <p className="text-2xs text-ink-muted">None yet.</p>
            ) : (
              <ul className="max-h-[18rem] divide-y divide-hairline/60 overflow-y-auto">
                {book.crystallizations.map((c, i) => (
                  <li key={`${c.date}-${c.investorId}-${i}`} className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-3 py-2 text-xs sm:grid-cols-[7rem_minmax(0,1fr)_8rem_auto]">
                    <span className="tabular-nums text-ink-secondary">{dayLabel(c.date)}</span>
                    <span className="truncate text-ink max-sm:order-3">{c.name ?? c.investorId}</span>
                    <span className="text-[0.625rem] uppercase tracking-[0.12em] text-ink-muted max-sm:order-4">{CRYSTALLIZATION_REASON[c.reason] ?? c.reason}</span>
                    <span className="text-right tabular-nums text-ink max-sm:order-2">{money(c.amount)}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </>
      )}
    </Panel>
  );
}
