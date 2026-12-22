"use client";

import { useCallback, useEffect, useState } from "react";

import { Badge, Button, Card, Skeleton } from "@/components/ui";
import { apiGet } from "@/lib/client-api";
import { SIGN_LABEL, inOrder, overall, signText, signTone, type EarlySignsReport } from "@/lib/earlySigns";
import { errorText } from "@/lib/resource";
import { pollWhileVisible } from "@/lib/pollWhileVisible";

/** What would show first if something were going wrong, read by the desk instead of from memory. */
export function EarlySigns() {
  const [data, setData] = useState<EarlySignsReport | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setData(await apiGet<EarlySignsReport>("/reliability/early-signs"));
      setError(null);
    } catch (e) {
      setError(errorText(e));
    }
  }, []);
  useEffect(() => pollWhileVisible(() => void load(), 300_000), [load]);

  const total = data ? overall(data.signs) : null;
  return (
    <Card
      title="Early signs of trouble"
      subtitle="What would show first for each way of losing the account (the risk register). For your decision: none of them stops the program or changes a limit"
      action={total ? <Badge tone={total.tone}>{total.text}</Badge> : undefined}
    >
      {error && (
        <p role="status" className="mb-3 text-xs text-warning">
          {data ? `Could not refresh (${error}); showing the last reading. ` : `Could not read them (${error}). If the server has not been updated yet, they appear after the update. `}
          <Button variant="ghost" onClick={() => void load()}>Retry</Button>
        </p>
      )}
      {!data ? (
        !error && <Skeleton rows={6} />
      ) : (
        <>
          <ul className="divide-y divide-hairline text-xs">
            {inOrder(data.signs).map((s) => (
              <li key={s.id} className="py-3 first:pt-0">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-semibold text-ink">{s.title}</p>
                    <p className={`mt-0.5 break-words tabular-nums ${s.state === "on" ? "text-ink" : "text-ink-secondary"}`}>{signText(s)}</p>
                  </div>
                  <Badge tone={signTone(s)}>{SIGN_LABEL[s.state]}</Badge>
                </div>
                {s.state === "on" && s.do && <p className="mt-1.5 leading-relaxed text-ink-secondary">{s.do}</p>}
                {s.rule && <p className="mt-1 text-2xs text-ink-muted">{s.rule}</p>}
              </li>
            ))}
          </ul>
          <p className="mt-3 text-2xs text-ink-muted">Two causes show nothing the desk can read:</p>
          <ul className="mt-1 space-y-1 text-2xs text-ink-muted">
            {data.not_read.map((t) => <li key={t}>{t}</li>)}
          </ul>
        </>
      )}
    </Card>
  );
}
