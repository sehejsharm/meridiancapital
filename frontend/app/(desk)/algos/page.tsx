"use client";

import Link from "next/link";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { ModeBadge } from "@/components/AlgoCard";
import { GateReport } from "@/components/GateReport";
import { useIsOwner } from "@/components/OwnerAccess";
import { Badge, Breakable, Button, Card, Empty, Skeleton } from "@/components/ui";
import { apiDelete, apiGet, apiPost } from "@/lib/client-api";
import { gateText, gateTone } from "@/lib/gate";
import { fetchAlgos } from "@/lib/algos";
import { pickedAlgo } from "@/lib/algoSelection";
import { istDateTime } from "@/lib/format";
import { describeFile, readProgramVersion, versionAndUpload, versionName } from "@/lib/programVersion";
import type { Algo, AlgoList, GateCheck, GateReport as Report } from "@/lib/types";

/** The id the control plane gives a name — the same rule as its slugify. */
function slugOf(name: string): string {
  const slug = name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return slug.slice(0, 40) || "algo";
}

/** The count of the next upload. What the file calls itself is read from the file (lib/programVersion). */
function nextUpload(algo: Algo): number {
  return Math.max(0, ...algo.versions.map((v) => v.version), algo.active?.version ?? 0) + 1;
}

/** What the gate checks, as listed before anything was uploaded: a check, without a result. */
type CatalogueCheck = Pick<GateCheck, "key" | "title" | "spec" | "critical">;

interface UploadResult {
  ok: boolean;
  algo_id: string;
  version: number;
  program_version?: string | null;
  program_label?: string | null;
  passed: boolean;
  report: Report;
  mode: "paper" | "live";
  next: string;
}

