"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { ErrorState } from "@/components/Async";
import { Badge, Card, Empty, Skeleton } from "@/components/ui";
import { apiGet } from "@/lib/client-api";
import { istTime } from "@/lib/format";
import {
  appendPage,
  eventsPath,
  groupKey,
  groupSpan,
  lineCount,
  mergeFirstPage,
  SEVERITY_PRESETS,
  TYPE_AREAS,
  windowSlice,
  type JournalFilters,
} from "@/lib/journal";
import { pollWhileVisible } from "@/lib/pollWhileVisible";
import { useLiveFeed } from "@/lib/LiveContext";
import { backstopMs, newestId } from "@/lib/pushed";
import { usePushedTick } from "@/lib/usePushedTick";
import { maskMoneyText } from "@/lib/presentation";
import { errorText } from "@/lib/resource";
import type { EventLevel, EventPage, EventRow } from "@/lib/types";

const LEVEL_STYLE: Record<EventLevel, { dot: string; text: string; label: string }> = {
  debug: { dot: "bg-ink-muted", text: "text-ink-muted", label: "DEBUG" },
  info: { dot: "bg-ink-muted", text: "text-ink-secondary", label: "INFO" },
  ok: { dot: "bg-good", text: "text-ink", label: "OK" },
  warn: { dot: "bg-warning", text: "text-ink", label: "WARN" },
  error: { dot: "bg-critical", text: "text-ink", label: "ERROR" },
  critical: { dot: "bg-critical", text: "text-critical", label: "CRITICAL" },
};

const PAGE = 200;
const ROW_H = 64;          // a row: time, two clamped lines of message, its tags
const MEMBER_H = 28;       // one line of an expanded group
const DETAIL_H = 132;      // an expanded single line: its full text, scrolling inside
const MAX_MEMBERS = 50;
const VIEWPORT = 560;

type Members = { rows: EventRow[] } | { error: string } | "loading";

/**
 * The journal list: filters (severity, type, text, the scope and dates the page owns), cursor paging, repeats
 * collapsed into one row with a count, a windowed list so a 5,000-line day renders a screenful at a time, and
 * groups that open to show their lines.
 */
