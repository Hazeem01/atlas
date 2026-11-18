"use client";

import { AppShell } from "@/components/AppShell";

/**
 * Route error boundary (Stage 12.1, D-12).
 *
 * Shows an honest failure state inside the app shell rather than a bare Next.js
 * error screen. The underlying error is deliberately not rendered: it may carry
 * internal detail, and Atlas must degrade honestly without leaking internals.
 */
export default function ErrorBoundary({ reset }: { reset: () => void }) {
  return (
    <AppShell showNav={false} narrow>
      <h1>Something went wrong</h1>
      <p role="alert">
        Atlas could not display this screen. Your stored data was not changed.
        No research, prices, or calculations are shown, because Atlas does not
        display values it cannot verify.
      </p>
      <p>
        <button type="button" onClick={reset}>
          Try again
        </button>
      </p>
    </AppShell>
  );
}
