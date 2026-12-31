/**
 * How much of a long list is on the page. A year of trades is 500 rows of 25 elements each, and a phone needed
 * 1.6 seconds to build them before it showed the first one. A list starts with about a screenful and grows as
 * its end comes near the screen; on a wide screen the rest follows by itself once the first rows are up, so
 * the browser's own search and print see all of it. Pure: the tests import it.
 */
export const FIRST_ROWS = 40;
export const MORE_ROWS = 80;

/** How many of `total` rows to draw next. */
export function grown(drawn: number, total: number, step: number = MORE_ROWS): number {
  return Math.min(Math.max(drawn, 0) + Math.max(step, 1), Math.max(total, 0));
}

/** The words on the button under a list that is not drawn to its end. */
export function moreLabel(drawn: number, total: number): string {
  const left = total - drawn;
  return `Show more (${left.toLocaleString("en-IN")} left)`;
}
