"use client";

import { useState } from "react";

import { Button } from "@/components/ui";
import { CopyButton, ErrorLine, SelectInput, Sheet, TextArea, TextInput, Toggle } from "@/components/management/kit";
import { apiDelete, apiPatch, apiPost } from "@/lib/client-api";
import { dateTimeLabel, money } from "@/lib/format";
import {
  DEFAULT_TERMS,
  INVESTOR_STATUSES,
  INVESTOR_TYPES,
  TXN_LABEL,
  CASH_TYPES,
  TXN_TYPES,
  fundPaths,
  termsPayload,
  type FundSummary,
  type FundTerms,
  type Investor,
  type Letter,
  type TxnType,
} from "@/lib/fund";
import { draftKey } from "@/lib/sessionPolicy";
import { istToday } from "@/lib/istDay";
import { useAction, useDraftState } from "@/lib/management";
import { sensitive } from "@/lib/presentation";
import type { Algo } from "@/lib/types";

/**
 * The owner's forms. Every write goes through client-api, which asks for the password when
 * the control plane wants a fresh step-up and repeats the call once; an operator never sees
 * these (the pages hide them, and the server refuses them anyway).
 */

/** A rupee amount typed by a person: positive, to the paisa; null when it is not one. */
export function parseAmount(text: string): number | null {
  const n = Number(text.replace(/[,₹\s]/g, ""));
  if (!Number.isFinite(n) || n <= 0) return null;
  return Math.round(n * 100) / 100;
}

function parsePct(text: string): number | null {
  if (text.trim() === "") return null;
  const n = Number(text);
  return Number.isFinite(n) && n >= 0 && n <= 100 ? n / 100 : null;
}

/** Ids travel as strings here; the books number them, so a numeric id goes back as a number. */
export function idOut(id: string): string | number {
  return /^\d+$/.test(id) ? Number(id) : id;
}

const pctText = (v: number | null) => (v === null ? "" : String(Math.round(v * 10000) / 100));

function Actions({ busy, onCancel, label, disabled }: { busy: boolean; onCancel: () => void; label: string; disabled?: boolean }) {
  return (
    <div className="flex justify-end gap-2 pt-2">
      <Button onClick={onCancel} disabled={busy}>
        Cancel
      </Button>
      <Button type="submit" variant="primary" disabled={busy || disabled}>
        {busy ? "Saving…" : label}
      </Button>
    </div>
  );
}

// ── funds ───────────────────────────────────────────────────────────────────

