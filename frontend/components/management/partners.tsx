"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { FitMoney } from "@/components/FitMoney";
import { Blank, Panel, Readout } from "@/components/management/kit";
import { dayLabel, money, percent, pnlClass, signedMoney } from "@/lib/format";
import { moneyLines, payoutParts, shareNote, type MoneyLine, type PartnerMoney, type PartnerRow, type Partners } from "@/lib/partnerMoney";

/** A share to two decimals: 50.03%, never "about half". */
const part = (fraction: number | null) => percent(fraction, 2);
const result = (v: number | null) => pnlClass(v, 0.005);

function amount(l: MoneyLine): string {
  return l.sign ? money(Math.abs(l.value)) : l.result ? signedMoney(l.value) : money(l.value);
}

/** The sum itself: what came in, what was made, what went out, what is there. */
// An empty sign column would have no text to stand on, and pull its line's amount below the label.
const NBSP = "\u00a0";

export function MoneyStatement({ m, you = false }: { m: PartnerMoney; you?: boolean }) {
  return (
    <dl data-testid="money-statement" className="tabular-nums">
      {moneyLines(m, you).map((l) => {
        const main = l.sign !== "";
        return (
          <div
            key={l.key}
            className={`flex items-baseline justify-between gap-3 ${
              l.sign === "=" ? "mt-1 border-t border-brand/40 pt-2 text-sm font-semibold" : main ? "pt-2 text-xs" : "pt-0.5 text-2xs"
            }`}
          >
            <dt className={`flex min-w-0 gap-2 ${main ? "text-ink" : "text-ink-muted"}`}>
              <span className="w-3 shrink-0 text-center text-ink-muted" aria-hidden="true">{main && l.sign !== "given" ? l.sign : NBSP}</span>
              <span className="min-w-0">{l.label}</span>
            </dt>
            <dd className={`shrink-0 text-right ${l.result ? result(l.value) : main ? "text-ink" : "text-ink-muted"}`}>{amount(l)}</dd>
          </div>
        );
      })}
    </dl>
  );
}

/** One partner's money in one fund: how much is there, how much of the fund they own, and how it came about. */
export function MoneyPanel({ m, title, kicker, index, footer }: { m: PartnerMoney; title: ReactNode; kicker?: ReactNode; index: number; footer?: ReactNode }) {
  const note = shareNote(m, part);
  return (
    <Panel title={title} kicker={kicker} index={index} bodyClass="p-0">
      <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.35fr)]">
        <div className="grid min-w-0 grid-cols-2 content-start gap-x-4 gap-y-5 p-4 sm:p-5">
          <div className="col-span-2">
            <Readout label="In the fund now" value={<FitMoney value={m.now} />} size="lg" tone="text-brand" />
          </div>
          {m.over !== null && (
            <Readout
              label={m.over <= -0.005 ? "Below the capital" : "Over the capital"}
              value={<FitMoney value={m.over} signed />}
              tone={result(m.over)}
              sub={m.over <= -0.005 ? "loss still in the fund" : "profit still in the fund"}
            />
          )}
          {m.owns !== null ? (
            <Readout label="Owns" value={part(m.owns)} sub="of the partners' capital" />
          ) : (
            m.ofFund !== null && <Readout label="Share of the fund" value={part(m.ofFund)} />
          )}
          {note && <p className="col-span-2 text-2xs leading-relaxed text-ink-muted">{note}</p>}
        </div>
        <div className="min-w-0 border-t border-hairline p-4 sm:p-5 lg:border-l lg:border-t-0">
          <MoneyStatement m={m} />
        </div>
      </div>
      {footer && <div className="border-t border-hairline px-4 py-3 text-2xs leading-relaxed text-ink-muted sm:px-5">{footer}</div>}
    </Panel>
  );
}

const HEAD = "px-2.5 py-2.5 text-right font-medium";
const CELL = "px-2.5 py-3 text-right align-top";

/**
 * Who has what in one fund: each partner's capital, what they took out, what is there now and how much of it is over
 * the capital, and what they made. The last line is the fund, to the paisa.
 */
