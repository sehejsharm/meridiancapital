"use client";

import { useEffect } from "react";

import { HIDDEN_KEY, TAB_KEY, clearTabMark, shouldSignOut } from "@/lib/awayGuard";
import { signOut } from "@/lib/client-api";

/** Signs out a page that was closed, slept or locked (see lib/awayGuard.ts). Renders nothing. */
export function SessionGuard() {
  useEffect(() => {
    let done = false;
    const end = () => {
      if (done) return;
      done = true;
      clearTabMark();
      // Signing in again returns to this page (lib/returnPath.ts).
      void signOut({ returnHere: true });
    };
    const check = () => {
      let tabMarked: boolean;
      let hiddenAt: number | null;
      try {
        tabMarked = sessionStorage.getItem(TAB_KEY) === "1";
        const raw = sessionStorage.getItem(HIDDEN_KEY);
        hiddenAt = raw ? Number(raw) : null;
      } catch {
        return; // storage blocked: the server's limits still apply
      }
      if (shouldSignOut({ tabMarked, hiddenAt, now: Date.now() })) end();
      else {
        try {
          sessionStorage.removeItem(HIDDEN_KEY);
        } catch {
          /* ignore */
        }
      }
    };
    const onVisibility = () => {
      if (document.visibilityState === "hidden") {
        try {
          sessionStorage.setItem(HIDDEN_KEY, String(Date.now()));
        } catch {
          /* ignore */
        }
      } else {
        check();
      }
    };
    check();
    document.addEventListener("visibilitychange", onVisibility);
    window.addEventListener("pageshow", check);
    window.addEventListener("focus", check);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("pageshow", check);
      window.removeEventListener("focus", check);
    };
  }, []);
  return null;
}
