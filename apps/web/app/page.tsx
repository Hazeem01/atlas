"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { AppShell } from "@/components/AppShell";
import {
  AtlasApiError,
  fetchCurrentUser,
  fetchPortfolio,
  fetchWatchlist,
  type AuthUser,
  type PortfolioResponse,
  type WatchlistItem,
} from "@/lib/api";
import { FRAMING_AUTH, FRAMING_WITH_DATA } from "@/lib/framing";
import {
  formatUsdPrice,
  instrumentTypeLabel,
} from "@/lib/instruments/display";
import {
  formatConcentration,
  formatWeight,
  isMissingPrice,
} from "@/lib/portfolio/helpers";
import styles from "./page.module.css";

type AuthState =
  | { status: "loading" }
  | { status: "anonymous" }
  | { status: "authenticated"; user: AuthUser };

/**
 * Stage 10 home — Research Foundation landing (J1).
 * Summaries only: no predictions, signals, Market Context, or Decision cards.
 */
export default function Home() {
  const [auth, setAuth] = useState<AuthState>({ status: "loading" });
  const [watchlist, setWatchlist] = useState<WatchlistItem[] | null>(null);
  const [portfolio, setPortfolio] = useState<PortfolioResponse | null>(null);
  const [summaryError, setSummaryError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const user = await fetchCurrentUser();
      if (!user) {
        setAuth({ status: "anonymous" });
        setWatchlist(null);
        setPortfolio(null);
        return;
      }
      setAuth({ status: "authenticated", user });
      setSummaryError(null);
      try {
        const [wl, pf] = await Promise.all([
          fetchWatchlist(),
          fetchPortfolio(),
        ]);
        setWatchlist(wl.items);
        setPortfolio(pf);
      } catch (err) {
        setWatchlist(null);
        setPortfolio(null);
        if (err instanceof AtlasApiError) {
          setSummaryError(err.message);
        } else {
          setSummaryError("Unable to load workspace summaries.");
        }
      }
    } catch {
      setAuth({ status: "anonymous" });
      setWatchlist(null);
      setPortfolio(null);
    }
  }, []);

  useEffect(() => {
    void refresh();
  }, [refresh]);

  if (auth.status === "loading") {
    return (
      <AppShell showNav={false} framing={FRAMING_AUTH}>
        <p className={styles.sessionNote} role="status">
          Checking session…
        </p>
      </AppShell>
    );
  }

  if (auth.status === "anonymous") {
    return (
      <AppShell showNav={false} framing={FRAMING_AUTH} narrow>
        <h1 className={styles.headline}>
          Research and portfolio records in one place
        </h1>
        <p className={styles.support}>
          A workstation for reviewing US equities and ETFs alongside a manually
          maintained book — with sourced evidence, not forecasts.
        </p>
        <p className={styles.sessionNote}>
          Sign in or register to establish your private workspace. Atlas does
          not require a broker connection.
        </p>
        <p className={styles.ctaRow}>
          <Link className={styles.ctaPrimary} href="/register">
            Register
          </Link>
          <Link className={styles.ctaSecondary} href="/login">
            Sign in
          </Link>
        </p>
      </AppShell>
    );
  }

  const pricedCount =
    portfolio?.totals.concentration.priced_holding_count ?? 0;
  const holdingCount = portfolio?.totals.concentration.holding_count ?? 0;
  const watchCount = watchlist?.length ?? 0;

  return (
    <AppShell user={auth.user} framing={FRAMING_WITH_DATA}>
      <h1 className={styles.headline}>Your research workspace</h1>
      <p className={styles.support}>
        Search instruments, keep a watchlist, maintain your book, and read
        horizon-tagged research with Evidence provenance.
      </p>

      {summaryError ? (
        <p className={styles.error} role="alert">
          {summaryError}
        </p>
      ) : null}

      <section className={styles.panel} aria-labelledby="watchlist-summary">
        <h2 id="watchlist-summary" className={styles.panelTitle}>
          Watchlist
        </h2>
        {watchlist === null && !summaryError ? (
          <p className={styles.sessionNote} role="status">
            Loading watchlist…
          </p>
        ) : null}
        {watchlist && watchCount === 0 ? (
          <>
            <p className={styles.sessionNote}>
              Your watchlist is empty. Search for a supported equity or ETF and
              add it from the instrument page.
            </p>
            <p className={styles.sessionNote}>
              <Link className={styles.inlineLink} href="/instruments">
                Search instruments
              </Link>
            </p>
          </>
        ) : null}
        {watchlist && watchCount > 0 ? (
          <>
            <p className={styles.sessionNote}>
              {watchCount} instrument{watchCount === 1 ? "" : "s"} watched.
            </p>
            <ul className={styles.summaryList}>
              {watchlist.slice(0, 5).map((item) => (
                <li key={item.id}>
                  <Link
                    className={styles.inlineLink}
                    href={`/instruments/${encodeURIComponent(item.symbol)}`}
                  >
                    {item.symbol}
                  </Link>
                  <span className={styles.meta}>
                    {" "}
                    · {instrumentTypeLabel(item.instrument_type)}
                    {item.quote.availability !== "MISSING" && item.quote.price
                      ? ` · ${formatUsdPrice(item.quote.price)}`
                      : " · quote unavailable"}
                  </span>
                </li>
              ))}
            </ul>
            <p className={styles.sessionNote}>
              <Link className={styles.inlineLink} href="/watchlist">
                Open watchlist
              </Link>
            </p>
          </>
        ) : null}
      </section>

      <section className={styles.panel} aria-labelledby="portfolio-summary">
        <h2 id="portfolio-summary" className={styles.panelTitle}>
          Portfolio
        </h2>
        {portfolio === null && !summaryError ? (
          <p className={styles.sessionNote} role="status">
            Loading portfolio…
          </p>
        ) : null}
        {portfolio && holdingCount === 0 ? (
          <>
            <p className={styles.sessionNote}>
              Your manually maintained portfolio has no holdings yet.
            </p>
            <p className={styles.sessionNote}>
              <Link className={styles.inlineLink} href="/portfolio">
                Open portfolio
              </Link>
            </p>
          </>
        ) : null}
        {portfolio && holdingCount > 0 ? (
          <>
            <p className={styles.sessionNote}>
              {holdingCount} holding{holdingCount === 1 ? "" : "s"}
              {pricedCount > 0
                ? ` · ${pricedCount} priced · largest weight ${formatConcentration(portfolio.totals.concentration.largest_weight)}`
                : " · no priced holdings yet"}
            </p>
            {portfolio.as_of ? (
              <p className={styles.sessionNote}>
                Valuation as of {portfolio.as_of}
                {portfolio.totals.total_priced_market_value != null
                  ? ` · priced market value ${formatUsdPrice(portfolio.totals.total_priced_market_value)}`
                  : null}
              </p>
            ) : null}
            <ul className={styles.summaryList}>
              {portfolio.holdings.slice(0, 5).map((holding) => (
                <li key={holding.id}>
                  <Link
                    className={styles.inlineLink}
                    href={`/instruments/${encodeURIComponent(holding.instrument.symbol)}`}
                  >
                    {holding.instrument.symbol}
                  </Link>
                  <span className={styles.meta}>
                    {isMissingPrice(holding.pricing_status)
                      ? " · price unavailable"
                      : holding.weight != null
                        ? ` · weight ${formatWeight(holding.weight)}`
                        : ""}
                  </span>
                </li>
              ))}
            </ul>
            <p className={styles.sessionNote}>
              <Link className={styles.inlineLink} href="/portfolio">
                Open portfolio
              </Link>
            </p>
          </>
        ) : null}
      </section>

      <section className={styles.panel} aria-labelledby="workflow">
        <h2 id="workflow" className={styles.panelTitle}>
          Research workflow
        </h2>
        <p className={styles.sessionNote}>
          <Link className={styles.inlineLink} href="/instruments">
            Search an instrument
          </Link>
          {" — open identity, delayed/EOD fixture quotes, research lenses, Evidence provenance, and private notes."}
        </p>
      </section>
    </AppShell>
  );
}
