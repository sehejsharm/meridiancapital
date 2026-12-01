/**
 * The partners' sign-in and activation rules, shared by the pages (to say what is
 * wrong before anything is sent) and the route handlers (to refuse it again on the
 * server). Pure: the tests import it.
 */

export const PASSWORD_MIN = 12;
export const PASSWORD_MAX = 256;

/** An invite code as typed or pasted: spaces and line breaks dropped, case kept. */
export function normalizeInviteCode(raw: string): string {
  return raw.replace(/\s+/g, "");
}

/** 6-64 letters, digits, "-" or "_" (codes are shown grouped, e.g. K7QF-29XM-PL3D). */
export function validInviteCode(code: string): boolean {
  return /^[A-Za-z0-9_-]{6,64}$/.test(code) && /[A-Za-z0-9]/.test(code);
}

/** Usernames are case-insensitive: always sent in lower case. */
export function normalizeUsername(raw: string): string {
  return raw.trim().toLowerCase();
}

/** 3-32 characters: a letter or digit first, then letters, digits, ".", "_" or "-". */
export function validUsername(name: string): boolean {
  return /^[a-z0-9][a-z0-9._-]{2,31}$/.test(name);
}

export function validTotp(code: string): boolean {
  return /^\d{6}$/.test(code);
}

/** The invite / recovery code alphabet: no 0/O, 1/I/L (nothing to misread). */
export const CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789";

/** A one-time recovery code as typed: "abcd efgh" → "ABCD-EFGH"; null if it is not one. */
export function normalizeRecoveryCode(raw: string): string | null {
  const s = raw.replace(/[\s-]/g, "").toUpperCase();
  if (s.length !== 8 || [...s].some((c) => !CODE_ALPHABET.includes(c))) return null;
  return `${s.slice(0, 4)}-${s.slice(4)}`;
}

/** The second factor at sign-in: a six-digit authenticator code or a one-time recovery code. */
export function normalizeSecondFactor(raw: string): string {
  const digits = raw.replace(/[\s-]/g, "");
  if (/^\d+$/.test(digits)) return digits.slice(0, 6);
  return normalizeRecoveryCode(raw) ?? raw.trim().slice(0, 12);
}

export function validSecondFactor(code: string): boolean {
  return validTotp(code) || normalizeRecoveryCode(code) === code;
}

/** The digits of a six-digit code as typed ("123 456", "123-456"). */
export function normalizeTotp(raw: string): string {
  return raw.replace(/[\s-]/g, "").slice(0, 6);
}

const COMMON = [
  "password", "passw0rd", "123456", "qwerty", "letmein", "welcome", "meridian", "capital", "investor",
  "iloveyou", "admin", "monkey", "dragon", "sunshine", "football", "baseball", "abc123", "trustno1",
  "india", "mumbai", "delhi", "nifty", "sensex",
];

function classes(pw: string): number {
  return [/[a-z]/, /[A-Z]/, /\d/, /[^A-Za-z0-9]/].filter((r) => r.test(pw)).length;
}

/** Why a new password is refused; empty when it is acceptable. */
export function passwordIssues(password: string, username = ""): string[] {
  const issues: string[] = [];
  if (password.length < PASSWORD_MIN) issues.push(`At least ${PASSWORD_MIN} characters`);
  if (password.length > PASSWORD_MAX) issues.push(`At most ${PASSWORD_MAX} characters`);
  if (password.trim() !== password) issues.push("No spaces at the start or end");
  if (/^(.)\1+$/.test(password)) issues.push("Not one character repeated");
  const lower = password.toLowerCase();
  const user = username.trim().toLowerCase();
  if (user.length >= 3 && lower.includes(user)) issues.push("Must not contain your username");
  if (password.length >= PASSWORD_MIN && classes(password) < 2 && password.length < 16) {
    issues.push("Mix letters with digits or symbols, or use 16+ characters");
  }
  if (COMMON.some((w) => lower.replace(/[^a-z0-9]/g, "") === w || lower.replace(/[^a-z0-9]/g, "").startsWith(w.repeat(2)))) {
    issues.push("Too common");
  }
  return issues;
}

export type Strength = { score: 0 | 1 | 2 | 3 | 4; label: string; bits: number };

const LABELS = ["Too weak", "Weak", "Fair", "Strong", "Excellent"] as const;

