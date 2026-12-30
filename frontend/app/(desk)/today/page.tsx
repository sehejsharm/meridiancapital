"use client";

import { ExitPlanCard } from "@/components/ExitPlan";
import { NoTradeNotice } from "@/components/NoTradeNotice";
import { TodayControls } from "@/components/TodayControls";
import { Badge, Card, Empty } from "@/components/ui";
import { minutes, money, pnlClass, qty, signedMoney, signedPercent } from "@/lib/format";
import { useLiveFeed } from "@/lib/LiveContext";
import { recordedAt, useDeskSnapshot } from "@/lib/recorded";

/** The day on one phone screen: the P&L, the open trade with its stop, and the three controls. */
export default function TodayPage() {
  const { status } = useLiveFeed();
  const { snapshot, live } = useDeskSnapshot();
  const account = snapshot?.account;
  const pos = live ? (snapshot?.position ?? null) : null;
  const liveCount = status?.fleet?.live_running ?? 0;
  // Whose money the figures below are: the run's that published them, not what else is running.
  const paper = snapshot?.engine?.mode === "paper";
  return (
    <div className="mx-auto max-w-xl space-y-4">
      <NoTradeNotice always />
      <Card
        title="Today"
        subtitle={live ? `${snapshot?.engine?.banner ?? "Running"} · updated ${recordedAt(snapshot?.ts)}` : snapshot ? `Nothing running · last figures ${recordedAt(snapshot.ts)}` : "Nothing running"}
        action={<Badge tone={liveCount ? "critical" : "neutral"} glow={liveCount > 0}>{liveCount ? "Real money" : live ? "Paper" : "Idle"}</Badge>}
      >
        {!account ? (
          <Empty>No figures yet today.</Empty>
        ) : (
          <>
            <div className="text-2xs uppercase tracking-[0.14em] text-ink-muted">Day&apos;s P&amp;L after charges{paper ? ", on paper" : ""}</div>
            <div className={`mt-1 text-4xl font-semibold tabular-nums ${pnlClass(account.day_pl)}`}>{signedMoney(account.day_pl)}</div>
            <div className="mt-1 text-xs tabular-nums text-ink-secondary">{paper ? "Paper balance" : "Balance"} {money(account.equity, true)}</div>
            {paper && <p className="mt-2 text-2xs text-warning">Practice money: nothing of this is real.</p>}
          </>
        )}
      </Card>

      {pos ? (
        <>
          <Card title={paper ? "Open trade, on paper" : "Open trade"} subtitle={`${pos.tsym} · ${qty(pos.lots)} lot · held ${minutes(pos.hold_min)}`}>
            <div className={`text-3xl font-semibold tabular-nums ${pnlClass(pos.unrealised)}`}>{signedMoney(pos.unrealised)}</div>
            <div className={`mt-1 text-sm tabular-nums ${pnlClass(pos.gain_pct)}`}>{signedPercent(pos.gain_pct != null ? pos.gain_pct / 100 : null)} on premium</div>
            <dl className="mt-3 grid grid-cols-3 gap-2 text-xs">
              <div><dt className="text-ink-muted">Bought</dt><dd className="tabular-nums text-ink">{money(pos.entry_premium, true)}</dd></div>
              <div><dt className="text-ink-muted">Now</dt><dd className="tabular-nums text-ink">{pos.live_premium != null ? money(pos.live_premium, true) : "—"}</dd></div>
              <div><dt className="text-ink-muted">Stop</dt><dd className="tabular-nums text-ink">{pos.stop_price ? money(pos.stop_price, true) : "—"}</dd></div>
            </dl>
          </Card>
          <ExitPlanCard position={pos} />
        </>
      ) : (
        <Card title="Open trade"><Empty>Flat. Nothing is held right now.</Empty></Card>
      )}

      <TodayControls holding={Boolean(pos)} />
    </div>
  );
}
