"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { useIsOwner } from "@/components/OwnerAccess";
import { Button } from "@/components/ui";
import { PageHead } from "@/components/management/Frame";
import { Ring } from "@/components/management/charts";
import { CommitmentForm, InvestorForm, InviteSheet, TxnForm } from "@/components/management/forms";
import { Blank, BooksMissing, Chip, ErrorLine, Loading, Panel, PnlPair, Private, ReadOnlyNote } from "@/components/management/kit";
import { MoneyPanel } from "@/components/management/partners";
import { FitMoney } from "@/components/FitMoney";
import { fetchMe } from "@/lib/admin";
import { apiDelete, apiPatch, apiPost } from "@/lib/client-api";
import { dateTimeLabel, dayLabel, money, signedMoney } from "@/lib/format";
import {
  CHECKLIST_STATUSES,
  CHECKLIST_STATUS_LABEL,
  STATUS_TONE,
  TXN_LABEL,
  capitalTimeline,
  checklistPatch,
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
  type Commitment,
  type Investor,
  type KycOverride,
  type TimelineEntry,
  type TxnType,
} from "@/lib/fund";
import { istToday } from "@/lib/istDay";
import { useAction, useFundData, useMgmtRole, type MgmtRole } from "@/lib/management";
import { payoutParts } from "@/lib/partnerMoney";

type SheetKind = "edit" | "commit" | "txn" | "invite" | null;

