/**
 * Roughly where a visitor is, from the hosting platform's own request headers only.
 *
 * Vercel adds x-vercel-ip-city (percent-encoded), x-vercel-ip-country-region and
 * x-vercel-ip-country to every request it serves. Nothing is looked up from a third
 * party: without those headers (a local build, another host) there is no location,
 * and a pending sign-in request says nothing about where it came from rather than guess.
 */
export function clientGeo(headers: Headers): string {
  const part = (name: string, max: number) => {
    const raw = headers.get(name);
    if (!raw) return "";
    let text = raw;
    try {
      text = decodeURIComponent(raw);
    } catch {
      /* not percent-encoded */
    }
    return text.replace(/[^\p{L}\p{N} .'-]/gu, "").trim().slice(0, max);
  };
  return [part("x-vercel-ip-city", 40), part("x-vercel-ip-country-region", 8), part("x-vercel-ip-country", 4)]
    .filter(Boolean)
    .join(", ");
}
