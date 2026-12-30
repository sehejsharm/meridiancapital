/**
 * Which Angel login the server gives an algorithm (GET /api/algos/{id}, owner only), in one phrase. Never the
 * login itself. Null when the server gives none: the program then uses what is written in its own file, which
 * the desk does not know.
 */
export type AngelLogin = "own" | "incomplete" | "server" | "none";

export function angelLoginText(login: string | null | undefined): string | null {
  if (login === "own") return "Its own";
  if (login === "incomplete") return "Its own, but not complete: it will not start";
  if (login === "server") return "The server's, shared with every program without its own";
  return null;
}
