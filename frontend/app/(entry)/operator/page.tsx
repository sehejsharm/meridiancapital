"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { AddAlgorithm } from "@/components/AddAlgorithm";
import { usePresentation } from "@/components/Presentation";
import { Badge, Button, Skeleton } from "@/components/ui";
import { adminError, fetchMe } from "@/lib/admin";
import { chooseAlgo, pickAlgo, pickedAlgo } from "@/lib/algoSelection";
import { fetchAlgos } from "@/lib/algos";
import type { Me } from "@/lib/audit";
import { apiPatch } from "@/lib/client-api";
import { sensitive } from "@/lib/presentation";
import { versionName } from "@/lib/programVersion";
import type { Algo } from "@/lib/types";

/**
 * The algorithm picker: the first page after sign-in. Each algorithm is a card;
 * choosing one remembers it (the meridian_algo cookie) and opens the desk. New
 * algorithms are added here and only here. Owners also reach Admin from here.
 */
export default function OperatorPage() {
  const router = useRouter();
  const [algos, setAlgos] = useState<Algo[] | null>(null);
  const [me, setMe] = useState<(Me & { legacy?: boolean }) | null>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const list = (await fetchAlgos()).algos;
      setAlgos(list);
      // One algorithm: it is the choice, so remember it without asking.
      const choice = chooseAlgo(list, pickedAlgo());
      if (choice.auto && choice.id) pickAlgo(choice.id);
      setPicked(choice.id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "could not load the algorithms");
    }
  }, []);

  useEffect(() => {
    void load();
    fetchMe()
      .then(setMe)
      .catch(() => setMe(null));
  }, [load]);

  const open = useCallback(
    (id: string) => {
      pickAlgo(id);
      setPicked(id);
      // No splash on a route change (lib/splash.ts): the desk shows its skeletons while it loads.
      router.push("/desk");
    },
    [router],
  );

  const owner = me ? me.role === "owner" : false;

  return (
    <div className="space-y-8">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div className="min-w-0">
          <p className="text-2xs font-semibold uppercase tracking-[0.24em] text-brand">
            {me ? `Signed in as ${me.display_name}` : "Operator"}
          </p>
          <h1 className="mt-2 text-3xl font-light tracking-[0.04em] text-ink sm:text-4xl">Choose an algorithm</h1>
          <p className="mt-1.5 text-xs text-ink-secondary">The desk opens on the one you pick. You can switch back here at any time.</p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {me && (
            <Link
              href="/admin"
              className="inline-flex min-h-[40px] items-center rounded-md border border-hairline bg-surface-raised px-3 text-xs font-semibold uppercase tracking-[0.1em] text-ink transition-colors hover:border-brand/50"
            >
              {owner ? "Admin" : "Activity log"}
            </Link>
          )}
          {/* Adding code is the owner's: the server refuses an operator's upload. */}
          {owner && (
            <Button variant="primary" onClick={() => setAdding((v) => !v)}>
              {adding ? "Close" : "+ Add algorithm"}
            </Button>
          )}
        </div>
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-critical/40 bg-critical/10 px-4 py-3 text-xs text-critical">
          {error}
        </div>
      )}

      {owner && adding && (
        <AddAlgorithm
          existing={algos ?? []}
          onAdded={() => void load()}
          onClose={() => setAdding(false)}
        />
      )}

      {!algos ? (
        error ? null : <Skeleton rows={4} className="rounded-xl border border-hairline bg-surface p-5" />
      ) : !algos.length ? (
        <div className="rounded-xl border border-dashed border-hairline bg-surface/60 px-6 py-12 text-center">
          <p className="text-sm text-ink">No algorithms yet.</p>
          <p className="mt-1.5 text-xs text-ink-muted">Add one to open its desk.</p>
        </div>
      ) : (
        <ul className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {algos.map((a) => (
            <li key={a.id}>
              <AlgoChoice
                algo={a}
                selected={picked === a.id}
                editing={editing === a.id}
                onOpen={() => open(a.id)}
                onEdit={() => setEditing(editing === a.id ? null : a.id)}
                onSaved={() => {
                  setEditing(null);
                  void load();
                }}
              />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function AlgoChoice({
  algo,
  selected,
  editing,
  onOpen,
  onEdit,
  onSaved,
}: {
  algo: Algo;
  selected: boolean;
  editing: boolean;
  onOpen: () => void;
  onEdit: () => void;
  onSaved: () => void;
}) {
  const running = algo.runtime.running;
  const live = running ? algo.runtime.mode === "live" : algo.mode === "live";
  const title = algo.display_name || algo.name;
  const label = algo.angel_account_label;
  // Editing would show the account label in the field: not while presenting.
  const { on: presenting } = usePresentation();

  return (
    <div
      className={`group relative flex h-full flex-col overflow-hidden rounded-xl border bg-surface/90 backdrop-blur transition-all duration-300 ${
        selected ? "border-brand/70" : "border-hairline hover:border-brand/50"
      }`}
    >
      <span
        className={`pointer-events-none absolute inset-x-0 top-0 h-px rule-gold transition-opacity duration-300 ${
          selected ? "opacity-100" : "opacity-0 group-hover:opacity-100"
        }`}
        aria-hidden="true"
      />
      <button type="button" onClick={onOpen} className="flex flex-1 flex-col p-5 text-left focus-visible:outline-none">
        <span className="flex items-start justify-between gap-3">
          <span className="min-w-0">
            <span className="block text-lg font-semibold text-ink [overflow-wrap:anywhere]">{title}</span>
            {title !== algo.name && (
              <span className="mt-0.5 block font-mono text-2xs text-ink-muted [overflow-wrap:anywhere]">{algo.name}</span>
            )}
          </span>
          {selected && <Badge tone="brand">Selected</Badge>}
        </span>

        <span className="mt-4 flex flex-wrap items-center gap-2">
          <Badge tone={running ? (live ? "critical" : "good") : "neutral"} dot={running} glow={running && live}>
            {running ? "Running" : "Stopped"}
          </Badge>
          <Badge tone={live ? "warning" : "neutral"} dashed={!running}>
            {live ? "Live" : "Paper"}
          </Badge>
        </span>

        <dl className="mt-5 grid grid-cols-2 gap-3 text-xs">
          <div>
            <dt className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Version</dt>
            <dd className="mt-0.5 tabular-nums text-ink">{algo.active ? versionName(algo.active) : "—"}</dd>
          </div>
          <div className="min-w-0">
            <dt className="text-2xs uppercase tracking-[0.12em] text-ink-muted">Angel account</dt>
            <dd className="mt-0.5 truncate text-ink">{label ? sensitive(label) : "—"}</dd>
          </div>
        </dl>

        <span className="mt-6 inline-flex items-center gap-2 text-2xs font-semibold uppercase tracking-[0.16em] text-brand">
          Open the desk
          <span className="transition-transform duration-300 group-hover:translate-x-1" aria-hidden="true">
            →
          </span>
        </span>
      </button>

      {!presenting && (
      <div className="border-t border-hairline px-5 py-2.5">
        <button
          type="button"
          onClick={onEdit}
          className="inline-flex min-h-[36px] items-center text-2xs uppercase tracking-[0.12em] text-ink-muted transition-colors hover:text-brand"
        >
          {editing ? "Cancel" : "Rename · account label"}
        </button>
        {editing && <EditAlgo algo={algo} onSaved={onSaved} />}
      </div>
      )}
    </div>
  );
}

function EditAlgo({ algo, onSaved }: { algo: Algo; onSaved: () => void }) {
  const [displayName, setDisplayName] = useState(algo.display_name || algo.name);
  const [label, setLabel] = useState(algo.angel_account_label ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      await apiPatch(`/algos/${encodeURIComponent(algo.id)}`, {
        display_name: displayName.trim(),
        angel_account_label: label.trim(),
      });
      onSaved();
    } catch (e) {
      setError(adminError(e, "renaming algorithms"));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form
      className="space-y-2.5 pb-2 pt-1"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      <label className="block text-2xs uppercase tracking-[0.12em] text-ink-muted">
        Display name
        <input
          value={displayName}
          onChange={(e) => setDisplayName(e.target.value)}
          maxLength={80}
          className="mt-1 block w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs normal-case tracking-normal text-ink outline-none focus:border-brand"
        />
      </label>
      <label className="block text-2xs uppercase tracking-[0.12em] text-ink-muted">
        Angel account label
        <input
          value={label}
          onChange={(e) => setLabel(e.target.value)}
          maxLength={80}
          placeholder="e.g. Main account"
          className="mt-1 block w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs normal-case tracking-normal text-ink outline-none focus:border-brand"
        />
      </label>
      {error && (
        <p role="alert" className="text-2xs text-critical">
          {error}
        </p>
      )}
      <Button type="submit" variant="primary" disabled={busy || !displayName.trim()}>
        {busy ? "Saving…" : "Save"}
      </Button>
    </form>
  );
}
