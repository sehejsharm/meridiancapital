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
  TXN_TYPES,
  fundPaths,
  termsPayload,
  type FundSummary,
  type FundTerms,
  type Investor,
  type TxnType,
} from "@/lib/fund";
import { istToday, useAction } from "@/lib/management";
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
  const act = useAction();

  const terms: FundTerms = {
    mgmtFee: parsePct(mgmt),
    perfFee: parsePct(perf),
    hurdle: parsePct(hurdle) ?? 0,
    hwm,
    crystallization: cryst === "quarterly" ? "quarterly" : "annual",
    mgmtFeeBasis: basis === "committed" ? "committed" : "nav",
  };
  const valid = name.trim() && terms.mgmtFee !== null && terms.perfFee !== null;

  const save = async () => {
    const body = { name: name.trim(), status, inception, terms: termsPayload(terms), ...termsPayload(terms) };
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
          <TextInput label="Inception" type="date" value={inception} onChange={setInception} />
          <SelectInput
            label="Status"
            value={status}
            onChange={setStatus}
            options={["raising", "active", "closed"].map((s) => ({ value: s, label: s[0].toUpperCase() + s.slice(1) }))}
          />
        </div>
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
            <div className="flex items-end">
              <Toggle label="High-water mark" checked={hwm} onChange={setHwm} hint="per investor" />
            </div>
          </div>
        </fieldset>
        {fund && (
          <p className="text-2xs text-ink-muted">
            Changing terms applies from the server&apos;s next accrual; fees already accrued or crystallized stay as booked.
          </p>
        )}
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
  const act = useAction();
  return (
    <Sheet title={`Link an algorithm · ${fund.name}`} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          void act.run("the link", () => apiPost(fundPaths.fundAlgos(fund.id), { algo_id: algoId })).then((r) => r !== null && onSaved());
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
        <p className="text-2xs text-ink-muted">
          From its next daily close the algorithm&apos;s Angel account counts in this fund&apos;s NAV. A deposit into that account must be booked as a
          contribution, or it reads as profit.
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
  const [contact, setContact] = useState(investor?.contact ?? "");
  const [feeExempt, setFeeExempt] = useState(investor?.feeExempt ?? false);
  const [notes, setNotes] = useState(investor?.notes ?? "");
  const act = useAction();
  const save = async () => {
    const body: Record<string, unknown> = { name: name.trim(), type, status, fee_exempt: feeExempt, notes };
    // Contact is private: sent only when typed or changed, and never shown while presenting.
    if (!investor || contact !== (investor.contact ?? "")) body.contact = contact.trim();
    const out = await act.run("the investor", () =>
      investor ? apiPatch<{ id?: string | number }>(fundPaths.investor(investor.id), body) : apiPost<{ id?: string | number }>(fundPaths.investors, body),
    );
    if (out !== null) onSaved(out && out.id !== undefined ? String(out.id) : undefined);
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
          <TextInput label="Contact" value={contact} onChange={setContact} placeholder="email · phone" hint="Private: never logged, masked while presenting" maxLength={200} />
        </div>
        <Toggle label="Fee exempt" checked={feeExempt} onChange={setFeeExempt} hint="The house (Meridian's own money) pays no fees" />
        <TextArea label="Notes" value={notes} onChange={setNotes} rows={3} />
        <ErrorLine>{act.error}</ErrorLine>
        <Actions busy={act.busy} onCancel={onClose} label={investor ? "Save" : "Add investor"} disabled={!name.trim()} />
      </form>
    </Sheet>
  );
}

export function CommitmentForm({ investor, funds, onClose, onSaved }: { investor: Investor; funds: FundSummary[]; onClose: () => void; onSaved: () => void }) {
  const [fundId, setFundId] = useState(funds[0]?.id ?? "");
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(istToday());
  const act = useAction();
  const value = parseAmount(amount);
  return (
    <Sheet title={`Commitment · ${investor.name}`} onClose={onClose}>
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (value === null) return;
          void act.run("the commitment", () => apiPost(fundPaths.commitments(investor.id), { fund_id: fundId, amount: value, date })).then((r) => r !== null && onSaved());
        }}
      >
        <SelectInput label="Fund" value={fundId} onChange={setFundId} options={funds.map((f) => ({ value: f.id, label: f.name }))} />
        <TextInput label="Amount (₹)" type="number" step="0.01" min="0" value={amount} onChange={setAmount} hint={value !== null ? money(value) : "the capital promised"} />
        <TextInput label="Date" type="date" value={date} onChange={setDate} />
        <ErrorLine>{act.error}</ErrorLine>
        <Actions busy={act.busy} onCancel={onClose} label="Record commitment" disabled={!fundId || value === null} />
      </form>
    </Sheet>
  );
}