export function FundForm({ fund, onClose, onSaved }: { fund?: FundSummary; onClose: () => void; onSaved: () => void }) {
  const t: FundTerms = fund?.terms ?? DEFAULT_TERMS;
  const [name, setName] = useState(fund?.name ?? "");
  const [status, setStatus] = useState(fund?.status ?? "active");
  const [inception, setInception] = useState(fund?.inception?.slice(0, 10) ?? istToday());
  const [mgmt, setMgmt] = useState(pctText(t.mgmtFee));
  const [perf, setPerf] = useState(pctText(t.perfFee));
  const [hurdle, setHurdle] = useState(pctText(t.hurdle));
  const [basis, setBasis] = useState<string>(t.mgmtFeeBasis);
  const [cryst, setCryst] = useState<string>(t.crystallization);
  const [hwm, setHwm] = useState(t.hwm);
  const [yearEnd, setYearEnd] = useState(String(t.yearEndMonth));
  const [effective, setEffective] = useState(istToday());
  const [isTest, setIsTest] = useState(false);
  const [closeReason, setCloseReason] = useState("");
  const act = useAction();
  const closing = Boolean(fund) && status === "closed" && fund?.status !== "closed";

  const terms: FundTerms = {
    mgmtFee: parsePct(mgmt),
    perfFee: parsePct(perf),
    hurdle: parsePct(hurdle) ?? 0,
    hwm,
    crystallization: cryst === "quarterly" ? "quarterly" : "annual",
    mgmtFeeBasis: basis === "committed" ? "committed" : "nav",
    yearEndMonth: Number(yearEnd) || 3,
  };
  const valid = name.trim() && terms.mgmtFee !== null && terms.perfFee !== null;

  const save = async () => {
    // Terms are dated on the server: an edit applies from `terms_effective`; earlier books keep the old terms.
    const body = fund
      ? { name: name.trim(), status, terms: termsPayload(terms), terms_effective: effective,
          ...(closing && closeReason.trim() ? { close_override_reason: closeReason.trim() } : {}) }
      : { name: name.trim(), status, inception, terms: termsPayload(terms), is_test: isTest };
    const ok = await act.run("the fund", () => (fund ? apiPatch(fundPaths.fund(fund.id), body) : apiPost(fundPaths.funds, body)));
    if (ok !== null) onSaved();
  };

  return (
    <Sheet title={fund ? `Edit ${fund.name}` : "New fund"} onClose={onClose} wide>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <TextInput label="Name" value={name} onChange={setName} required maxLength={80} />
          {fund ? (
            <TextInput label="New terms apply from" type="date" value={effective} onChange={setEffective} hint="the books before this day keep the old terms" />
          ) : (
            <TextInput label="Inception" type="date" value={inception} onChange={setInception} />
          )}
          <SelectInput
            label="Status"
            value={status}
            onChange={setStatus}
            options={["active", "closed"].map((s) => ({ value: s, label: s[0].toUpperCase() + s.slice(1) }))}
          />
          {!fund && (
            <div className="flex items-end">
              <Toggle label="Test fund" checked={isTest} onChange={setIsTest} hint="sandbox data: badged TEST, never in AUM, NAV totals or reports" />
            </div>
          )}
        </div>
        {closing && (
          <TextInput label="Reason, if commitments are still open" value={closeReason} onChange={setCloseReason} maxLength={500}
            hint="Closing a fund with uncalled commitments needs a reason (10+ characters); it is kept in the audit trail" />
        )}
        <fieldset className="rounded-lg border border-hairline p-3">
          <legend className="px-1 text-[0.625rem] font-semibold uppercase tracking-[0.18em] text-brand">Terms</legend>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <TextInput label="Management fee %" type="number" step="0.01" min="0" value={mgmt} onChange={setMgmt} hint="a year, accrued daily" />
            <TextInput label="Performance fee %" type="number" step="0.01" min="0" value={perf} onChange={setPerf} hint="over the high-water mark" />
            <TextInput label="Hurdle %" type="number" step="0.01" min="0" value={hurdle} onChange={setHurdle} hint="0 for none" />
            <SelectInput
              label="Management fee on"
              value={basis}
              onChange={setBasis}
              options={[
                { value: "nav", label: "Capital (NAV)" },
                { value: "committed", label: "Commitment" },
              ]}
            />
            <SelectInput
              label="Crystallization"
              value={cryst}
              onChange={setCryst}
              options={[
                { value: "annual", label: "Annual" },
                { value: "quarterly", label: "Quarterly" },
              ]}
            />
            <SelectInput
              label="Year ends with"
              value={yearEnd}
              onChange={setYearEnd}
              options={["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"].map((m, i) => ({
                value: String(i + 1),
                label: i === 2 ? "March (Indian FY)" : m,
              }))}
            />
            <div className="flex items-end sm:col-span-2">
              <Toggle label="High-water mark" checked={hwm} onChange={setHwm} hint="per investor; off resets it to capital at each period end" />
            </div>
          </div>
        </fieldset>

        <ErrorLine>{act.error}</ErrorLine>
        <Actions busy={act.busy} onCancel={onClose} label={fund ? "Save terms" : "Create fund"} disabled={!valid} />
      </form>
    </Sheet>
  );
}

