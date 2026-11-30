"use client";

import { ClientApiError, apiGet } from "@/lib/client-api";
import type { Me } from "@/lib/audit";

/**
 * Who is signed in. A control plane from before named operators has no
 * /auth/me: its one password is the owner's, so that reads as the owner.
 */
export async function fetchMe(): Promise<Me & { legacy?: boolean }> {
  try {
    const me = await apiGet<Partial<Me>>("/auth/me");
    return {
      operator: me.operator ?? "owner",
      display_name: me.display_name || me.operator || "Owner",
      role: me.role === "operator" ? "operator" : "owner",
    };
  } catch (e) {
    if (e instanceof ClientApiError && e.status === 404) {
      return { operator: "owner", display_name: "Owner", role: "owner", legacy: true };
    }
    throw e;
  }
}

/** A message for an admin call that failed, naming the fix where there is one. */
export function adminError(e: unknown, what: string): string {
  if (e instanceof ClientApiError) {
    if (e.status === 404) return `This server does not support ${what} yet — update the VM (git pull and install.sh), then try again.`;
    if (e.status === 403) return e.message === "owner only" ? "Only the owner can do this." : e.message;
    return e.message;
  }
  return e instanceof Error ? e.message : `could not load ${what}`;
}
