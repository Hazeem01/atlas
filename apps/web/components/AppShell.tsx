"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState, useTransition, type ReactNode } from "react";

import { AtlasApiError, logout, type AuthUser } from "@/lib/api";
import { FRAMING_BANNER, FRAMING_WITH_DATA } from "@/lib/framing";
import styles from "./AppShell.module.css";

export type AppShellProps = {
  children: ReactNode;
  /** Authenticated user for account strip; omit on public auth pages. */
  user?: AuthUser | null;
  /** Show primary research nav (Home / Instruments / Watchlist / Portfolio). */
  showNav?: boolean;
  /** Narrower main column (auth / marketing). */
  narrow?: boolean;
  /** Override framing footer copy. */
  framing?: string;
  /** Optional aria-label for primary nav. */
  navLabel?: string;
};

const NAV_ITEMS = [
  { href: "/", label: "Home" },
  { href: "/instruments", label: "Instruments" },
  { href: "/watchlist", label: "Watchlist" },
  { href: "/portfolio", label: "Portfolio" },
] as const;

function navIsCurrent(pathname: string, href: string): boolean {
  if (href === "/") {
    return pathname === "/";
  }
  return pathname === href || pathname.startsWith(`${href}/`);
}

/**
 * Shared authenticated research workstation chrome.
 * Brand + primary nav + optional account + unobtrusive framing.
 */
export function AppShell({
  children,
  user = null,
  showNav = true,
  narrow = false,
  framing = FRAMING_WITH_DATA,
  navLabel = "Primary",
}: AppShellProps) {
  const pathname = usePathname() ?? "/";
  const router = useRouter();
  const [pending, startTransition] = useTransition();
  const [logoutError, setLogoutError] = useState<string | null>(null);

  function onLogout() {
    setLogoutError(null);
    startTransition(async () => {
      try {
        await logout();
        router.replace("/login");
        router.refresh();
      } catch (err) {
        if (err instanceof AtlasApiError) {
          setLogoutError(err.message);
        } else {
          setLogoutError("Sign-out failed. Try again.");
        }
      }
    });
  }

  return (
    <div className={styles.shell}>
      <a href="#main-content" className={styles.skipLink}>
        Skip to main content
      </a>
      <header className={styles.header}>
        <Link href="/" className={styles.brand}>
          Atlas
        </Link>
        <div className={styles.headerRight}>
          {showNav ? (
            <nav className={styles.nav} aria-label={navLabel}>
              {NAV_ITEMS.map((item) => (
                <Link
                  key={item.href}
                  href={item.href}
                  className={
                    navIsCurrent(pathname, item.href) ? styles.navCurrent : undefined
                  }
                  aria-current={
                    navIsCurrent(pathname, item.href) ? "page" : undefined
                  }
                >
                  {item.label}
                </Link>
              ))}
            </nav>
          ) : null}
          {user ? (
            <div className={styles.account}>
              <span>{user.email}</span>
              <button
                type="button"
                onClick={onLogout}
                disabled={pending}
                aria-busy={pending}
              >
                {pending ? "Signing out…" : "Sign out"}
              </button>
            </div>
          ) : null}
          {logoutError ? (
            <p role="alert" style={{ color: "var(--danger)", margin: 0, fontSize: "0.85rem" }}>
              {logoutError}
            </p>
          ) : null}
        </div>
      </header>

      <p className={styles.banner}>{FRAMING_BANNER}</p>

      <main
        id="main-content"
        tabIndex={-1}
        className={narrow ? `${styles.main} ${styles.mainNarrow}` : styles.main}
      >
        {children}
      </main>

      <footer className={styles.footer}>
        <p className={styles.framing}>{framing}</p>
      </footer>
    </div>
  );
}
