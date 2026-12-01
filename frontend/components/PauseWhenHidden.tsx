"use client";

import { useEffect } from "react";

/**
 * Marks the page while its tab is hidden (html[data-hidden]), so the welcome's
 * endless CSS motion holds still instead of running for nobody (globals.css,
 * "Entrance motion"). Renders nothing.
 */
export function PauseWhenHidden() {
  useEffect(() => {
    const root = document.documentElement;
    const sync = () => {
      if (document.visibilityState === "hidden") root.dataset.hidden = "";
      else delete root.dataset.hidden;
    };
    sync();
    document.addEventListener("visibilitychange", sync);
    return () => {
      document.removeEventListener("visibilitychange", sync);
      delete root.dataset.hidden;
    };
  }, []);
  return null;
}
