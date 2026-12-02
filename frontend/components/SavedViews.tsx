"use client";

import { useCallback, useEffect, useState } from "react";

import { apiDelete, apiGet, apiPost } from "@/lib/client-api";
import { errorText } from "@/lib/resource";
import { compact, matchingView, type SavedView, type ViewFilters, type ViewPage } from "@/lib/savedViews";

/**
 * Saved views for a page's filters, kept on the server per operator (yours only; the owner's
 * are the owner's). Picking one applies its filters; saving under an existing name replaces it.
 */
export function SavedViews({
  page,
  current,
  onApply,
}: {
  page: ViewPage;
  current: Record<string, unknown>;
  onApply: (filters: ViewFilters) => void;
}) {
  const [views, setViews] = useState<SavedView[] | null>(null);
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const r = await apiGet<{ views: SavedView[] }>(`/views?page=${page}`);
      setViews(r.views);
    } catch (e) {
      // A server from before saved views answers 404: the control simply stays empty.
      setViews([]);
      if (!(e instanceof Error && e.message === "Not Found")) setError(errorText(e));
    }
  }, [page]);

  useEffect(() => {
    void load();
  }, [load]);

  const selected = views ? matchingView(views, current) : null;

  const save = async () => {
    const n = name.trim();
    if (!n) return;
    setBusy(true);
    setError(null);
    try {
      await apiPost("/views", { page, name: n, filters: compact(current) });
      setNaming(false);
      setName("");
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const remove = async (v: SavedView) => {
    setBusy(true);
    setError(null);
    try {
      await apiDelete(`/views/${v.id}`);
      await load();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const id = `saved-views-${page}`;
  return (
    <div className="flex flex-wrap items-end gap-2">
      <label className="flex min-w-0 flex-col gap-1" htmlFor={id}>
        <span className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Saved views</span>
        <select
          id={id}
          value={selected ? String(selected.id) : ""}
          onChange={(e) => {
            const v = views?.find((x) => String(x.id) === e.target.value);
            if (v) onApply(v.filters);
          }}
          className="max-w-[16rem] rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs text-ink outline-none focus:border-brand"
        >
          <option value="">{views === null ? "Loading…" : views.length ? "Choose a view…" : "None saved yet"}</option>
          {(views ?? []).map((v) => (
            <option key={v.id} value={String(v.id)}>
              {v.name}
            </option>
          ))}
        </select>
      </label>
      {naming ? (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          <input
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={40}
            aria-label="Name for this view"
            placeholder="Name this view"
            className="w-40 rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs text-ink outline-none focus:border-brand"
          />
          <button type="submit" disabled={busy || !name.trim()} className="rounded-md border border-brand/60 px-3 py-2 text-2xs font-semibold uppercase tracking-[0.1em] text-brand disabled:opacity-40">
            Save
          </button>
          <button type="button" onClick={() => setNaming(false)} className="px-2 py-2 text-2xs uppercase tracking-[0.1em] text-ink-muted hover:text-ink">
            Cancel
          </button>
        </form>
      ) : (
        <button
          type="button"
          onClick={() => {
            setName(selected?.name ?? "");
            setNaming(true);
          }}
          className="rounded-md border border-hairline px-3 py-2 text-2xs font-semibold uppercase tracking-[0.1em] text-ink-secondary hover:border-brand/50 hover:text-ink"
        >
          Save view
        </button>
      )}
      {selected && !naming && (
        <button
          type="button"
          disabled={busy}
          onClick={() => void remove(selected)}
          className="px-2 py-2 text-2xs uppercase tracking-[0.1em] text-ink-muted hover:text-critical disabled:opacity-40"
        >
          Delete “{selected.name}”
        </button>
      )}
      {error && <p role="alert" className="basis-full text-2xs text-critical">{error}</p>}
    </div>
  );
}
