/**
 * Presentation (external) mode: the desk shown to someone else, with every
 * figure that reveals money or size replaced by a mask.
 *
 * One module-level switch that the formatters in lib/format.ts read, so the
 * masking is done in one place instead of in every card. PresentationProvider
 * sets it before the desk renders and remounts the desk when it changes, so no
 * figure computed under the other setting survives the switch.
 *
 * Pure (no React, no `@/` imports): the tests import it directly.
 */

export const MASK = "•••";
export const PRESENT_KEY = "meridian.present";

let on = false;

export function presenting(): boolean {
  return on;
}

export function setPresenting(value: boolean): void {
  on = value;
}

/** The text as given, or the mask while presenting. For account labels, client codes, sizes. */
export function sensitive(text: string): string {
  return on ? MASK : text;
}

// "₹1,234.56", "-₹ 80", "+Rs. 1,200", "INR 5000": rupee amounts written into free text.
const RUPEE_AMOUNT = /(?:[+\-−]\s?)?(?:₹|\bRs\.?|\bINR)\s?-?[\d,]+(?:\.\d+)?/g;

/**
 * Free text from the engine (journal lines, the tape, a program's own output)
 * with any rupee amount masked while presenting. The formatters cover figures
 * the desk draws itself; these lines arrive already written.
 */
export function maskMoneyText(text: string): string {
  return on ? text.replace(RUPEE_AMOUNT, MASK) : text;
}

/** Whether this browser was left presenting. Storage can throw (private window): off then. */
export function readStoredPresenting(): boolean {
  try {
    return localStorage.getItem(PRESENT_KEY) === "1";
  } catch {
    return false;
  }
}

export function storePresenting(value: boolean): void {
  try {
    if (value) localStorage.setItem(PRESENT_KEY, "1");
    else localStorage.removeItem(PRESENT_KEY);
  } catch {
    /* not kept across reloads; the switch still works for this page */
  }
}
