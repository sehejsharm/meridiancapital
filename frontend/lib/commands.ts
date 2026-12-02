/** The command palette's entries and matching (pure, so it is tested). */
export interface Command {
  id: string;
  label: string;
  hint: string;
  href: string;
  keywords?: string;
  /** Only offered to this role: the server refuses the action to anyone else. */
  role?: "owner";
}

export type Role = "owner" | "operator" | null;

export function baseCommands(todayIso: string): Command[] {
  return [
    { id: "deck", label: "Deck", hint: "Go to", href: "/desk" },
    { id: "today", label: "Today", hint: "The day on one phone screen", href: "/today", keywords: "phone pnl position stop" },
    { id: "plan", label: "Pre-market checklist", hint: "Before 09:15, and the week ahead", href: "/plan", keywords: "checklist week planner holidays expiry margin calendar" },
    { id: "alerts", label: "Alert centre", hint: "Every alert, with acknowledgement", href: "/alerts", keywords: "alerts ack acknowledge errors warnings notifications" },
    { id: "metrics", label: "Desk metrics", hint: "Go to", href: "/metrics", keywords: "delta greeks alpha beta trail sharpe vix pcr" },
    { id: "algos", label: "Algorithms", hint: "Go to", href: "/algos" },
    { id: "trades", label: "Blotter", hint: "Go to", href: "/trades", keywords: "trades notes tags review" },
    { id: "reports", label: "Reports", hint: "Go to", href: "/reports" },
    { id: "analytics", label: "Analytics", hint: "Go to", href: "/analytics", keywords: "stats heatmap kelly monte carlo" },
    { id: "journal-today", label: "Today's journal", hint: todayIso, href: "/journal", keywords: "log events" },
    { id: "replay", label: "Session replay", hint: "Go to", href: "/replay", keywords: "post-mortem chart past day" },
    { id: "reliability", label: "Reliability", hint: "Go to", href: "/reliability", keywords: "errors crashes uptime" },
    { id: "strategy", label: "Strategy", hint: "Go to", href: "/strategy", keywords: "parameters config" },
    { id: "controls", label: "Controls", hint: "Halt, flatten, automation", href: "/controls", keywords: "halt flatten kill automation" },
    { id: "nuke", label: "Emergency stop…", hint: "Opens Controls — the button is there", href: "/controls", keywords: "stop everything nuke" },
    { id: "shortcuts", label: "Keyboard shortcuts", hint: "Press ? anywhere", href: "#shortcuts", keywords: "keys help hotkeys" },
    // The owner's own: uploads, risk settings and accounts are refused to an operator by the server.
    { id: "upload", label: "Upload an algorithm…", hint: "Opens Algorithms; asks your password", href: "/algos", keywords: "new code program version", role: "owner" },
    { id: "tune", label: "Change strategy settings…", hint: "Opens Strategy; asks your password", href: "/strategy", keywords: "tuning parameters", role: "owner" },
    { id: "exit-settings", label: "Exit settings…", hint: "Opens Controls; asks your password", href: "/controls", keywords: "stop trail exit rules", role: "owner" },
    { id: "operators", label: "Operators", hint: "Add, rename, disable", href: "/admin", keywords: "accounts users people", role: "owner" },
  ];
}

/** Start or stop an algorithm is one keystroke away on its page — never fired from a search box. */
export function algoCommands(algos: { id: string; name: string; running: boolean }[]): Command[] {
  return algos.map((a) => ({
    id: `algo-${a.id}`,
    label: `${a.running ? "Stop" : "Start"} ${a.name}…`,
    hint: "Opens its page; you confirm there",
    href: `/algos/${encodeURIComponent(a.id)}`,
    keywords: a.id,
  }));
}

/**
 * What this account may be offered. While the role is not known yet, only what every
 * account can do: an owner-only entry never shows to an operator, even for a moment.
 */
export function forRole<T extends { role?: "owner" }>(all: T[], role: Role): T[] {
  return all.filter((c) => !c.role || c.role === role);
}

/** Every word typed must appear in the label, hint or keywords; earlier label matches rank first. */
export function matchCommands(all: Command[], query: string): Command[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (!words.length) return all;
  return all
    .map((c) => {
      const hay = `${c.label} ${c.hint} ${c.keywords ?? ""}`.toLowerCase();
      if (!words.every((w) => hay.includes(w))) return null;
      return { c, rank: c.label.toLowerCase().indexOf(words[0]) };
    })
    .filter((x): x is { c: Command; rank: number } => x !== null)
    .sort((a, b) => (a.rank < 0 ? 99 : a.rank) - (b.rank < 0 ? 99 : b.rank))
    .map((x) => x.c);
}
