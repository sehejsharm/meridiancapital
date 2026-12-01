/**
 * What a partner is told when sign-in or activation is refused. Pure: the tests
 * import it. Plain words, nothing about the infrastructure behind the portal, and
 * for sign-in never which of username, password or code was wrong.
 */
export type Step = "login" | "activate" | "confirm";

export const NOT_OPEN = "Partner access is being prepared. Your relationship manager will let you know when it opens.";
export const BAD_INVITE = "That invite code is not valid. It may have expired (codes last 72 hours) or been used already. Ask Meridian for a new one.";

function sentence(text: string): string {
  const t = text.trim().replace(/\s+—\s+/g, ". ");
  const s = t.charAt(0).toUpperCase() + t.slice(1);
  return /[.!?]$/.test(s) ? s : `${s}.`;
}

export function partnerDetail(step: Step, status: number, detail: unknown): string {
  const text = typeof detail === "string" ? detail.trim().slice(0, 240) : "";
  if (status === 404 || status === 501) return NOT_OPEN;
  if (status === 429) return text && /retry|wait|minute|locked/i.test(text) ? sentence(text) : "Too many attempts. Please wait a few minutes and try again.";
  if (status === 423) return "This account is locked for a while after repeated attempts. Please try again later.";
  if (status >= 500 || status === 403) return "The portal cannot complete this right now. Please try again shortly.";
  if (step === "login" && (status === 401 || status === 400)) return "Those details are not right. Check your username, password and the current code.";
  if ((step === "activate" || step === "confirm") && [400, 401, 409, 410, 422].includes(status)) {
    if (/invite|expired/i.test(text)) return BAD_INVITE;
    if (/user ?name/i.test(text) && /taken|exists|in use/i.test(text)) return "That username is taken. Please choose another.";
    if (/authenticator|totp|code is not right|bad code|code/i.test(text) && step === "confirm") {
      return "That code did not match. Check the time on your phone, wait for the next code in your authenticator app and try again.";
    }
    if (/password|user ?name/i.test(text)) return sentence(text);
    return step === "confirm" ? "That code did not match. Wait for the next code in your authenticator app and try again." : BAD_INVITE;
  }
  return "Something went wrong. Please try again.";
}
