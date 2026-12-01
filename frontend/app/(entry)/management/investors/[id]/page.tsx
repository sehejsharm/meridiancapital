"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { useIsOwner } from "@/components/OwnerAccess";
import { Button } from "@/components/ui";
import { PageHead } from "@/components/management/Frame";
import { Ring } from "@/components/management/charts";
import { CommitmentForm, InvestorForm, InviteSheet, TxnForm } from "@/components/management/forms";
import { Blank, BooksMissing, Chip, ErrorLine, Loading, Panel, PnlPair, Private, Readout, ReadOnlyNote } from "@/components/management/kit";
import { fetchMe } from "@/lib/admin";
import { apiPatch } from "@/lib/client-api";
import { dayLabel, money, signedMoney } from "@/lib/format";
import {
  CHECKLIST_STATUSES,
  CHECKLIST_STATUS_LABEL,
  STATUS_TONE,
  TXN_LABEL,
  capitalTimeline,
  checklistPayload,
  checklistProgress,
  fundPaths,
  periodLabel,
  readFunds,
  readInvestorDetail,
  readTxns,
  statementPeriods,
  txnDirection,
  type ChecklistItem,
  type ChecklistStatus,
  type Investor,
  type TimelineEntry,
  type TxnType,
} from "@/lib/fund";
import { share } from "@/lib/fundMath";
import { istToday, useAction, useFundData } from "@/lib/management";

type SheetKind = "edit" | "commit" | "txn" | "invite" | null;

