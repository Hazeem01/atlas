"use client";

import type { FormEvent } from "react";
import { useState, useTransition } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { AppShell } from "@/components/AppShell";
import {
  AtlasApiError,
  searchInstruments,
  type InstrumentListItem,
} from "@/lib/api";
import {
  redirectIfUnauthorized,
  useRequireAuth,
} from "@/lib/auth/useRequireAuth";
import { searchEmptySupport } from "@/lib/errors/display";
import { instrumentTypeLabel } from "@/lib/instruments/display";
import styles from "./instruments.module.css";

/**
 * Instrument discovery (J2) — authenticated search of EQUITY/ETF only.
 */
export default function InstrumentsSearchPage() {
  const router = useRouter();
  const auth = useRequireAuth();
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<InstrumentListItem[]>([]);
  const [searched, setSearched] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();

  function onSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = query.trim();
    if (!trimmed) {
      setError("Enter a ticker or name to search.");
      return;
    }
    setError(null);
    startTransition(async () => {
      try {
        const response = await searchInstruments(trimmed);
        setItems(response.items);
        setSearched(true);
      } catch (err) {
        setItems([]);
        setSearched(true);
        if (redirectIfUnauthorized(err, router)) return;
        if (err instanceof AtlasApiError) {
          setError(err.message);
        } else {
          setError("Search failed. Try again.");
        }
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
      <h1 className={styles.headline}>Instruments</h1>
      <p className={styles.support}>
        Search US equities and ETFs in the development fixture universe. Quotes
        are delayed or end-of-day fixture data — not live market prices.
      </p>

      <form className={styles.searchRow} onSubmit={onSearch} noValidate>
        <label className="visually-hidden" htmlFor="instrument-query">
          Ticker or name
        </label>
        <input
          id="instrument-query"
          className={styles.input}
          type="search"
          name="query"
          placeholder="Ticker or name (e.g. AAPL, SPY)"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          autoComplete="off"
        />
        <button className={styles.button} type="submit" disabled={pending}>
          {pending ? "Searching…" : "Search"}
        </button>
      </form>

      {error ? (
        <p className={styles.error} role="alert">
          {error}
        </p>
      ) : null}

      {!pending && searched && items.length === 0 && !error ? (
        <p className={styles.note} role="status">
          {searchEmptySupport()}
        </p>
      ) : null}

      {items.length > 0 ? (
        <ul className={styles.results}>
          {items.map((item) => (
            <li key={item.id}>
              <Link
                className={styles.resultLink}
                href={`/instruments/${encodeURIComponent(item.symbol)}`}
              >
                <span className={styles.symbol}>{item.symbol}</span>
                <span className={styles.meta}>{item.name}</span>
                <span className={styles.type}>
                  {instrumentTypeLabel(item.instrument_type)}
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
    </AppShell>
  );
}
