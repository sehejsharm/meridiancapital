/**
 * One partner's money in a fund and how it adds up (docs/FUND_ACCOUNTING.md, "What a partner has, and what a partner
 * owns"). The management pages and the partners' own portal both draw it from here, so the two never say different
 * things about the same money:
 *
 *     capital given + profit made - taken out = in the fund now = capital still in + profit still in
 *
 * A payout comes out of profit first. Taking profit out therefore leaves the capital, and the part of the fund's
 * capital the partner owns, as they were.
 *
 * Every figure is the server's. One it did not send (a server older than this page) is null and its line is left out,
 * never worked out here. Pure: the tests import it.
 */

type Raw = Record<string, unknown>;

export interface PartnerMoney {
  given: number | null;
  /** Everything paid out, and what it was made of. */
  takenOut: number | null;
  takenProfit: number | null;
  takenCapital: number | null;
  /** The capital that is still in. */
  capitalIn: number | null;
  /** In the fund now, and how much of that is over the capital still in (below it: negative). */
  now: number | null;
  over: number | null;
  /** Everything made so far, after charges and fees: closed trades and the one that is open now. */
  profit: number | null;
  realised: number | null;
  unrealised: number | null;
  /** Fractions: of the partners' capital, and of the money in the fund today. */
  owns: number | null;
  ofFund: number | null;
}

function figure(o: Raw, key: string): number | null {
  const v = o[key];
  const n = typeof v === "number" ? v : typeof v === "string" && v.trim() !== "" ? Number(v) : NaN;
  return Number.isFinite(n) ? n : null;
}

const part = (percent: number | null) => (percent === null ? null : percent / 100);

/** Reads the fields app/fund/views.py `money_of` writes: an account, a row of a fund's partners, or their total. */
export function readPartnerMoney(raw: unknown): PartnerMoney {
  const o = (typeof raw === "object" && raw !== null && !Array.isArray(raw) ? raw : {}) as Raw;
  return {
    given: figure(o, "contributed"),
    takenOut: figure(o, "distributed"),
    takenProfit: figure(o, "paid_from_profit"),
    takenCapital: figure(o, "paid_from_capital"),
    capitalIn: figure(o, "capital_in"),
    now: figure(o, "current_value"),
    over: figure(o, "profit_in"),
    profit: figure(o, "pnl"),
    realised: figure(o, "realised"),
    unrealised: figure(o, "unrealised"),
    owns: part(figure(o, "share_of_capital_pct")),
    ofFund: part(figure(o, "share_of_fund_pct")),
  };
}

const SUMMED = ["given", "takenOut", "takenProfit", "takenCapital", "capitalIn", "now", "over", "profit", "realised", "unrealised"] as const;

/** Several accounts (one a fund) as one. A share is of one fund, so it stays only when there is one account. */
export function sumPartnerMoney(all: PartnerMoney[]): PartnerMoney {
  const out: PartnerMoney = {
    given: null, takenOut: null, takenProfit: null, takenCapital: null, capitalIn: null, now: null, over: null,
    profit: null, realised: null, unrealised: null,
    owns: all.length === 1 ? all[0].owns : null, ofFund: all.length === 1 ? all[0].ofFund : null,
  };
  for (const k of SUMMED) {
    const known = all.map((m) => m[k]);
    if (known.length && known.every((v): v is number => v !== null)) out[k] = Math.round(known.reduce((a, b) => a + b, 0) * 100) / 100;
  }
  return out;
}

export interface MoneyLine {
  key: keyof PartnerMoney;
  label: string;
  value: number;
  /** How the line enters the sum: its amount is written without a sign of its own. "" for a line that only says what
   *  the one above it is made of. */
  sign: "" | "given" | "+" | "−" | "=";
  /** A result (made or lost), written with its own + or − and coloured. */
  result: boolean;
}

const zero = (v: number | null) => v !== null && Math.abs(v) < 0.005;

