"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { memo, useEffect, useState, type ReactNode } from "react";
import { pollWhileVisible } from "@/lib/pollWhileVisible";

import { AlertBadge, AlertMenuCount } from "@/components/AlertBadge";
import { CommandPalette } from "@/components/CommandPalette";
import { CrashLoopBanner } from "@/components/CrashLoopBanner";
import { PhoneKeeper } from "@/components/PhoneKeeper";
import { PresentToggle } from "@/components/Presentation";
import { Wordmark } from "@/components/Logo";
import {
  IconAlgos,
  IconChart,
  IconGauge,
  IconControls,
  IconDeck,
  IconJournal,
  IconPulse,
  IconMore,
  IconReplay,
  IconReports,
  IconSignOut,
  IconTrades,
  IconTune,
} from "@/components/NavIcons";
import { ReconnectNotice, StalenessDot } from "@/components/StalenessMonitor";
import { Badge } from "@/components/ui";
import { signOut } from "@/lib/client-api";
import { useLiveFeed } from "@/lib/LiveContext";
import { istTime } from "@/lib/format";
import { useLinkView } from "@/lib/link";
import { SessionGuard } from "@/components/SessionGuard";
import { playSplash } from "@/lib/splash";

const NAV = [
  { href: "/desk", label: "Deck", short: "Deck", Icon: IconDeck },
  { href: "/metrics", label: "Metrics", short: "Metrics", Icon: IconGauge },
  { href: "/algos", label: "Algorithms", short: "Algos", Icon: IconAlgos },
  { href: "/trades", label: "Blotter", short: "Trades", Icon: IconTrades },
  { href: "/reports", label: "Reports", short: "Reports", Icon: IconReports },
  { href: "/analytics", label: "Analytics", short: "Stats", Icon: IconChart },
  { href: "/journal", label: "Journal", short: "Log", Icon: IconJournal },
  { href: "/replay", label: "Replay", short: "Replay", Icon: IconReplay },
  { href: "/reliability", label: "Reliability", short: "Health", Icon: IconPulse },
  { href: "/strategy", label: "Strategy", short: "Tune", Icon: IconTune },
  { href: "/controls", label: "Controls", short: "Controls", Icon: IconControls },
];

/**
 * A phone gets five tabs, not seven: seven at a usable width is wider than the
 * screen, and the one pushed off the edge was Controls — the page with the
 * emergency stop. Controls is therefore always a tab; the pages you visit
 * rather than act from sit behind More.
 */
const TABS = ["/desk", "/algos", "/trades", "/controls"];
const MORE = NAV.filter((n) => !TABS.includes(n.href));

function isActive(pathname: string, href: string): boolean {
  return href === "/desk" ? pathname === "/desk" : pathname.startsWith(href);
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { snapshot, status } = useLiveFeed();

  // Renew the sign-in every half hour while the dashboard is open and visible, so a
  // session does not run out mid-session. The API refuses 30 minutes after sign-in.
  useEffect(() => pollWhileVisible(() => { void fetch("/api/session", { method: "PUT" }).catch(() => undefined); }, 30 * 60_000), []);

  const fleet = status?.fleet;
  const liveCount = fleet?.live_running ?? 0;

  return (
    <div className="min-h-screen">
      <div className="pointer-events-none fixed inset-0 plane-grid" aria-hidden="true" />
      <PhoneKeeper />
      <SessionGuard />

      {/* Real money is the one state worth interrupting the layout for. */}
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-md focus:border focus:border-brand focus:bg-surface focus:px-3 focus:py-2 focus:text-xs focus:text-ink"
      >
        Skip to the page
      </a>
      {liveCount > 0 && (
        <div className="relative z-20 bg-critical/15 px-4 py-1.5 text-center text-2xs font-semibold uppercase tracking-[0.14em] text-critical">
          {liveCount} algorithm{liveCount === 1 ? "" : "s"} trading real money
        </div>
      )}

      {status?.staging && (
        <div className="relative z-20 bg-warning/20 px-4 py-1.5 text-center text-2xs font-semibold uppercase tracking-[0.14em] text-warning">
          Staging copy: paper only, real money is refused here
        </div>
      )}

      <CrashLoopBanner />
      <CommandPalette />

      <header className="header-glass pt-safe sticky top-0 z-30 border-b border-hairline">
        <div className="mx-auto flex max-w-[2200px] items-center gap-3 px-4 py-3 sm:px-6 xl:px-8">
          <Link href="/desk" onClick={playSplash} className="-my-1.5 shrink-0 py-1.5" aria-label="Meridian Capital — deck">
            {/* Below 1536 px the full rail, the name and a "1 on real money" badge
                do not all fit (1366 and 1440 laptops overflowed): the mark alone
                stands for the name there. */}
            <Wordmark textClassName="lg:max-2xl:hidden" />
          </Link>

          <NavRail pathname={pathname} />

          <div className="ml-auto flex min-w-0 items-center gap-2">
            {/* Back to the algorithm picker — only worth a place when there is a choice. */}
            {(fleet?.total ?? 0) > 1 && (
              <Link
                href="/operator"
                title="Switch algorithm"
                className="hidden shrink-0 whitespace-nowrap rounded-md px-2 py-1 text-2xs uppercase tracking-[0.12em] text-ink-muted transition-colors hover:text-brand sm:inline-flex"
              >
                Switch<span className="hidden 2xl:inline">&nbsp;algorithm</span>
              </Link>
            )}
            <PresentToggle />
            <AlertBadge />
            {fleet && <FleetChip running={fleet.running} live={liveCount} />}
            <DataLink ts={snapshot?.ts} />
            <button
              type="button"
              onClick={() => void signOut()}
              aria-label="Sign out"
              title="Sign out"
              className="hidden shrink-0 items-center gap-1.5 whitespace-nowrap rounded-md px-2 py-1 text-2xs uppercase tracking-[0.12em] text-ink-muted transition-colors hover:text-ink lg:inline-flex"
            >
              <IconSignOut className="h-4 w-4 shrink-0" />
              <span className="hidden 2xl:inline">Sign out</span>
            </button>
          </div>
        </div>
        <div className="h-px rule-gold" />
      </header>

      <ReconnectNotice />

      {/* Wide enough to use a laptop or desktop screen edge to edge; the cap only
          stops a 4K monitor stretching a table across a metre of glass. */}
      <main id="main" tabIndex={-1} className="relative z-10 mx-auto max-w-[2200px] px-4 py-5 outline-none sm:px-6 xl:px-8">
        {children}
      </main>

      <footer className="pb-tabbar relative z-10 mx-auto max-w-[2200px] px-4 text-2xs text-ink-muted sm:px-6 lg:pb-8 xl:px-8">
        Meridian Capital{snapshot?.engine.banner ? ` · ${snapshot.engine.banner}` : ""} · all money figures
        read from Angel One
      </footer>

      <TabBar pathname={pathname} switchable={(fleet?.total ?? 0) > 1} />
    </div>
  );
}