export function CrystallizeForm({ fund, onClose, onSaved }: { fund: FundSummary; onClose: () => void; onSaved: () => void }) {
  const [periodEnd, setPeriodEnd] = useState(istToday());
  const [sure, setSure] = useState(false);
  const act = useAction();
  return (
    <Sheet title={`Crystallize · ${fund.name}`} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void act.run("crystallization", () => apiPost(fundPaths.crystallize(fund.id), { period_end: periodEnd })).then((r) => r !== null && onSaved());
        }}
      >
        <p className="text-xs leading-relaxed text-ink-secondary">
          Every investor&apos;s accrued performance fee up to this date leaves their capital account and goes to the manager. Each
          high-water mark resets to post-fee capital. This is booked and audited; it is not undone from here.
        </p>
        <TextInput label="Period end" type="date" value={periodEnd} onChange={setPeriodEnd} />
        <Toggle label="I have checked the accrued fees for this period" checked={sure} onChange={setSure} />
        <ErrorLine>{act.error}</ErrorLine>
        <Actions busy={act.busy} onCancel={onClose} label="Crystallize" disabled={!sure || !periodEnd} />
      </form>
    </Sheet>
  );
}

export function LinkAlgoForm({ fund, algos, taken, onClose, onSaved }: { fund: FundSummary; algos: Algo[]; taken: Set<string>; onClose: () => void; onSaved: () => void }) {
  const free = algos.filter((a) => !fund.algoIds.includes(a.id) && !taken.has(a.id));
  const [algoId, setAlgoId] = useState(free[0]?.id ?? "");
  const [since, setSince] = useState(fund.inception?.slice(0, 10) ?? istToday());
  const act = useAction();
  return (
    <Sheet title={`Link an algorithm · ${fund.name}`} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void act.run("the link", () => apiPost(fundPaths.fundAlgos(fund.id), { algo_id: algoId, since })).then((r) => r !== null && onSaved());
        }}
      >
        {free.length ? (
          <SelectInput
            label="Algorithm"
            value={algoId}
            onChange={setAlgoId}
            options={free.map((a) => ({ value: a.id, label: `${a.display_name || a.name}${a.angel_account_label ? ` · ${sensitive(a.angel_account_label)}` : ""}` }))}
          />
        ) : (
          <p className="text-xs text-ink-muted">Every algorithm already belongs to a fund (an algorithm belongs to at most one).</p>
        )}
        <TextInput label="Counts in the fund from" type="date" value={since} onChange={setSince} hint="default: the fund's inception" />
        <p className="text-2xs text-ink-muted">
          From that day the algorithm&apos;s Angel account counts in this fund&apos;s NAV. A deposit into that account must be booked as a
          contribution, or it reads as profit. Once cash is booked to it, it cannot leave the fund.
        </p>
        <ErrorLine>{act.error}</ErrorLine>
        <Actions busy={act.busy} onCancel={onClose} label="Link" disabled={!algoId} />
      </form>
    </Sheet>
  );
}

export async function unlinkAlgo(fundId: string, algoId: string): Promise<void> {
  await apiDelete(fundPaths.fundAlgo(fundId, algoId));
}

// ── investors ───────────────────────────────────────────────────────────────

