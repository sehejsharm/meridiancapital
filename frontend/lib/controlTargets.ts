import type { FleetAlgo } from "@/lib/types";

/** The built-in engine's id (backend app/supervisor.py DEFAULT_ALGO). */
export const BUILTIN_ID = "gk50k";

/**
 * What each in-session control does to each engine.
 *
 * The built-in engine reads a command queue: Halt, Resume, Clear weekly kill
 * and Flatten act on it within seconds and it keeps running. An uploaded
 * program reads no commands; what reaches it is Ctrl-C, on which it sells any
 * open position through its own exit path and exits. So for a program
 * (the operator's choice, 7 Nov 2026):
 *   Flatten - stops it: it sells what it holds and stays off for today.
 *   Halt    - stops it, only while it is confirmed flat.
 *   Resume  - starts it again (asks paper or real money).
 *   Clear weekly kill - not available.
 * Both stops keep it armed for the next session.
 *
 * A program from v13 also reads the desk's control file. For it:
 *   Halt    - no new entries, for today or until Resume; it keeps running and manages an open trade.
 *   Resume  - while it runs: allows entries again. While it does not: starts it.
 *
 * Every control names the algorithm it is for (``algoId``), the built-in too: a control that names
 * none is refused by the API once the built-in is retired.
 */
export interface ControlTarget {
  algoId: string;
  name: string;
  kind: "builtin" | "uploaded";
  running: boolean;
  mode: "paper" | "live";
  pid: number | null;
  /** Reads the desk's control file. null: the API does not say (an older one). */
  controlFile: boolean | null;
  /** Taking no new entries, on the desk's order. */
  entriesHalted: boolean | null; // null: the server does not say (one that ran on the VM before 22 Dec 2026)
  /** What Resume does now: allow entries in the running program, start a stopped one, or nothing. */
  resumes: "entries" | "start" | null;
  halt: string;
  flatten: string;
  resume: string;
  clearWeek: string | null; // null: not available
}

/** The built-in, whatever word the API uses for the process: one that ran on the VM before 22 Dec 2026
 * answers "program" or "engine" here, and every program was taken for the built-in. */
function isBuiltin(a: FleetAlgo): boolean {
  return a.kind === "builtin" || a.algo_id === BUILTIN_ID;
}

const HALT_BY_FILE = "No new entries today, or until Resume. It keeps running and still manages an open trade.";
const HALT_BY_STOP = "Stops it for the rest of today — only while it is flat (holding, use Flatten). Stays armed for the next session.";

export function controlTargets(algos: FleetAlgo[] | undefined): ControlTarget[] {
  return (algos ?? []).map((a): ControlTarget => {
    const same = { algoId: a.algo_id, name: a.name, running: a.running, mode: a.mode, pid: a.pid };
    const file = a.control_file ?? null;
    return isBuiltin(a)
      ? {
          ...same, kind: "builtin", controlFile: false, entriesHalted: false, resumes: a.running ? "entries" : null,
          halt: "No new entries today; it keeps managing any open trade.",
          flatten: "Sends a market exit for the open position and halts further entries.",
          resume: "Re-arms entries.",
          clearWeek: "Clears the weekly kill so it can trade again this week.",
        }
      : {
          ...same, kind: "uploaded", controlFile: file, entriesHalted: a.entries_halted ?? null,
          resumes: !a.running ? "start" : file === false ? null : "entries",
          halt: file ? HALT_BY_FILE : file === false ? HALT_BY_STOP
            : "No new entries. A program that reads the desk's control file (v13 and later) keeps running; an older one is stopped, only while it is flat.",
          flatten: "Stops it with Ctrl-C: it sells any open position on its way out and stays off for today. Stays armed for the next session.",
          resume: a.running && file !== false
            ? "Allows entries again after a Halt; its own kill switches still apply."
            : "Starts it again; you choose paper or real money.",
          clearWeek: null,
        };
  });
}

/** The engine the controls should open on: one trading real money, else one running, else the built-in. */
export function defaultTarget(targets: ControlTarget[]): string | null {
  const pick =
    targets.find((t) => t.running && t.mode === "live") ??
    targets.find((t) => t.running) ??
    targets.find((t) => t.kind === "builtin") ??
    targets[0];
  return pick?.algoId ?? null;
}

/** "Applies to" line for the in-session controls. */
export function appliesTo(t: ControlTarget | undefined): string {
  if (!t) return "Applies to: —";
  const state = !t.running ? "not running" : t.mode === "live" ? "running on real money" : "running on paper";
  return `Applies to: ${t.name} (${t.kind === "builtin" ? "built-in engine" : "uploaded program"}) — ${state}`;
}
