/**
 * The desk and management share one sign-in (/login). Its heading and button say which one the
 * visitor came for, from the page they are going to: "Management" from the welcome page's
 * management door read "Operator sign-in / Enter the desk" before. Pure: the tests import it.
 */
export interface SignInDoor {
  title: string;
  enter: string;
}

export function signInDoor(next: string | null | undefined): SignInDoor {
  const path = (next ?? "").split(/[?#]/)[0];
  if (path === "/management" || path.startsWith("/management/")) {
    return { title: "Management sign-in", enter: "Enter management" };
  }
  return { title: "Operator sign-in", enter: "Enter the desk" };
}
