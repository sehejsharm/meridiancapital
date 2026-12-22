"use client";

import { Badge, Card } from "@/components/ui";
import { apiGet } from "@/lib/client-api";
import { SIGN_WORD, closerLine, signText, signsHeadline, type EarlySigns } from "@/lib/earlySigns";
import { pnlClass, signedMoney } from "@/lib/format";
import { useResource } from "@/lib/useResource";

const load = () => apiGet<EarlySigns>("/desk/early-signs");
const TONE = { ok: "good", watch: "critical", waiting: "neutral" } as const;

/** Signs that the strategy is going wrong, and the program's own results apart from trades closed by hand. */
export function EarlySignsCard() {
  const { data } = useResource("early-signs", load);
  if (!data) return null; // still reading, or a server from before this
  const watching = data.signs.some((s) => s.state === "watch");
  const groups = [
    { key: "program", label: "Closed by the program", g: data.closers.program },
    { key: "hand", label: "Closed by hand", g: data.closers.hand },
  ];
  return (
    <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
      <Card
        title="Early signs"
        subtitle="Checked after every close. A new one is sent to your phone. Nothing is changed."
        action={<Badge tone={watching ? "critical" : "good"}>{signsHeadline(data.signs)}</Badge>}
      >
        <ul className="space-y-3 text-xs">
          {data.signs.map((s) => (
            <li key={s.key} className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="font-semibold text-ink">{s.label}</div>
                <p className="mt-0.5 leading-relaxed text-ink-secondary">{signText(s.text)}</p>
              </div>
              <Badge tone={TONE[s.state]}>{SIGN_WORD[s.state]}</Badge>
            </li>
          ))}
        </ul>
      </Card>
      <Card
        title="Who closed the trade"
        subtitle="Judge the program on the trades it closed itself. By hand: Stop, Sell now, or sold in the Angel app."
      >
        <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
          {groups.map(({ key, label, g }) => (
            <div key={key} className="min-w-0 rounded-lg border border-hairline bg-surface-raised p-3">
              <dt className="text-ink-muted">{label}</dt>
              <dd className={`mt-1 text-base font-semibold tabular-nums ${pnlClass(g.net)}`}>{g.trades ? signedMoney(g.net) : "—"}</dd>
              <dd className="mt-0.5 leading-relaxed text-ink-secondary">{closerLine(g)}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-2xs leading-relaxed text-ink-muted">
          Trades closed by hand are usually the ones in profit at the time, so the rest look worse than they would have
          if the program had closed them all.
        </p>
      </Card>
    </div>
  );
}