export function PartnersPanel({ partners, title, index }: { partners: Partners; title: ReactNode; index: number }) {
  const { rows, total, feesInFund, nav } = partners;
  const fees = feesInFund !== null && feesInFund >= 0.005 ? feesInFund : null;
  const kicker = `Capital, payouts and profit of every partner${partners.asOf ? `, as of ${dayLabel(partners.asOf)}` : ""}. A payout comes out of profit first, so taking profit out never lowers what a partner owns.`;
  return (
    <Panel title={title} kicker={kicker} index={index} bodyClass="p-0">
      {!rows.length ? (
        <div className="p-5">
          <Blank>No partner has money in this fund yet.</Blank>
        </div>
      ) : (
        <>
          <ul className="divide-y divide-hairline md:hidden" data-testid="partners-phone">
            {rows.map((r) => (
              <li key={r.investorId} className="px-4 py-4">
                <div className="flex items-baseline justify-between gap-3">
                  <PartnerName r={r} />
                  <span className="shrink-0 text-xs font-semibold tabular-nums text-brand">owns {part(r.owns)}</span>
                </div>
                <PhoneFigures m={r} />
              </li>
            ))}
            {rows.length > 1 && (
              <li className="bg-surface-raised/40 px-4 py-4">
                <p className="text-xs font-semibold text-ink">All partners</p>
                <PhoneFigures m={total} />
              </li>
            )}
          </ul>
          <table className="hidden w-full table-fixed text-left text-xs md:table" data-testid="partners-table">
            <thead className="text-[0.625rem] uppercase tracking-[0.12em] text-ink-muted">
              <tr className="border-b border-hairline">
                <th className="w-[18%] py-2.5 pl-4 pr-2.5 font-medium sm:pl-5">Partner</th>
                <th className={HEAD}>Capital given</th>
                <th className={`w-[16%] ${HEAD}`}>Taken out</th>
                <th className={HEAD}>In the fund now</th>
                <th className={HEAD}>Over the capital</th>
                <th className={`w-[19%] ${HEAD}`}>Profit so far</th>
                <th className="w-[11%] py-2.5 pl-1 pr-4 text-right font-medium sm:pr-5">Owns</th>
              </tr>
            </thead>
            <tbody className="tabular-nums">
              {rows.map((r) => (
                <Row key={r.investorId} name={<PartnerName r={r} />} m={r} owns={part(r.owns)} />
              ))}
            </tbody>
            {rows.length > 1 && (
              <tfoot className="border-t border-brand/40 tabular-nums">
                <Row name={<span className="font-semibold text-ink">All partners</span>} m={total} owns={part(rows.reduce((a, r) => a + (r.owns ?? 0), 0))} />
              </tfoot>
            )}
          </table>
          <p className="border-t border-hairline px-4 py-3 text-2xs text-ink-muted sm:px-5">
            {fees !== null
              ? <>All partners <Sum v={total.now} /> + fees taken and still in the fund <Sum v={fees} /> = the fund&apos;s value <Sum v={nav} />.</>
              : <>All partners together are the fund&apos;s value, <Sum v={nav} />.</>}{" "}
            Each day&apos;s profit or loss is shared out by the money each partner has in the fund.
          </p>
        </>
      )}
    </Panel>
  );
}

function Sum({ v }: { v: number | null }) {
  return <span className="tabular-nums text-ink">{money(v)}</span>;
}

function PartnerName({ r }: { r: PartnerRow }) {
  return (
    <Link href={`/management/investors/${encodeURIComponent(r.investorId)}`} className="block min-w-0 font-semibold text-ink [overflow-wrap:anywhere] hover:text-brand">
      {r.name}
    </Link>
  );
}

/** The two halves of the profit, each kept whole: an amount never breaks from its sign or its word. */
function Split({ m, stacked = false }: { m: PartnerMoney; stacked?: boolean }) {
  if (m.realised === null || m.unrealised === null) return null;
  return (
    <span className="block text-[0.625rem] leading-snug text-ink-muted">
      <span className={`whitespace-nowrap ${stacked ? "block" : "mr-2 inline-block"}`}>realised {signedMoney(m.realised)}</span>
      <span className={`whitespace-nowrap ${stacked ? "block" : "inline-block"}`}>unrealised {signedMoney(m.unrealised)}</span>
    </span>
  );
}

function Paid({ m }: { m: PartnerMoney }) {
  const paid = payoutParts(m.takenProfit, m.takenCapital, money);
  if (!paid) return null;
  return (
    <span className="block text-[0.625rem] leading-snug text-ink-muted">
      {paid.split(", ").map((x, i, all) => (
        <span key={x} className="mr-1 inline-block whitespace-nowrap last:mr-0">{x}{i < all.length - 1 ? "," : ""}</span>
      ))}
    </span>
  );
}

function Row({ name, m, owns }: { name: ReactNode; m: PartnerMoney; owns: string }) {
  return (
    <tr className="border-b border-hairline/50 last:border-0">
      <td className="py-3 pl-4 pr-2.5 align-top sm:pl-5">{name}</td>
      <td className={`${CELL} text-ink-secondary`}><FitMoney value={m.given} /></td>
      <td className={`${CELL} text-ink-secondary`}>
        <FitMoney value={m.takenOut} />
        <Paid m={m} />
      </td>
      <td className={`${CELL} font-semibold text-ink`}><FitMoney value={m.now} /></td>
      <td className={`${CELL} ${result(m.over)}`}><FitMoney value={m.over} signed /></td>
      <td className={`${CELL} ${result(m.profit)}`}>
        <FitMoney value={m.profit} signed />
        <Split m={m} stacked />
      </td>
      <td className="whitespace-nowrap py-3 pl-1 pr-4 text-right align-top font-semibold text-brand sm:pr-5">{owns}</td>
    </tr>
  );
}

function PhoneFigures({ m }: { m: PartnerMoney }) {
  return (
    <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-3">
      <Small label="Capital given" value={<FitMoney value={m.given} />} />
      <Small label="Taken out" value={<FitMoney value={m.takenOut} />} sub={<Paid m={m} />} />
      <Small label="In the fund now" value={<FitMoney value={m.now} />} tone="text-ink font-semibold" />
      <Small label="Over the capital" value={<FitMoney value={m.over} signed />} tone={result(m.over)} />
      <Small wide label="Profit so far" value={<FitMoney value={m.profit} signed />} tone={result(m.profit)} sub={<Split m={m} />} />
    </dl>
  );
}

function Small({ label, value, sub, tone = "text-ink", wide = false }: { label: string; value: ReactNode; sub?: ReactNode; tone?: string; wide?: boolean }) {
  return (
    <div className={wide ? "col-span-2 min-w-0" : "min-w-0"}>
      <dt className="text-[0.625rem] uppercase tracking-[0.12em] text-ink-muted">{label}</dt>
      <dd className={`mt-0.5 min-w-0 text-xs tabular-nums ${tone}`}>{value}</dd>
      {sub && <dd className="tabular-nums">{sub}</dd>}
    </div>
  );
}