/**
 * What is running, in one badge.
 *
 * Paper or real money is a property of a running algorithm — it is picked each
 * time one is started — so with nothing running there is no mode to show, and
 * the header says so instead of a standing "Paper" that read as a setting.
 */
function FleetChip({ running, live }: { running: number; live: number }) {
  if (live > 0) {
    const paper = running - live;
    return (
      <span title="Algorithms placing real orders at Angel One right now">
        <Badge tone="critical" dot>
          {live} <span className="lg:max-2xl:hidden">on </span>real money
          {paper > 0 && ` · ${paper} paper`}
        </Badge>
      </span>
    );
  }
  if (running > 0) {
    return (
      <span title="Running on paper: signals and fills are simulated, no orders reach Angel One">
        <Badge tone="good" dot>
          {running} <span className="lg:max-2xl:hidden">running · </span>paper
        </Badge>
      </span>
    );
  }
  return (
    <span title="No algorithm is running. Start one from the deck; it asks paper or real money.">
      <Badge tone="neutral">All stopped</Badge>
    </span>
  );
}

/**
 * The dashboard's own link to the server, not anything to do with trading:
 * whether updates are pushed as they happen, fetched every few seconds, or not
 * arriving at all — and how long since the last one.
 */
function DataLink({ ts }: { ts?: string }) {
  const { connection } = useLiveFeed();
  const view = useLinkView();
  const why = {
    live: "updates are pushed from the server as they happen",
    polling: "live push unavailable, re-reading every few seconds",
    connecting: "opening the link to the server",
    offline: "the server cannot be reached — figures are not current",
  }[connection];
  const state = view.tone === "good" ? "live" : view.tone === "critical" ? "offline" : "polling";
  const copy = { label: view.label ?? "", why };

  return (
    <span
      className="hidden shrink-0 items-center gap-2 whitespace-nowrap rounded-full border border-hairline px-2.5 py-0.5 sm:inline-flex"
      title={`Dashboard ↔ server: ${copy.why}${ts ? `. Last engine update ${istTime(ts)} IST` : ""}`}
    >
      <StalenessDot />
      {copy.label && (
        <span
          className={`text-2xs font-medium uppercase tracking-[0.1em] lg:max-2xl:hidden ${
            state === "live" ? "text-ink-secondary" : state === "offline" ? "text-critical" : "text-warning"
          }`}
        >
          {copy.label}
        </span>
      )}
    </span>
  );
}

/**
 * The navigation is memoised (here and the tab bar below): the shell redraws with
 * every engine tick for its badges, and the links only change with the page.
 */
