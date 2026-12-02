"use client";

import { useCallback, useEffect, useState } from "react";

import { Button, Skeleton } from "@/components/ui";
import { apiGet, apiPost } from "@/lib/client-api";
import { istClock } from "@/lib/premarket";
import { errorText } from "@/lib/resource";
import { MAX_NOTE, mistakeLabel, parseTags, tagProblem, type ReviewHistoryRow, type TradeReview as Review } from "@/lib/tradeReview";

interface Loaded {
  review: Review | null;
  history: ReviewHistoryRow[];
  closed: boolean;
  can_edit: boolean;
  mistakes: string[];
}

function when(ts: number): string {
  const d = new Date(ts * 1000 + 5.5 * 3600 * 1000).toISOString().slice(0, 10);
  return `${d} ${istClock(ts)} IST`;
}

/** Yes / No / not answered, as three buttons a thumb can hit. */
function TriState({ label, value, onChange, disabled }: {
  label: string;
  value: boolean | null;
  onChange: (v: boolean | null) => void;
  disabled: boolean;
}) {
  const opts: { v: boolean | null; t: string }[] = [{ v: true, t: "Yes" }, { v: false, t: "No" }, { v: null, t: "—" }];
  return (
    <fieldset className="flex flex-wrap items-center justify-between gap-2" disabled={disabled}>
      <legend className="sr-only">{label}</legend>
      <span aria-hidden="true" className="text-xs text-ink-secondary">{label}</span>
      <div className="flex gap-1">
        {opts.map((o) => (
          <button
            key={o.t}
            type="button"
            aria-pressed={value === o.v}
            onClick={() => onChange(o.v)}
            className={`min-w-[2.75rem] rounded-md border px-2.5 py-1.5 text-2xs font-semibold uppercase tracking-[0.08em] transition-colors touch:min-h-[44px] ${
              value === o.v ? "border-brand/70 bg-brand-dim text-brand" : "border-hairline text-ink-muted hover:text-ink"
            }`}
          >
            {o.t}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

/**
 * A closed trade's note, tags and post-trade review. Annotations only: the trade's figures
 * are never touched. The first writer is the author; afterwards only they or the owner can
 * change it, and every version is kept with who and when.
 */
export function TradeReviewForm({ tradeId, onSaved }: { tradeId: number; onSaved?: (r: Review) => void }) {
  const [data, setData] = useState<Loaded | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [tagText, setTagText] = useState("");
  const [followed, setFollowed] = useState<boolean | null>(null);
  const [perRules, setPerRules] = useState<boolean | null>(null);
  const [mistakes, setMistakes] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState(false);

  const fill = useCallback((d: Loaded) => {
    setData(d);
    setNote(d.review?.note ?? "");
    setTagText((d.review?.tags ?? []).join(", "));
    setFollowed(d.review?.followed_plan ?? null);
    setPerRules(d.review?.exit_per_rules ?? null);
    setMistakes(d.review?.mistakes ?? []);
  }, []);

  useEffect(() => {
    apiGet<Loaded>(`/trades/${tradeId}/review`)
      .then(fill)
      .catch((e) => setError(e instanceof Error && e.message === "Not Found" ? "The server does not keep trade reviews yet." : errorText(e)));
  }, [tradeId, fill]);

  if (error && !data) return <p className="text-xs text-ink-muted">{error}</p>;
  if (!data) return <Skeleton rows={4} />;
  if (!data.closed) return <p className="text-xs text-ink-muted">A trade is reviewed once it has closed.</p>;

  const tags = parseTags(tagText);
  const problem = tagProblem(tags) ?? (note.length > MAX_NOTE ? `a note is at most ${MAX_NOTE} characters` : null);
  const ro = !data.can_edit;
  const catalogue = [...data.mistakes, ...mistakes.filter((m) => !data.mistakes.includes(m))];

  const save = async () => {
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      const r = await apiPost<{ review: Review; history: ReviewHistoryRow[] }>(`/trades/${tradeId}/review`, {
        note, tags, followed_plan: followed, exit_per_rules: perRules, mistakes, version: data.review?.version ?? 0,
      });
      fill({ ...data, review: r.review, history: r.history });
      setSaved(true);
      onSaved?.(r.review);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!ro && !problem) void save();
      }}
    >
      {data.review && (
        <p className="text-2xs text-ink-muted">
          Written by <span className="text-ink-secondary">{data.review.author}</span> {when(data.review.created_ts)}
          {data.review.version > 1 && (
            <> · last changed by <span className="text-ink-secondary">{data.review.updated_by}</span> {when(data.review.updated_ts)}</>
          )}
          {ro && " · only the author or the owner can change it"}
        </p>
      )}
      <label className="block">
        <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Note</span>
        <textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          readOnly={ro}
          rows={3}
          maxLength={MAX_NOTE + 50}
          placeholder="What happened, and what to do next time"
          className="mt-1 w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs text-ink outline-none focus:border-brand"
        />
      </label>
      <label className="block">
        <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Tags, separated by commas</span>
        <input
          value={tagText}
          onChange={(e) => setTagText(e.target.value)}
          readOnly={ro}
          placeholder="breakout, gap-day"
          className="mt-1 w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs text-ink outline-none focus:border-brand"
        />
      </label>
      <div className="space-y-2 rounded-md border border-hairline p-3">
        <p className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Review</p>
        <TriState label="Followed the plan?" value={followed} onChange={setFollowed} disabled={ro} />
        <TriState label="Exit per the rules?" value={perRules} onChange={setPerRules} disabled={ro} />
        <fieldset disabled={ro}>
          <legend className="text-xs text-ink-secondary">Mistakes</legend>
          <div className="mt-1.5 flex flex-wrap gap-1.5">
            {catalogue.map((m) => {
              const on = mistakes.includes(m);
              return (
                <label
                  key={m}
                  className={`inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-2.5 py-1 text-2xs ${
                    on ? "border-warning/60 bg-warning/10 text-warning" : "border-hairline text-ink-muted"
                  }`}
                >
                  <input
                    type="checkbox"
                    className="sr-only"
                    checked={on}
                    onChange={() => setMistakes((l) => (on ? l.filter((x) => x !== m) : [...l, m]))}
                  />
                  {mistakeLabel(m)}
                </label>
              );
            })}
          </div>
        </fieldset>
      </div>
      {problem && <p className="text-2xs text-warning">{problem}</p>}
      {error && <p role="alert" className="text-2xs text-critical">{error}</p>}
      {!ro && (
        <div className="flex items-center gap-3">
          <Button type="submit" variant="primary" disabled={busy || !!problem}>
            {busy ? "Saving…" : data.review ? "Save changes" : "Save review"}
          </Button>
          {saved && <span role="status" className="text-2xs text-good">Saved.</span>}
        </div>
      )}
      <p className="text-2xs text-ink-muted">A note on the trade: its figures, fills and P&amp;L do not change.</p>
      {data.history.length > 1 && (
        <details className="text-2xs text-ink-muted">
          <summary className="cursor-pointer">Earlier versions ({data.history.length - 1})</summary>
          <ul className="mt-2 space-y-1.5">
            {data.history.slice(1).map((h) => (
              <li key={h.version} className="border-l border-hairline pl-2">
                v{h.version} · {h.actor} · {when(h.ts)}
                {h.tags.length > 0 && ` · ${h.tags.join(", ")}`}
                {h.note && <span className="block text-ink-secondary">{h.note}</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </form>
  );
}

/** The tags on a Blotter row. */
export function TagChips({ review }: { review?: Review | null }) {
  if (!review || (!review.tags.length && !review.mistakes.length)) return null;
  return (
    <span className="inline-flex flex-wrap gap-1">
      {review.tags.map((t) => (
        <span key={t} className="rounded-full border border-brand/40 px-1.5 py-px text-[10px] text-brand">
          {t}
        </span>
      ))}
      {review.mistakes.map((m) => (
        <span key={m} className="rounded-full border border-warning/50 px-1.5 py-px text-[10px] text-warning" title="Mistake">
          {mistakeLabel(m)}
        </span>
      ))}
    </span>
  );
}
