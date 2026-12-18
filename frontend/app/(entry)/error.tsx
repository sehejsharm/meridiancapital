"use client";

import { useEffect } from "react";

import { CrashNotice } from "@/components/CrashNotice";

/** Management, admin and the operator home: a failing page shows the notice inside the frame
 *  (with the way to Controls) instead of the whole site falling back to the root error page. */
export default function EntryError({
  error,
  retry,
}: {
  error: Error & { digest?: string };
  retry: () => void;
}) {
  useEffect(() => {
    console.error(error);
  }, [error]);
  return <CrashNotice error={error} retry={retry} />;
}