export function JournalList({
  filters,
  live,
  algoNames,
  canReadRaw,
  title,
  subtitle,
  onQueryChange,
}: {
  filters: JournalFilters;
  /** The filters in force (the page's, plus this list's severity, type and text): for saved views. */
  onQueryChange?: (q: JournalFilters) => void;
  /** Re-read the newest page every 30 s (the range includes today). */
  live: boolean;
  algoNames?: Record<string, string>;
  canReadRaw: boolean;
  title: string;
  subtitle?: string;
}) {
  const [preset, setPreset] = useState<string>(filters.severity?.length ? "custom" : "activity");
  const [area, setArea] = useState<string>(filters.types?.[0] ?? "");
  const [text, setText] = useState(filters.q ?? "");
  const [q, setQ] = useState(filters.q ?? "");
  const [grouped, setGrouped] = useState(true);
  const [raw, setRaw] = useState(false);

  const severity = useMemo(() => {
    if (preset === "custom") return filters.severity;
    return SEVERITY_PRESETS.find((p) => p.id === preset)?.levels ?? undefined;
  }, [preset, filters.severity]);

  const query: JournalFilters = useMemo(
    () => ({ ...filters, severity: severity ?? undefined, types: area ? [area] : undefined, q: q || undefined }),
    [filters, severity, area, q],
  );
  const key = JSON.stringify([query, grouped, raw]);
  useEffect(() => {
    onQueryChange?.(query);
  }, [query, onQueryChange]);

  const [rows, setRows] = useState<EventRow[] | undefined>(undefined);
  const [cursor, setCursor] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [more, setMore] = useState(false);
  const [open, setOpen] = useState<Record<string, boolean>>({});
  const [members, setMembers] = useState<Record<string, Members>>({});
  const seq = useRef(0);
  const { events: pushed, connection } = useLiveFeed();
  const pushTick = usePushedTick(newestId(pushed), 5000);

  const first = useCallback(
    async (replace: boolean) => {
      const mine = ++seq.current;
      try {
        const page = await apiGet<EventPage>(eventsPath(query, { group: grouped, limit: PAGE, raw }));
        if (mine !== seq.current) return;
        setError(null);
        setRows((held) => (replace || held === undefined ? page.events : mergeFirstPage(held, page.events)));
        if (replace) setCursor(page.next_cursor);
      } catch (e) {
        if (mine === seq.current) setError(errorText(e));
      }
    },
    [query, grouped, raw],
  );

  // A new filter: drop what is held (a skeleton, never another filter's lines standing in) and read again.
  useEffect(() => {
    setRows(undefined);
    setCursor(null);
    setError(null);
    setOpen({});
    setMembers({});
    void first(true);
    return () => {
      seq.current++;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  // Today's lines keep coming: re-read the first page (merged) every 30 s while the socket is down, and
  // every 2 minutes as a backstop while it pushes new lines (below). A change of transport keeps what is held.
  const socketLive = connection === "live";
  useEffect(() => {
    if (!live) return;
    return pollWhileVisible(() => void first(false), backstopMs(socketLive ? "live" : "polling", 30_000), false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, live, socketLive]);

  // A line pushed on the live socket: read the first page again (merged, at most every 5 s).
  useEffect(() => {
    if (live && pushTick > 0) void first(false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pushTick]);

  const older = async () => {
    if (!cursor) return;
    setMore(true);
    try {
      const page = await apiGet<EventPage>(eventsPath(query, { group: grouped, limit: PAGE, cursor, raw }));
      setRows((held) => appendPage(held ?? [], page.events));
      setCursor(page.next_cursor);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setMore(false);
    }
  };

  const toggle = async (e: EventRow) => {
    const k = groupKey(e);
    const next = !open[k];
    setOpen((o) => ({ ...o, [k]: next }));
    if (!next || lineCount(e) <= 1 || !e.fp || (members[k] && members[k] !== "loading" && !("error" in members[k]))) return;
    setMembers((m) => ({ ...m, [k]: "loading" }));
    try {
      const day = (e.ts ?? "").slice(0, 10);
      const page = await apiGet<EventPage>(
        eventsPath({ algo: e.algo_id, from: day, to: day, q: query.q }, { fp: e.fp, limit: MAX_MEMBERS, raw }),
      );
      setMembers((m) => ({ ...m, [k]: { rows: page.events } }));
    } catch (err) {
      setMembers((m) => ({ ...m, [k]: { error: errorText(err) } }));
    }
  };

  const heightOf = useCallback(
    (e: EventRow) => {
      const k = groupKey(e);
      if (!open[k]) return ROW_H;
      if (lineCount(e) <= 1) return ROW_H + DETAIL_H;
      const m = members[k];
      const n = m && m !== "loading" && "rows" in m ? Math.max(1, m.rows.length) : 1;
      return ROW_H + n * MEMBER_H + (lineCount(e) > MAX_MEMBERS ? MEMBER_H : 0) + 8;
    },
    [open, members],
  );

  const list = rows ?? [];
  const heights = useMemo(() => list.map(heightOf), [list, heightOf]);
  const [scrollTop, setScrollTop] = useState(0);
  const win = windowSlice(heights, scrollTop, VIEWPORT);
  const lines = list.reduce((n, e) => n + lineCount(e), 0);

  const submit = (ev: FormEvent) => {
    ev.preventDefault();
    setQ(text.trim());
  };

  return (
    <Card
      title={title}
      subtitle={subtitle}
      action={
        rows !== undefined ? (
          // data-e2e: the row count grows with the day, so its width is not part of a snapshot
          <span data-e2e="calendar"><Badge tone="neutral">
            {list.length.toLocaleString("en-IN")} row{list.length === 1 ? "" : "s"}
            {grouped && lines > list.length ? ` · ${lines.toLocaleString("en-IN")} lines` : ""}
            {cursor ? "+" : ""}
          </Badge></span>
        ) : undefined
      }
    >
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap gap-1 rounded-md border border-hairline p-0.5" role="group" aria-label="Severity">
          {SEVERITY_PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              aria-pressed={preset === p.id}
              onClick={() => setPreset(p.id)}
              className={`rounded px-2 py-1 text-2xs font-medium uppercase tracking-[0.1em] transition-colors touch:min-h-[40px] touch:px-3 ${
                preset === p.id ? "bg-brand-dim text-brand" : "text-ink-muted hover:text-ink-secondary"
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>
        <label className="sr-only" htmlFor="journal-type">Event type</label>
        <select
          id="journal-type"
          value={area}
          onChange={(e) => setArea(e.target.value)}
          className="rounded-md border border-hairline bg-surface-raised px-2 py-1.5 text-xs text-ink outline-none focus:border-brand"
        >
          <option value="">Every type</option>
          {TYPE_AREAS.map((a) => (
            <option key={a.id} value={a.id}>{a.label}</option>
          ))}
          {area && !TYPE_AREAS.some((a) => a.id === area) && <option value={area}>{area}</option>}
        </select>
        <form onSubmit={submit} className="flex min-w-0 flex-1 gap-1">
          <label className="sr-only" htmlFor="journal-q">Search the journal</label>
          <input
            id="journal-q"
            type="search"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onBlur={() => setQ(text.trim())}
            placeholder="Search text"
            maxLength={200}
            className="min-w-0 flex-1 rounded-md border border-hairline bg-surface-raised px-2 py-1.5 text-xs text-ink outline-none focus:border-brand"
          />
        </form>
        <label className="flex items-center gap-1.5 text-2xs text-ink-muted">
          <input type="checkbox" checked={grouped} onChange={(e) => setGrouped(e.target.checked)} />
          Collapse repeats
        </label>
        {canReadRaw && (
          <label className="flex items-center gap-1.5 text-2xs text-ink-muted" title="Lines as stored, without the display redaction (owner only)">
            <input type="checkbox" checked={raw} onChange={(e) => setRaw(e.target.checked)} />
            Raw
          </label>
        )}
      </div>

      {rows === undefined && error ? (
        <ErrorState what="the journal" error={error} onRetry={() => void first(true)} />
      ) : rows === undefined ? (
        <Skeleton rows={8} />
      ) : list.length === 0 ? (
        <Empty>Nothing logged for these filters.</Empty>
      ) : (
        <>
          {error && (
            <p role="status" className="mb-2 text-2xs text-warning">
              Could not refresh ({error}); showing the last answer.{" "}
              <button type="button" className="underline underline-offset-2" onClick={() => void first(false)}>
                Retry
              </button>
            </p>
          )}
          <div
            data-e2e="calendar-list"
            className="overflow-y-auto"
            style={{ maxHeight: VIEWPORT }}
            onScroll={(e) => setScrollTop(e.currentTarget.scrollTop)}
          >
            <ol style={{ height: win.total, position: "relative" }}>
              {list.slice(win.start, win.end).map((e, i) => {
                const top = win.offset + heights.slice(win.start, win.start + i).reduce((a, b) => a + b, 0);
                return (
                  <JournalRow
                    key={groupKey(e)}
                    e={e}
                    top={top}
                    height={heights[win.start + i]}
                    open={!!open[groupKey(e)]}
                    members={members[groupKey(e)]}
                    algoNames={algoNames}
                    onToggle={() => void toggle(e)}
                  />
                );
              })}
            </ol>
          </div>
          <div className="mt-3 flex items-center justify-between gap-3 text-2xs text-ink-muted">
            <span>{grouped ? "Repeats of a line within an algorithm's day are one row; open it for each time." : "Every line."}</span>
            {cursor ? (
              <button
                type="button"
                onClick={() => void older()}
                disabled={more}
                className="rounded-md border border-hairline px-3 py-1.5 font-medium uppercase tracking-[0.1em] text-ink hover:bg-surface-raised touch:min-h-[40px]"
              >
                {more ? "Reading…" : "Older"}
              </button>
            ) : (
              <span>End of the range.</span>
            )}
          </div>
        </>
      )}
    </Card>
  );
}

function JournalRow({
  e,
  top,
  height,
  open,
  members,
  algoNames,
  onToggle,
}: {
  e: EventRow;
  top: number;
  height: number;
  open: boolean;
  members: Members | undefined;
  algoNames?: Record<string, string>;
  onToggle: () => void;
}) {
  const style = LEVEL_STYLE[e.level] ?? LEVEL_STYLE.info;
  const n = lineCount(e);
  const span = groupSpan(e, istTime);
  return (
    <li className="absolute inset-x-0 border-b border-hairline" style={{ top, height }}>
      <button
        type="button"
        onClick={onToggle}
        aria-expanded={open}
        className="flex w-full gap-3 py-2 text-left hover:bg-surface-raised/50"
        style={{ height: ROW_H }}
      >
        <span className="w-16 shrink-0 pt-0.5 text-2xs tabular-nums text-ink-muted">{istTime(e.ts)}</span>
        <span className={`mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full ${style.dot}`} aria-hidden="true" />
        <span className="min-w-0 flex-1">
          <span className="sr-only">{style.label}: </span>
          <span className={`line-clamp-2 break-words text-xs leading-snug ${style.text}`} title={e.message}>
            {maskMoneyText(e.message)}
          </span>
          <span className="flex flex-wrap gap-x-2 text-2xs uppercase tracking-[0.1em] text-ink-muted">
            {e.type && <span>{e.type}</span>}
            {algoNames && e.algo_id && <span className="text-brand">{algoNames[e.algo_id] ?? e.algo_id}</span>}
            {e.source !== "engine" && e.source !== "program" && <span>{e.source}</span>}
          </span>
        </span>
        {n > 1 && (
          <span className="shrink-0 pt-0.5 text-right text-2xs tabular-nums text-ink-secondary" title={`${n} identical lines`}>
            {span}
          </span>
        )}
      </button>
      {open && n <= 1 && (
        <div className="overflow-y-auto rounded-md bg-surface-raised px-3 py-2 text-xs leading-relaxed text-ink [overflow-wrap:anywhere]" style={{ height: DETAIL_H - 8 }}>
          {maskMoneyText(e.message)}
          {e.extra ? <span className="mt-1 block text-2xs text-ink-muted">{JSON.stringify(e.extra).slice(0, 600)}</span> : null}
        </div>
      )}
      {open && n > 1 && (
        <ol className="ml-16 border-l border-hairline pl-3">
          {members === undefined || members === "loading" ? (
            <li className="flex items-center" style={{ height: MEMBER_H }}>
              <Skeleton rows={1} className="w-full" />
            </li>
          ) : "error" in members ? (
            <li className="text-2xs text-critical" style={{ height: MEMBER_H }}>Could not read its lines: {members.error}</li>
          ) : (
            <>
              {members.rows.map((m) => (
                <li key={m.id} className="flex items-center gap-3 truncate text-2xs" style={{ height: MEMBER_H }} title={m.message}>
                  <span className="w-14 shrink-0 tabular-nums text-ink-muted">{istTime(m.ts)}</span>
                  <span className="truncate text-ink-secondary">{maskMoneyText(m.message)}</span>
                </li>
              ))}
              {n > MAX_MEMBERS && (
                <li className="text-2xs text-ink-muted" style={{ height: MEMBER_H }}>
                  The newest {MAX_MEMBERS} of {n.toLocaleString("en-IN")}; untick &ldquo;Collapse repeats&rdquo; to page through all.
                </li>
              )}
            </>
          )}
        </ol>
      )}
    </li>
  );
}
