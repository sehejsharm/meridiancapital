"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { use, useCallback, useEffect, useState } from "react";

import { ModeBadge } from "@/components/AlgoCard";
import { useIsOwner } from "@/components/OwnerAccess";
import { GateReport } from "@/components/GateReport";
import { RemoveAlgoDialog } from "@/components/RemoveAlgoDialog";
import { RunModeDialog } from "@/components/RunModeDialog";
import { ShadowPanel } from "@/components/ShadowPanel";
import { Badge, Button, Card, Empty, Field } from "@/components/ui";
import { apiGet, apiPost } from "@/lib/client-api";
import { fetchAlgo } from "@/lib/algos";
import { angelLoginText } from "@/lib/angelLogin";
import { useLiveFeed } from "@/lib/LiveContext";
import { istDateTime } from "@/lib/format";
import { gateText } from "@/lib/gate";
import { versionAndUpload, versionName } from "@/lib/programVersion";
import { noSale, staysDown, stopState } from "@/lib/stopState";
import { switchPlan } from "@/lib/switchLive";
import type { Algo, GateReport as Report } from "@/lib/types";
import { pollWhileVisible } from "@/lib/pollWhileVisible";

// The version diff is the owner's, at the foot of the page: its code loads when it is shown.
const CodeDiff = dynamic(() => import("@/components/CodeDiff").then((m) => m.CodeDiff));

type Notice = { tone: "good" | "critical"; text: string } | null;


