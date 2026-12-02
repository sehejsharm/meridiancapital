/**
 * Trade notes, tags and the post-trade review (pure, so it is tested). The server
 * (app/trade_reviews.py) applies the same rules and is the one that decides; these keep the
 * form honest before it asks. Annotations only: nothing here touches a trade's figures.
 */

export interface TradeReview {
  trade_id: number;
  note: string;
  tags: string[];
  followed_plan: boolean | null;
  exit_per_rules: boolean | null;
  mistakes: string[];
  author: string;
  created_ts: number;
  updated_by: string;
  updated_ts: number;
  version: number;
}

export interface ReviewHistoryRow {
  version: number;
  actor: string;
  ts: number;
  note: string;
  tags: string[];
  mistakes: string[];
  followed_plan: boolean | null;
  exit_per_rules: boolean | null;
}

export const MAX_NOTE = 2000;
export const MAX_TAGS = 10;
export const MAX_TAG = 24;

/** "Good entry, FOMO" → ["good-entry", "fomo"]: lowercase, spaces to hyphens, no repeats. */
export function parseTags(text: string): string[] {
  const out: string[] = [];
  for (const raw of text.split(",")) {
    const tag = raw.trim().toLowerCase().split(/\s+/).filter(Boolean).join("-");
    if (tag && !out.includes(tag)) out.push(tag);
  }
  return out;
}

/** What is wrong with a set of tags, or null when the server will take them. */
export function tagProblem(tags: string[]): string | null {
  if (tags.length > MAX_TAGS) return `at most ${MAX_TAGS} tags`;
  const bad = tags.find((t) => t.length > MAX_TAG || !/^[a-z0-9][a-z0-9_-]*$/.test(t));
  return bad ? `"${bad}": up to ${MAX_TAG} letters, digits, - or _` : null;
}

export function mistakeLabel(m: string): string {
  return m.replace(/[-_]/g, " ");
}

/** A review's checklist in a few words, for the Blotter row. */
export function reviewSummary(r: TradeReview | null | undefined): string {
  if (!r) return "";
  const bits: string[] = [];
  if (r.followed_plan === false) bits.push("off plan");
  if (r.exit_per_rules === false) bits.push("exit off rules");
  if (r.mistakes.length) bits.push(`${r.mistakes.length} mistake${r.mistakes.length === 1 ? "" : "s"}`);
  if (!bits.length && (r.followed_plan || r.exit_per_rules)) bits.push("to plan");
  return bits.join(" · ");
}
