import { Logo } from "@/components/Logo";
import { NotFoundActions } from "@/components/NotFoundActions";

export const metadata = { title: "Off the chart · Meridian Capital" };

/**
 * Every unmatched URL lands here. Signed-out visitors never do (the proxy sends them to a
 * sign-in first). The wording and the ways back follow the part of the site the visitor was in
 * (lib/notFoundContext.ts): the desk, management, or the partners' portal.
 */
export default function NotFound() {
  return (
    <main className="pt-safe relative flex min-h-[100dvh] items-center justify-center px-6 py-12">
      <div className="pointer-events-none fixed inset-0 plane-grid" aria-hidden="true" />

      <div className="relative w-full max-w-sm text-center">
        <Logo size={72} className="mx-auto text-brand" />

        <p className="mt-8 text-2xs font-semibold uppercase tracking-[0.2em] text-brand">
          404 · off the chart
        </p>
        <h1 className="mt-3 text-xl font-semibold text-ink">There is nothing at this address.</h1>
        <NotFoundActions />
      </div>
    </main>
  );
}