export function InvestorForm({ investor, onClose, onSaved }: { investor?: Investor; onClose: () => void; onSaved: (id?: string) => void }) {
  const [name, setName] = useState(investor?.name ?? "");
  const [type, setType] = useState(investor?.type ?? "individual");
  const [status, setStatus] = useState(investor?.status ?? "prospect");
  // Contact is sealed at rest and returned to the owner only: short named fields.
  const [email, setEmail] = useState(investor?.contactFields?.email ?? "");
  const [phone, setPhone] = useState(investor?.contactFields?.phone ?? "");
  const [address, setAddress] = useState(investor?.contactFields?.address ?? "");
  const [feeExempt, setFeeExempt] = useState(investor?.feeExempt ?? false);
  const [notes, setNotes] = useState(investor?.notes ?? "");
  const [isTest, setIsTest] = useState(false);
  const act = useAction();
  const save = async () => {
    const body: Record<string, unknown> = { name: name.trim(), type, status, fee_exempt: feeExempt, notes, ...(investor ? {} : { is_test: isTest }) };
    // Contact is private: sent only when typed or changed, and never shown while presenting.
    const contact = { ...(investor?.contactFields ?? {}), email: email.trim(), phone: phone.trim(), address: address.trim() };
    const before = investor?.contactFields ?? {};
    if (!investor || ["email", "phone", "address"].some((k) => (contact as Record<string, string>)[k] !== (before[k] ?? ""))) body.contact = contact;
    const out = await act.run("the investor", () =>
      investor
        ? apiPatch<{ investor?: { id?: string | number } }>(fundPaths.investor(investor.id), body)
        : apiPost<{ investor?: { id?: string | number } }>(fundPaths.investors, body),
    );
    const newId = out?.investor?.id;
    if (out !== null) onSaved(newId !== undefined ? String(newId) : undefined);
  };
  return (
    <Sheet title={investor ? `Edit ${investor.name}` : "Add investor"} onClose={onClose} wide>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void save();
        }}
      >
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <TextInput label="Name" value={name} onChange={setName} required maxLength={120} />
          <SelectInput label="Type" value={type} onChange={setType} options={INVESTOR_TYPES.map((t) => ({ value: t, label: t === "HUF" || t === "LLP" ? t : t[0].toUpperCase() + t.slice(1) }))} />
          <SelectInput label="Status" value={status} onChange={setStatus} options={INVESTOR_STATUSES.map((s) => ({ value: s, label: s[0].toUpperCase() + s.slice(1) }))} />
        </div>
        <p className="text-2xs text-ink-muted">
          Status moves on its own: onboarding with the first checklist item or invite, active once KYC is complete (or an override is approved) and the
          first contribution is booked, redeemed when nothing is left. Active cannot be set before KYC is clear.
        </p>
        <fieldset className="rounded-lg border border-hairline p-3">
          <legend className="px-1 text-[0.625rem] font-semibold uppercase tracking-[0.18em] text-brand">Contact · private</legend>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <TextInput label="Email" type="email" value={email} onChange={setEmail} maxLength={200} />
            <TextInput label="Phone" value={phone} onChange={setPhone} maxLength={40} />
            <div className="sm:col-span-2">
              <TextInput label="Address" value={address} onChange={setAddress} maxLength={300} />
            </div>
          </div>
          <p className="mt-2 text-2xs text-ink-muted">Sealed on the server, never logged, shown to the owner only and masked while presenting.</p>
        </fieldset>
        <Toggle label="Fee exempt" checked={feeExempt} onChange={setFeeExempt} hint="The house (Meridian's own money) pays no fees" />
        {!investor && <Toggle label="Test investor" checked={isTest} onChange={setIsTest} hint="sandbox data: only in test funds, badged TEST, never in any total" />}
        <TextArea label="Notes" value={notes} onChange={setNotes} rows={3} />
        <ErrorLine>{act.error}</ErrorLine>
        <Actions busy={act.busy} onCancel={onClose} label={investor ? "Save" : "Add investor"} disabled={!name.trim()} />
      </form>
    </Sheet>
  );
}

