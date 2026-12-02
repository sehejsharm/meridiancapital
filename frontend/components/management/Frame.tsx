"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useCallback, type ReactNode } from "react";

import { useIsOwner } from "@/components/OwnerAccess";
import { usePresentation } from "@/components/Presentation";
import { SessionTimeout } from "@/components/SessionTimeout";
import { readSignedAt } from "@/lib/awayGuard";
import { signOut } from "@/lib/client-api";
import { useIstClock, useMgmtRole } from "@/lib/management";

/**
 * The control center's frame inside the entry shell: a left rail on a desktop, a segmented
 * tab grid on phones and tablets in portrait (three across, then six), never a sideways scroll.
 */

const glyph = {
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.6,
  strokeLinecap: "round" as const,
  strokeLinejoin: "round" as const,
  "aria-hidden": true,
};

const NAV: { href: string; label: string; short: string; icon: ReactNode }[] = [
  {
    href: "/management",
    label: "Mission control",
    short: "Overview",
    icon: (
      <svg {...glyph} className="h-4 w-4 shrink-0">
        <circle cx="12" cy="12" r="8.5" />
        <path d="M12 12 17 7" />
        <path d="M12 3.5v2M20.5 12h-2M12 20.5v-2M3.5 12h2" />
      </svg>
    ),
  },
  {
    href: "/management/funds",
    label: "Funds",
    short: "Funds",
    icon: (
      <svg {...glyph} className="h-4 w-4 shrink-0">
        <path d="M4 20V10l8-5 8 5v10" />
        <path d="M8 20v-6M12 20v-6M16 20v-6M3 20h18" />
      </svg>
    ),
  },
  {
    href: "/management/investors",
    label: "Investors",
    short: "Investors",
    icon: (
      <svg {...glyph} className="h-4 w-4 shrink-0">
        <circle cx="9" cy="8" r="3.2" />
        <path d="M3.5 19.5a5.5 5.5 0 0 1 11 0" />
        <path d="M16 5.2a3 3 0 0 1 0 5.6M17.5 14.2a5 5 0 0 1 3 5.3" />
      </svg>
    ),
  },
  {
    href: "/management/analytics",
    label: "Analytics",
    short: "Analytics",
    icon: (
      <svg {...glyph} className="h-4 w-4 shrink-0">
        <path d="M3.5 20.5h17" />
        <path d="m4.5 16 4.5-5 3.5 3 7-8" />
        <path d="M15.5 6h4v4" />
      </svg>
    ),
  },
  {
    href: "/management/updates",
    label: "Investor letters",
    short: "Letters",
    icon: (
      <svg {...glyph} className="h-4 w-4 shrink-0">
        <rect x="3.5" y="5.5" width="17" height="13" rx="2" />
        <path d="m4 7 8 6 8-6" />
      </svg>
    ),
  },
  {
    href: "/management/reports",
    label: "Reports",
    short: "Reports",
    icon: (
      <svg {...glyph} className="h-4 w-4 shrink-0">
        <path d="M7 3.5h7l4 4v13H7z" />
        <path d="M14 3.5v4h4M10 12h5M10 15.5h5" />
      </svg>
    ),
  },
  {
    href: "/management/roles",
    label: "Roles and audit",
    short: "Roles",
    icon: (
      <svg {...glyph} className="h-4 w-4 shrink-0">
        <path d="M12 3.5 19 6v5.5c0 4.2-3 7.4-7 9-4-1.6-7-4.8-7-9V6z" />
        <path d="m9 12 2 2 4-4" />
      </svg>
    ),
  },
];

function isActive(path: string, href: string): boolean {
  if (href === "/management") return path === "/management";
  return path === href || path.startsWith(`${href}/`);
}

