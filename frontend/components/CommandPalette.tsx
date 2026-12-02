"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";

import { useIsOwner } from "@/components/OwnerAccess";
import { fetchAlgos } from "@/lib/algos";
import { algoCommands, baseCommands, forRole, matchCommands, type Command } from "@/lib/commands";
import { isTypingTarget, keyLabel, pressKey, shortcutsFor, type SeqState } from "@/lib/shortcuts";

function istToday(): string {
  return new Date(Date.now() + 5.5 * 3600 * 1000).toISOString().slice(0, 10);
}

const HELP_HREF = "#shortcuts";

/**
 * Ctrl+K / ⌘K: jump anywhere on the desk. Starting or stopping an algorithm
 * opens its page, where the confirmation is — a search box is too easy to
 * fat-finger for anything that moves money.
 *
 * Also the desk's keyboard shortcuts (lib/shortcuts.ts): "g" then a letter opens a page,
 * "?" lists them. Both lists follow the account's role: the owner's own actions are not
 * offered to an operator.
 */
export function CommandPalette() {
  const router = useRouter();
  const role = useIsOwner() ? "owner" : "operator";
  const [open, setOpen] = useState(false);
  const [help, setHelp] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  const [algos, setAlgos] = useState<{ id: string; name: string; running: boolean }[]>([]);
  const input = useRef<HTMLInputElement | null>(null);
  const seq = useRef<SeqState>({ keys: [], at: 0 });
  const opened = open || help;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setHelp(false);
        setOpen((v) => !v);
        return;
      }
      if (e.key === "Escape") {
        setOpen(false);
        setHelp(false);
        return;
      }
      if (opened || e.defaultPrevented || e.repeat || isTypingTarget(e.target as HTMLElement | null)) return;
      const r = pressKey(seq.current, e, Date.now(), role);
      seq.current = r.state;
      if (r.help) {
        e.preventDefault();
        setHelp(true);
      } else if (r.go) {
        e.preventDefault();
        router.push(r.go.href);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [opened, role, router]);

  useEffect(() => {
    if (!open) return;
    setQuery("");
    setActive(0);
    setTimeout(() => input.current?.focus(), 0);
    void fetchAlgos()
      .then((l) => setAlgos(l.algos.map((a) => ({ id: a.id, name: a.name, running: a.runtime.running }))))
      .catch(() => setAlgos([]));
  }, [open]);

  const items = useMemo(
    () => matchCommands(forRole([...baseCommands(istToday()), ...algoCommands(algos)], role), query),
    [algos, query, role],
  );

  const go = (c: Command | undefined) => {
    if (!c) return;
    setOpen(false);
    if (c.href === HELP_HREF) setHelp(true);
    else router.push(c.href);
  };

  if (help) return <ShortcutHelp role={role} onClose={() => setHelp(false)} />;
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 px-4 pt-[12vh]" onClick={() => setOpen(false)}>
      <div
        role="dialog"
        aria-label="Command palette"
        className="w-full max-w-lg overflow-hidden rounded-lg border border-brand/40 bg-surface shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <input
          ref={input}
          value={query}
          onChange={(e) => {
            setQuery(e.target.value);
            setActive(0);
          }}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setActive((i) => Math.min(items.length - 1, i + 1));
            } else if (e.key === "ArrowUp") {
              e.preventDefault();
              setActive((i) => Math.max(0, i - 1));
            } else if (e.key === "Enter") {
              go(items[active]);
            }
          }}
          placeholder="Go to a page or an algorithm…"
          aria-label="Search the desk"
          className="w-full border-b border-hairline bg-transparent px-4 py-3 text-sm text-ink outline-none placeholder:text-ink-muted"
        />
        <ul className="max-h-80 overflow-y-auto py-1" role="listbox">
          {items.length === 0 && <li className="px-4 py-3 text-xs text-ink-muted">Nothing matches.</li>}
          {items.map((c, i) => (
            <li key={c.id} role="option" aria-selected={i === active}>
              <button
                type="button"
                onMouseEnter={() => setActive(i)}
                onClick={() => go(c)}
                className={`flex w-full items-baseline justify-between gap-3 px-4 py-2 text-left text-xs ${
                  i === active ? "bg-brand-dim text-brand" : "text-ink"
                }`}
              >
                <span>{c.label}</span>
                <span className="truncate text-2xs text-ink-muted">{c.hint}</span>
              </button>
            </li>
          ))}
        </ul>
        <div className="border-t border-hairline px-4 py-2 text-2xs text-ink-muted">
          ↑↓ to move · Enter to open · Esc to close · ? for keyboard shortcuts
        </div>
      </div>
    </div>
  );
}

function Kbd({ children }: { children: string }) {
  return (
    <kbd className="inline-flex min-w-[1.5rem] items-center justify-center rounded border border-hairline bg-surface-raised px-1.5 py-0.5 font-mono text-2xs text-ink">
      {children}
    </kbd>
  );
}

/** "?": every shortcut this account can use. Keys only navigate; nothing here moves money. */
function ShortcutHelp({ role, onClose }: { role: "owner" | "operator"; onClose: () => void }) {
  const close = useRef<HTMLButtonElement | null>(null);
  useEffect(() => {
    close.current?.focus();
  }, []);
  const list = shortcutsFor(role);
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 px-4 pt-[8vh]" onClick={onClose}>
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="shortcut-help-title"
        className="w-full max-w-lg rounded-lg border border-brand/40 bg-surface p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-4">
          <h2 id="shortcut-help-title" className="text-gold text-2xs font-semibold uppercase tracking-[0.2em]">
            Keyboard shortcuts
          </h2>
          <button ref={close} type="button" onClick={onClose} className="text-2xs uppercase tracking-[0.12em] text-ink-muted hover:text-ink">
            Close
          </button>
        </div>
        <p className="mt-2 text-xs text-ink-secondary">
          Type them anywhere on the desk outside a text box. They only open pages: starting, stopping, halting or
          selling is always a button you confirm.
        </p>
        <dl className="mt-4 grid grid-cols-1 gap-x-6 gap-y-1.5 text-xs sm:grid-cols-2">
          <div className="flex items-center justify-between gap-3">
            <dt className="text-ink-secondary">Search the desk</dt>
            <dd className="flex gap-1"><Kbd>Ctrl/⌘</Kbd><Kbd>K</Kbd></dd>
          </div>
          <div className="flex items-center justify-between gap-3">
            <dt className="text-ink-secondary">This list</dt>
            <dd><Kbd>?</Kbd></dd>
          </div>
          <div className="flex items-center justify-between gap-3">
            <dt className="text-ink-secondary">Close a dialog</dt>
            <dd><Kbd>Esc</Kbd></dd>
          </div>
          {list.map((s) => (
            <div key={s.href} className="flex items-center justify-between gap-3" title={keyLabel(s.keys)}>
              <dt className="text-ink-secondary">{s.label}</dt>
              <dd className="flex shrink-0 gap-1">
                {s.keys.map((k, i) => (
                  <Kbd key={i}>{k}</Kbd>
                ))}
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}