export function CommitmentForm({ investor, funds, onClose, onSaved }: { investor: Investor; funds: FundSummary[]; onClose: () => void; onSaved: () => void }) {
  const [draft, setDraft, clear] = useDraftState(draftKey("commitment", investor.id), { fundId: funds[0]?.id ?? "", amount: "", date: istToday() });
  const { fundId, amount, date } = draft;
  const setFundId = (v: string) => setDraft({ fundId: v });
  const setAmount = (v: string) => setDraft({ amount: v });
  const setDate = (v: string) => setDraft({ date: v });
  const act = useAction();
  const value = parseAmount(amount);
  const zero = amount.trim() !== "" && Number(amount.replace(/[,₹\s]/g, "")) === 0;
  return (
    <Sheet title={`Commitment · ${investor.name}`} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (zero) {
            act.setError(ZERO_COMMITMENT);
            return;
          }
          if (value === null) {
            act.setError("Enter the amount committed, in rupees.");
            return;
          }
          void act.run("the commitment", () => apiPost(fundPaths.commitments(investor.id), { fund_id: idOut(fundId), amount: value, date })).then((r) => {
            if (r === null) return;
            clear();
            onSaved();
          });
        }}
      >
        <SelectInput label="Fund" value={fundId} onChange={setFundId} options={funds.map((f) => ({ value: f.id, label: f.name }))} />
        <TextInput label="Amount (₹)" type="number" step="0.01" min="0" value={amount} onChange={setAmount} hint={value !== null ? money(value) : "the capital promised"} />
        <TextInput label="Date" type="date" value={date} onChange={setDate} />
        <ErrorLine>{act.error}</ErrorLine>
        <Actions busy={act.busy} onCancel={onClose} label="Record commitment" disabled={!fundId || amount.trim() === ""} />
      </form>
    </Sheet>
  );
}

/** The server's own words for a zero commitment (app/fund/models.py ZERO_COMMITMENT). */
export const ZERO_COMMITMENT = "A commitment must be more than zero; to reduce one, amend or void it";

const TXN_HINT: Record<TxnType, string> = {
  call: "A request for part of the commitment. No money moves yet.",
  contribution: "Money received. If it went into an algorithm's Angel account, booking it here stops it reading as profit.",
  redemption: "Money paid out because the investor asked for it. It comes out of their profit first, then out of their capital. Crystallizes their performance fee pro rata.",
  distribution: "Money paid out to the investor, out of their profit first, then out of their capital. Treated like a redemption for the performance fee.",
  fee_payment: "The manager's balance (fees collected) paid out of the fund. Names no investor.",
};