export default function InvestorDetailPage() {
  const params = useParams<{ id: string }>();
  const id = decodeURIComponent(String(params?.id ?? ""));
  const isOwner = useIsOwner();
  const role = useMgmtRole();
  // What this account's management role may do (the server enforces it on every call).
  const can = (perm: string) => (role ? role.can.has(perm) : isOwner);
  const owner = can("books");
  const router = useRouter();
  const detail = useFundData(fundPaths.investor(id), readInvestorDetail);
  const txnsQuery = useFundData(fundPaths.transactions({ investorId: id }), readTxns);
  const funds = useFundData(fundPaths.funds, readFunds);
  const [sheet, setSheet] = useState<SheetKind>(null);
  const [txnType, setTxnType] = useState<TxnType>("contribution");
  const voiding = useAction();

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

  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead
        kicker="Investor"
        title={inv.name}
        sub={
          <span className="mt-1 flex flex-wrap items-center gap-1.5">
            {inv.isTest && <Chip tone="warning">TEST</Chip>}
            <Chip tone={STATUS_TONE[inv.status] ?? "neutral"}>{inv.status}</Chip>
            <Chip>{inv.type}</Chip>
            {inv.feeExempt && <Chip tone="brand">fee exempt</Chip>}
            <span className="text-2xs text-ink-muted">
              {can("contact") ? <Private text={inv.contact} /> : "contact: KYC roles only"}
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
              <Button
                variant="danger"
                onClick={() => {
                  const reason = window.prompt(`Delete ${inv.name}? Their portal access ends at once. Give a reason (kept in the audit trail):`);
                  if (!reason || reason.trim().length < 3) return;
                  void voiding.run("the deletion", () => apiDelete(fundPaths.investor(inv.id), { reason })).then((r) => r !== null && router.push("/management/investors"));
                }}
              >
                Delete
              </Button>
              {can("roles") && (
                <Button
                  variant="danger"
                  onClick={() => {
                    if (window.prompt(`Purge ${inv.name} for good? Only test records, or ones no money ever moved through, can be purged. Type PURGE to confirm.`) !== "PURGE") return;
                    void voiding.run("the purge", () => apiDelete(fundPaths.purgeInvestor(inv.id))).then((r) => r !== null && router.push("/management/investors"));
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

      {inv.accounts.length > 1 && (
        <MoneyPanel m={inv.money} title="All funds together" kicker="Every capital account of this investor, added up" index={1} />
      )}
      {inv.accounts.map((a) => (
        <MoneyPanel
          key={a.fundId}
          m={a.money}
          title={`Money in ${a.fundName ?? fundName(a.fundId)}`}
          kicker="What they gave, made and took out, and what is there now"
          index={1}
          footer="A payout comes out of profit first, so taking profit out leaves their capital, and what they own, as it was."
        />
      ))}

      <Accounts investor={inv} fundName={fundName} />

      <div className="grid grid-cols-1 gap-4 sm:gap-5 lg:grid-cols-2">
        <Timeline entries={timeline} fundName={fundName} />
        <Checklist investor={inv} owner={can("kyc")} onSaved={() => void detail.reload()} />
      </div>

      <div className="grid grid-cols-1 gap-4 sm:gap-5 lg:grid-cols-2">
        <KycGate investor={inv} overrides={detail.data?.overrides ?? []} role={role} can={can} onChanged={() => void detail.reload()} />
        <Commitments rows={detail.data?.commitments ?? []} fundName={fundName} canEdit={owner} onChanged={reload} />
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
                <th className="py-2.5 pl-4 pr-1 font-medium sm:px-5">Date</th>
                <th className="px-2 py-2.5 font-medium sm:px-3">Type</th>
                <th className="hidden px-3 py-2.5 font-medium md:table-cell">Fund</th>
                <th className="hidden px-3 py-2.5 font-medium lg:table-cell">Note</th>
                <th className="w-[34%] py-2.5 pl-1 pr-3 text-right font-medium sm:w-auto sm:px-5">Amount</th>
                {owner && <th className="w-12 px-1 py-2.5 sm:w-20"><span className="sr-only">Void</span></th>}
              </tr>
            </thead>
            <tbody>
              {txns.map((t) => {
                const d = txnDirection(t.type);
                return (
                  <tr key={t.id} className={`border-b border-hairline/50 last:border-0 ${t.voided ? "opacity-60" : ""}`} data-voided={t.voided ? "1" : undefined}>
                    <td className="py-2.5 pl-4 pr-1 tabular-nums text-ink-secondary sm:px-5">{dayLabel(t.date)}</td>
                    <td className="px-2 py-2.5 text-ink sm:px-3">
                      <span className={`block truncate ${t.voided ? "line-through" : ""}`}>{TXN_LABEL[t.type] ?? t.type}</span>
                      {t.voided && (
                        <span className="mt-0.5 inline-block rounded border border-critical/50 px-1 text-[0.625rem] font-semibold uppercase tracking-[0.1em] text-critical" title={t.voidReason ?? undefined}>
                          Voided{t.voidReason ? ` · ${t.voidReason}` : ""}
                        </span>
                      )}
                      {payoutParts(t.fromProfit, t.fromCapital, money) && (
                        <span className="block text-[0.625rem] leading-snug text-ink-muted">{payoutParts(t.fromProfit, t.fromCapital, money)}</span>
                      )}
                      {t.algoId && <span className="block truncate text-[0.625rem] text-ink-muted">{t.algoId}</span>}
                    </td>
                    <td className="hidden truncate px-3 py-2.5 text-ink-secondary md:table-cell">{fundName(t.fundId)}</td>
                    <td className="hidden truncate px-3 py-2.5 text-ink-muted lg:table-cell">{t.note || "—"}</td>
                    <td className={`truncate py-2.5 pl-1 pr-3 text-right tabular-nums sm:px-5 ${t.voided ? "text-ink-muted line-through" : d > 0 ? "text-profit" : d < 0 ? "text-loss" : "text-ink-secondary"}`}>
                      {d === 0 ? money(t.amount) : signedMoney(d * Math.abs(t.amount ?? 0))}
                    </td>
                    {owner && (
                      <td className="px-2 py-2.5 text-right">
                        {!t.voided && (
                          <button
                            type="button"
                            disabled={voiding.busy}
                            onClick={() => {
                              const reason = window.prompt(`Void this ${TXN_LABEL[t.type]?.toLowerCase() ?? t.type} of ${dayLabel(t.date)}? The row stays on the record, marked VOIDED; the books are rebuilt without it. Reason:`);
                              if (reason === null) return;
                              void voiding.run("the void", () => apiDelete(fundPaths.txn(t.id), { reason })).then((r) => r !== null && reload());
                            }}
                            className="min-h-[32px] rounded px-1.5 text-[0.625rem] uppercase tracking-[0.1em] text-ink-muted hover:text-critical"
                          >
                            Void
                          </button>
                        )}
                      </td>
                    )}
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
        {voiding.error && (
          <div className="px-4 pb-3 sm:px-5">
            <ErrorLine>{voiding.error}</ErrorLine>
          </div>
        )}
      </Panel>

      <div className="grid grid-cols-1 gap-4 sm:gap-5 lg:grid-cols-3">
        <Statements investor={inv} first={first} periods={detail.data?.statements ?? null} />
        <PortalCard investor={inv} owner={owner} canSecurity={can("partner_security")} requests={detail.data?.securityRequests ?? []} onInvite={() => setSheet("invite")} onChanged={() => void detail.reload()} />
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
    <Panel title="Commitment, fees and return" kicker="One capital account per fund, with the investor's own high-water mark" index={2} bodyClass="p-0">
      {!investor.accounts.length ? (
        <div className="p-5">
          <Blank>No capital account yet: record a commitment to open one.</Blank>
        </div>
      ) : (
        <table className="w-full table-fixed text-left text-xs">
          <thead className="text-[0.625rem] uppercase tracking-[0.12em] text-ink-muted">
            <tr className="border-b border-hairline">
              <th className="px-4 py-2.5 font-medium sm:px-5">Fund</th>
              <th className="px-3 py-2.5 text-right font-medium">Committed</th>
              <th className="hidden px-3 py-2.5 text-right font-medium sm:table-cell">Called</th>
              <th className="px-3 py-2.5 text-right font-medium">Fees paid</th>
              <th className="hidden px-3 py-2.5 text-right font-medium lg:table-cell">High-water mark</th>
              <th className="hidden px-4 py-2.5 text-right font-medium sm:px-5 md:table-cell">Return</th>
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
                <td className="px-3 py-2.5 text-right text-ink-secondary"><FitMoney value={a.committed} /></td>
                <td className="hidden px-3 py-2.5 text-right text-ink-secondary sm:table-cell"><FitMoney value={a.called} /></td>
                <td className="px-3 py-2.5 text-right text-ink-secondary">
                  <FitMoney value={(a.mgmtFeesPaid ?? 0) + (a.perfFeesPaid ?? 0)} />
                  {investor.feeExempt ? (
                    <span className="block text-[0.625rem] text-ink-muted">fee exempt</span>
                  ) : (
                    <span className="hidden text-[0.625rem] text-ink-muted sm:block">
                      management {money(a.mgmtFeesPaid)} · performance {money(a.perfFeesPaid)}
                    </span>
                  )}
                </td>
                <td className="hidden px-3 py-2.5 text-right text-ink-secondary lg:table-cell"><FitMoney value={a.hwm} /></td>
                <td className="hidden px-4 py-2.5 text-right sm:px-5 md:table-cell">
                  <PnlPair pnl={null} ret={a.pnlPct} />
                </td>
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
                  <span>capital in the fund {money(e.capitalIn)}</span>
                </div>
                {payoutParts(e.fromProfit, e.fromCapital, money) && (
                  <p className="mt-0.5 text-[0.625rem] tabular-nums text-ink-muted">{payoutParts(e.fromProfit, e.fromCapital, money)}</p>
                )}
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

  const change = (key: string, status: ChecklistStatus, expires?: string | null) => {
    const next = items.map((i) => (i.key === key ? { ...i, status, date: status === "pending" ? null : istToday(), by: me ?? i.by, expires: expires ?? i.expires } : i));
    setItems(next);
    // The server sets the date and "by" (the owner) itself; only the change goes up.
    void act.run("the checklist", () => apiPatch(fundPaths.investor(investor.id), checklistPatch(key, status, expires))).then((r) => {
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
          <p className="text-2xs text-ink-muted">Done or not applicable counts as complete.</p>
        </div>
      </div>
      <ul className="max-h-[22rem] divide-y divide-hairline/60 overflow-y-auto">
        {items.map((it) => (
          <li key={it.key} className="flex items-center justify-between gap-3 py-2">
            <div className="min-w-0">
              <p className="text-xs text-ink">{it.label}</p>
              {(it.date || it.by || it.expires) && (
                <p className="text-[0.625rem] text-ink-muted">
                  {it.date ? dayLabel(it.date) : ""}
                  {it.by ? ` · ${it.by}` : ""}
                  {it.expires && <span className={it.expires < istToday() ? "text-critical" : ""}>{` · expires ${dayLabel(it.expires)}`}</span>}
                </p>
              )}
              {owner && it.status === "done" && (
                <label className="mt-1 flex items-center gap-1.5 text-[0.625rem] text-ink-muted">
                  Expires
                  <input
                    type="date"
                    defaultValue={it.expires ?? ""}
                    disabled={act.busy}
                    onBlur={(e) => e.target.value && e.target.value !== it.expires && change(it.key, it.status, e.target.value)}
                    className="rounded border border-hairline bg-surface-raised px-1.5 py-0.5 text-[0.625rem] text-ink outline-none focus:border-brand"
                  />
                </label>
              )}
            </div>
            {owner ? (
              <select
                value={it.status}
                onChange={(e) => change(it.key, e.target.value as ChecklistStatus)}
                disabled={act.busy}
                aria-label={`${it.label} status`}
                className={`min-h-[32px] shrink-0 rounded-md border bg-surface-raised px-2 text-[0.625rem] font-semibold uppercase tracking-[0.08em] outline-none focus:border-brand ${
                  it.status === "done" ? "border-good/50 text-good" : it.status === "na" ? "border-hairline text-ink-secondary" : "border-warning/40 text-warning"
                }`}
              >
                {CHECKLIST_STATUSES.map((s) => (
                  <option key={s} value={s}>
                    {CHECKLIST_STATUS_LABEL[s]}
                  </option>
                ))}
              </select>
            ) : (
              <Chip tone={it.status === "done" ? "good" : it.status === "na" ? "neutral" : "warning"}>{CHECKLIST_STATUS_LABEL[it.status]}</Chip>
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

function Statements({ investor, first, periods: given }: { investor: Investor; first: string | null; periods: string[] | null }) {
  // The server lists the months itself (first activity to now); older servers do not.
  const periods = given ?? statementPeriods(first, istToday(), 24);
  return (
    <Panel title="Statements" kicker="Monthly PDF, prepared by the server from the books" index={7}>
      {!periods.length ? (
        <Blank>Statements start with the first booked transaction.</Blank>
      ) : (
        <ul className="grid max-h-[22rem] grid-cols-1 gap-1.5 overflow-y-auto">
          {periods.slice(0, 36).map((p) => (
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


/** Investor portal access: who can sign in, the last sign-in, an invite still open. */
function PortalCard({ investor, owner, canSecurity, requests, onInvite, onChanged }: {
  investor: Investor;
  owner: boolean;
  canSecurity: boolean;
  requests: { id: string; status: string; createdMs: number | null; decidedBy: string | null }[];
  onInvite: () => void;
  onChanged: () => void;
}) {
  const p = investor.portal;
  const act = useAction();
  const [resetCode, setResetCode] = useState<string | null>(null);
  const pending = requests.find((r) => r.status === "pending");
  const at = (ms: number | null) => (ms ? dateTimeLabel(new Date(ms + 5.5 * 3600_000).toISOString().slice(0, 16)) : "—");
  return (
    <Panel title="Portal" kicker="Username, password and an authenticator app" index={8}>
      <dl className="space-y-2 text-xs">
        <div className="flex justify-between gap-3">
          <dt className="text-ink-secondary">Access</dt>
          <dd className={p?.active ? "text-good" : "text-ink-muted"}>{p?.active ? "Active" : "No access"}</dd>
        </div>
        <div className="flex justify-between gap-3">
          <dt className="text-ink-secondary">Username</dt>
          <dd className="truncate text-ink">{p?.username ? <Private text={p.username} /> : "—"}</dd>
        </div>
        <div className="flex justify-between gap-3">
          <dt className="text-ink-secondary">Last sign-in</dt>
          <dd className="tabular-nums text-ink">{p?.lastLoginMs ? `${at(p.lastLoginMs)} IST` : "never"}</dd>
        </div>
        {p?.invitePendingUntilMs ? (
          <div className="flex justify-between gap-3">
            <dt className="text-ink-secondary">Invite open until</dt>
            <dd className="tabular-nums text-warning">{at(p.invitePendingUntilMs)} IST</dd>
          </div>
        ) : null}
      </dl>
      {owner && (
        <div className="mt-4 flex flex-wrap gap-2">
          <Button onClick={onInvite}>{p?.active ? "New invite code" : "Issue invite code"}</Button>
          {(p?.active || p?.invitePendingUntilMs) && (
            <Button
              variant="danger"
              disabled={act.busy}
              onClick={() => {
                if (!window.confirm(`Remove ${investor.name}'s portal access and any open invite?`)) return;
                void act.run("removing access", () => apiDelete(fundPaths.login(investor.id))).then((r) => r !== null && onChanged());
              }}
            >
              Remove access
            </Button>
          )}
        </div>
      )}
      {pending && (
        <div className="mt-4 rounded-lg border border-warning/40 bg-warning/5 p-3 text-xs">
          <p className="font-semibold text-warning">Authenticator reset requested</p>
          <p className="mt-1 text-ink-secondary">
            {investor.name} asked to reset their authenticator{pending.createdMs ? ` on ${dateTimeLabel(new Date(pending.createdMs + 5.5 * 3600_000).toISOString().slice(0, 16))} IST` : ""}. Confirm it is them (call them on a number you already hold) before approving: approval issues a one-time code they use to set up a new authenticator.
          </p>
          {canSecurity && (
            <div className="mt-2 flex flex-wrap gap-2">
              <Button variant="primary" disabled={act.busy} onClick={() => void act.run("the approval", () => apiPost<{ code?: string }>(fundPaths.securityRequest(pending.id), { approve: true })).then((r) => {
                if (r && r.code) setResetCode(r.code);
                onChanged();
              })}>Approve and issue code</Button>
              <Button disabled={act.busy} onClick={() => void act.run("declining", () => apiPost(fundPaths.securityRequest(pending.id), { approve: false })).then(() => onChanged())}>Decline</Button>
            </div>
          )}
        </div>
      )}
      {resetCode && (
        <div className="mt-3 rounded-lg border border-brand/40 bg-brand-dim p-3 text-center">
          <p className="text-2xs text-ink-secondary">Give this code to {investor.name} privately. Shown once, works once, 72 hours.</p>
          <p className="mt-1 break-all font-mono text-base font-semibold tracking-[0.14em] text-brand"><Private text={resetCode} /></p>
        </div>
      )}
      <div className="mt-2">
        <ErrorLine>{act.error}</ErrorLine>
      </div>
    </Panel>
  );
}

/**
 * The KYC gate: Active and the first contribution need every checklist item done (or not
 * applicable), or an override that names a reason and is approved by a second account.
 */
function KycGate({ investor, overrides, role, can, onChanged }: {
  investor: Investor;
  overrides: KycOverride[];
  role: MgmtRole | null;
  can: (perm: string) => boolean;
  onChanged: () => void;
}) {
  const k = investor.kyc;
  const act = useAction();
  const [reason, setReason] = useState("");
  if (!k) return null;
  const requested = k.overrideRequested;
  const mine = requested && role ? requested.requestedBy.toLowerCase() === role.subject.toLowerCase() : false;
  return (
    <Panel title="KYC gate" kicker="Active status and the first contribution wait for it" index={5}>
      <div className={`rounded-lg border p-3 text-xs ${k.clear ? "border-good/40 bg-good/5" : "border-warning/40 bg-warning/5"}`}>
        <p className={`font-semibold ${k.clear ? "text-good" : "text-warning"}`}>
          {k.complete ? "KYC complete" : k.override ? "Cleared by an approved override" : `Blocked: ${k.pendingItems.length} item${k.pendingItems.length === 1 ? "" : "s"} pending`}
        </p>
        {!k.complete && k.pendingItems.length > 0 && <p className="mt-1 text-ink-secondary">{k.pendingItems.join(" · ")}</p>}
        {k.override && (
          <p className="mt-1 text-ink-secondary">
            “{k.override.reason}” — asked by {k.override.requestedBy}, approved by {k.override.approvedBy}
          </p>
        )}
      </div>
      {!k.complete && !k.override && requested && (
        <div className="mt-3 rounded-lg border border-hairline p-3 text-xs">
          <p className="text-ink">Override requested by {requested.requestedBy}</p>
          <p className="mt-1 text-ink-secondary">“{requested.reason}”</p>
          {can("kyc_approve") && (
            <div className="mt-2">
              <Button variant="primary" disabled={act.busy || mine} onClick={() => void act.run("the approval", () => apiPost(fundPaths.kycApprove(investor.id, requested.id))).then((r) => r !== null && onChanged())}>
                {mine ? "A second person must approve" : "Approve override"}
              </Button>
            </div>
          )}
        </div>
      )}
      {!k.complete && !k.override && !requested && can("kyc") && (
        <div className="mt-3 space-y-2">
          <label className="block text-[0.625rem] uppercase tracking-[0.12em] text-ink-muted" htmlFor="kyc-reason">Ask for an override</label>
          <textarea id="kyc-reason" value={reason} onChange={(e) => setReason(e.target.value)} rows={2} maxLength={1000}
            placeholder="Why the investor may proceed before every item is in (10+ characters)"
            className="block w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs text-ink outline-none focus:border-brand" />
          <Button disabled={act.busy || reason.trim().length < 10} onClick={() => void act.run("the override request", () => apiPost(fundPaths.kycOverride(investor.id), { reason: reason.trim() })).then((r) => {
            if (r === null) return;
            setReason("");
            onChanged();
          })}>Request override</Button>
          <p className="text-2xs text-ink-muted">A different signed-in account must approve it; both names are recorded in the audit trail.</p>
        </div>
      )}
      {overrides.length > 0 && (
        <details className="mt-3 text-2xs text-ink-muted">
          <summary className="cursor-pointer">Override history ({overrides.length})</summary>
          <ul className="mt-1 space-y-1">
            {overrides.map((o) => (
              <li key={o.id}>
                #{o.id} {o.requestedBy} {o.requestedAt.slice(0, 10)}: “{o.reason}” — {o.approvedBy ? `approved by ${o.approvedBy}` : o.revokedAt ? "withdrawn" : "open"}
              </li>
            ))}
          </ul>
        </details>
      )}
      <div className="mt-2">
        <ErrorLine>{act.error}</ErrorLine>
      </div>
    </Panel>
  );
}

/** Commitments: amend (a new amount) or void (with a reason). A voided one stays visible, struck through. */
function Commitments({ rows, fundName, canEdit, onChanged }: { rows: Commitment[]; fundName: (id: string | null) => string; canEdit: boolean; onChanged: () => void }) {
  const act = useAction();
  return (
    <Panel title="Commitments" kicker="Capital promised; amend or void, never zero" index={5}>
      {!rows.length ? (
        <Blank>No commitments.</Blank>
      ) : (
        <ul className="divide-y divide-hairline/60 text-xs">
          {rows.map((c, i) => (
            <li key={c.id ?? i} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span className="min-w-0">
                <span className={`block text-ink ${c.voided ? "line-through opacity-60" : ""}`}>{money(c.amount)} · {fundName(c.fundId)}</span>
                <span className="text-[0.625rem] text-ink-muted">{dayLabel(c.date)}</span>
                {c.voided && (
                  <span className="ml-1.5 rounded border border-critical/50 px-1 text-[0.625rem] font-semibold uppercase tracking-[0.1em] text-critical">
                    Voided{c.voidReason ? ` · ${c.voidReason}` : ""}
                  </span>
                )}
              </span>
              {canEdit && !c.voided && c.id && (
                <span className="flex gap-1">
                  <Button onClick={() => {
                    const v = window.prompt("New committed amount (₹). A commitment must be more than zero; to remove it, void it.", String(c.amount ?? ""));
                    if (v === null) return;
                    void act.run("the amendment", () => apiPatch(fundPaths.commitment(c.id as string), { amount: v.replace(/[,₹\s]/g, "") })).then((r) => r !== null && onChanged());
                  }}>Amend</Button>
                  <Button variant="danger" onClick={() => {
                    const reason = window.prompt("Void this commitment? Give a reason (kept in the audit trail):");
                    if (!reason || reason.trim().length < 3) return;
                    void act.run("the void", () => apiDelete(fundPaths.commitment(c.id as string), { reason })).then((r) => r !== null && onChanged());
                  }}>Void</Button>
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      <div className="mt-2">
        <ErrorLine>{act.error}</ErrorLine>
      </div>
    </Panel>
  );
}