const TXN_HINT: Record<TxnType, string> = {
  call: "A request for part of the commitment. No money moves yet.",
  contribution: "Money received. If it went into an algorithm's Angel account, booking it here stops it reading as profit.",
  redemption: "Capital returned at the investor's request; crystallizes their performance fee pro rata.",
  distribution: "Money paid out to the investor.",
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
  const [inv, setInv] = useState(investorId ?? investors[0]?.id ?? "");
  const [fundId, setFundId] = useState(funds[0]?.id ?? "");
  const [type, setType] = useState<TxnType>(initialType);
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(istToday());
  const [note, setNote] = useState("");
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
            .run("the transaction", () => apiPost(fundPaths.transactions(), { investor_id: inv, fund_id: fundId, type, amount: value, date, note: note.trim() }))
            .then((r) => r !== null && onSaved());
        }}
      >
        <div className="grid grid-cols-2 gap-1 rounded-lg border border-hairline bg-surface-raised p-1 sm:grid-cols-4" role="radiogroup" aria-label="Type">
          {TXN_TYPES.map((t) => (
            <button
              key={t}
              type="button"
              role="radio"
              aria-checked={type === t}
              onClick={() => setType(t)}
              className={`min-h-[36px] rounded-md px-2 text-[0.625rem] font-semibold uppercase tracking-[0.1em] ${type === t ? "nav-active" : "text-ink-muted hover:text-ink"}`}
            >
              {TXN_LABEL[t].replace("Capital ", "")}
            </button>
          ))}
        </div>
        <p className="text-2xs text-ink-muted">{TXN_HINT[type]}</p>
        {!investorId && <SelectInput label="Investor" value={inv} onChange={setInv} options={investors.map((i) => ({ value: i.id, label: i.name }))} />}
        <SelectInput label="Fund" value={fundId} onChange={setFundId} options={funds.map((f) => ({ value: f.id, label: f.name }))} />
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <TextInput label="Amount (₹)" type="number" step="0.01" min="0" value={amount} onChange={setAmount} hint={value !== null ? money(value) : undefined} />
          <TextInput label="Date" type="date" value={date} onChange={setDate} hint="effective at the start of the day" />
        </div>
        <TextInput label="Note" value={note} onChange={setNote} maxLength={300} />
        <ErrorLine>{act.error}</ErrorLine>
        <Actions busy={act.busy} onCancel={onClose} label={`Record ${TXN_LABEL[type].toLowerCase()}`} disabled={!inv || !fundId || value === null} />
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

export function LetterForm({ funds, onSaved }: { funds: FundSummary[]; onSaved: () => void }) {
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [fundId, setFundId] = useState("");
  const [date, setDate] = useState(istToday());
  const act = useAction();
  return (
    <form
      className="space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        void act
          .run("the letter", () => apiPost(fundPaths.updates, { title: title.trim(), body, fund_id: fundId || null, date }))
          .then((r) => {
            if (r === null) return;
            setTitle("");
            setBody("");
            onSaved();
          });
      }}
    >
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-[minmax(0,2fr)_minmax(0,1fr)_minmax(0,1fr)]">
        <TextInput label="Title" value={title} onChange={setTitle} required maxLength={160} />
        <SelectInput label="To" value={fundId} onChange={setFundId} options={[{ value: "", label: "Every investor" }, ...funds.map((f) => ({ value: f.id, label: `${f.name} investors` }))]} />
        <TextInput label="Date" type="date" value={date} onChange={setDate} />
      </div>
      <TextArea label="Letter" value={body} onChange={setBody} rows={10} />
      <p className="text-2xs text-ink-muted">
        Investors read this in their portal. Performance shown to investors or prospects falls under SEBI&apos;s disclosure and advertising
        rules: have it checked before it goes out.
      </p>
      <ErrorLine>{act.error}</ErrorLine>
      <div className="flex justify-end">
        <Button type="submit" variant="primary" disabled={act.busy || !title.trim() || !body.trim()}>
          {act.busy ? "Publishing…" : "Publish letter"}
        </Button>
      </div>
    </form>
  );
}
