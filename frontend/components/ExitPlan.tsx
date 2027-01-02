import { Badge, Card } from "@/components/ui";
import { describeAdded, describeNifty, describePlan } from "@/lib/exitPlan";
import { money, signedPercent } from "@/lib/format";
import type { Position } from "@/lib/types";

/**
 * What the exit will do next on the open trade: the stop now, the next step up
 * and how far away it is, and when the late take-profit switches on. Worked out
 * by the API from the running program's own settings; the program decides.
 */
export function ExitPlanCard({ position }: { position: Position | null }) {
  const plan = position?.exit_plan;
  if (!position || !plan) return null;
  const v = describePlan(plan, position.live_premium, position.stop_price || null, position.exchange_stop);
  const nifty = describeNifty(plan.nifty);
  const added = describeAdded(position.added, position.live_premium);
  return (
    <Card
      title="What the exit will do next"
      subtitle="From the running program's own settings. The program decides; this only reads them."
      action={<Badge tone={plan.stop_gain > 0 ? "good" : plan.stop_gain === 0 ? "neutral" : "warning"}>{v.stage}</Badge>}
    >
      <dl className="space-y-3 text-xs">
        <div>
          <dt className="text-2xs uppercase tracking-[0.14em] text-ink-muted">Stop now</dt>
          <dd className="mt-0.5 text-lg font-semibold tabular-nums text-ink">{v.stop}</dd>
          <dd className="text-ink-secondary">{v.stopNote}</dd>
          {v.exchange && <dd className={v.exchange.ok ? "text-ink-secondary" : "text-critical"}>{v.exchange.text}</dd>}
        </div>
        <div>
          <dt className="text-2xs uppercase tracking-[0.14em] text-ink-muted">Next step</dt>
          <dd className="mt-0.5 text-ink">{v.next ?? "Every step has been reached: the stop follows the best price from here."}</dd>
          {v.nextDistance && <dd className="tabular-nums text-ink-secondary">{v.nextDistance}</dd>}
        </div>
        {added && (
          <div>
            <dt className="text-2xs uppercase tracking-[0.14em] text-ink-muted">More lots</dt>
            <dd className="mt-0.5 text-ink">{added.text}</dd>
            {added.note && <dd className="tabular-nums text-ink-secondary">{added.note}</dd>}
          </div>
        )}
        {v.late && (
          <div>
            <dt className="text-2xs uppercase tracking-[0.14em] text-ink-muted">Late take-profit</dt>
            <dd className="mt-0.5 text-ink">{v.late}</dd>
          </div>
        )}
        {nifty.length > 0 ? (
          <div>
            <dt className="text-2xs uppercase tracking-[0.14em] text-ink-muted">
              NIFTY exits{plan.nifty?.spot != null ? ` · NIFTY now ${plan.nifty.spot.toLocaleString("en-IN", { maximumFractionDigits: 0 })}` : ""}
            </dt>
            <dd className="mt-1">
              <ul className="space-y-1.5">
                {nifty.map((l) => (
                  <li key={l.key} className="flex items-start justify-between gap-3">
                    <span className="min-w-0">
                      <span className={`font-semibold ${l.tone === "near" ? "text-warning" : "text-ink"}`}>{l.label}</span>
                      {l.nearest && <span className="ml-1.5 text-2xs text-ink-muted">nearest</span>}
                      <span className="block text-ink-secondary">{l.rule}</span>
                    </span>
                    <span className={`shrink-0 tabular-nums ${l.tone === "near" ? "text-warning" : l.tone === "waiting" ? "text-ink-muted" : "text-ink-secondary"}`}>
                      {l.tone === "waiting" ? `from ${plan.rule?.pday_min_held ?? 5} min` : l.room}
                    </span>
                  </li>
                ))}
              </ul>
            </dd>
            <dd className="mt-1 text-ink-secondary">Any of these sells at once, ahead of the stop. The program decides; these lines restate its rules.</dd>
          </div>
        ) : plan.rule?.failed_brk_k != null ? (
          <div>
            <dt className="text-2xs uppercase tracking-[0.14em] text-ink-muted">Also watching</dt>
            <dd className="mt-0.5 text-ink">NIFTY back through the breakout · NIFTY {plan.rule.failed_brk_k}σ against the trade</dd>
            <dd className="text-ink-secondary">Either sells at once, ahead of the stop.</dd>
          </div>
        ) : null}
        <div className="border-t border-hairline pt-2 text-2xs text-ink-muted">
          Best so far {signedPercent(plan.peak_gain)} ·{" "}
          {plan.first_price != null
            ? <>average paid {money(position.entry_premium, true)}, first lot {money(plan.first_price, true)}</>
            : <>entry {money(position.entry_premium, true)}</>}{" "}
          · {v.close}
        </div>
      </dl>
    </Card>
  );
}
