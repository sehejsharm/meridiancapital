/**
 * What a partner is told when sign-in or activation is refused. Pure: the tests
 * import it. Plain words, nothing about the infrastructure behind the portal,
 * and never which of username, password or code was wrong.
 */
export type Step = "login" | "activate" | "confirm";

export const NOT_OPEN = "Partner access is being prepared. Your relationship manager will let you know when it opens.";

export function partnerDetail(step: Step, status: number, detail: unknown): string {
  const text = typeof detail === "string" ? detail.trim() : "";
  if (status === 404 || status === 501) return NOT_OPEN;
  if (status === 429) return text && /retry|wait|minute|locked/i.test(text) ? text : "Too many attempts. Please wait a few minutes and try again.";
  if (status === 423) return "This account is locked for a while after repeated attempts. Please try again later.";
  if (status >= 500 || status === 403) return "The portal cannot complete this right now. Please try again shortly.";
  if (step === "login" && (status === 401 || status === 400)) return "Those details are not right. Check your username, password and the current code.";
  if (step === "activate" && (status === 400 || status === 401 || status === 409 || status === 410)) {
    if (/user ?name/i.test(text) && /taken|exists|use/i.test(text)) return "That username is taken. Please choose another.";
    if (/password/i.test(text)) return text;
    return "That invite code is not valid. It may have expired (codes last 72 hours) or been used already.";
  }
  if (step === "confirm" && (status === 400 || status === 401)) return "That code did not match. Wait for the next code in your authenticator app and try again.";
  return "Something went wrong. Please try again.";
}
