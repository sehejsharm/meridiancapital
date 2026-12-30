"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { Logo } from "@/components/Logo";
import { Heatmap } from "@/components/investor/Heatmap";
import { CountUp, Reveal } from "@/components/investor/Motion";
import { SessionClock, usePortal } from "@/components/investor/PortalShell";
import { SecuritySelf } from "@/components/investor/SecuritySelf";
import { ValueChart } from "@/components/investor/ValueChart";
import { investorSignOut, notReady, portalGet } from "@/lib/investor/client";
import {
  type Account,
  type Check,
  type Letter,
  type Me,
  type NavPoint,
  type Statement,
  type Txn,
  greeting,
  growthIndex,
  dayOneFees,
  monthlyReturns,
  onboardingProgress,
  paragraphs,
  periodReturns,
  readAccounts,
  readLetters,
  readMe,
  readNav,
  readStatements,
  readTransactions,
} from "@/lib/investor/data";
import { type MoneyUnit, dateLabel, inr, pct, periodLabel, shareLabel, signedInr, signedPct, toneClass } from "@/lib/investor/format";
import { PLAIN } from "@/lib/investor/plainWords";
import { moneyLines, payoutParts, shareNote, type PartnerMoney } from "@/lib/partnerMoney";
import { deviceLabel } from "@/lib/request-guard";

type Load<T> = { state: "loading" } | { state: "ready"; data: T } | { state: "missing" } | { state: "error"; message: string };

async function load<T>(path: string, read: (v: unknown) => T): Promise<Load<T>> {
  try {
    return { state: "ready", data: read(await portalGet(path)) };
  } catch (error) {
    if (notReady(error)) return { state: "missing" };
    return { state: "error", message: error instanceof Error ? error.message : "could not load" };
  }
}

/** The partner's home: everything about their capital account, in one calm page. */
export function Portal() {
  const { unit } = usePortal();
  const [me, setMe] = useState<Load<Me>>({ state: "loading" });
  const [accounts, setAccounts] = useState<Load<Account[]>>({ state: "loading" });
  const [txns, setTxns] = useState<Load<Txn[]>>({ state: "loading" });
  const [statements, setStatements] = useState<Load<Statement[]>>({ state: "loading" });
  const [letters, setLetters] = useState<Load<Letter[]>>({ state: "loading" });
  const [navs, setNavs] = useState<Record<string, Load<NavPoint[]>>>({});
  const [fundId, setFundId] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let live = true;
    void load("/me", readMe).then((v) => live && setMe(v));
    void load("/accounts", readAccounts).then((v) => {
      if (!live) return;
      setAccounts(v);
      if (v.state === "ready" && v.data.length) setFundId((f) => f ?? v.data[0].fundId);
    });
    void load("/transactions", readTransactions).then((v) => live && setTxns(v));
    void load("/statements", readStatements).then((v) => live && setStatements(v));
    void load("/updates", readLetters).then((v) => live && setLetters(v));
    return () => {
      live = false;
    };
  }, [attempt]);

  useEffect(() => {
    if (!fundId || navs[fundId]) return;
    setNavs((n) => ({ ...n, [fundId]: { state: "loading" } }));
    void load(`/nav?fund_id=${encodeURIComponent(fundId)}`, readNav).then((v) => setNavs((n) => ({ ...n, [fundId]: v })));
  }, [fundId, navs]);

  const list = accounts.state === "ready" ? accounts.data : [];
  const account = list.find((a) => a.fundId === fundId) ?? list[0] ?? null;
  const nav = account ? navs[account.fundId] ?? { state: "loading" as const } : { state: "loading" as const };
  const points = nav.state === "ready" ? nav.data : [];
  const multi = list.length > 1;

  if (me.state === "missing" || accounts.state === "missing") return <Prepared />;
  if (accounts.state === "error") {
    return (
      <Centered title="We could not load your portal" body="The connection to Meridian's servers was interrupted. Your account is unaffected.">
        <button type="button" onClick={() => setAttempt((a) => a + 1)} className="btn-gold mt-6 min-h-[46px] rounded-lg px-6 text-xs font-semibold uppercase tracking-[0.18em] text-[color:var(--plane)]">
          Try again
        </button>
      </Centered>
    );
  }
  if (accounts.state === "loading" || me.state === "loading") return <Skeleton />;
  if (!account) {
    return (
      <Centered
        title="Your capital account is being set up"
        body="Your account will appear here once your first contribution is recorded. Your relationship manager will be in touch with next steps."
      />
    );
  }

  const meData = me.state === "ready" ? me.data : null;
  const inFund = <T extends { fundId: string | null }>(rows: T[]) => (multi ? rows.filter((r) => !r.fundId || r.fundId === account.fundId) : rows);
  const asOf = account.asOf ?? points[points.length - 1]?.date ?? null;
  const derived = periodReturns(points, asOf);
  const returns = {
    itd: account.returns.itd ?? account.pnlPct ?? derived.itd,
    ytd: account.returns.ytd ?? derived.ytd,
    mtd: account.returns.mtd ?? derived.mtd,
  };

  return (
    <div className="space-y-6 sm:space-y-8">
      <div className="inv-rise flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="text-gold text-2xs font-semibold uppercase tracking-[0.3em]">Partner portal</p>
          <h1 className="mt-2 text-2xl font-light tracking-[0.02em] text-ink sm:text-3xl">
            {greeting(Date.now())}
            {meData ? `, ${meData.name.split(" ")[0]}` : ""}
          </h1>
        </div>
        {asOf && (
          <span
            title={`${PLAIN.nav.hint} (${PLAIN.nav.term})`}
            className="inline-flex items-center gap-2 rounded-full border border-hairline bg-surface/70 px-3 py-1 text-2xs uppercase tracking-[0.16em] text-ink-muted"
          >
            <span className="h-1.5 w-1.5 rounded-full bg-profit" aria-hidden="true" />
            {PLAIN.nav.label} {dateLabel(asOf)}
          </span>
        )}
      </div>

      {multi && (
        <div role="radiogroup" aria-label="Fund" className="inv-rise flex flex-wrap gap-2" style={{ animationDelay: "120ms" }}>
          {list.map((a) => (
            <button
              key={a.fundId}
              type="button"
              role="radio"
              aria-checked={a.fundId === account.fundId}
              onClick={() => setFundId(a.fundId)}
              className={`min-h-[44px] rounded-xl border px-4 py-2 text-left transition-all ${a.fundId === account.fundId ? "border-brand/60 bg-brand-dim shadow-[0_10px_30px_-18px_rgba(212,175,55,0.8)]" : "border-hairline bg-surface/60 hover:border-brand/30"}`}
            >
              <span className={`block text-xs font-semibold tracking-[0.04em] ${a.fundId === account.fundId ? "text-brand" : "text-ink"}`}>{a.fundName}</span>
              <span className="block text-2xs text-ink-muted tnum">{inr(a.value, unit)}</span>
            </button>
          ))}
        </div>
      )}

      <Hero account={account} returns={returns} points={points} unit={unit} />

      <Section id="performance" eyebrow="Performance" title="Your account over time" delay={0}>
        {nav.state === "missing" ? (
          <Preparing what="Performance history" />
        ) : nav.state === "error" ? (
          <p className="text-xs text-ink-muted">The history could not be loaded just now.</p>
        ) : nav.state === "loading" ? (
          <div className="inv-shimmer h-[300px] rounded-xl" />
        ) : (
          <ValueChart points={points} unit={unit} />
        )}
      </Section>

      {nav.state === "ready" && (
        <Section id="returns" eyebrow="Monthly returns" title="Month by month, net of fees" delay={0}>
          <Heatmap rows={monthlyReturns(points)} />
        </Section>
      )}

      <div id="capital" className="grid scroll-mt-28 grid-cols-1 gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] sm:gap-8">
        <CapitalCard account={account} unit={unit} />
        <ActivityCard load={txns} filter={inFund} unit={unit} />
      </div>

      <FeesCard account={account} unit={unit} days={points.length} />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2 sm:gap-8">
        <StatementsCard load={statements} filter={inFund} />
        <LettersCard load={letters} filter={inFund} />
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2 sm:gap-8">
        <DocumentsCard me={me} />
        <SecurityCard me={meData} />
      </div>

      <Footnote asOf={asOf} />
    </div>
  );
}

