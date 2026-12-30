"use client";

import type { ReactNode } from "react";
import { createPortal } from "react-dom";

/**
 * Draws a dialog over the whole screen, the header and the phone's tab bar included. In its place inside the page a
 * dialog belongs to the page's layer, which lies under both: on a phone its last buttons ("Cancel", "Remove for good")
 * were half hidden behind the tab bar. Only for what is drawn after a tap: there is no document on the server.
 */
export function OverPage({ children }: { children: ReactNode }) {
  return createPortal(children, document.body);
}