/**
 * A guide to how hard the password is to guess: the size of its alphabet times
 * its length, discounted for runs, repeats, keyboard sequences and common words.
 * Advisory beyond the rules above; it never lets a refused password through.
 */
export function passwordStrength(password: string, username = ""): Strength {
  if (!password) return { score: 0, label: LABELS[0], bits: 0 };
  let pool = 0;
  if (/[a-z]/.test(password)) pool += 26;
  if (/[A-Z]/.test(password)) pool += 26;
  if (/\d/.test(password)) pool += 10;
  if (/[^A-Za-z0-9]/.test(password)) pool += 33;
  // Each character counts less when it repeats the one before or continues a sequence.
  let effective = 0;
  for (let i = 0; i < password.length; i += 1) {
    const c = password.charCodeAt(i);
    const prev = i > 0 ? password.charCodeAt(i - 1) : -10;
    const prev2 = i > 1 ? password.charCodeAt(i - 2) : -10;
    if (c === prev) effective += 0.25;
    else if (Math.abs(c - prev) === 1 && c - prev === prev - prev2) effective += 0.35;
    else effective += 1;
  }
  const lower = password.toLowerCase();
  for (const w of COMMON) if (lower.includes(w)) effective -= w.length * 0.75;
  for (const row of ["qwertyuiop", "asdfghjkl", "zxcvbnm", "1234567890"]) {
    for (let k = 4; k <= row.length; k += 1) {
      for (let s = 0; s + k <= row.length; s += 1) if (lower.includes(row.slice(s, s + k))) effective -= 0.5;
    }
  }
  const user = username.trim().toLowerCase();
  if (user.length >= 3 && lower.includes(user)) effective -= user.length;
  const bits = Math.max(0, Math.round(Math.max(0, effective) * Math.log2(Math.max(pool, 2))));
  let score: Strength["score"] = bits < 40 ? 0 : bits < 56 ? 1 : bits < 70 ? 2 : bits < 90 ? 3 : 4;
  if (passwordIssues(password, username).length > 0) score = Math.min(score, 1) as Strength["score"];
  return { score, label: LABELS[score], bits };
}

/** The parts of an authenticator enrolment link: its secret, for typing in by hand. */
export function parseOtpauth(uri: string): { secret: string; issuer: string; account: string } | null {
  if (typeof uri !== "string" || uri.length > 2048) return null;
  let url: URL;
  try {
    url = new URL(uri);
  } catch {
    return null;
  }
  if (url.protocol !== "otpauth:" || url.host !== "totp") return null;
  const secret = (url.searchParams.get("secret") ?? "").toUpperCase().replace(/=+$/, "");
  if (!/^[A-Z2-7]{16,128}$/.test(secret)) return null;
  const label = decodeURIComponent(url.pathname.replace(/^\//, ""));
  const [labelIssuer, ...rest] = label.split(":");
  const account = rest.length ? rest.join(":").trim() : labelIssuer.trim();
  const issuer = url.searchParams.get("issuer") ?? (rest.length ? labelIssuer : "");
  return { secret, issuer, account };
}

/** "JBSW Y3DP EHPK 3PXP": a secret in fours, for reading off a screen. */
export function groupSecret(secret: string): string {
  return secret.replace(/(.{4})/g, "$1 ").trim();
}

/**
 * Whether a control-plane sign-in answer is a partner's session. The investor
 * endpoints issue only partner tokens; this refuses one that says otherwise in
 * the answer or in the token's own claims, so a desk token can never be planted
 * in the investor cookie.
 */
export function isPartnerToken(token: string, answer: Record<string, unknown>): boolean {
  if (typeof token !== "string" || !token || token.length > 4096) return false;
  const said = answer.scope ?? answer.role;
  if (said !== undefined && said !== null && said !== "investor") return false;
  const parts = token.split(".");
  if (parts.length === 3) {
    let claims: Record<string, unknown> | null = null;
    try {
      const padded = parts[1].replace(/-/g, "+").replace(/_/g, "/");
      const raw = atob(padded + "=".repeat((4 - (padded.length % 4)) % 4));
      const bytes = Uint8Array.from(raw, (c) => c.charCodeAt(0));
      claims = JSON.parse(new TextDecoder().decode(bytes)) as Record<string, unknown>;
    } catch {
      claims = null; // not a JWT: the control plane is the judge
    }
    if (claims) {
      const scope = claims.scope ?? claims.role;
      if (scope !== undefined && scope !== null && scope !== "investor") return false;
    }
  }
  return true;
}