// ── the hero ────────────────────────────────────────────────────────────────
function Hero({ account, returns, points, unit }: { account: Account; returns: { itd: number | null; ytd: number | null; mtd: number | null }; points: NavPoint[]; unit: MoneyUnit }) {
  const curve = useMemo(() => {
    const g = growthIndex(points);
    if (g.length < 2) return null;
    const lo = Math.min(...g.map((p) => p.index));
    const hi = Math.max(...g.map((p) => p.index));
    return g.map((p, i) => `${i ? "L" : "M"}${((i / (g.length - 1)) * 600).toFixed(1)},${(150 - ((p.index - lo) / (hi - lo || 1)) * 110 - 20).toFixed(1)}`).join(" ");
  }, [points]);
  const fmt = useCallback((v: number | null) => inr(v, unit), [unit]);
  const fmtSigned = useCallback((v: number | null) => signedInr(v, unit), [unit]);
  // What they own of the capital; a server from before it sends their part of the money only.
  const owns = account.money.owns;
  const note = shareNote(account.money, shareLabel, true);
  return (
    <section id="overview" aria-label="Current value" className="inv-panel inv-hero inv-rise relative scroll-mt-28 overflow-hidden rounded-3xl border border-hairline px-5 py-7 sm:px-10 sm:py-10" style={{ animationDelay: "200ms" }}>
      <div className="inv-aurora pointer-events-none absolute -inset-1/4" aria-hidden="true" />
      {curve && (
        <svg viewBox="0 0 600 150" preserveAspectRatio="none" className="inv-wipe pointer-events-none absolute inset-x-0 bottom-0 h-[42%] w-full opacity-30 [mask-image:linear-gradient(90deg,transparent,#000_55%)]" aria-hidden="true">
          <defs>
            <linearGradient id="inv-hero-fill" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="var(--brand)" stopOpacity="0.25" />
              <stop offset="100%" stopColor="var(--brand)" stopOpacity="0" />
            </linearGradient>
          </defs>
          <path d={`${curve} L600,150 L0,150 Z`} fill="url(#inv-hero-fill)" />
          <path d={curve} fill="none" stroke="var(--brand)" strokeWidth="1.5" vectorEffect="non-scaling-stroke" />
        </svg>
      )}
      <div className="relative">
        <p className="text-2xs font-semibold uppercase tracking-[0.24em] text-ink-muted">
          Current value <span className="text-ink-muted/50">·</span> <span className="text-brand">{account.fundName}</span>
        </p>
        <p className="mt-3 text-[2.1rem] font-extralight leading-none tracking-[-0.01em] text-ink tnum min-[400px]:text-[2.5rem] sm:text-6xl lg:text-7xl">
          <CountUp value={account.value} format={fmt} duration={1800} delay={350} />
        </p>
        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium tnum ${account.pnl !== null && account.pnl < 0 ? "border-loss/30 bg-loss/10 text-loss" : "border-profit/30 bg-profit/10 text-profit"}`}>
            <CountUp value={account.pnl} format={fmtSigned} duration={1800} delay={500} />
            <span className="opacity-60">·</span>
            {signedPct(account.pnlPct)}
          </span>
          <span className="text-2xs uppercase tracking-[0.14em] text-ink-muted">Net profit since you joined</span>
        </div>
        <div className="mt-7 h-px w-full rule-gold opacity-60" aria-hidden="true" />
        <dl className="mt-6 grid grid-cols-2 gap-x-4 gap-y-5 sm:grid-cols-4">
          <HeroStat label="Since inception" value={returns.itd} delay={650} />
          <HeroStat label="Year to date" value={returns.ytd} delay={750} />
          <HeroStat label="Month to date" value={returns.mtd} delay={850} />
          <div className="min-w-0">
            <dt className="text-[10px] uppercase tracking-[0.18em] text-ink-muted">{owns !== null ? PLAIN.owns.label : "Share of fund"}</dt>
            <dd className="mt-1.5 text-xl font-light text-ink tnum sm:text-2xl">
              <CountUp value={owns ?? account.share} format={shareLabel} delay={950} />
            </dd>
            {owns !== null && <dd className="text-2xs text-ink-muted">of the partners&apos; capital</dd>}
          </div>
        </dl>
        {note && <p className="mt-5 max-w-2xl text-2xs leading-relaxed text-ink-muted">{PLAIN.owns.hint} {note}</p>}
      </div>
    </section>
  );
}

function HeroStat({ label, value, delay }: { label: string; value: number | null; delay: number }) {
  return (
    <div className="min-w-0">
      <dt className="text-[10px] uppercase tracking-[0.18em] text-ink-muted">{label}</dt>
      <dd className={`mt-1.5 text-xl font-light tnum sm:text-2xl ${toneClass(value)}`}>
        <CountUp value={value} format={(v) => signedPct(v)} delay={delay} />
      </dd>
    </div>
  );
}

// ── capital ─────────────────────────────────────────────────────────────────
function CapitalCard({ account, unit }: { account: Account; unit: MoneyUnit }) {
  const c = account.committed ?? 0;
  const calledPct = c > 0 && account.called !== null ? Math.min(100, (account.called / c) * 100) : null;
  const contribPct = c > 0 && account.contributed !== null ? Math.min(100, (account.contributed / c) * 100) : null;
  // The sum of the account comes first; what was paid in and paid out is in it then, and not listed a second time.
  const summed = account.money.given !== null && account.money.capitalIn !== null;
  // Plain words first, the statement's term in brackets, and what it means underneath (lib/investor/plainWords.ts).
  const rows: [string, number | null, string?][] = [
    [`${PLAIN.committed.label} (${PLAIN.committed.term.toLowerCase()})`, account.committed, PLAIN.committed.hint],
    [`${PLAIN.called.label} (${PLAIN.called.term.toLowerCase()})`, account.called,
      calledPct !== null ? `${PLAIN.called.hint} That is ${pct(calledPct, 1)} of what you promised.` : PLAIN.called.hint],
    ...(summed ? [] : [[`${PLAIN.contributed.label} (${PLAIN.contributed.term.toLowerCase()})`, account.contributed, PLAIN.contributed.hint] as [string, number | null, string?]]),
    [`${PLAIN.uncalled.label} (${PLAIN.uncalled.term.toLowerCase()})`, account.uncalled, PLAIN.uncalled.hint],
    ...(summed ? [] : [[`${PLAIN.distributed.label} (${PLAIN.distributed.term.toLowerCase()})`, account.distributed,
      account.redeemed ? `${PLAIN.distributed.hint} Of it, ${inr(account.redeemed, unit)} was paid out because you asked to withdraw.` : PLAIN.distributed.hint] as [string, number | null, string?]]),
  ];
  return (
    <Panel eyebrow="Your money in the fund" title={summed ? "What you gave, what it made, and what is there now" : "What you promised, and what you have paid in"}>
      {summed && (
        <>
          <MoneySum m={account.money} unit={unit} />
          <p className="mb-4 mt-8 text-2xs font-semibold uppercase tracking-[0.2em] text-ink-muted">What you promised</p>
        </>
      )}
      {calledPct !== null && (
        <div className="mb-6">
          <div className="relative h-2.5 overflow-hidden rounded-full bg-surface-raised" aria-hidden="true">
            <div className="inv-bar absolute inset-y-0 left-0 rounded-full bg-brand/30" style={{ width: `${calledPct}%` }} />
            {contribPct !== null && <div className="inv-bar absolute inset-y-0 left-0 rounded-full bg-gradient-to-r from-brand/70 to-brand-bright" style={{ width: `${contribPct}%`, animationDelay: "250ms" }} />}
          </div>
          <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-[10px] uppercase tracking-[0.14em] text-ink-muted">
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-brand-bright" /> {PLAIN.contributed.label}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-brand/30" /> {PLAIN.called.label}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <span className="h-2 w-2 rounded-full bg-surface-raised ring-1 ring-hairline" /> {PLAIN.uncalled.label}
            </span>
          </div>
        </div>
      )}
      <dl className="divide-y divide-hairline">
        {rows.map(([label, value, note]) => (
          <div key={label} className="flex items-baseline justify-between gap-4 py-3">
            <dt className="min-w-0">
              <span className="block text-sm text-ink">{label}</span>
              {note && <span className="block text-2xs text-ink-muted">{note}</span>}
            </dt>
            <dd className="shrink-0 text-right text-sm text-ink tnum sm:text-base">{inr(value, unit)}</dd>
          </div>
        ))}
      </dl>
    </Panel>
  );
}

/** The account as a sum, line by line: the same lines as the desk's own page of this partner. */
function MoneySum({ m, unit }: { m: PartnerMoney; unit: MoneyUnit }) {
  return (
    <dl data-testid="money-statement">
      {moneyLines(m, true).map((l) => {
        const main = l.sign !== "";
        const shown = main ? inr(Math.abs(l.value), unit) : l.result ? signedInr(l.value, unit) : inr(l.value, unit);
        return (
          <div key={l.key} className={`flex items-baseline justify-between gap-4 ${l.sign === "=" ? "mt-2 border-t border-brand/40 pt-3 text-base" : main ? "pt-3 text-sm" : "pt-0.5 text-2xs"}`}>
            <dt className={`flex min-w-0 gap-2 ${main ? "text-ink" : "text-ink-muted"}`}>
              <span className="w-3 shrink-0 text-center text-ink-muted" aria-hidden="true">{main && l.sign !== "given" ? l.sign : "\u00a0"}</span>
              <span className="min-w-0">{l.label}</span>
            </dt>
            <dd className={`shrink-0 text-right tnum ${l.result ? toneClass(l.value) : main ? "text-ink" : "text-ink-muted"}`}>{shown}</dd>
          </div>
        );
      })}
    </dl>
  );
}

const TXN_ICON: Record<Txn["kind"], string> = { call: "◷", contribution: "↓", redemption: "↑", distribution: "↑", other: "•" };

function ActivityCard({ load: state, filter, unit }: { load: Load<Txn[]>; filter: <T extends { fundId: string | null }>(rows: T[]) => T[]; unit: MoneyUnit }) {
  const [all, setAll] = useState(false);
  return (
    <Panel eyebrow="Capital activity" title="Calls, contributions and returns">
      <Loaded state={state} what="Capital activity">
        {(rows) => {
          const shown = filter(rows);
          if (!shown.length) return <p className="text-xs text-ink-muted">No capital activity yet.</p>;
          const visible = all ? shown : shown.slice(0, 6);
          return (
            <>
              <ol className="relative space-y-5 border-l border-hairline pl-6">
                {visible.map((t, i) => (
                  <li key={t.id} className="inv-rise relative" style={{ animationDelay: `${i * 70}ms` }}>
                    <span
                      className={`absolute -left-[34px] top-0.5 flex h-5 w-5 items-center justify-center rounded-full border text-[10px] ${t.kind === "contribution" ? "border-brand/60 bg-brand-dim text-brand" : t.kind === "distribution" || t.kind === "redemption" ? "border-profit/50 bg-profit/10 text-profit" : "border-hairline bg-surface-raised text-ink-muted"}`}
                      aria-hidden="true"
                    >
                      {TXN_ICON[t.kind]}
                    </span>
                    <div className="flex items-baseline justify-between gap-3">
                      <span className="min-w-0 text-sm text-ink">{t.label}</span>
                      <span className="shrink-0 text-sm text-ink tnum">{inr(t.amount, unit)}</span>
                    </div>
                    <p className="text-2xs text-ink-muted">
                      {dateLabel(t.date)}
                      {payoutParts(t.fromProfit, t.fromCapital, (v) => inr(v, unit)) ? ` · ${payoutParts(t.fromProfit, t.fromCapital, (v) => inr(v, unit))}` : ""}
                      {t.note ? ` · ${t.note}` : ""}
                    </p>
                  </li>
                ))}
              </ol>
              {shown.length > 6 && (
                <button type="button" onClick={() => setAll((a) => !a)} className="mt-5 text-2xs uppercase tracking-[0.16em] text-brand hover:text-brand-bright">
                  {all ? "Show fewer" : `Show all ${shown.length}`}
                </button>
              )}
            </>
          );
        }}
      </Loaded>
    </Panel>
  );
}

// ── fees and the high-water mark ────────────────────────────────────────────
function FeesCard({ account, unit, days }: { account: Account; unit: MoneyUnit; days: number }) {
  const t = account.terms;
  const first = dayOneFees(days, account.mgmtFees, account.perfFees);
  const total = (account.mgmtFees ?? 0) + (account.perfFees ?? 0);
  const anyFee = account.mgmtFees !== null || account.perfFees !== null;
  const threshold = account.hwm !== null ? account.hwm * (1 + t.hurdlePct / 100) : null;
  const above = threshold !== null && account.value !== null ? account.value >= threshold : null;
  const gap = threshold !== null && account.value !== null ? account.value - threshold : null;
  const ratio = threshold && account.value !== null ? Math.max(0, Math.min(1.25, account.value / threshold)) : null;
  return (
    <Reveal as="section" id="fees" className="inv-panel scroll-mt-28 rounded-2xl border border-hairline p-5 sm:p-8">
      <Heading eyebrow="Fees" title={t.known ? `${trimPct(t.mgmtPct)} and ${trimPct(t.perfPct)}, charged only on new gains` : "Management and performance fees, charged only on new gains"} />
      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-3 lg:gap-8">
        <dl className="space-y-4 lg:col-span-1">
          {first.note && <p className="rounded-lg border border-brand/30 bg-brand-dim px-3 py-2 text-xs leading-relaxed text-ink-secondary">{first.note}</p>}
          <FeeRow label={first.dayOne ? "Management fee built up today" : "Management fees paid"} value={inr(account.mgmtFees, unit)} />
          <FeeRow label="Performance fees paid" value={inr(account.perfFees, unit)} />
          {account.perfAccrued !== null && <FeeRow label={`Performance fee ${PLAIN.accrued.label.toLowerCase()}`} value={inr(account.perfAccrued, unit)} muted />}
          <div className="h-px rule-gold opacity-50" aria-hidden="true" />
          <FeeRow label={first.dayOne ? "Total fees so far" : "Total fees paid"} value={anyFee ? inr(total, unit) : "—"} strong />
        </dl>

        <div className="rounded-xl border border-hairline bg-plane/40 p-5 lg:col-span-1">
          <p className="text-[10px] uppercase tracking-[0.18em] text-ink-muted">{PLAIN.hwm.label}</p>
          <p className="mt-1.5 text-2xl font-light text-ink tnum">{inr(account.hwm, unit)}</p>
          <p className="mt-1 text-2xs leading-relaxed text-ink-muted">
            What this means: {PLAIN.hwm.hint} Statements call it the {PLAIN.hwm.term.toLowerCase()}.
          </p>
          {ratio !== null && (
            <div className="mt-4">
              <div className="relative h-2 rounded-full bg-surface-raised" aria-hidden="true">
                <div className={`inv-bar absolute inset-y-0 left-0 rounded-full ${above ? "bg-gradient-to-r from-brand/60 to-profit" : "bg-gradient-to-r from-brand/40 to-brand"}`} style={{ width: `${(Math.min(ratio, 1.25) / 1.25) * 100}%` }} />
                <span className="absolute -top-1 bottom-[-4px] w-px bg-ink/60" style={{ left: `${(1 / 1.25) * 100}%` }} />
              </div>
              <p className={`mt-3 text-xs leading-relaxed ${above ? "text-profit" : "text-ink-secondary"}`}>
                {above
                  ? `Above your fee threshold by ${inr(gap, unit)}. A performance fee builds up only on gains above it.`
                  : `Below your fee threshold by ${inr(gap === null ? null : Math.abs(gap), unit)}. No performance fee is charged until your account recovers past it.`}
              </p>
            </div>
          )}
          {account.hwm === null && <p className="mt-3 text-xs text-ink-muted">Your fee threshold appears with your first statement.</p>}
        </div>

        <details className="group rounded-xl border border-hairline bg-plane/40 p-5 lg:col-span-1" open>
          <summary className="flex cursor-pointer list-none items-center justify-between gap-3 text-sm text-ink">
            How your fees work
            <span className="text-brand transition-transform group-open:rotate-45" aria-hidden="true">
              +
            </span>
          </summary>
          <div className="mt-3 space-y-3 text-xs leading-relaxed text-ink-secondary">
            {!t.known && (
              <p>
                Meridian&apos;s standard terms are <span className="text-ink">&ldquo;2 and 20&rdquo;</span>, shown here; your own terms are those in your fee
                schedule, which is the record.
              </p>
            )}
            <p>
              <span className="text-ink">Management fee — {trimPct(t.mgmtPct)} a year</span> of {t.basis === "committed" ? "what you promised the fund" : "your account's value"}, built up a little each day (
              {trimPct(t.mgmtPct)} ÷ 365) and deducted from your account.
            </p>
            <p>
              <span className="text-ink">Performance fee — {trimPct(t.perfPct)} of profits</span> above your fee threshold
              {t.hurdlePct > 0 ? `, once your gain beats a ${trimPct(t.hurdlePct)} minimum return (the hurdle)` : ""}. The threshold starts at your
              first payment in, rises with each payment in and falls in proportion to any withdrawal.
            </p>
            <p>
              The performance fee is settled (statements say &ldquo;{PLAIN.crystallization.term.toLowerCase()}&rdquo;){" "}
              {t.crystallization === "quarterly" ? "each quarter" : `once a year, at the end of ${MONTH_NAMES[t.yearEndMonth - 1]}`}, and when you
              withdraw. Then the threshold moves up to your account&apos;s value after fees. <span className="text-ink">You never pay a performance fee twice on the same gain</span>, and
              after a loss nothing is charged until it has been made back.
            </p>
          </div>
        </details>
      </div>
    </Reveal>
  );
}

const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

function trimPct(v: number): string {
  return `${Number(v.toFixed(2))}%`;
}

function FeeRow({ label, value, strong, muted }: { label: string; value: string; strong?: boolean; muted?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-4">
      <dt className={`min-w-0 text-xs ${muted ? "text-ink-muted" : "text-ink-secondary"}`}>{label}</dt>
      <dd className={`shrink-0 text-right tnum ${strong ? "text-lg text-ink" : muted ? "text-sm text-ink-muted" : "text-sm text-ink"}`}>{value}</dd>
    </div>
  );
}

// ── statements and letters ──────────────────────────────────────────────────
function StatementsCard({ load: state, filter }: { load: Load<Statement[]>; filter: <T extends { fundId: string | null }>(rows: T[]) => T[] }) {
  const [all, setAll] = useState(false);
  return (
    <Panel id="statements" eyebrow="Statements" title="Your statements">
      <Loaded state={state} what="Statements">
        {(rows) => {
          const shown = filter(rows);
          if (!shown.length) return <p className="text-xs text-ink-muted">Your first statement is issued after your first month in the fund.</p>;
          return (
            <ul className="divide-y divide-hairline">
              {shown.slice(0, all ? 120 : 6).map((s) => (
                <li key={`${s.period}-${s.fundId ?? ""}`} className="flex items-center justify-between gap-3 py-3">
                  <span className="min-w-0">
                    <span className="block text-sm text-ink">{periodLabel(s.period)}</span>
                    <span className="block truncate text-2xs text-ink-muted">
                      {s.fundName ?? "Capital account statement"}
                      {s.issued ? ` · issued ${dateLabel(s.issued)}` : ""}
                    </span>
                  </span>
                  <a
                    href={s.href}
                    download
                    className="inline-flex min-h-[40px] shrink-0 items-center gap-2 rounded-lg border border-brand/40 px-3 text-2xs font-semibold uppercase tracking-[0.14em] text-brand transition-colors hover:bg-brand hover:text-[color:var(--plane)]"
                  >
                    <span aria-hidden="true">↓</span> PDF<span className="sr-only"> statement for {periodLabel(s.period)}</span>
                  </a>
                </li>
              ))}
              {shown.length > 6 && (
                <li className="pt-4">
                  <button type="button" onClick={() => setAll((x) => !x)} className="text-2xs uppercase tracking-[0.16em] text-brand hover:text-brand-bright">
                    {all ? "Show fewer" : `Show all ${shown.length}`}
                  </button>
                </li>
              )}
            </ul>
          );
        }}
      </Loaded>
    </Panel>
  );
}

function LettersCard({ load: state, filter }: { load: Load<Letter[]>; filter: <T extends { fundId: string | null }>(rows: T[]) => T[] }) {
  const dialog = useRef<HTMLDialogElement | null>(null);
  const [open, setOpen] = useState<Letter | null>(null);
  const read = (l: Letter) => {
    setOpen(l);
    requestAnimationFrame(() => dialog.current?.showModal());
  };
  return (
    <Panel id="letters" eyebrow="Letters" title="Updates from Meridian">
      <Loaded state={state} what="Letters">
        {(rows) => {
          const shown = filter(rows);
          if (!shown.length) return <p className="text-xs text-ink-muted">Letters to partners will appear here.</p>;
          return (
            <ul className="space-y-2">
              {shown.slice(0, 12).map((l) => (
                <li key={l.id}>
                  <button type="button" onClick={() => read(l)} className="group block w-full rounded-xl border border-transparent px-3 py-3 text-left transition-colors hover:border-hairline hover:bg-plane/40 -mx-3">
                    <span className="flex items-baseline justify-between gap-3">
                      <span className="min-w-0 text-sm text-ink group-hover:text-brand">{l.title}</span>
                      <span className="shrink-0 text-2xs text-ink-muted tnum">{dateLabel(l.date)}</span>
                    </span>
                    <span className="mt-1 line-clamp-2 block text-xs leading-relaxed text-ink-muted">{paragraphs(l.body)[0] ?? ""}</span>
                  </button>
                </li>
              ))}
            </ul>
          );
        }}
      </Loaded>
      <dialog
        ref={dialog}
        onClose={() => setOpen(null)}
        onClick={(e) => {
          if (e.target === dialog.current) dialog.current?.close();
        }}
        className="inv-dialog m-auto max-h-[88svh] w-[min(42rem,calc(100vw-2rem))] overflow-y-auto overscroll-contain rounded-2xl border border-hairline bg-surface p-0 text-ink shadow-2xl"
        aria-label={open?.title ?? "Letter"}
      >
        {open && (
          <article className="px-6 py-8 sm:px-10 sm:py-10">
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0">
                <p className="text-gold text-2xs font-semibold uppercase tracking-[0.28em]">{open.fundName ?? "Letter to partners"}</p>
                <h3 className="mt-3 text-2xl font-light leading-snug tracking-[0.01em] text-ink">{open.title}</h3>
                <p className="mt-2 text-2xs uppercase tracking-[0.16em] text-ink-muted">{dateLabel(open.date)}</p>
              </div>
              <button type="button" onClick={() => dialog.current?.close()} className="min-h-[40px] shrink-0 rounded-md px-2 text-2xs uppercase tracking-[0.14em] text-ink-muted hover:text-ink" autoFocus>
                Close
              </button>
            </div>
            <div className="my-6 h-px rule-gold opacity-60" aria-hidden="true" />
            <div className="inv-prose text-[15px] leading-[1.75] text-ink-secondary">
              {paragraphs(open.body).map((p, i) => (
                <p key={i}>{p}</p>
              ))}
            </div>
          </article>
        )}
      </dialog>
    </Panel>
  );
}

// ── documents and security ──────────────────────────────────────────────────
const STATUS: Record<Check["status"], [string, string]> = {
  complete: ["Complete", "border-profit/40 bg-profit/10 text-profit"],
  in_review: ["In review", "border-brand/40 bg-brand-dim text-brand"],
  pending: ["Pending", "border-warning/40 bg-warning/10 text-warning"],
  not_applicable: ["Not needed", "border-hairline text-ink-muted"],
};

function DocumentsCard({ me }: { me: Load<Me> }) {
  return (
    <Panel id="documents" eyebrow="Documents" title="Onboarding and documents">
      <Loaded state={me} what="Your documents">
        {(m) => {
          const items = m.checklist;
          if (!items.length) {
            // No checklist from the server: never claim onboarding is complete.
            return (
              <div className="flex items-start gap-4">
                <span className="mt-0.5 flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-brand/40 bg-brand-dim text-sm text-brand" aria-hidden="true">…</span>
                <p className="text-sm leading-relaxed text-ink-secondary">Your onboarding checklist is not available just now. Your relationship manager can confirm which documents Meridian still needs.</p>
              </div>
            );
          }
          const p = onboardingProgress(items);
          const share = p.total ? p.settled / p.total : 0;
          const R = 30;
          const L = 2 * Math.PI * R;
          return (
            <>
              <div className="mb-5 flex items-center gap-5">
                <svg viewBox="0 0 80 80" className="h-20 w-20 shrink-0 -rotate-90" aria-hidden="true">
                  <circle cx="40" cy="40" r={R} fill="none" stroke="var(--gridline)" strokeWidth="6" />
                  <circle cx="40" cy="40" r={R} fill="none" stroke="var(--brand)" strokeWidth="6" strokeLinecap="round" strokeDasharray={L} strokeDashoffset={L * (1 - share)} className="inv-ring" />
                </svg>
                <div className="min-w-0">
                  <p className="text-2xl font-light text-ink tnum" data-testid="onboarding-count">
                    {p.settled}/{p.total} <span className="text-base text-ink-muted">complete</span>
                  </p>
                  <p className="text-xs text-ink-secondary">
                    {p.complete ? "Your onboarding is complete. Thank you." : `${p.pending.length} ${p.pending.length === 1 ? "item is" : "items are"} still needed. Your relationship manager will help with each one.`}
                  </p>
                </div>
              </div>
              {!p.complete && (
                <div className="mb-4 rounded-xl border border-warning/30 bg-warning/5 p-3">
                  <p className="mb-2 text-2xs font-semibold uppercase tracking-[0.12em] text-warning">Still needed</p>
                  <ul className="space-y-1.5">
                    {p.pending.map((c) => (
                      <li key={c.key} className="text-sm text-ink">
                        {c.plain ?? c.label}
                        {c.status === "in_review" && <span className="ml-2 text-2xs text-ink-muted">(with us for review)</span>}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
              <ul className="divide-y divide-hairline">
                {items.map((c) => (
                  <li key={c.key} className="flex items-center justify-between gap-3 py-2.5">
                    <span className="min-w-0">
                      <span className="block text-sm text-ink">{c.label}</span>
                      {c.date && <span className="block text-2xs text-ink-muted">{dateLabel(c.date)}</span>}
                    </span>
                    <span className={`shrink-0 rounded-full border px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-[0.12em] ${STATUS[c.status][1]}`}>{STATUS[c.status][0]}</span>
                  </li>
                ))}
              </ul>
            </>
          );
        }}
      </Loaded>
    </Panel>
  );
}

function SecurityCard({ me }: { me: Me | null }) {
  const { signedInAt } = usePortal();
  const [device, setDevice] = useState("");
  useEffect(() => setDevice(deviceLabel(navigator.userAgent)), []);
  const signedTime = signedInAt ? new Date(signedInAt).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : null;
  return (
    <Panel id="security" eyebrow="Profile and security" title="Your account">
      <dl className="divide-y divide-hairline">
        <Row label="Name" value={me?.name ?? "—"} />
        {me?.username && <Row label="Username" value={me.username} />}
        {me?.type && <Row label="Account type" value={me.type.length <= 4 ? me.type.toUpperCase() : me.type.replace(/^./, (c) => c.toUpperCase())} />}
        {me?.since && <Row label="Partner since" value={dateLabel(me.since)} />}
      </dl>
      <div className="mt-5 rounded-xl border border-hairline bg-plane/40 p-4">
        <p className="flex items-center gap-2 text-sm text-ink">
          <span className="live-dot h-2 w-2 rounded-full bg-profit" aria-hidden="true" />
          Active session · this device
        </p>
        <p className="mt-1 text-xs text-ink-muted">
          {device || "This browser"}
          {signedTime ? ` · signed in at ${signedTime}` : ""}
        </p>
        <p className="mt-2 text-xs text-ink-secondary">
          Signs out automatically in <span className="text-ink tnum"><SessionClock signedInAt={signedInAt} /></span>, after 5 minutes without use, when you
          close the browser, or after 30 seconds away from the page. You are warned two minutes before.
        </p>
      </div>
      <ul className="mt-5 space-y-1.5 text-xs leading-relaxed text-ink-muted">
        <li>· Two-step sign-in with your authenticator app protects every visit.</li>
        <li>· Meridian will never ask for your password or a code by email, message or phone.</li>
        <li>· Lost your phone? Ask for an authenticator reset below or from the sign-in page; Meridian confirms it with you first.</li>
      </ul>
      <SecuritySelf username={me?.username ?? null} />
      <button
        type="button"
        onClick={() => void investorSignOut()}
        className="mt-6 inline-flex min-h-[46px] w-full items-center justify-center rounded-lg border border-hairline bg-surface-raised px-5 text-xs font-semibold uppercase tracking-[0.16em] text-ink transition-colors hover:border-brand/60 hover:text-brand"
      >
        Sign out
      </button>
    </Panel>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-2.5">
      <dt className="text-xs text-ink-muted">{label}</dt>
      <dd className="min-w-0 text-right text-sm text-ink">{value}</dd>
    </div>
  );
}

function Footnote({ asOf }: { asOf: string | null }) {
  return (
    <Reveal>
      <footer className="mx-auto max-w-3xl pt-4 text-center text-[11px] leading-relaxed text-ink-muted">
        <div className="mx-auto mb-5 h-px w-24 rule-gold" aria-hidden="true" />
        All figures are in Indian rupees and net of management and performance fees, as of the last day the fund was valued
        {asOf ? ` (${dateLabel(asOf)})` : ""}. Returns are measured so that money you add or take out does not count as a gain or a loss
        (time-weighted).
        Past performance does not guarantee future results. Your statements are the official record: if a figure here ever differs
        from a statement, the statement prevails.
      </footer>
    </Reveal>
  );
}

// ── frames and states ───────────────────────────────────────────────────────
function Heading({ eyebrow, title }: { eyebrow: string; title: string }) {
  return (
    <header>
      <p className="text-gold text-2xs font-semibold uppercase tracking-[0.28em]">{eyebrow}</p>
      <h2 className="mt-2 text-lg font-light tracking-[0.02em] text-ink sm:text-xl">{title}</h2>
    </header>
  );
}

function Section({ id, eyebrow, title, children, delay }: { id: string; eyebrow: string; title: string; children: ReactNode; delay: number }) {
  return (
    <Reveal as="section" id={id} delay={delay} className="inv-panel scroll-mt-28 rounded-2xl border border-hairline p-5 sm:p-8">
      <Heading eyebrow={eyebrow} title={title} />
      <div className="mt-6">{children}</div>
    </Reveal>
  );
}

function Panel({ id, eyebrow, title, children }: { id?: string; eyebrow: string; title: string; children: ReactNode }) {
  return (
    <Reveal as="section" id={id} className="inv-panel min-w-0 scroll-mt-28 rounded-2xl border border-hairline p-5 sm:p-8">
      <Heading eyebrow={eyebrow} title={title} />
      <div className="mt-6">{children}</div>
    </Reveal>
  );
}

function Loaded<T>({ state, what, children }: { state: Load<T>; what: string; children: (data: T) => ReactNode }) {
  if (state.state === "loading") {
    return (
      <div className="space-y-3">
        <div className="inv-shimmer h-4 w-3/4 rounded" />
        <div className="inv-shimmer h-4 w-1/2 rounded" />
        <div className="inv-shimmer h-4 w-2/3 rounded" />
      </div>
    );
  }
  if (state.state === "missing") return <Preparing what={what} />;
  if (state.state === "error") return <p className="text-xs text-ink-muted">{what} could not be loaded just now. Please refresh in a moment.</p>;
  return <>{children(state.data)}</>;
}

function Preparing({ what }: { what: string }) {
  return (
    <p className="flex items-center gap-2 text-xs text-ink-muted">
      <span className="h-1.5 w-1.5 rounded-full bg-brand/60" aria-hidden="true" />
      {what} will appear here soon.
    </p>
  );
}

function Centered({ title, body, children }: { title: string; body: string; children?: ReactNode }) {
  return (
    <div className="flex min-h-[60svh] flex-col items-center justify-center text-center">
      <div className="medallion-box relative flex items-center justify-center" style={{ ["--m" as string]: "72px" }}>
        <div className="medallion-glow pointer-events-none absolute inset-0 rounded-full" aria-hidden="true" />
        <div className="medallion-halo pointer-events-none absolute inset-[6%] rounded-full" aria-hidden="true" />
        <div className="medallion-in relative">
          <Logo size={72} className="medallion-logo logo-glow text-brand" />
        </div>
      </div>
      <h1 className="inv-rise mt-8 text-2xl font-light tracking-[0.04em] text-ink sm:text-3xl" style={{ animationDelay: "300ms" }}>
        {title}
      </h1>
      <p className="inv-rise mt-4 max-w-md text-sm leading-relaxed text-ink-secondary" style={{ animationDelay: "500ms" }}>
        {body}
      </p>
      {children}
    </div>
  );
}

/** The backend's partner endpoints are not live yet. */
function Prepared() {
  return (
    <Centered
      title="Your portal is being prepared"
      body="Meridian is setting up your capital account, statements and reporting. Your relationship manager will let you know as soon as everything is ready. Thank you for your patience."
    >
      <div className="inv-rise mt-8 grid w-full max-w-lg grid-cols-1 gap-3 text-left sm:grid-cols-3" style={{ animationDelay: "700ms" }}>
        {[
          ["Performance", "Value, returns and monthly results, net of fees."],
          ["Statements", "Monthly statements to download as PDF."],
          ["Letters", "Updates and letters from Meridian."],
        ].map(([t, b]) => (
          <div key={t} className="inv-panel rounded-xl border border-hairline p-4">
            <p className="text-gold text-[10px] font-semibold uppercase tracking-[0.24em]">{t}</p>
            <p className="mt-1.5 text-xs leading-relaxed text-ink-muted">{b}</p>
          </div>
        ))}
      </div>
      <button type="button" onClick={() => void investorSignOut()} className="mt-8 min-h-[44px] rounded-lg px-5 text-2xs uppercase tracking-[0.16em] text-ink-muted hover:text-ink">
        Sign out
      </button>
    </Centered>
  );
}

function Skeleton() {
  return (
    <div className="space-y-6" aria-busy="true" aria-label="Loading your portal">
      <div className="inv-shimmer h-8 w-64 rounded" />
      <div className="inv-shimmer h-[280px] rounded-3xl" />
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="inv-shimmer h-[240px] rounded-2xl" />
        <div className="inv-shimmer h-[240px] rounded-2xl" />
      </div>
    </div>
  );
}
