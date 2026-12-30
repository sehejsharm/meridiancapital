"use client";

import { useCallback, useRef, useState } from "react";

import { GateReport } from "@/components/GateReport";
import { Badge, Button, Card } from "@/components/ui";
import { apiPost } from "@/lib/client-api";
import { readProgramVersion, versionName } from "@/lib/programVersion";
import type { Algo, GateReport as Report } from "@/lib/types";

/** The id the control plane gives a name — the same rule as its slugify. */
function slugOf(name: string): string {
  const slug = name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "");
  return slug.slice(0, 40) || "algo";
}

interface UploadResult {
  ok: boolean;
  algo_id: string;
  version: number;
  passed: boolean;
  report: Report;
  mode: "paper" | "live";
  next: string;
  changes?: string[];
}

/**
 * A new algorithm: a name, its program file, and the gate's report. The same
 * upload the Algorithms page makes (POST /algos), kept here so new algorithms
 * are only ever added from the picker; new versions are uploaded inside the desk.
 */
export function AddAlgorithm({
  existing,
  onAdded,
  onClose,
}: {
  existing: Algo[];
  onAdded: (algoId: string) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState("");
  const [source, setSource] = useState("");
  const [fileName, setFileName] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<UploadResult | null>(null);
  const fileInput = useRef<HTMLInputElement | null>(null);

  const clash = name.trim() ? existing.find((a) => a.id === slugOf(name)) ?? null : null;

  const onFile = useCallback(
    async (file: File) => {
      setSource(await file.text());
      setFileName(file.name);
      if (!name.trim()) setName(file.name.replace(/\.py$/i, ""));
      if (fileInput.current) fileInput.current.value = "";
    },
    [name],
  );

  const submit = useCallback(async () => {
    if (!name.trim() || !source.trim()) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const out = await apiPost<UploadResult>("/algos", { name: name.trim(), source });
      setResult(out);
      onAdded(out.algo_id);
    } catch (e) {
      setError(e instanceof Error ? e.message : "upload failed");
    } finally {
      setBusy(false);
    }
  }, [name, source, onAdded]);

  return (
    <Card
      title="Add an algorithm"
      subtitle="A name and its program file. The gate's checks run on every upload (advisory — nothing is blocked)."
      action={
        <Button variant="ghost" onClick={onClose}>
          Close
        </Button>
      }
    >
      <div className="space-y-3">
        <label className="block text-2xs uppercase tracking-[0.14em] text-ink-muted">
          Name
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Ganesh Kavach"
            maxLength={80}
            className="mt-1.5 block w-full rounded-md border border-hairline bg-surface-raised px-3 py-2 text-xs normal-case tracking-normal text-ink outline-none focus:border-brand"
          />
        </label>
        {clash && (
          <p className="rounded-md border border-warning/40 bg-warning/10 px-3 py-2 text-2xs text-warning">
            {clash.display_name || clash.name} already exists under this name: the upload would become its next
            version, not a new algorithm. Pick another name, or update it from inside its desk.
          </p>
        )}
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
            Choose program file
          </Button>
          <span className="min-w-0 break-all text-2xs text-ink-muted">
            {fileName ? `${fileName} · ${new Blob([source]).size.toLocaleString()} bytes` : "No file chosen — or paste it below"}
          </span>
        </div>
        <textarea
          aria-label="Program source"
          value={source}
          onChange={(e) => setSource(e.target.value)}
          spellCheck={false}
          placeholder="Paste the program, or choose its .py file"
          className="h-48 w-full resize-y rounded-md border border-hairline bg-surface-raised p-3 font-mono text-2xs leading-relaxed text-ink outline-none focus:border-brand"
        />
        {error && (
          <p role="alert" className="rounded-md border border-critical/40 bg-critical/10 px-3 py-2 text-xs text-critical">
            {error}
          </p>
        )}
        <div className="flex justify-end">
          <Button variant="primary" onClick={() => void submit()} disabled={busy || !name.trim() || !source.trim() || !!clash}>
            {busy ? "Uploading…" : "Upload and run the gate"}
          </Button>
        </div>

        {result && (
          <div className="space-y-3 border-t border-hairline pt-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs text-ink">
                Gate result — {versionName({ ...readProgramVersion(source), ...result })} of <span className="font-semibold">{result.algo_id}</span>
              </p>
              <Badge tone={result.passed ? "good" : "critical"}>{result.passed ? "accepted" : "rejected"}</Badge>
            </div>
            {result.next && <p className="text-2xs text-ink-muted">{result.next}</p>}
            {result.changes && result.changes.length > 0 && (
              <ul className="list-disc space-y-1 pl-5 text-2xs text-ink-secondary">
                {result.changes.map((c) => (
                  <li key={c}>{c}</li>
                ))}
              </ul>
            )}
            <GateReport report={result.report} />
          </div>
        )}
      </div>
    </Card>
  );
}
