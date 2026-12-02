"use client";

import { useState } from "react";

import { useIsOwner } from "@/components/OwnerAccess";
import { Button } from "@/components/ui";
import { PageHead } from "@/components/management/Frame";
import { LetterForm } from "@/components/management/forms";
import { Blank, BooksMissing, Chip, ErrorLine, Loading, Panel, ReadOnlyNote } from "@/components/management/kit";
import { apiDelete, apiPost } from "@/lib/client-api";
import { dayLabel } from "@/lib/format";
import { maskMoneyText } from "@/lib/presentation";
import { LETTER_STATUS_LABEL, fundPaths, readFunds, readInvestors, readLetters, type Letter } from "@/lib/fund";
import { useAction, useFundData, useMgmtRole } from "@/lib/management";

const STATUS_TONE: Record<Letter["status"], "neutral" | "brand" | "good" | "warning"> = {
  draft: "neutral",
  pending_approval: "warning",
  published: "good",
  unpublished: "neutral",
};

/**
 * Letters to investors: written as drafts (to everyone, one fund's investors or one investor),
 * sent for compliance approval, published only when someone other than the author approves,
 * withdrawn (unpublished) and edited again, or deleted with a reason.
 */
export default function UpdatesPage() {
  const owner = useIsOwner();
  const role = useMgmtRole();
  const canWrite = role ? role.can.has("letters") : owner;
  const canApprove = role ? role.can.has("letters_approve") : owner;
  const me = role?.subject.toLowerCase() ?? null;
  const letters = useFundData(fundPaths.updates, readLetters);
  const funds = useFundData(fundPaths.funds, readFunds);
  const investors = useFundData(fundPaths.investors, readInvestors);
  const [open, setOpen] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const act = useAction();
  const target = (l: Letter) =>
    l.investorId
      ? `Only ${investors.data?.find((i) => i.id === l.investorId)?.name ?? `investor ${l.investorId}`}`
      : l.fundId
        ? `${funds.data?.find((f) => f.id === l.fundId)?.name ?? `Fund ${l.fundId}`} investors`
        : "Every investor";
  const run = (what: string, call: () => Promise<unknown>) =>
    void act.run(what, call).then((r) => {
      if (r !== null) void letters.reload();
    });
  const groups: [string, Letter[]][] = [
    ["Awaiting compliance approval", (letters.data ?? []).filter((l) => l.status === "pending_approval")],
    ["Drafts and withdrawn", (letters.data ?? []).filter((l) => l.status === "draft" || l.status === "unpublished")],
    ["Published", (letters.data ?? []).filter((l) => l.status === "published")],
  ];

  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead kicker="Investor relations" title="Letters" sub="Drafts, compliance approval, and what investors read in their portal." actions={canWrite ? null : <ReadOnlyNote />} />

      {letters.missing ? (
        <BooksMissing />
      ) : (
        <>
          {canWrite && (
            <Panel title="Write a letter" kicker="Plain text; paragraphs are kept. Drafts are kept in this tab if the session ends." index={1}>
              <LetterForm funds={funds.data ?? []} investors={(investors.data ?? []).filter((i) => !i.isTest)} onSaved={() => void letters.reload()} />
            </Panel>
          )}
          <ErrorLine>{act.error}</ErrorLine>
          {groups.map(([title, rows], gi) => (
            <Panel key={title} title={title} kicker={letters.data ? `${rows.length} letter${rows.length === 1 ? "" : "s"}` : undefined} index={gi + 2}>
              {!letters.data ? (
                letters.error ? <ErrorLine>{letters.error}</ErrorLine> : <Loading rows={3} />
              ) : !rows.length ? (
                <Blank>{gi === 2 ? "No letters published yet." : "None."}</Blank>
              ) : (
                <ol className="space-y-2.5">
                  {rows.map((l) => {
                    const expanded = open === l.id;
                    const mine = me !== null && [l.author, l.editor].some((a) => a?.toLowerCase() === me);
                    if (editing === l.id) {
                      return (
                        <li key={l.id} className="rounded-lg border border-brand/40 p-3">
                          <LetterForm funds={funds.data ?? []} investors={(investors.data ?? []).filter((i) => !i.isTest)} letter={l}
                            onCancel={() => setEditing(null)} onSaved={() => { setEditing(null); void letters.reload(); }} />
                        </li>
                      );
                    }
                    return (
                      <li key={l.id} className="rounded-lg border border-hairline">
                        <button type="button" onClick={() => setOpen(expanded ? null : l.id)} aria-expanded={expanded}
                          className="flex w-full items-start justify-between gap-3 px-4 py-3 text-left">
                          <span className="min-w-0">
                            <span className="block text-sm font-semibold text-ink">{l.title}</span>
                            <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[0.625rem] text-ink-muted">
                              <span className="tabular-nums">{dayLabel(l.date)}</span>
                              <Chip tone={STATUS_TONE[l.status]}>{LETTER_STATUS_LABEL[l.status]}</Chip>
                              <Chip>{target(l)}</Chip>
                              {l.author && <span>by {l.author}</span>}
                              {l.editor && l.editor !== l.author && <span>· edited by {l.editor}</span>}
                              {l.approvedBy && <span>· approved by {l.approvedBy}</span>}
                            </span>
                          </span>
                          <span className={`mt-1 shrink-0 text-ink-muted transition-transform ${expanded ? "rotate-180" : ""}`} aria-hidden="true">▾</span>
                        </button>
                        {expanded ? (
                          <div className="border-t border-hairline px-4 py-3 text-xs leading-relaxed text-ink-secondary [white-space:pre-wrap]">{maskMoneyText(l.body)}</div>
                        ) : (
                          <p className="line-clamp-2 px-4 pb-3 text-xs text-ink-muted">{maskMoneyText(l.body)}</p>
                        )}
                        {canWrite && (
                          <div className="flex flex-wrap gap-2 border-t border-hairline/60 px-4 py-2.5">
                            {(l.status === "draft" || l.status === "unpublished") && (
                              <>
                                <Button onClick={() => setEditing(l.id)}>Edit</Button>
                                <Button onClick={() => run("sending for approval", () => apiPost(fundPaths.letterAction(l.id, "submit")))}>Send for approval</Button>
                                <Button variant="danger" onClick={() => {
                                  const reason = window.prompt(`Delete "${l.title}"? Give a reason (kept in the audit trail):`);
                                  if (reason && reason.trim().length >= 3) run("deleting the letter", () => apiDelete(fundPaths.letter(l.id), { reason }));
                                }}>Delete</Button>
                              </>
                            )}
                            {l.status === "pending_approval" && canApprove && (
                              <Button variant="primary" disabled={mine} onClick={() => run("the approval", () => apiPost(fundPaths.letterAction(l.id, "approve")))}>
                                {mine ? "Approval needs someone else" : "Approve and publish"}
                              </Button>
                            )}
                            {(l.status === "published" || l.status === "pending_approval") && (
                              <Button onClick={() => {
                                if (window.confirm(l.status === "published" ? `Withdraw "${l.title}" from the portal?` : `Take "${l.title}" back from approval?`)) {
                                  run("withdrawing the letter", () => apiPost(fundPaths.letterAction(l.id, "unpublish")));
                                }
                              }}>{l.status === "published" ? "Unpublish" : "Withdraw"}</Button>
                            )}
                          </div>
                        )}
                      </li>
                    );
                  })}
                </ol>
              )}
            </Panel>
          ))}
        </>
      )}
    </div>
  );
}