export function TxnForm({
  investors,
  funds,
  investorId,
  initialType = "contribution",
  onClose,
  onSaved,
}: {
  investors: { id: string; name: string }[];
  funds: FundSummary[];
  investorId?: string;
  initialType?: TxnType;
  onClose: () => void;
  onSaved: () => void;
}) {
  const [draft, setDraft, clearDraft] = useDraftState(draftKey("transaction", investorId ?? "any"), {
    inv: investorId ?? investors[0]?.id ?? "", fundId: funds[0]?.id ?? "", algoId: "", amount: "", date: istToday(), note: "",
  });
  // The type is the button that opened the form, not the draft's.
  const [type, setType] = useState<TxnType>(initialType);
  const { inv, fundId, algoId, amount, date, note } = draft;
  const setInv = (v: string) => setDraft({ inv: v });
  const setFundId = (v: string) => setDraft({ fundId: v });
  const setAlgoId = (v: string) => setDraft({ algoId: v });
  const setAmount = (v: string) => setDraft({ amount: v });
  const setDate = (v: string) => setDraft({ date: v });
  const setNote = (v: string) => setDraft({ note: v });
  const fund = funds.find((f) => f.id === fundId);
  const accounts = fund?.algoIds ?? [];
  // A cash flow names the algorithm account it moved in; with one account it is implied.
  const needsAccount = CASH_TYPES.includes(type) && accounts.length > 1;
  const types: TxnType[] = investorId ? [...TXN_TYPES] : [...TXN_TYPES, "fee_payment"];
  const act = useAction();
  const value = parseAmount(amount);
  return (
    <Sheet title="Record a transaction" onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (value === null) return;
          void act
            .run("the transaction", () => apiPost(fundPaths.transactions(), {
                investor_id: type === "fee_payment" ? null : idOut(inv),
                fund_id: idOut(fundId),
                type,
                amount: value,
                date,
                note: note.trim(),
                ...(CASH_TYPES.includes(type) && accounts.length > 1 ? { algo_id: algoId } : {}),
              }))
            .then((r) => {
              if (r === null) return;
              clearDraft();
              onSaved();
            });
        }}
      >
        <div className="grid grid-cols-2 gap-1 rounded-lg border border-hairline bg-surface-raised p-1 sm:grid-cols-3" role="radiogroup" aria-label="Type">
          {types.map((t) => (
            <button
              key={t}
              type="button"
              role="radio"
              aria-checked={type === t}
              onClick={() => setType(t)}
              className={`min-h-[36px] min-w-0 whitespace-normal break-words rounded-md px-1.5 py-1 text-center text-[0.625rem] font-semibold uppercase leading-tight tracking-[0.06em] ${type === t ? "nav-active" : "text-ink-muted hover:text-ink"}`}
            >
              {t === "fee_payment" ? "Fee payment" : TXN_LABEL[t].replace("Capital ", "")}
            </button>
          ))}
        </div>
        <p className="text-2xs text-ink-muted">{TXN_HINT[type]}</p>
        {!investorId && type !== "fee_payment" && (
          <SelectInput label="Investor" value={inv} onChange={setInv} options={investors.map((i) => ({ value: i.id, label: i.name }))} />
        )}
        <SelectInput label="Fund" value={fundId} onChange={(v) => setDraft({ fundId: v, algoId: "" })} options={funds.map((f) => ({ value: f.id, label: f.name }))} />
        {needsAccount && (
          <SelectInput
            label="Algorithm account the money moved in"
            value={algoId}
            onChange={setAlgoId}
            options={[{ value: "", label: "Choose the account…" }, ...accounts.map((a) => ({ value: a, label: a }))]}
          />
        )}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <TextInput label="Amount (₹)" type="number" step="0.01" min="0" value={amount} onChange={setAmount} hint={value !== null ? money(value) : undefined} />
          <TextInput label="Date" type="date" value={date} onChange={setDate} hint="effective at the start of the day" />
        </div>
        <TextInput label="Note" value={note} onChange={setNote} maxLength={300} />
        <ErrorLine>{act.error}</ErrorLine>
        <Actions busy={act.busy} onCancel={onClose} label={`Record ${TXN_LABEL[type].toLowerCase()}`} disabled={(type !== "fee_payment" && !inv) || !fundId || value === null || (needsAccount && !algoId)} />
      </form>
    </Sheet>
  );
}

/** Issues a one-time invite code and shows it once, with a copy button. */
export function InviteSheet({ investor, onClose }: { investor: Investor; onClose: () => void }) {
  const act = useAction();
  const [issued, setIssued] = useState<{ code: string; expires: string | null } | null>(null);
  return (
    <Sheet title={`Portal invite · ${investor.name}`} onClose={onClose}>
      {issued ? (
        <div className="space-y-4">
          <p className="text-xs text-ink-secondary">Give this code to {investor.name} privately. It is shown once, works once, and expires in 72 hours.</p>
          <div className="rounded-lg border border-brand/40 bg-brand-dim px-4 py-4 text-center">
            <p className="break-all font-mono text-xl font-semibold tracking-[0.18em] text-brand">{sensitive(issued.code)}</p>
            {issued.expires && <p className="mt-2 text-2xs text-ink-muted">expires {dateTimeLabel(issued.expires)}</p>}
          </div>
          <div className="flex justify-between gap-2">
            <CopyButton text={issued.code} label="Copy code" />
            <Button variant="primary" onClick={onClose}>
              Done
            </Button>
          </div>
          <p className="text-2xs text-ink-muted">
            They activate at /investor with the code, choose a username and a password of 12+ characters, and enrol an authenticator app.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          <p className="text-xs leading-relaxed text-ink-secondary">
            A one-time code lets {investor.name} activate the investor portal and see only their own capital accounts. Issuing a new code
            replaces any earlier unused one.
          </p>
          <ErrorLine>{act.error}</ErrorLine>
          <div className="flex justify-end gap-2">
            <Button onClick={onClose} disabled={act.busy}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={act.busy}
              onClick={() =>
                void act.run("the invite", () => apiPost<{ code: string; expires?: string }>(fundPaths.invite(investor.id))).then((r) => {
                  if (r && r.code) setIssued({ code: r.code, expires: r.expires ?? null });
                })
              }
            >
              {act.busy ? "Issuing…" : "Issue invite code"}
            </Button>
          </div>
        </div>
      )}
    </Sheet>
  );
}

