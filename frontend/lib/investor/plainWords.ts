/**
 * The partner portal's words. Fund jargon (NAV, called/uncalled capital, high-water mark,
 * crystallization, hurdle, accrual, time-weighted) is shown in plain words with a short
 * "what this means"; the jargon stays in brackets where a statement or a fee schedule uses it,
 * so a partner can match the two. Words only: every figure is the one the server sent.
 */
export interface PlainTerm {
  /** What the portal shows. */
  label: string;
  /** The term a statement or fee schedule uses for it. */
  term: string;
  /** What this means, in a sentence. */
  hint: string;
}

export const PLAIN = {
  nav: { label: "Valued as of", term: "NAV date", hint: "The last day the fund's holdings were valued; every figure here is as of that day." },
  committed: { label: "Promised to the fund", term: "Committed", hint: "The total you agreed to invest. The fund asks for it in stages." },
  called: { label: "Asked for so far", term: "Called", hint: "The part of your promise the fund has asked you to pay in." },
  contributed: { label: "Paid in", term: "Contributed", hint: "Money the fund has received from you." },
  uncalled: { label: "Not yet asked for", term: "Uncalled", hint: "The rest of your promise. The fund tells you before it asks for any of it." },
  distributed: { label: "Paid back to you", term: "Distributed", hint: "Money the fund has returned to you." },
  owns: { label: "You own", term: "Share of the partners' capital", hint: "Your part of the capital all partners have in the fund. Being paid out profit does not lower it." },
  hwm: {
    label: "Fee threshold (your high point)",
    term: "High-water mark",
    hint: "Your account's highest value after fees. A performance fee is only charged on gains above it, so you never pay twice for the same gain.",
  },
  crystallization: {
    label: "When the performance fee is settled",
    term: "Crystallization",
    hint: "The moment an earned performance fee is actually charged and the fee threshold moves up to your new value.",
  },
  hurdle: { label: "Minimum return before a fee", term: "Hurdle", hint: "The return your account must beat before any performance fee is earned." },
  accrued: { label: "Earned so far, not yet charged", term: "Accrued", hint: "Built up day by day; it is only taken from your account when it is settled." },
  timeWeighted: {
    label: "Returns",
    term: "Time-weighted return",
    hint: "Measured so that money you add or take out does not count as a gain or a loss.",
  },
} as const satisfies Record<string, PlainTerm>;

export type PlainKey = keyof typeof PLAIN;

/** The words a partner should not meet unexplained in a label. */
export const JARGON = /\b(NAV|HWM|high-water|crystalli[sz]ation|uncalled|called|hurdle|accrued|time-weighted)\b/i;
