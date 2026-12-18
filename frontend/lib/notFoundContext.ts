/**
 * What the 404 page says and offers, by the part of the site the visitor was in. It used to
 * always talk about algorithms and send everyone to the deck, a management or partner visitor
 * included. Pure: the tests import it.
 */
export interface NotFoundContext {
  message: string;
  primary: { label: string; href: string };
  secondary: { label: string; href: string };
}

export function notFoundContext(pathname: string | null | undefined): NotFoundContext {
  const path = pathname ?? "";
  if (path === "/management" || path.startsWith("/management/")) {
    return {
      message: "The link may be out of date, or the fund, investor or report it pointed to has been removed.",
      primary: { label: "Back to the overview", href: "/management" },
      secondary: { label: "Funds", href: "/management/funds" },
    };
  }
  if (path === "/investor" || path.startsWith("/investor/")) {
    return {
      message: "The link may be out of date. Your capital account and statements are in your portal.",
      primary: { label: "Back to your portal", href: "/investor/portal" },
      secondary: { label: "Partner sign-in", href: "/investor/login" },
    };
  }
  return {
    message: "The link may be out of date, or the algorithm it pointed to has been removed.",
    primary: { label: "Back to the deck", href: "/desk" },
    secondary: { label: "Algorithms", href: "/algos" },
  };
}
