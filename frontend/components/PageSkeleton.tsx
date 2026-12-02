/**
 * What a page shows while its code and first data load after a route change, instead of the full-
 * screen splash (lib/splash.ts): the frame (header, navigation) stays and the content area holds the
 * shape of a page. Used by the loading.tsx files of the desk, the entry pages, mission control and
 * the partners' portal. No figures, no guesses: grey bars only.
 */
export function PageSkeleton({ cards = 3, kpis = 4 }: { cards?: number; kpis?: number }) {
  const bar = "animate-pulse rounded bg-surface-raised";
  return (
    <div role="status" aria-busy="true" aria-live="polite" className="space-y-5" data-testid="page-skeleton">
      <span className="sr-only">Loading the page</span>
      <div className={`h-6 w-48 ${bar}`} aria-hidden="true" />
      {kpis > 0 && (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4" aria-hidden="true">
          {Array.from({ length: kpis }, (_, i) => (
            <div key={i} className="space-y-3 rounded-xl border border-hairline bg-surface p-4">
              <div className={`h-3 w-24 ${bar}`} />
              <div className={`h-7 w-32 max-w-full ${bar}`} />
            </div>
          ))}
        </div>
      )}
      {Array.from({ length: cards }, (_, i) => (
        <div key={i} className="space-y-3 rounded-xl border border-hairline bg-surface p-5" aria-hidden="true">
          <div className={`h-3 w-32 ${bar}`} />
          {Array.from({ length: 4 }, (_, j) => (
            <div key={j} className={`h-4 ${bar}`} style={{ width: `${92 - j * 13}%` }} />
          ))}
        </div>
      ))}
    </div>
  );
}
