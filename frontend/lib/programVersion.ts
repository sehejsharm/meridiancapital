import type { AlgoVersion } from "@/lib/types";

/**
 * Which version a program says it is. `version` on an upload only counts uploads, and the desk
 * used to print it as "v27" for a file that was v24. The rule is the server's
 * (backend/app/program_version.py), applied here to a file before it is sent; both pass
 * backend/tests/program_versions.json.
 */
export interface ProgramVersion {
  program_version?: string | null;
  program_label?: string | null;
}

const TAG = /(?:^|\s)(?:#+|"""|''')[ \t]*v(\d{1,3}(?:\.\d{1,2})?)(?=[\s:(),;]|\.(?!\d)|$)/gm;
const VERSION = /^VERSION[ \t]*=[ \t]*(["'])([A-Za-z0-9 ._:+#-]{1,40})\1/m;

function compare(a: string, b: string): number {
  const [am, an = "0"] = a.replace(/^v/, "").split(".");
  const [bm, bn = "0"] = b.replace(/^v/, "").split(".");
  return Number(am) - Number(bm) || Number(an) - Number(bn);
}

export function readProgramVersion(source: string): Required<ProgramVersion> {
  const text = source.replace(/\r\n/g, "\n");
  const tags = [...text.matchAll(TAG)].map((m) => m[1]).sort(compare);
  const label = (VERSION.exec(text)?.[2] ?? "").trim().replace(/^config(\d+)-(v.+)$/, "Config #$1 $2");
  return { program_version: tags.length ? `v${tags[tags.length - 1]}` : null, program_label: label || null };
}

type Named = Pick<AlgoVersion, "version"> & ProgramVersion;

/** "v24"; its VERSION line when it has no version notes; "upload 27" when it says nothing
 *  (or the server is too old to tell). */
export function versionName(v: Named): string {
  return v.program_version || v.program_label || `upload ${v.version}`;
}

/** "v24 · upload 27" */
export function versionAndUpload(v: Named): string {
  const name = versionName(v);
  const upload = `upload ${v.version}`;
  return name === upload ? name : `${name} · ${upload}`;
}

/** What the upload form says about the chosen file, before anything is sent. */
export function describeFile(source: string, upload: number, active: Named | null | undefined): string {
  const file = readProgramVersion(source);
  if (!file.program_version && !file.program_label)
    return `This file does not say which version it is, so the desk will call it upload ${upload}.`;
  const both = file.program_version && file.program_label ? ` (${file.program_label})` : "";
  const back =
    file.program_version && active?.program_version && compare(file.program_version, active.program_version) < 0
      ? ` It is older than ${active.program_version}, the one on the desk now: this goes back.`
      : "";
  return `This file is ${file.program_version ?? file.program_label}${both}, kept as upload ${upload}.${back}`;
}
