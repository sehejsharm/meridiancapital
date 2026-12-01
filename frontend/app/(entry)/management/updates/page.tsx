"use client";

import { useState } from "react";

import { useIsOwner } from "@/components/OwnerAccess";
import { PageHead } from "@/components/management/Frame";
import { LetterForm } from "@/components/management/forms";
import { Blank, BooksMissing, Chip, ErrorLine, Loading, Panel, ReadOnlyNote } from "@/components/management/kit";
import { dayLabel } from "@/lib/format";
import { maskMoneyText } from "@/lib/presentation";
import { fundPaths, readFunds, readLetters } from "@/lib/fund";
import { useFundData } from "@/lib/management";

export default function UpdatesPage() {
  const owner = useIsOwner();
  const letters = useFundData(fundPaths.updates, readLetters);
  const funds = useFundData(fundPaths.funds, readFunds);
  const [open, setOpen] = useState<string | null>(null);
  const fundName = (id: string | null) => (id ? (funds.data?.find((f) => f.id === id)?.name ?? `Fund ${id}`) : "Every investor");

  return (
    <div className="space-y-4 sm:space-y-5">
      <PageHead kicker="Investor relations" title="Letters" sub="Updates investors read in their portal, newest first." actions={owner ? null : <ReadOnlyNote />} />

      {letters.missing ? (
        <BooksMissing />
      ) : (
        <>
          {owner && (
            <Panel title="Write a letter" kicker="Plain text; paragraphs are kept" index={1}>
              <LetterForm funds={funds.data ?? []} onSaved={() => void letters.reload()} />
            </Panel>
          )}
          <Panel title="Published" kicker={letters.data ? `${letters.data.length} letter${letters.data.length === 1 ? "" : "s"}` : undefined} index={2}>
            {!letters.data ? (
              letters.error ? <ErrorLine>{letters.error}</ErrorLine> : <Loading rows={4} />
            ) : !letters.data.length ? (
              <Blank>No letters yet.</Blank>
            ) : (
              <ol className="space-y-2.5">
                {letters.data.map((l, i) => {
                  const expanded = open === l.id;
                  return (
                    <li key={l.id} className="mc-rise rounded-lg border border-hairline" style={{ ["--i" as string]: Math.min(i, 8) }}>
                      <button
                        type="button"
                        onClick={() => setOpen(expanded ? null : l.id)}
                        aria-expanded={expanded}
                        className="flex w-full items-start justify-between gap-3 px-4 py-3 text-left"
                      >
                        <span className="min-w-0">
                          <span className="block text-sm font-semibold text-ink">{l.title}</span>
                          <span className="mt-1 flex flex-wrap items-center gap-1.5 text-[0.625rem] text-ink-muted">
                            <span className="tabular-nums">{dayLabel(l.date)}</span>
                            <Chip>{fundName(l.fundId)}</Chip>
                            {l.author && <span>by {l.author}</span>}
                          </span>
                        </span>
                        <span className={`mt-1 shrink-0 text-ink-muted transition-transform ${expanded ? "rotate-180" : ""}`} aria-hidden="true">
                          ▾
                        </span>
                      </button>
                      {expanded ? (
                        <div className="border-t border-hairline px-4 py-3 text-xs leading-relaxed text-ink-secondary [white-space:pre-wrap]">{maskMoneyText(l.body)}</div>
                      ) : (
                        <p className="line-clamp-2 px-4 pb-3 text-xs text-ink-muted">{maskMoneyText(l.body)}</p>
                      )}
                    </li>
                  );
                })}
              </ol>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}
