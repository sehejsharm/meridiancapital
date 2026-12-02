/**
 * The desk's section rail on a laptop or desktop shows as many sections as fit, in order, and puts
 * the rest behind "More" (a priority+ menu). Which ones fit is measured in the browser
 * (components/AppShell.tsx); this decides what the menu holds and whether it is shown. Pure: the
 * tests import it.
 */
export interface RailItem {
  href: string;
  label: string;
}

export function isActivePath(pathname: string, href: string): boolean {
  return href === "/desk" ? pathname === "/desk" : pathname === href || pathname.startsWith(`${href}/`);
}

export function railMore(
  nav: readonly RailItem[],
  hidden: ReadonlySet<string>,
  pathname: string,
  switchable: boolean,
  /** Fixed entries the menu always holds (the desk's tools without a rail place). */
  extras: readonly RailItem[] = [],
): { items: RailItem[]; active: boolean; show: boolean } {
  const items = nav.filter((n) => hidden.has(n.href));
  return {
    items,
    // The page you are on is behind More: the button says so.
    active: [...items, ...extras].some((n) => isActivePath(pathname, n.href)),
    // "Switch algorithm" lives in the menu on a desktop, so the menu is there whenever there is a choice.
    show: items.length > 0 || switchable || extras.length > 0,
  };
}

/** Two sets with the same members (to keep a state update a no-op when nothing moved). */
export function sameSet(a: ReadonlySet<string>, b: ReadonlySet<string>): boolean {
  if (a.size !== b.size) return false;
  for (const v of a) if (!b.has(v)) return false;
  return true;
}
