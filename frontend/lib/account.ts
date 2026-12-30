import type { AngelMoney } from "@/lib/types";

/**
 * The desk's money words. Each has one meaning, on every page:
 *
 * - Angel balance: what Angel holds for the account now (the Angel app's
 *   trading balance). With a trade open, "account value" is that balance plus
 *   the open option at market.
 * - Trading P&L: what trades made or lost, after Angel's charges.
 * - Money in/out: anything else that moved the balance — a deposit, a
 *   withdrawal, a fee Angel took outside a trade.
 * - Paper balance: practice money, the account a run on paper keeps for itself.
 *   It is on no page beside real money without that word.
 *
 * And one rule, which every figure built here keeps to the paisa:
 *
 *     Angel balance = opening balance + trading P&L + money in/out
 *
 * The desk used to show the program's own equity beside Angel's balance under
 * one word, and the two parted whenever Angel booked something outside a trade
 * (₹286.00 on 26 Oct 2026), with nothing on screen saying why.
 */
export interface AccountFigures {
  /** The figures are Angel's own (v8 programs); else the bot's equity, paper or older builds. */
  fromAngel: boolean;
  inTrade: boolean;
  /** Angel balance; with a trade open, the balance plus the open option at market. */
  value: number | null;
  /** Angel's opening ledger balance for the day. */
  opening: number | null;
  /** The day's trading P&L, after charges. */
  trading: number | null;
  /** Money in or out that was not a trade. */
  other: number | null;
  charges: number | null;
}

interface AccountLike {
  equity: number | null;
  day_pl: number | null;
  money?: AngelMoney | null;
}

// "+ 0" turns a rounded -0 (a balance a hair under its parts) into 0.
const round2 = (n: number) => Math.round(n * 100) / 100 + 0;

export function accountFigures(account: AccountLike | null | undefined, inTrade = false): AccountFigures {
  if (!account) {
    return { fromAngel: false, inTrade, value: null, opening: null, trading: null, other: null, charges: null };
  }
  const m = account.money;
  if (!m || m.balance == null || m.opening_balance == null) {
    // An account at exactly zero with no P&L and none of Angel's figures is a
    // record that never had figures (a program's "STOPPED" status turned into
    // zeros), not an empty account: 6 Nov 2026 read "Equity ₹0.00 · opening
    // ₹0.00 · ₹0.00 trading" after a +₹3,847.64 day. Unknown shows as "—".
    if (!account.equity && !account.day_pl) {
      return { fromAngel: false, inTrade, value: null, opening: null, trading: null, other: null, charges: null };
    }
    const opening = account.equity != null && account.day_pl != null ? round2(account.equity - account.day_pl) : null;
    return { fromAngel: false, inTrade, value: account.equity, opening, trading: account.day_pl, other: null, charges: null };
  }
  const opening = m.opening_balance;
  const charges = m.charges != null ? Math.abs(m.charges) : null;
  if (!inTrade && !m.charges_estimated) {
    // Flat, every charge settled: all three are Angel's figures and the rest is in/out.
    const trading = round2((m.realised_gross ?? 0) - (charges ?? 0));
    return {
      fromAngel: true, inTrade: false, value: m.balance, opening, trading,
      other: round2(m.balance - opening - trading), charges,
    };
  }
  // A trade open (or its charges not yet settled at Angel): the day's P&L counts it
  // at market, and money in/out is what Angel already held beyond its ledger at the open.
  const trading = m.day_net ?? account.day_pl;
  const other = m.added ?? 0;
  return {
    fromAngel: true, inTrade, value: trading != null ? round2(opening + other + trading) : account.equity,
    opening, trading, other, charges,
  };
}

/**
 * The tile's name for `value`. A run on paper has an account of its own, whose balance is practice money: it is never
 * called Angel's, whatever figures the program sends with it.
 */
export function valueLabel(f: AccountFigures, paper = false): string {
  if (paper) return f.inTrade ? "Paper account value" : "Paper balance";
  if (!f.fromAngel) return "Equity, the bot's figure";
  return f.inTrade ? "Account value" : "Angel balance";
}

/** The day's trading result, which is no money at all when it was made on paper. */
export function dayLabelOf(paper: boolean): string {
  return paper ? "Day's P&L, on paper" : "Day's trading P&L";
}