export default function AlgoDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { status } = useLiveFeed();
  // Code, versions, real money and removal are the owner's; an operator runs it on paper.
  const owner = useIsOwner();
  const [algo, setAlgo] = useState<Algo | null>(null);
  const [notice, setNotice] = useState<Notice>(null);
  const [busy, setBusy] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [asking, setAsking] = useState(false);
  const [removing, setRemoving] = useState(false);
  // Its page has nothing left to show once it is removed; polling on would only read "not found".
  const [removed, setRemoved] = useState<string | null>(null);
  const [openReport, setOpenReport] = useState<number | null>(null);
  const [reports, setReports] = useState<Record<number, Report>>({});

  const load = useCallback(async () => {
    try {
      setAlgo(await fetchAlgo(id));
    } catch (e) {
      setNotice({ tone: "critical", text: e instanceof Error ? e.message : "not found" });
    }
  }, [id]);

  useEffect(() => (removed ? undefined : pollWhileVisible(() => void load(), 8000)), [load, removed]);

  const act = useCallback(
    async (fn: () => Promise<unknown>, success: string) => {
      setBusy(true);
      setNotice(null);
      try {
        const unsold = noSale(await fn());
        setNotice(unsold ? { tone: "critical", text: unsold } : { tone: "good", text: success });
        await load();
      } catch (e) {
        setNotice({ tone: "critical", text: e instanceof Error ? e.message : "failed" });
      } finally {
        setBusy(false);
      }
    },
    [load],
  );

  /** Answer from the run dialog, which only Start opens. */
  const pickMode = useCallback(
    async (mode: "paper" | "live") => {
      setAsking(false);
      await act(
        () => apiPost(`/algos/${id}/start`, { mode }),
        mode === "live" ? "Started on real money." : "Started on paper.",
      );
    },
    [act, id],
  );
  const [confirmingLive, setConfirmingLive] = useState(false);

  const showReport = useCallback(
    async (versionId: number) => {
      if (openReport === versionId) {
        setOpenReport(null);
        return;
      }
      setOpenReport(versionId);
      if (reports[versionId]) return;
      try {
        const v = await apiGet<{ gate_report: string | null }>(
          `/algos/${id}/versions/${versionId}`,
        );
        if (v.gate_report) {
          setReports((r) => ({ ...r, [versionId]: JSON.parse(v.gate_report!) as Report }));
        }
      } catch {
        /* the row still shows its status */
      }
    },
    [id, openReport, reports],
  );

  if (removed) {
    return (
      <div className="space-y-4">
        <div role="status" className="rounded-lg border border-good/40 bg-good/10 px-4 py-3 text-xs text-good">
          {removed}
        </div>
        <Link href="/algos" className="inline-block text-xs text-brand hover:underline">
          The algorithms that are left
        </Link>
      </div>
    );
  }
  if (!algo) {
    return notice ? (
      <div className="rounded-lg border border-critical/40 bg-critical/10 px-4 py-3 text-xs text-critical">
        {notice.text}
      </div>
    ) : (
      <p className="text-xs text-ink-muted">Loading…</p>
    );
  }

  const running = algo.runtime.running;
  // The mode of the run in progress; when stopped, the mode an armed algorithm
  // will be started in at the open.
  const liveNow = running && algo.runtime.mode === "live";
  const autoLive = algo.mode === "live";
  const automationOff = status?.schedule ? !status.schedule.enabled : false;
  const down = staysDown(algo, status?.schedule?.max_restarts_per_session);

  return (
    <div className="space-y-5">
      <RunModeDialog
        name={algo.name}
        open={asking}
        busy={busy}
        onPick={(mode) => void pickMode(mode)}
        onCancel={() => setAsking(false)}
      />
      <RemoveAlgoDialog
        algo={removing ? algo : null}
        onClose={() => setRemoving(false)}
        onRemoved={(text) => {
          setRemoving(false);
          setRemoved(text);
        }}
      />

      {notice && (
        <div
          role="status"
          className={`rounded-lg border px-4 py-3 text-xs ${
            notice.tone === "good"
              ? "border-good/40 bg-good/10 text-good"
              : "border-critical/40 bg-critical/10 text-critical"
          }`}
        >
          {notice.text}
        </div>
      )}

      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h1 className="truncate text-lg font-semibold text-ink">{algo.name}</h1>
          <p className="mt-0.5 text-2xs text-ink-muted">
            {algo.kind === "builtin" ? "Built-in build" : `uploaded · ${algo.id}`}
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <ModeBadge algo={algo} />
          {running && <Badge tone="neutral">pid {algo.runtime.pid}</Badge>}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card title="Control">
          <dl className="divide-y divide-hairline">
            <Field
              label="Trading"
              value={
                !running
                  ? "Off — you pick paper or real money when you start it"
                  : liveNow
                    ? "Real money — orders go to Angel One"
                    : "Paper — simulated, no orders"
              }
              mono={false}
            />
            <Field label="Active version" value={algo.active ? versionAndUpload(algo.active) : "none"} />
            {algo.paper_first && (
              <Field
                label="Full paper sessions, this version"
                value={`${algo.paper_first.paper_sessions} of ${algo.paper_first.required}${algo.paper_first.live_days ? ` · real money on ${algo.paper_first.live_days} day${algo.paper_first.live_days === 1 ? "" : "s"}` : ""}`}
              />
            )}
            <Field label="Gate" value={gateText(algo.gate.status, algo.runtime_kind)} />
            {angelLoginText(algo.angel_login) && (
              <Field label="Angel login" value={angelLoginText(algo.angel_login)} mono={false} />
            )}
          </dl>

          {(() => {
            // Real money is trading on another algorithm: move it here in one step.
            const plan = switchPlan(status?.fleet?.algos, id, algo.name);
            if (!plan || !owner) return null;
            return switching ? (
              <div role="alertdialog" aria-label="Confirm the switch" className="mt-4 rounded-md border border-critical/50 bg-critical/10 p-3">
                <p className="text-xs text-ink">{plan.confirm}</p>
                {algo.paper_first?.warning && (
                  <p className="mt-2 text-xs font-semibold text-warning">{algo.paper_first.warning}</p>
                )}
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button
                    variant="danger"
                    disabled={busy}
                    onClick={() => {
                      setSwitching(false);
                      void act(() => apiPost(`/algos/${id}/switch`, { confirm: true }), "Real money moved here.");
                    }}
                  >
                    Stop {plan.from.map((a) => a.name).join(", ")} and start this on real money
                  </Button>
                  <Button variant="ghost" disabled={busy} onClick={() => setSwitching(false)}>
                    Cancel
                  </Button>
                </div>
              </div>
            ) : (
              <div className="mt-4">
                <Button variant="default" disabled={busy} onClick={() => setSwitching(true)}>
                  {plan.button}
                </Button>
              </div>
            );
          })()}

          <div className="mt-4 flex flex-wrap gap-2">
            {running ? (
              <Button
                variant="danger"
                disabled={busy || stopState(algo.runtime, Date.now() / 1000).waiting}
                onClick={() => act(() => apiPost(`/algos/${id}/stop`), "Stopped.")}
              >
                {stopState(algo.runtime, Date.now() / 1000).label}
              </Button>
            ) : (
              <Button variant="primary" disabled={busy} onClick={() => setAsking(true)}>
                Start
              </Button>
            )}
            {stopState(algo.runtime, Date.now() / 1000).note && (
              <p role="status" className="basis-full text-2xs text-warning">
                {stopState(algo.runtime, Date.now() / 1000).note}
              </p>
            )}
            {owner && algo.kind !== "builtin" && (
              <Link
                href={`/algos?update=${encodeURIComponent(id)}`}
                className="inline-flex items-center rounded-md border border-hairline px-3 py-2 text-2xs font-semibold uppercase tracking-[0.12em] text-ink hover:border-brand hover:text-brand"
              >
                Upload a new version
              </Link>
            )}
            {owner && algo.kind !== "builtin" && (
              <Button variant="ghost" disabled={busy} onClick={() => setRemoving(true)}>
                Remove
              </Button>
            )}
          </div>
        </Card>

        <Card title="Daily auto-start" subtitle="Starting it arms it; stopping it disarms it">
          {running ? (
            <p className="text-xs text-ink-secondary">
              Running on{" "}
              <strong className={liveNow ? "text-critical" : "text-ink"}>
                {liveNow ? "real money" : "paper"}
              </strong>
              . It keeps that mode until it stops, then starts itself at 09:05 on every trading
              day in the same mode until you press Stop.
            </p>
          ) : algo.enabled ? (
            <>
              {automationOff && (
                <p className="mb-3 rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-2xs text-warning">
                  Automation is switched off on the Controls page, so this will not start itself
                  until you arm it there.
                </p>
              )}
              {down ? (
                <p className="text-xs text-critical">
                  It ended with an error (exit {algo.runtime.last_exit_code}) and is not started again by
                  itself, today or any other day, until you press Start. Look in Angel for an open trade first.
                </p>
              ) : (
                <p className="text-xs text-ink-secondary">
                  Armed. It starts itself at 09:05 on the next trading day on{" "}
                  <strong className={autoLive ? "text-critical" : "text-ink"}>
                    {autoLive ? "real money" : "paper"}
                  </strong>
                  .
                </p>
              )}
              {owner && (
              <div className="mt-4 flex flex-wrap gap-2">
                {autoLive ? (
                  <Button
                    disabled={busy}
                    onClick={() =>
                      act(() => apiPost(`/algos/${id}/mode`, { mode: "paper" }), "It will start on paper.")
                    }
                  >
                    Start it on paper instead
                  </Button>
                ) : (
                  <>
                    <Button
                      variant="danger"
                      disabled={busy || !!algo.shadow_of}
                      onClick={() => {
                        if (!confirmingLive) {
                          setConfirmingLive(true);
                          return;
                        }
                        setConfirmingLive(false);
                        void act(
                          () => apiPost(`/algos/${id}/mode`, { mode: "live" }),
                          "It will start on real money.",
                        );
                      }}
                    >
                      {confirmingLive ? "Tap again: real money at the open" : "Start it on real money instead"}
                    </Button>
                    {confirmingLive && (
                      <Button variant="ghost" disabled={busy} onClick={() => setConfirmingLive(false)}>
                        Cancel
                      </Button>
                    )}
                  </>
                )}
              </div>
              )}
            </>
          ) : (
            <p className="text-xs text-ink-secondary">
              Off. Press Start and pick paper or real money; from then on it starts itself at 09:05
              on every trading day in that mode, until you press Stop.
            </p>
          )}
        </Card>
      </div>

      {owner && !algo.shadow_of && <ShadowPanel algoId={id} />}

      <Card title="Versions" subtitle="Every upload, with the verdict it received">
        {!algo.versions.length ? (
          <Empty>No uploaded versions — this is the built-in build.</Empty>
        ) : (
          <ul className="divide-y divide-hairline">
            {algo.versions.map((v) => (
              <li key={v.id} className="py-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="min-w-0">
                    <p className="text-xs font-medium text-ink">
                      {versionName(v)}
                      {algo.active_version === v.id && (
                        <span className="ml-2 text-2xs uppercase tracking-[0.1em] text-brand">active</span>
                      )}
                    </p>
                    <p className="mt-0.5 text-2xs text-ink-muted">
                      {v.program_version && v.program_label ? `${v.program_label} · ` : ""}
                      {v.program_version || v.program_label ? `upload ${v.version} · ` : ""}
                      {istDateTime(v.created_ts)} · {v.uploaded_by ?? "unknown"} ·{" "}
                      <span className="font-mono">{v.sha256.slice(0, 12)}</span>
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <Badge
                      tone={
                        v.status === "passed" ? "good" : v.status === "failed" ? "warning" : "neutral"
                      }
                    >
                      {v.status}
                    </Badge>
                    {v.gate_report && (
                      <Button variant="ghost" onClick={() => void showReport(v.id)}>
                        {openReport === v.id ? "Hide report" : "Report"}
                      </Button>
                    )}
                    {owner && algo.active_version !== v.id && (
                      <Button
                        disabled={busy || running}
                        onClick={() =>
                          act(
                            () => apiPost(`/algos/${id}/activate`, { version_id: v.id }),
                            `Activated ${versionName(v)}.`,
                          )
                        }
                      >
                        Activate
                      </Button>
                    )}
                  </div>
                </div>
                {openReport === v.id && reports[v.id] && (
                  <div className="mt-3">
                    <GateReport report={reports[v.id]} />
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
      </Card>

      {owner && algo.versions.length >= 2 && <CodeDiff key={algo.versions[0]?.id} algoId={id} versions={algo.versions} />}
    </div>
  );
}