// ── letters ─────────────────────────────────────────────────────────────────

export function LetterForm({ funds, investors = [], letter, onSaved, onCancel }: {
  funds: FundSummary[];
  investors?: { id: string; name: string }[];
  letter?: Letter;
  onSaved: () => void;
  onCancel?: () => void;
}) {
  const initial = {
    title: letter?.title ?? "",
    body: letter?.body ?? "",
    to: letter?.investorId ? `investor:${letter.investorId}` : letter?.fundId ? `fund:${letter.fundId}` : "",
    date: letter?.date?.slice(0, 10) ?? istToday(),
  };
  const [draft, setDraft, clear] = useDraftState(draftKey("letter", letter?.id ?? "new"), initial);
  const act = useAction();
  const [kind, target] = draft.to.split(":");
  const payload = {
    title: draft.title.trim(),
    body: draft.body,
    fund_id: kind === "fund" ? idOut(target) : null,
    investor_id: kind === "investor" ? idOut(target) : null,
    date: draft.date,
  };
  const save = (submit: boolean) =>
    void act
      .run("the letter", async () => {
        const out = letter
          ? await apiPatch<{ update?: { id?: number | string } }>(fundPaths.letter(letter.id), payload)
          : await apiPost<{ update?: { id?: number | string } }>(fundPaths.updates, payload);
        const id = out?.update?.id ?? letter?.id;
        if (submit && id !== undefined) await apiPost(fundPaths.letterAction(String(id), "submit"));
        return out;
      })
      .then((r) => {
        if (r === null) return;
        clear();
        onSaved();
      });
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        save(true);
      }}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]">
        <TextInput label="Title" value={draft.title} onChange={(v) => setDraft({ title: v })} required maxLength={160} />
        <SelectInput label="To" value={draft.to} onChange={(v) => setDraft({ to: v })} options={[
          { value: "", label: "Every investor" },
          ...funds.map((f) => ({ value: `fund:${f.id}`, label: `${f.name} investors` })),
          ...investors.map((i) => ({ value: `investor:${i.id}`, label: `Only ${i.name}` })),
        ]} />
        <TextInput label="Date" type="date" value={draft.date} onChange={(v) => setDraft({ date: v })} />
      </div>
      <TextArea label="Letter" value={draft.body} onChange={(v) => setDraft({ body: v })} rows={10} />
      <p className="text-2xs text-ink-muted">
        Investors read this in their portal once compliance approves it (someone other than the author). Performance shown to investors or
        prospects falls under SEBI&apos;s disclosure and advertising rules: have it checked before it goes out.
      </p>
      <ErrorLine>{act.error}</ErrorLine>
      <div className="flex flex-wrap justify-end gap-2">
        {onCancel && <Button onClick={onCancel} disabled={act.busy}>Cancel</Button>}
        <Button onClick={() => save(false)} disabled={act.busy || !draft.title.trim() || !draft.body.trim()}>
          Save draft
        </Button>
        <Button type="submit" variant="primary" disabled={act.busy || !draft.title.trim() || !draft.body.trim()}>
          {act.busy ? "Saving…" : "Send for compliance approval"}
        </Button>
      </div>
    </form>
  );
}