export function ManagementFrame({ children }: { children: ReactNode }) {
  const path = usePathname() ?? "/management";
  const owner = useIsOwner();
  const role = useMgmtRole();
  const access = role?.label ?? (owner ? "Owner" : "Read-only");
  const clock = useIstClock();
  const { on: presenting } = usePresentation();
  const renew = useCallback(async () => {
    try {
      return (await fetch("/api/session", { method: "PUT" })).ok;
    } catch {
      return false;
    }
  }, []);
  const endSession = useCallback(() => void signOut(), []);

  return (
    <div className="grid grid-cols-1 gap-5 lg:grid-cols-[12.5rem_minmax(0,1fr)] lg:gap-7">
      <SessionTimeout signedInAt={readSignedAt} renew={renew} signOut={endSession} />
      {/* the rail */}
      <aside className="max-lg:hidden">
        <div className="sticky top-6 space-y-5">
          <div>
            <p className="text-[0.625rem] font-semibold uppercase tracking-[0.3em] text-brand">Meridian</p>
            <p className="mt-1 text-lg font-light tracking-[0.04em] text-ink">Management</p>
            <div className="mt-2 h-px rule-gold" />
          </div>
          <nav aria-label="Management">
            <ul className="space-y-1">
              {NAV.map((n) => {
                const active = isActive(path, n.href);
                return (
                  <li key={n.href} className="relative">
                    {active && <span className="mc-tick absolute -left-3 top-1.5 bottom-1.5 w-0.5 rounded-full bg-brand" aria-hidden="true" />}
                    <Link
                      href={n.href}
                      aria-current={active ? "page" : undefined}
                      className={`flex min-h-[38px] items-center gap-2.5 rounded-lg px-3 text-xs font-medium tracking-[0.04em] transition-colors ${
                        active ? "nav-active" : "text-ink-secondary hover:bg-surface-raised hover:text-ink"
                      }`}
                    >
                      {n.icon}
                      {n.label}
                    </Link>
                  </li>
                );
              })}
            </ul>
          </nav>
          <div className="space-y-2 rounded-lg border border-hairline px-3 py-3">
            <div className="flex items-center justify-between text-[0.625rem] uppercase tracking-[0.16em] text-ink-muted">
              <span>IST</span>
              <span className="font-mono text-xs tracking-normal tabular-nums text-ink">{clock ?? "--:--:--"}</span>
            </div>
            <div className="flex items-center justify-between gap-2 text-[0.625rem] uppercase tracking-[0.16em] text-ink-muted">
              <span>Access</span>
              <span className={access === "Owner" ? "text-brand" : "text-ink-secondary"}>{access}</span>
            </div>
            {presenting && (
              <div className="flex items-center justify-between gap-2 text-[0.625rem] uppercase tracking-[0.16em] text-ink-muted">
                <span>Figures</span>
                <span className="text-warning">Masked</span>
              </div>
            )}
          </div>
          <Link href="/operator" className="block px-3 text-2xs uppercase tracking-[0.14em] text-ink-muted transition-colors hover:text-brand">
            ← Algorithms
          </Link>
        </div>
      </aside>

      {/* phones and tablets */}
      <nav aria-label="Management" className="lg:hidden">
        <div className="flex items-center justify-between gap-3 pb-3">
          <p className="text-[0.625rem] font-semibold uppercase tracking-[0.3em] text-brand">Management</p>
          <span className="font-mono text-2xs tabular-nums text-ink-muted">
            {clock ? `${clock} IST` : ""} · {access}
          </span>
        </div>
        <ul className="grid grid-cols-4 gap-1 rounded-xl border border-hairline bg-surface-raised/60 p-1 sm:grid-cols-7">
          {NAV.map((n) => {
            const active = isActive(path, n.href);
            return (
              <li key={n.href} className="min-w-0">
                <Link
                  href={n.href}
                  aria-current={active ? "page" : undefined}
                  className={`flex min-h-[44px] flex-col items-center justify-center gap-0.5 rounded-lg px-1 text-[0.625rem] font-semibold uppercase tracking-[0.1em] transition-colors ${
                    active ? "nav-active" : "text-ink-muted hover:text-ink"
                  }`}
                >
                  {n.icon}
                  <span className="max-w-full truncate">{n.short}</span>
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="min-w-0">{children}</div>
    </div>
  );
}

/** A page's title row: kicker, title, a line of context, and its actions. */
export function PageHead({ kicker, title, sub, actions }: { kicker: string; title: ReactNode; sub?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mc-rise mb-5 flex flex-wrap items-end justify-between gap-x-4 gap-y-3">
      <div className="min-w-0">
        <p className="text-[0.625rem] font-semibold uppercase tracking-[0.28em] text-brand">{kicker}</p>
        <h1 className="mt-1.5 text-2xl font-light tracking-[0.03em] text-ink sm:text-3xl">{title}</h1>
        {sub && <div className="mt-1 text-xs text-ink-secondary">{sub}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
