import Link from "next/link";

import { AppShell } from "@/components/AppShell";

/**
 * Route boundary for unknown paths (Stage 12.1, D-12).
 * Keeps D14 framing and the app shell instead of a bare Next.js page.
 */
export default function NotFound() {
  return (
    <AppShell showNav={false} narrow>
      <h1>Page not found</h1>
      <p>
        That page does not exist in Atlas. Nothing was changed in your
        portfolio, watchlist, or notes.
      </p>
      <p>
        <Link href="/">Return to the Atlas home page</Link>
      </p>
    </AppShell>
  );
}
