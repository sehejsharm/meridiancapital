/**
 * The session check in front of the desk's pages (proxy.ts) runs as a function on the hosting platform, and after a quiet
 * spell it has to start first: about a second. The sign-in pages no longer go through it, so while a name and a
 * password are typed it is knocked on once, and is awake when the first page behind it is opened.
 *
 * Without the cookies, on purpose: the answer to a stale session clears it, and arriving late it could clear the one
 * that has just been opened. The answer (a redirect to the sign-in page) is not followed and not looked at.
 */
export function wakeDoor(page: "/operator" | "/investor/portal", ask: typeof fetch = fetch): void {
  void ask(page, { method: "HEAD", redirect: "manual", credentials: "omit", cache: "no-store" }).catch(() => undefined);
}
