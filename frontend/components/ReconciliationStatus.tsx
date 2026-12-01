import { Badge, Card } from "@/components/ui";
import { headline, latestLine, overallTone, sourceLines, type ReconciliationSummary, type Tone } from "@/lib/reconciliation";

const DOT: Record<Tone, string> = { good: "bg-good", warning: "bg-warning", critical: "bg-critical", muted: "bg-ink-muted" };
const TEXT: Record<Tone, string> = { good: "text-ink-secondary", warning: "text-warning", critical: "text-critical", muted: "text-ink-muted" };
const BADGE: Record<Tone, "good" | "warning" | "critical" | "neutral"> = { good: "good", warning: "warning", critical: "critical", muted: "neutral" };
const WORD: Record<Tone, string> = { good: "Matched", warning: "Partly matched", critical: "Check", muted: "Nothing yet" };

/**
 * Reconciliation, the same everywhere it appears (Blotter, Reports, Reliability):
 * the counts, what the newest trade was matched against and when, and each broker
 * source with an explicit read / not read yet / could not read state.
 */
export function ReconciliationStatus({ rec, title = "Reconciliation with Angel", card = true }: {
  rec: ReconciliationSummary | null | undefined;
  title?: string;
  card?: boolean;
}) {
  if (!rec) return null;
  const tone = overallTone(rec);
  const latest = latestLine(rec);
  const body = (
    <div className="space-y-2 text-xs">
      <p className="font-medium text-ink">{headline(rec)}</p>
      {latest && <p className="text-ink-secondary">{latest}</p>}
      <ul className="divide-y divide-hairline">
        {sourceLines(rec).map((l) => (
          <li key={l.key} className="flex items-start gap-2.5 py-1.5">
            <span className={`mt-1.5 h-2 w-2 shrink-0 rounded-full ${DOT[l.tone]}`} aria-hidden="true" />
            <span className="min-w-0 break-words">
              <span className="text-ink">{l.label}</span>
              <span className={`block text-2xs ${TEXT[l.tone]}`}>{l.text}</span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
  if (!card) return body;
  return (
    <Card title={title} subtitle="What each real-money figure was matched against, per day or per trade, and when" action={<Badge tone={BADGE[tone]}>{WORD[tone]}</Badge>}>
      {body}
    </Card>
  );
}
