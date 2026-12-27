/** The desk's day is India's, whatever time zone the browser is set to. */
const IST_DAY = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata", year: "numeric", month: "2-digit", day: "2-digit" });

/** Today's date in India (or the date there at another moment), YYYY-MM-DD. The one place that works it out. */
export function istToday(now = new Date()): string {
  return IST_DAY.format(now);
}