export default function AlgosPage() {
  // Uploading, updating and removing code are the owner's (the server refuses anyone else).
  const owner = useIsOwner();
  const [data, setData] = useState<AlgoList | null>(null);
  const [catalogue, setCatalogue] = useState<CatalogueCheck[] | null>(null);
  const [name, setName] = useState("");
  // "" uploads a new algorithm; an id uploads a new version of that one,
  // whatever the file is called — a browser saving "file (4).py" used to turn
  // an update into a new algorithm with no history.
  const [target, setTarget] = useState("");
  const [source, setSource] = useState("");
  const [busy, setBusy] = useState(false);
  const [removing, setRemoving] = useState<string | null>(null);
  const [result, setResult] = useState<UploadResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const fileInput = useRef<HTMLInputElement | null>(null);
  const uploadCard = useRef<HTMLDivElement | null>(null);
  const resultCard = useRef<HTMLDivElement | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await fetchAlgos());
    } catch (e) {
      setError(e instanceof Error ? e.message : "could not load algorithms");
    }
  }, []);

  useEffect(() => {
    const update = new URLSearchParams(window.location.search).get("update");
    if (update) {
      setTarget(update);
      uploadCard.current?.scrollIntoView({ block: "start" });
    }
  }, []);

  // The report lands below the form; bring it into view once it does.
  useEffect(() => {
    if (result) resultCard.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [result]);

  useEffect(() => {
    void load();
    void apiGet<{ checks: CatalogueCheck[] }>("/algos/gate-catalogue")
      .then((c) => setCatalogue(c.checks))
      .catch(() => setCatalogue(null));
  }, [load]);

  const updatable = (data?.algos ?? []).filter((a) => a.kind !== "builtin");
  const updating = updatable.find((a) => a.id === target) ?? null;

  // New algorithms are added on the algorithm picker (/operator); here the form
  // only ever updates one, aimed by default at the algorithm this desk has open.
  useEffect(() => {
    if (updating || !updatable.length) return;
    const picked = pickedAlgo();
    setTarget(updatable.some((a) => a.id === picked) ? picked! : updatable[0].id);
  }, [updating, updatable]);
  const sameName = !updating && name.trim() ? updatable.find((a) => a.id === slugOf(name)) ?? null : null;

  const fileVersion = useMemo(() => {
    const v = readProgramVersion(source);
    return v.program_version ?? v.program_label;
  }, [source]);

  const submit = useCallback(async () => {
    if ((!updating && !name.trim()) || !source.trim()) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const out = await apiPost<UploadResult>(
        "/algos",
        updating ? { name: updating.name, algo_id: updating.id, source } : { name, source },
      );
      setResult({ ...readProgramVersion(source), ...out });
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "upload failed");
    } finally {
      setBusy(false);
    }
  }, [name, source, load, updating]);

  const remove = useCallback(
    async (algoId: string) => {
      setBusy(true);
      setError(null);
      try {
        await apiDelete(`/algos/${algoId}`);
        setRemoving(null);
        await load();
      } catch (e) {
        setError(e instanceof Error ? e.message : `could not remove ${algoId}`);
      } finally {
        setBusy(false);
      }
    },
    [load],
  );

  const onFile = useCallback(async (file: File) => {
    setSource(await file.text());
    if (!target && !name.trim()) setName(file.name.replace(/\.py$/i, ""));
    // The same file can be chosen again after an edit.
    if (fileInput.current) fileInput.current.value = "";
    uploadCard.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, [name, target]);

  // "Update code" on a row: aim the form at that algorithm and open the file
  // picker in the same tap, so the file's own name can never decide where it goes.
  const updateCode = useCallback((algoId: string) => {
    setTarget(algoId);
    setSource("");
    setResult(null);
    setError(null);
    fileInput.current?.click();
    uploadCard.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }, []);

  return (
    <div className="space-y-5">
      <div className="rounded-lg border border-hairline bg-surface-raised px-4 py-3 text-xs text-ink-secondary">
        <strong className="font-semibold text-ink">Your code, your call.</strong> Upload a strategy
        module and the engine trades it, after the checks on the right (advisory — nothing is
        blocked). Upload a complete trading program — one that logs in and places its own orders —
        and it runs exactly as written, started with <code className="text-ink">--paper</code> or{" "}
        <code className="text-ink">--live</code>. You pick paper or real money when you start it.
      </div>

      {error && (
        <div role="alert" className="rounded-lg border border-critical/40 bg-critical/10 px-4 py-3 text-xs text-critical">
          {error}
        </div>
      )}

      <Card title="Registered algorithms" subtitle={data ? `${data.algos.length} in the registry` : "Reading the registry…"}>
        {!data ? (
          <Skeleton rows={3} />
        ) : !data.algos.length ? (
          <Empty>Nothing registered yet.</Empty>
        ) : (
          <>
          {/* Phones: one card per algorithm, every action in reach of a thumb.
              A table scrolled sideways puts Remove off the edge of the screen. */}
          <ul className="divide-y divide-hairline lg:hidden">
            {data.algos.map((a) => (
              <li key={a.id} className="py-3 first:pt-0 last:pb-0">
                <div className="flex items-start justify-between gap-3">
                  <Link href={`/algos/${a.id}`} className="min-w-0 flex-1">
                    <span className="block text-sm font-medium text-ink [overflow-wrap:anywhere]"><Breakable text={a.name} /></span>
                    <span className="mt-0.5 block text-2xs text-ink-muted">
                      {a.kind} · {a.active ? versionName(a.active) : "no version"} ·{" "}
                      {istDateTime(a.created_ts)}
                    </span>
                  </Link>
                  <Badge tone={a.runtime.running ? "good" : "neutral"} dot={a.runtime.running}>
                    {a.runtime.running ? "running" : "stopped"}
                  </Badge>
                </div>
                <div className="mt-2.5 flex flex-wrap items-center gap-2">
                  <ModeBadge algo={a} />
                  {a.gate.status !== "none" && (
                    <Badge tone={gateTone(a.gate.status)}>
                      {gateText(a.gate.status, a.runtime_kind)}
                    </Badge>
                  )}
                  <span className="ml-auto flex gap-2">
                    {owner && a.kind !== "builtin" && removing !== a.id && (
                      <Button disabled={busy} onClick={() => updateCode(a.id)}>
                        Update code
                      </Button>
                    )}
                    {a.kind === "builtin" || !owner ? null : removing === a.id ? (
                      <>
                        <Button variant="danger" disabled={busy} onClick={() => void remove(a.id)}>
                          {a.runtime.running ? "Stop + remove" : "Remove"}
                        </Button>
                        <Button variant="ghost" disabled={busy} onClick={() => setRemoving(null)}>
                          Keep
                        </Button>
                      </>
                    ) : (
                      <Button variant="ghost" disabled={busy} onClick={() => setRemoving(a.id)}>
                        Remove
                      </Button>
                    )}
                  </span>
                </div>
              </li>
            ))}
          </ul>

          <div className="hidden lg:block">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-hairline text-left text-2xs uppercase tracking-[0.12em] text-ink-muted">
                  <th className="py-2 pr-3 font-medium">Name</th>
                  <th className="hidden py-2 pr-3 font-medium xl:table-cell">Kind</th>
                  <th className="py-2 pr-3 font-medium">Trading</th>
                  <th className="py-2 pr-3 font-medium">Ver.</th>
                  <th className="py-2 pr-3 font-medium">Gate</th>
                  <th className="py-2 pr-3 font-medium">State</th>
                  <th className="py-2 font-medium sr-only">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-hairline">
                {data.algos.map((a) => (
                  <tr key={a.id}>
                    <td className="py-2.5 pr-3">
                      <Link href={`/algos/${a.id}`} className="font-medium text-ink [overflow-wrap:anywhere] hover:text-brand">
                        {a.name}
                      </Link>
                      <div className="text-2xs text-ink-muted">{istDateTime(a.created_ts)}</div>
                    </td>
                    <td className="hidden py-2.5 pr-3 text-ink-secondary xl:table-cell">{a.kind}</td>
                    <td className="py-2.5 pr-3">
                      <ModeBadge algo={a} />
                    </td>
                    <td className="py-2.5 pr-3 tabular-nums text-ink-secondary">
                      {a.active ? versionName(a.active) : "—"}
                    </td>
                    <td className="py-2.5 pr-3">
                      <Badge
                        tone={
                          a.gate.status === "passed"
                            ? "good"
                            : a.gate.status === "failed"
                              ? "warning"
                              : "neutral"
                        }
                      >
                        {a.gate.status === "none" && a.runtime_kind !== "program" ? "—" : gateText(a.gate.status, a.runtime_kind)}
                      </Badge>
                    </td>
                    <td className="py-2.5 pr-3">
                      <Badge tone={a.runtime.running ? "good" : "neutral"} dot={a.runtime.running}>
                        {a.runtime.running ? "running" : "stopped"}
                      </Badge>
                    </td>
                    <td className="py-2.5 text-right">
                      {a.kind === "builtin" || !owner ? null : removing === a.id ? (
                        <span className="inline-flex gap-1.5 whitespace-nowrap">
                          <Button variant="danger" disabled={busy} onClick={() => void remove(a.id)}>
                            {a.runtime.running ? "Stop and remove" : "Remove"}
                          </Button>
                          <Button variant="ghost" disabled={busy} onClick={() => setRemoving(null)}>
                            Keep
                          </Button>
                        </span>
                      ) : (
                        <span className="inline-flex gap-1.5 whitespace-nowrap">
                          <Button disabled={busy} onClick={() => updateCode(a.id)}>
                            Update code
                          </Button>
                          <Button variant="ghost" disabled={busy} onClick={() => setRemoving(a.id)}>
                            Remove
                          </Button>
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          </>
        )}
      </Card>

      <div className="grid grid-cols-1 gap-5 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <div ref={uploadCard} className="scroll-mt-20">
        {!owner ? (
          <Card title="Uploading code" subtitle="The owner's">
            <p className="text-xs text-ink-secondary">
              Only the owner uploads or replaces an algorithm&apos;s code. You can start and stop algorithms on paper.
            </p>
          </Card>
        ) : (
        <Card
          title={updating ? `Update ${updating.name}` : "Upload an algorithm"}
          subtitle={
            updating
              ? `On the desk now: ${updating.active ? versionAndUpload(updating.active) : "no code"}`
              : "Paste a strategy module, or choose a .py file"
          }
        >
          <div className="space-y-3">
            <label className="block text-2xs uppercase tracking-[0.14em] text-ink-muted">
              Upload as
              <select
                value={target}
                onChange={(e) => setTarget(e.target.value)}
                className="mt-1.5 block w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs normal-case tracking-normal text-ink outline-none focus:border-brand"
              >
                {updatable.map((a) => (
                  <option key={a.id} value={a.id}>
                    A new version of {a.name}
                  </option>
                ))}
              </select>
            </label>
            {!updating && (
              <p className="text-2xs leading-relaxed text-ink-muted">
                To add a new algorithm, use{" "}
                <Link href="/operator" className="text-brand underline underline-offset-4">
                  the algorithm picker
                </Link>
                .
              </p>
            )}
            <p className="text-2xs leading-relaxed text-ink-muted">
              {updating
                ? `Replaces ${updating.name}'s code with this file. Its trades, reports, journal and the program's saved state are all kept. Uploading switches off its automatic start, so press Start afterwards${
                    updating.runtime.running ? " — it is running now, and keeps running its current code until you stop it and start it again" : ""
                  }.`
                : sameName
                  ? `An algorithm called ${sameName.name} already exists: this upload becomes its upload ${nextUpload(sameName)} and keeps its history.`
                  : "Creates a new algorithm with its own, empty history."}
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <input
                ref={fileInput}
                type="file"
                accept=".py,text/x-python"
                className="hidden"
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) void onFile(f);
                }}
              />
              <Button onClick={() => fileInput.current?.click()} disabled={busy}>
                Choose file
              </Button>
            </div>

            <textarea
              aria-label="Strategy source"
              value={source}
              onChange={(e) => setSource(e.target.value)}
              spellCheck={false}
              placeholder={"NAME = \"My strategy\"\n\ndef signal(closes): ...\ndef target_strike(spot, right): ...\ndef effective_stop(peak_gain): ...\ndef size_position(equity, premium): ...\ndef guards(): ..."}
              className="h-72 w-full resize-y rounded-md border border-hairline bg-surface-raised p-3 font-mono text-2xs leading-relaxed text-ink outline-none focus:border-brand"
            />


            {updating && source.trim() && (
              <p role="status" className="text-xs text-ink">
                {describeFile(source, nextUpload(updating), updating.active)}
              </p>
            )}

            <div className="flex flex-wrap items-center justify-between gap-3">
              <span className="text-2xs text-ink-muted">
                {new Blob([source]).size.toLocaleString()} bytes
              </span>
              <Button variant="primary" onClick={submit} disabled={busy || !updating || !source.trim()}>
                {busy
                  ? "Uploading…"
                  : updating
                    ? `Upload ${fileVersion ?? "this file"} to ${updating.name}`
                    : "Upload and run the gate"}
              </Button>
            </div>
          </div>
        </Card>
        )}
        </div>

        <Card
          title="What the gate checks"
          subtitle={catalogue ? `${catalogue.length} checks, every upload` : "loading…"}
        >
          {!catalogue ? (
            <Empty>Catalogue unavailable.</Empty>
          ) : (
            <ul className="-my-1 divide-y divide-hairline">
              {catalogue.map((c) => (
                <li key={c.key} className="py-2">
                  <p className="text-xs text-ink">{c.title}</p>
                  <p className="mt-0.5 text-2xs italic text-ink-muted">{c.spec}</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {result && (
        <div ref={resultCard} className="scroll-mt-20">
        <Card
          title={`Gate result — ${versionAndUpload(result)}`}
          subtitle={result.next}
          action={<Badge tone={result.passed ? "good" : "critical"}>{result.passed ? "accepted" : "rejected"}</Badge>}
        >
          <GateReport report={result.report} />
        </Card>
        </div>
      )}

    </div>
  );
}
