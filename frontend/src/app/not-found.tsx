import Link from "next/link";

/**
 * A336 (D289 §5) — a wrong URL (e.g. /reports) showed Next's default white
 * 404 inside a dark app. Static server component, same look as /offline, with
 * the way back to Today.
 */
export default function NotFound() {
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 px-6 text-center">
      <p className="text-5xl font-semibold tabular-nums text-muted-foreground" aria-hidden="true">
        404
      </p>
      <h1 className="text-xl font-semibold">Page not found</h1>
      <p className="max-w-sm text-sm text-muted-foreground">
        This page doesn&apos;t exist or has moved. Your training is one tap away.
      </p>
      <div className="flex flex-col gap-2 pt-2">
        <Link
          href="/today"
          className="flex min-h-[44px] items-center justify-center rounded-md bg-primary px-6 text-sm font-medium text-primary-foreground"
        >
          Go to Today
        </Link>
        <Link
          href="/week"
          className="flex min-h-[44px] items-center justify-center rounded-md border px-6 text-sm font-medium"
        >
          Go to Week
        </Link>
      </div>
    </div>
  );
}
