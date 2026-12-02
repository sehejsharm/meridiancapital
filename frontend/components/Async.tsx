"use client";

import type { ReactNode } from "react";

import { Empty, Skeleton } from "@/components/ui";
import { isEmptyValue, isStale, resourceView, type ResourceState } from "@/lib/resource";

/**
 * One server read on screen in exactly one of four states (lib/resource.ts): a skeleton while it loads, the
 * reason and a Retry when it failed, the page's empty text only after a successful empty answer, and the data.
 * A refresh that fails while data is held keeps the data and adds a quiet "could not refresh" line.
 */
export function Async<T>({
  resource,
  children,
  isEmpty = isEmptyValue,
  empty = "Nothing here.",
  skeleton,
  rows = 4,
  what = "this",
}: {
  resource: ResourceState<T> & { reload?: () => void };
  children: (data: T) => ReactNode;
  isEmpty?: (data: T) => boolean;
  /** Shown only after a successful answer with nothing in it. */
  empty?: ReactNode;
  skeleton?: ReactNode;
  rows?: number;
  /** Names the thing in the error line: "Could not load the blotter". */
  what?: string;
}) {
  const view = resourceView(resource, isEmpty);
  if (view === "loading") return <>{skeleton ?? <Skeleton rows={rows} />}</>;
  if (view === "error") return <ErrorState what={what} error={resource.error} onRetry={resource.reload} />;
  if (view === "empty") return <Empty>{empty}</Empty>;
  return (
    <>
      {children(resource.data as T)}
      {resource.revalidating && !resource.error && (
        <p role="status" className="mt-2 text-2xs text-ink-muted">
          Showing the answer from {new Date(resource.at ?? Date.now()).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Kolkata" })} IST while it updates…
        </p>
      )}
      {isStale(resource) && (
        <p role="status" className="mt-2 text-2xs text-warning">
          Could not refresh {what} ({resource.error}); showing the last answer.{" "}
          {resource.reload && (
            <button type="button" onClick={resource.reload} className="underline underline-offset-2">
              Retry
            </button>
          )}
        </p>
      )}
    </>
  );
}

export function ErrorState({ what = "this", error, onRetry }: { what?: string; error: string | null; onRetry?: () => void }) {
  return (
    <div
      role="alert"
      className="flex min-h-[7rem] flex-col items-center justify-center gap-2 rounded-md border border-dashed border-critical/50 px-4 py-6 text-center text-xs text-ink-secondary"
    >
      <span>
        Could not load {what}
        {error ? `: ${error}` : "."}
      </span>
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="rounded-md border border-hairline px-3 py-1.5 text-2xs font-medium uppercase tracking-[0.1em] text-ink hover:bg-surface-raised touch:min-h-[40px]"
        >
          Retry
        </button>
      )}
    </div>
  );
}