const NavRail = memo(function NavRail({ pathname }: { pathname: string }) {
  // Full rail from lg up; below that the bottom bar carries navigation.
  return (
    <nav aria-label="Sections" className="hidden shrink-0 gap-0 lg:flex xl:gap-0.5 2xl:gap-1">
      {NAV.map((item) => (
        <Link
          key={item.href}
          href={item.href}
          aria-current={isActive(pathname, item.href) ? "page" : undefined}
          className={`whitespace-nowrap rounded-full px-1.5 py-1.5 text-[11px] font-medium uppercase tracking-[0.04em] transition-colors xl:px-2 xl:text-xs xl:tracking-[0.06em] 2xl:px-3 2xl:tracking-[0.12em] ${
            isActive(pathname, item.href)
              ? "nav-active"
              : "text-ink-muted hover:bg-surface-raised/60 hover:text-ink"
          }`}
        >
          {item.label}
        </Link>
      ))}
    </nav>
  );
});

const TabBar = memo(function TabBar({ pathname, switchable }: { pathname: string; switchable: boolean }) {
  const [moreOpen, setMoreOpen] = useState(false);
  const moreActive = MORE.some((n) => isActive(pathname, n.href));

  // Navigating closes the sheet; so does the back gesture's Escape equivalent.
  useEffect(() => setMoreOpen(false), [pathname]);
  useEffect(() => {
    if (!moreOpen) return;
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setMoreOpen(false);
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [moreOpen]);

  return (
    <>
      {moreOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/60 backdrop-blur-sm lg:hidden"
          onClick={() => setMoreOpen(false)}
          aria-hidden="true"
        />
      )}

      {/* The sheet sits directly above the bar so the thumb travels upward
          from the button that opened it. */}
      <div
        id="more-sheet"
        role="menu"
        aria-label="More sections"
        hidden={!moreOpen}
        className="fixed inset-x-3 z-40 rounded-xl border border-hairline bg-surface p-2 shadow-2xl lg:hidden"
        style={{ bottom: "calc(64px + env(safe-area-inset-bottom))" }}
      >
        {MORE.map(({ href, label, Icon }) => {
          const active = isActive(pathname, href);
          return (
            <Link
              key={href}
              href={href}
              role="menuitem"
              aria-current={active ? "page" : undefined}
              className={`flex min-h-[52px] items-center gap-3 rounded-lg px-3 text-sm transition-colors ${
                active ? "bg-brand-dim text-brand" : "text-ink hover:bg-surface-raised"
              }`}
            >
              <Icon className="shrink-0" />
              {label}
            </Link>
          );
        })}
        {/* The desk's tools without a rail entry; on a phone the header's bell is not shown. */}
        <Link
          href="/alerts"
          role="menuitem"
          aria-current={isActive(pathname, "/alerts") ? "page" : undefined}
          className="flex min-h-[52px] items-center gap-3 rounded-lg px-3 text-sm text-ink transition-colors hover:bg-surface-raised"
        >
          <IconPulse className="shrink-0" />
          Alert centre
          <AlertMenuCount />
        </Link>
        <Link
          href="/plan"
          role="menuitem"
          aria-current={isActive(pathname, "/plan") ? "page" : undefined}
          className="flex min-h-[52px] items-center gap-3 rounded-lg px-3 text-sm text-ink transition-colors hover:bg-surface-raised"
        >
          <IconJournal className="shrink-0" />
          Pre-market checklist
        </Link>
        <div className="my-1 h-px bg-hairline" />
        {switchable && (
          <Link
            href="/operator"
            role="menuitem"
            className="flex min-h-[52px] items-center gap-3 rounded-lg px-3 text-sm text-ink-secondary transition-colors hover:bg-surface-raised"
          >
            <IconAlgos className="shrink-0" />
            Switch algorithm
          </Link>
        )}
        <button
          type="button"
          role="menuitem"
          onClick={() => void signOut()}
          className="flex min-h-[52px] w-full items-center gap-3 rounded-lg px-3 text-sm text-ink-secondary transition-colors hover:bg-surface-raised"
        >
          <IconSignOut className="shrink-0" />
          Sign out
        </button>
      </div>

      <nav
        aria-label="Sections"
        className="fixed inset-x-0 bottom-0 z-40 border-t border-hairline bg-surface/95 backdrop-blur lg:hidden"
        style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
      >
        <ul className="mx-auto grid max-w-lg grid-cols-5">
          {TABS.map((href) => {
            const item = NAV.find((n) => n.href === href)!;
            const active = isActive(pathname, href);
            return (
              <li key={href}>
                <Link
                  href={href}
                  aria-current={active ? "page" : undefined}
                  className={`flex h-14 flex-col items-center justify-center gap-1 text-[10px] font-medium uppercase tracking-[0.08em] transition-colors ${
                    active ? "text-brand" : "text-ink-muted"
                  }`}
                >
                  <item.Icon />
                  {item.short}
                </Link>
              </li>
            );
          })}
          <li>
            <button
              type="button"
              aria-expanded={moreOpen}
              aria-controls="more-sheet"
              onClick={() => setMoreOpen((v) => !v)}
              className={`flex h-14 w-full flex-col items-center justify-center gap-1 text-[10px] font-medium uppercase tracking-[0.08em] transition-colors ${
                moreOpen || moreActive ? "text-brand" : "text-ink-muted"
              }`}
            >
              <IconMore />
              More
            </button>
          </li>
        </ul>
      </nav>
    </>
  );
});