export default function InvestorDetailPage() {
  const params = useParams<{ id: string }>();
  const id = decodeURIComponent(String(params?.id ?? ""));
  const owner = useIsOwner();
  const detail = useFundData(fundPaths.investor(id), readInvestorDetail);
  const txnsQuery = useFundData(fundPaths.transactions({ investorId: id }), readTxns);
  const funds = useFundData(fundPaths.funds, readFunds);
  const [sheet, setSheet] = useState<SheetKind>(null);
  const [txnType, setTxnType] = useState<TxnType>("contribution");

  const inv = detail.data?.investor ?? null;
  const txns = useMemo(() => {
    const nested = detail.data?.transactions ?? [];
    const listed = (txnsQuery.data ?? []).filter((t) => !t.investorId || t.investorId === id);
    return nested.length ? nested : listed;
  }, [detail.data, txnsQuery.data, id]);
  const timeline = useMemo(() => capitalTimeline(txns, detail.data?.commitments ?? []), [txns, detail.data]);
  const fundName = (fid: string | null) => funds.data?.find((f) => f.id === fid)?.name ?? (fid ? `Fund ${fid}` : "—");

  if (detail.missing) return <BooksMissing />;
  if (!inv) {
    return detail.error ? (
      <div className="space-y-3">
        <ErrorLine>{detail.error}</ErrorLine>
        <Link href="/management/investors" className="text-2xs uppercase tracking-[0.14em] text-brand">
          ← All investors
        </Link>
      </div>
    ) : (
      <Panel>
        <Loading rows={6} />
      </Panel>
    );
  }

  const reload = () => {
    setSheet(null);
    void detail.reload();
    void txnsQuery.reload();
  };
  const first = timeline[0]?.date ?? inv.createdAt;
  const feesPaid = (inv.mgmtFeesPaid ?? 0) + (inv.perfFeesPaid ?? 0);

  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead
        kicker="Investor"
        title={inv.name}
        sub={
          <span className="mt-1 flex flex-wrap items-center gap-1.5">
            <Chip tone={STATUS_TONE[inv.status] ?? "neutral"}>{inv.status}</Chip>
            <Chip>{inv.type}</Chip>
            {inv.feeExempt && <Chip tone="brand">fee exempt</Chip>}
            <span className="text-2xs text-ink-muted">
              <Private text={inv.contact} />
            </span>
          </span>
        }
        actions={
          owner ? (
            <>
              <Button onClick={() => setSheet("edit")}>Edit</Button>
              <Button onClick={() => setSheet("commit")} disabled={!funds.data?.length}>
                Commitment
              </Button>
              <Button onClick={() => setSheet("invite")}>Portal invite</Button>
              <Button variant="primary" onClick={() => setSheet("txn")} disabled={!funds.data?.length}>
                Record transaction
              </Button>
            </>
          ) : (
            <ReadOnlyNote />
          )
        }
      />

      <Panel index={1} bodyClass="grid grid-cols-2 gap-4 p-4 sm:grid-cols-4 sm:p-5 lg:grid-cols-7">
        <Readout label="Committed" value={money(inv.committed)} size="sm" />
        <Readout label="Called" value={money(inv.called)} size="sm" />
        <Readout label="Contributed" value={money(inv.contributed)} size="sm" />
        <Readout label="Returned" value={money(inv.distributed)} size="sm" />
        <Readout label="Value" value={money(inv.value)} size="sm" tone="text-brand" />
        <Readout label="P&L" value={<PnlPair pnl={inv.pnl} ret={null} />} sub={<PnlPair pnl={null} ret={inv.pnlPct} />} size="sm" />
        <Readout label="Fees paid" value={money(feesPaid)} size="sm" sub={`mgmt ${money(inv.mgmtFeesPaid)} · perf ${money(inv.perfFeesPaid)}`} />
      </Panel>

      <Accounts investor={inv} fundName={fundName} />

      <div className="grid grid-cols-1 gap-4 sm:gap-5 lg:grid-cols-2">
        <Timeline entries={timeline} fundName={fundName} />
        <Checklist investor={inv} owner={owner} onSaved={() => void detail.reload()} />
      </div>

      <Panel
        title="Transactions"
        kicker="Calls, contributions, redemptions and distributions, newest first"
        index={6}
        bodyClass="p-0"
        action={
          owner ? (
            <span className="flex flex-wrap gap-1">
              {(["call", "contribution", "redemption", "distribution"] as TxnType[]).map((t) => (
                <button
                  key={t}
                  type="button"
                  onClick={() => {
                    setTxnType(t);
                    setSheet("txn");
                  }}
                  disabled={!funds.data?.length}
                  className="min-h-[32px] rounded-md border border-hairline px-2 text-[0.625rem] uppercase tracking-[0.1em] text-ink-secondary transition-colors hover:border-brand/50 hover:text-ink disabled:opacity-40"
                >
                  + {TXN_LABEL[t].replace("Capital ", "")}
                </button>
              ))}
            </span>
          ) : null
        }
      >
        {!txns.length ? (
          <div className="p-5">
            <Blank>No transactions yet.</Blank>
          </div>
        ) : (
          <table className="w-full table-fixed text-left text-xs">
            <thead className="text-[0.625rem] uppercase tracking-[0.12em] text-ink-muted">
              <tr className="border-b border-hairline">
                <th className="px-4 py-2.5 font-medium sm:px-5">Date</th>
                <th className="px-3 py-2.5 font-medium">Type</th>
                <th className="hidden px-3 py-2.5 font-medium md:table-cell">Fund</th>
                <th className="hidden px-3 py-2.5 font-medium lg:table-cell">Note</th>
                <th className="px-4 py-2.5 text-right font-medium sm:px-5">Amount</th>
              </tr>
            </thead>
            <tbody>
              {txns.map((t) => {
                const d = txnDirection(t.type);
                return (
                  <tr key={t.id} className="border-b border-hairline/50 last:border-0">
                    <td className="px-4 py-2.5 tabular-nums text-ink-secondary sm:px-5">{dayLabel(t.date)}</td>
                    <td className="truncate px-3 py-2.5 text-ink">{TXN_LABEL[t.type] ?? t.type}</td>
                    <td className="hidden truncate px-3 py-2.5 text-ink-secondary md:table-cell">{fundName(t.fundId)}</td>
                    <td className="hidden truncate px-3 py-2.5 text-ink-muted lg:table-cell">{t.note || "—"}</td>
                    <td className={`truncate px-4 py-2.5 text-right tabular-nums sm:px-5 ${d > 0 ? "text-profit" : d < 0 ? "text-loss" : "text-ink-secondary"}`}>
                      {d === 0 ? money(t.amount) : signedMoney(d * Math.abs(t.amount ?? 0))}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Panel>

      <div className="grid grid-cols-1 gap-4 sm:gap-5 lg:grid-cols-2">
        <Statements investor={inv} first={first} />
        <Notes investor={inv} owner={owner} onSaved={() => void detail.reload()} />
      </div>

      {sheet === "edit" && <InvestorForm investor={inv} onClose={() => setSheet(null)} onSaved={reload} />}
      {sheet === "commit" && funds.data && <CommitmentForm investor={inv} funds={funds.data} onClose={() => setSheet(null)} onSaved={reload} />}
      {sheet === "txn" && funds.data && (
        <TxnForm investors={[inv]} funds={funds.data} investorId={inv.id} initialType={txnType} onClose={() => setSheet(null)} onSaved={reload} />
      )}
      {sheet === "invite" && <InviteSheet investor={inv} onClose={() => setSheet(null)} />}
    </div>
  );
}

function Accounts({ investor, fundName }: { investor: Investor; fundName: (id: string | null) => string }) {
  return (
    <Panel title="Capital accounts" kicker="One per fund: the investor's own high-water mark and share" index={2} bodyClass="p-0">
      {!investor.accounts.length ? (
        <div className="p-5">
          <Blank>No capital account yet: record a commitment to open one.</Blank>
        </div>
      ) : (
        <table className="w-full table-fixed text-left text-xs">
          <thead className="text-[0.625rem] uppercase tracking-[0.12em] text-ink-muted">
            <tr className="border-b border-hairline">
              <th className="px-4 py-2.5 font-medium sm:px-5">Fund</th>
              <th className="hidden px-3 py-2.5 text-right font-medium md:table-cell">Committed</th>
              <th className="hidden px-3 py-2.5 text-right font-medium sm:table-cell">Contributed</th>
              <th className="px-3 py-2.5 text-right font-medium">Value</th>
              <th className="px-3 py-2.5 text-right font-medium">P&amp;L</th>
              <th className="hidden px-3 py-2.5 text-right font-medium lg:table-cell">HWM</th>
              <th className="hidden px-4 py-2.5 text-right font-medium sm:px-5 md:table-cell">Share</th>
            </tr>
          </thead>
          <tbody>
            {investor.accounts.map((a) => (
              <tr key={a.fundId} className="border-b border-hairline/50 tabular-nums last:border-0">
                <td className="px-4 py-2.5 sm:px-5">
                  <Link href={`/management/funds/${encodeURIComponent(a.fundId)}`} className="block truncate text-ink hover:text-brand">
                    {a.fundName ?? fundName(a.fundId)}
                  </Link>
                </td>
                <td className="hidden truncate px-3 py-2.5 text-right text-ink-secondary md:table-cell">{money(a.committed)}</td>
                <td className="hidden truncate px-3 py-2.5 text-right text-ink-secondary sm:table-cell">{money(a.contributed)}</td>
                <td className="truncate px-3 py-2.5 text-right font-semibold text-ink">{money(a.value)}</td>
                <td className="px-3 py-2.5 text-right">
                  <span className="block truncate">
                    <PnlPair pnl={a.pnl} ret={null} />
                  </span>
                  <span className="block text-[0.625rem]">
                    <PnlPair pnl={null} ret={a.pnlPct} />
                  </span>
                </td>
                <td className="hidden truncate px-3 py-2.5 text-right text-ink-secondary lg:table-cell">{money(a.hwm)}</td>
                <td className="hidden px-4 py-2.5 text-right text-ink-secondary sm:px-5 md:table-cell">{share(a.share)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

const NODE_TONE: Record<string, string> = {
  commitment: "border-brand bg-surface",
  call: "border-warning bg-surface",
  contribution: "border-profit bg-profit",
  redemption: "border-loss bg-loss",
  distribution: "border-loss bg-loss",
};

function Timeline({ entries, fundName }: { entries: TimelineEntry[]; fundName: (id: string | null) => string }) {
  const newest = [...entries].reverse();
  return (
    <Panel title="Capital account timeline" kicker="Promised, asked for, received and returned" index={3}>
      {!entries.length ? (
        <Blank>Nothing booked yet.</Blank>
      ) : (
        <ol className="relative max-h-[26rem] overflow-y-auto pl-5">
          <span className="absolute bottom-2 left-[0.3125rem] top-2 w-px bg-gradient-to-b from-brand/60 via-hairline to-transparent" aria-hidden="true" />
          {newest.map((e, i) => {
            const d = txnDirection(e.type);
            return (
              <li key={`${e.date}-${e.type}-${i}`} className="mc-rise relative pb-4 last:pb-0" style={{ ["--i" as string]: Math.min(i, 10) }}>
                <span className={`absolute -left-5 top-1 h-2.5 w-2.5 rounded-full border-2 ${NODE_TONE[e.type] ?? "border-hairline bg-surface"}`} aria-hidden="true" />
                <div className="flex flex-wrap items-baseline justify-between gap-x-3">
                  <span className="text-xs font-semibold text-ink">{TXN_LABEL[e.type] ?? e.type}</span>
                  <span className={`text-xs tabular-nums ${d > 0 ? "text-profit" : d < 0 ? "text-loss" : "text-ink"}`}>
                    {d === 0 ? money(e.amount) : signedMoney(d * Math.abs(e.amount ?? 0))}
                  </span>
                </div>
                <div className="mt-0.5 flex flex-wrap justify-between gap-x-3 text-[0.625rem] tabular-nums text-ink-muted">
                  <span>
                    {dayLabel(e.date)} · {fundName(e.fundId)}
                    {e.note ? ` · ${e.note}` : ""}
                  </span>
                  <span>net invested {money(e.netInvested)}</span>
                </div>
              </li>
            );
          })}
        </ol>
      )}
    </Panel>
  );
}

function Checklist({ investor, owner, onSaved }: { investor: Investor; owner: boolean; onSaved: () => void }) {
  const [items, setItems] = useState<ChecklistItem[]>(investor.checklist);
  const [me, setMe] = useState<string | null>(null);
  const act = useAction();
  useEffect(() => setItems(investor.checklist), [investor.checklist]);
  useEffect(() => {
    if (owner) fetchMe().then((m) => setMe(m.display_name)).catch(() => undefined);
  }, [owner]);
  const prog = checklistProgress(items);

  const change = (key: string, status: ChecklistStatus) => {
    const next = items.map((i) => (i.key === key ? { ...i, status, date: istToday(), by: me ?? i.by } : i));
    setItems(next);
    void act.run("the checklist", () => apiPatch(fundPaths.investor(investor.id), { checklist: checklistPayload(next) })).then((r) => {
      if (r === null) setItems(investor.checklist);
      else onSaved();
    });
  };

  return (
    <Panel title="Onboarding" kicker="Documents are referenced, not stored here" index={4}>
      <div className="mb-4 flex items-center gap-4">
        <Ring ratio={prog.ratio} label={`${prog.done} of ${prog.total} items done`}>
          {Math.round(prog.ratio * 100)}%
        </Ring>
        <div>
          <p className="text-sm font-semibold text-ink">
            {prog.done} of {prog.total} complete
          </p>
          <p className="text-2xs text-ink-muted">Verified or not applicable counts as complete.</p>
        </div>
      </div>
      <ul className="max-h-[22rem] divide-y divide-hairline/60 overflow-y-auto">
        {items.map((it) => (
          <li key={it.key} className="flex items-center justify-between gap-3 py-2">
            <div className="min-w-0">
              <p className="text-xs text-ink">{it.label}</p>
              {(it.date || it.by) && (
                <p className="text-[0.625rem] text-ink-muted">
                  {it.date ? dayLabel(it.date) : ""}
                  {it.by ? ` · ${it.by}` : ""}
                </p>
              )}
            </div>
            {owner ? (
              <select
                value={it.status}
                onChange={(e) => change(it.key, e.target.value as ChecklistStatus)}
                disabled={act.busy}
                aria-label={`${it.label} status`}
                className={`min-h-[32px] shrink-0 rounded-md border bg-surface-raised px-2 text-[0.625rem] font-semibold uppercase tracking-[0.08em] outline-none focus:border-brand ${
                  it.status === "verified" ? "border-good/50 text-good" : it.status === "received" ? "border-warning/50 text-warning" : "border-hairline text-ink-muted"
                }`}
              >
                {CHECKLIST_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {CHECKLIST_STATUS_LABEL[s]}
                  </option>
                ))}
              </select>
            ) : (
              <Chip tone={it.status === "verified" ? "good" : it.status === "received" ? "warning" : "neutral"}>{CHECKLIST_STATUS_LABEL[it.status]}</Chip>
            )}
          </li>
        ))}
      </ul>
      <div className="mt-2">
        <ErrorLine>{act.error}</ErrorLine>
      </div>
    </Panel>
  );
}

function Statements({ investor, first }: { investor: Investor; first: string | null }) {
  const periods = statementPeriods(first, istToday(), 24);
  return (
    <Panel title="Statements" kicker="Monthly PDF, prepared by the server from the books" index={7}>
      {!first ? (
        <Blank>Statements start with the first booked transaction.</Blank>
      ) : (
        <ul className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
          {periods.map((p) => (
            <li key={p}>
              <a
                href={fundPaths.statementHref(investor.id, p)}
                className="flex min-h-[40px] items-center justify-between gap-2 rounded-lg border border-hairline px-3 text-xs text-ink transition-colors hover:border-brand/50 hover:text-brand"
              >
                <span>{periodLabel(p)}</span>
                <span className="text-[0.625rem] font-semibold uppercase tracking-[0.14em] text-ink-muted">PDF ↓</span>
              </a>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Notes({ investor, owner, onSaved }: { investor: Investor; owner: boolean; onSaved: () => void }) {
  const [text, setText] = useState(investor.notes);
  const act = useAction();
  useEffect(() => setText(investor.notes), [investor.notes]);
  const dirty = text !== investor.notes;
  return (
    <Panel title="Notes" kicker="Visible to the owner and operators, never to the investor" index={8}>
      {owner ? (
        <>
          <textarea
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={8}
            maxLength={20000}
            aria-label="Notes"
            className="block w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs leading-relaxed text-ink outline-none focus:border-brand"
          />
          <div className="mt-2 flex items-center justify-between gap-3">
            <ErrorLine>{act.error}</ErrorLine>
            <span className="ml-auto">
              <Button variant="primary" disabled={!dirty || act.busy} onClick={() => void act.run("the notes", () => apiPatch(fundPaths.investor(investor.id), { notes: text })).then((r) => r !== null && onSaved())}>
                {act.busy ? "Saving…" : "Save notes"}
              </Button>
            </span>
          </div>
        </>
      ) : investor.notes ? (
        <p className="text-xs leading-relaxed text-ink-secondary [white-space:pre-wrap]">{investor.notes}</p>
      ) : (
        <Blank>No notes.</Blank>
      )}
    </Panel>
  );
}