/**
 * The account as a sum that can be followed line by line. `you`: said to the partner (the portal), else about them.
 * A payout that never happened is one line without parts.
 */
export function moneyLines(m: PartnerMoney, you = false): MoneyLine[] {
  const out: MoneyLine[] = [];
  const add = (key: keyof PartnerMoney, label: string, sign: MoneyLine["sign"] = "", result = false) => {
    const value = m[key];
    if (value !== null) out.push({ key, label, value, sign, result });
  };
  const lost = m.profit !== null && m.profit < 0 && !zero(m.profit);
  add("given", you ? "Capital you gave" : "Capital given", "given");
  add("profit", lost ? "Loss so far" : "Profit so far", lost ? "−" : "+", true);
  add("realised", "realised: closed trades, after charges and fees", "", true);
  add("unrealised", zero(m.unrealised) ? "unrealised: no trade is open" : "unrealised: the trade that is open now", "", true);
  add("takenOut", you ? "Paid out to you" : "Taken out", "−");
  if (!zero(m.takenOut)) {
    add("takenProfit", "of it profit");
    add("takenCapital", you ? "of it your capital" : "of it capital");
  }
  const below = m.over !== null && m.over < 0 && !zero(m.over);
  add("now", "In the fund now", "=");
  add("capitalIn", you ? "your capital still in" : "capital still in");
  add("over", below ? (you ? "below your capital" : "below the capital") : you ? "profit still in, over your capital" : "profit still in, over the capital", "", true);
  return out;
}

/** What a payout was made of, in a few words; null when the server does not say or nothing was paid out. */
export function payoutParts(profit: number | null, capital: number | null, money: (v: number) => string): string | null {
  if (profit === null || capital === null || (zero(profit) && zero(capital))) return null;
  if (zero(capital)) return "all of it profit";
  if (zero(profit)) return "all of it capital";
  return `${money(profit)} profit, ${money(capital)} capital`;
}

/**
 * Why the part of the money in the fund is not the part of the capital: said only when the two are different on
 * screen. Each day's result goes by the first.
 */
export function shareNote(m: PartnerMoney, percent: (fraction: number) => string, you = false): string | null {
  if (m.owns === null || m.ofFund === null || percent(m.owns) === percent(m.ofFund)) return null;
  return `Of all the money in the fund today, profit included, ${you ? "yours" : "theirs"} is ${percent(m.ofFund)}. Each day's profit or loss is shared out by that.`;
}

export interface PartnerRow extends PartnerMoney {
  investorId: string;
  name: string;
  feeExempt: boolean;
}

/** Who has what in one fund: every partner, the totals, and what makes them the fund's value. */
export interface Partners {
  rows: PartnerRow[];
  total: PartnerMoney;
  nav: number | null;
  asOf: string | null;
  /** Fees taken from the partners and not paid out yet: in the fund, and no partner's. */
  feesInFund: number | null;
  openTrade: boolean;
}

/** Null when the server does not send it (an older one). */
export function readPartners(raw: unknown): Partners | null {
  const o = (typeof raw === "object" && raw !== null && !Array.isArray(raw) ? raw : null) as Raw | null;
  if (!o || !Array.isArray(o.rows)) return null;
  return {
    rows: o.rows.map((r) => {
      const row = (r ?? {}) as Raw;
      const id = row.investor_id;
      return {
        investorId: typeof id === "string" || typeof id === "number" ? String(id) : "",
        name: typeof row.name === "string" && row.name ? row.name : "Unnamed partner",
        feeExempt: Boolean(row.fee_exempt),
        ...readPartnerMoney(row),
      };
    }),
    total: readPartnerMoney(o.total),
    nav: figure(o, "nav"),
    asOf: typeof o.as_of === "string" ? o.as_of : null,
    feesInFund: figure(o, "fees_in_fund"),
    openTrade: Boolean(o.open_trade),
  };
}
