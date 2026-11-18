"use client";

import { useCallback, useEffect, useRef, useState, useTransition } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { AppShell } from "@/components/AppShell";
import {
  AtlasApiError,
  fetchWatchlist,
  removeFromWatchlist,
  type WatchlistItem,
} from "@/lib/api";
import {
  redirectIfUnauthorized,
  useRequireAuth,
} from "@/lib/auth/useRequireAuth";
import {
  cadenceLabel,
  formatAsOf,
  formatUsdPrice,
  freshnessSummary,
  instrumentTypeLabel,
  isMissingQuote,
} from "@/lib/instruments/display";
import {
  WATCHLIST_EMPTY_HEADLINE,
  WATCHLIST_EMPTY_SUPPORT,
  WATCHLIST_MISSING_QUOTE,
} from "@/lib/watchlist/helpers";
import styles from "./watchlist.module.css";

/**
 * Watchlist (J3) — authenticated list with quote/as-of and remove.
 * No alerts, recommendations, or signal UI.
 */
export default function WatchlistPage() {
  const router = useRouter();
  const auth = useRequireAuth();
  const [items, setItems] = useState<WatchlistItem[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);
  const [pending, startTransition] = useTransition();
  const [removing, setRemoving] = useState<string | null>(null);
  const [activity, setActivity] = useState<string | null>(null);
  const activityRef = useRef<HTMLParagraphElement | null>(null);

  useEffect(() => {
    if (activity) {
      activityRef.current?.focus();
    }
  }, [activity]);

  const load = useCallback(async () => {
    const response = await fetchWatchlist();
    setItems(response.items);
  }, []);

  useEffect(() => {
    if (auth.status !== "authenticated") return;
    let cancelled = false;
    void (async () => {
      try {
        await load();
        if (!cancelled) {
          setError(null);
          setLoaded(true);
        }
      } catch (err) {
        if (cancelled) return;
        if (redirectIfUnauthorized(err, router)) return;
        setError(
          err instanceof AtlasApiError
            ? err.message
            : "Unable to load watchlist.",
        );
        setLoaded(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [auth.status, load, router]);

  function onRemove(item: WatchlistItem) {
    setError(null);
    setActivity(null);
    setRemoving(item.symbol);
    startTransition(async () => {
      try {
        await removeFromWatchlist(item.symbol);
        await load();
        // The focused button unmounts with its row; move focus somewhere real.
        setActivity(`Removed ${item.symbol} from your watchlist.`);
      } catch (err) {
        if (redirectIfUnauthorized(err, router)) return;
        setError(
          err instanceof AtlasApiError
            ? err.message
            : "Unable to remove from watchlist.",
        );
      } finally {
        setRemoving(null);
      }
    });
  }

  if (auth.status === "loading") {
    return (
      <AppShell showNav>
        <p className={styles.note} role="status">
          Checking session…
        </p>
      </AppShell>
    );
  }

  return (
    <AppShell user={auth.user}>
      <h1 className={styles.headline}>Watchlist</h1>
      <p className={styles.support}>
        Private list of instruments you are following. Quotes are delayed or
        end-of-day fixture data — not live market prices. No alerts in v0.1.
      </p>

      {/* Persistent live regions so a changed message is still announced. */}
      <div aria-live="assertive" aria-atomic="true">
        {error ? <p className={styles.error}>{error}</p> : null}
      </div>
      <div aria-live="polite" aria-atomic="true">
        {activity ? (
          <p className={styles.note} ref={activityRef} tabIndex={-1}>
            {activity}
          </p>
        ) : null}
      </div>

      {!loaded && !error ? (
        <p className={styles.note} role="status">
          Loading watchlist…
        </p>
      ) : null}

      {loaded && items.length === 0 && !error ? (
        <div className={styles.empty}>
          <h2 className={styles.emptyTitle}>{WATCHLIST_EMPTY_HEADLINE}</h2>
          <p className={styles.note}>{WATCHLIST_EMPTY_SUPPORT}</p>
          <p className={styles.note}>
            <Link className={styles.inlineLink} href="/instruments">
              Search instruments
            </Link>
          </p>
        </div>
      ) : null}

      {items.length > 0 ? (
        <>
        <h2 className={styles.sectionTitle}>Followed instruments</h2>
        <ul className={styles.list}>
          {items.map((item) => (
            <li key={item.id} className={styles.row}>
              <div className={styles.rowMain}>
                <Link
                  className={styles.symbol}
                  href={`/instruments/${encodeURIComponent(item.symbol)}`}
                >
                  {item.symbol}
                </Link>
                <span className={styles.meta}>{item.name}</span>
                <span className={styles.type}>
                  {instrumentTypeLabel(item.instrument_type)}
                </span>
              </div>
              <div className={styles.quoteBlock}>
                <span
                  className={
                    isMissingQuote(item.quote.availability)
                      ? styles.missing
                      : undefined
                  }
                >
                  {isMissingQuote(item.quote.availability)
                    ? WATCHLIST_MISSING_QUOTE
                    : formatUsdPrice(item.quote.price)}
                </span>
                <span className={styles.quoteMeta}>
                  {isMissingQuote(item.quote.availability)
                    ? "No as-of time"
                    : `${cadenceLabel(item.quote.cadence)} · ${formatAsOf(item.quote.as_of)}`}
                </span>
                <span className={styles.quoteMeta}>
                  {freshnessSummary(item.quote)}
                </span>
              </div>
              <button
                type="button"
                className={styles.removeButton}
                onClick={() => onRemove(item)}
                disabled={pending && removing === item.symbol}
              >
                {pending && removing === item.symbol
                  ? "Removing…"
                  : "Remove from watchlist"}
              </button>
            </li>
          ))}
        </ul>
        </>
      ) : null}
    </AppShell>
  );
}
