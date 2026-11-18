"use client";

import { useCallback, useEffect, useRef, useState, useTransition } from "react";
import type { FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { AppShell } from "@/components/AppShell";
import {
  AtlasApiError,
  addHolding,
  deleteHolding,
  fetchPortfolio,
  patchHolding,
  type PortfolioHolding,
  type PortfolioResponse,
} from "@/lib/api";
import {
  redirectIfUnauthorized,
  useRequireAuth,
} from "@/lib/auth/useRequireAuth";
import {
  formatAsOf,
  formatUsdPrice,
  instrumentTypeLabel,
} from "@/lib/instruments/display";
import {
  PORTFOLIO_CORPORATE_ACTIONS_NOTE,
  PORTFOLIO_EMPTY_HEADLINE,
  PORTFOLIO_EMPTY_SUPPORT,
  PORTFOLIO_FRAMING,
  PORTFOLIO_PNL_LABEL,
  formatConcentration,
  formatPnl,
  formatQuantity,
  formatWeight,
  isMissingPrice,
  pricingStatusLabel,
} from "@/lib/portfolio/helpers";
import styles from "./portfolio.module.css";

type FormState = {
  symbol: string;
  quantity: string;
  averageCost: string;
  acquiredOn: string;
};

const EMPTY_FORM: FormState = {
  symbol: "",
  quantity: "",
  averageCost: "",
  acquiredOn: "",
};

/**
 * Stage 6 portfolio — manually maintained long-only USD book.
 * Maths are server-computed. No recommendations, predictions, or trading UI.
 */
export default function PortfolioPage() {
  const router = useRouter();
  const auth = useRequireAuth();
  const [portfolio, setPortfolio] = useState<PortfolioResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, startTransition] = useTransition();
  const [form, setForm] = useState<FormState>(EMPTY_FORM);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [editForm, setEditForm] = useState<FormState>(EMPTY_FORM);
  const [activity, setActivity] = useState<string | null>(null);
  const activityRef = useRef<HTMLParagraphElement | null>(null);

  useEffect(() => {
    if (activity) {
      activityRef.current?.focus();
    }
  }, [activity]);

  const load = useCallback(async () => {
    const response = await fetchPortfolio();
    setPortfolio(response);
  }, []);

  useEffect(() => {
    if (auth.status !== "authenticated") return;
    let cancelled = false;
    void (async () => {
      try {
        await load();
        if (!cancelled) setError(null);
      } catch (err) {
        if (cancelled) return;
        if (redirectIfUnauthorized(err, router)) return;
        setError(
          err instanceof AtlasApiError
            ? err.message
            : "Unable to load portfolio.",
        );
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [auth.status, load, router]);

  function onAdd(event: FormEvent) {
    event.preventDefault();
    setError(null);
    startTransition(async () => {
      try {
        const response = await addHolding({
          symbol: form.symbol.trim().toUpperCase(),
          quantity: form.quantity.trim(),
          average_cost: form.averageCost.trim() || null,
          acquired_on: form.acquiredOn.trim() || null,
        });
        setPortfolio(response);
        setForm(EMPTY_FORM);
      } catch (err) {
        if (redirectIfUnauthorized(err, router)) return;
        setError(
          err instanceof AtlasApiError
            ? err.message
            : "Unable to add holding.",
        );
      }
    });
  }

  function startEdit(holding: PortfolioHolding) {
    setEditingId(holding.id);
    setEditForm({
      symbol: holding.instrument.symbol,
      quantity: holding.quantity,
      averageCost: holding.average_cost ?? "",
      acquiredOn: holding.acquired_on ?? "",
    });
  }

  function onSaveEdit(event: FormEvent) {
    event.preventDefault();
    if (!editingId) return;
    setError(null);
    startTransition(async () => {
      try {
        const response = await patchHolding(editingId, {
          quantity: editForm.quantity.trim(),
          average_cost: editForm.averageCost.trim() || null,
          acquired_on: editForm.acquiredOn.trim() || null,
        });
        setPortfolio(response);
        setEditingId(null);
        setEditForm(EMPTY_FORM);
      } catch (err) {
        if (redirectIfUnauthorized(err, router)) return;
        setError(
          err instanceof AtlasApiError
            ? err.message
            : "Unable to update holding.",
        );
      }
    });
  }

  function onDelete(holdingId: string, symbol: string) {
    setError(null);
    setActivity(null);
    startTransition(async () => {
      try {
        const response = await deleteHolding(holdingId);
        setPortfolio(response);
        if (editingId === holdingId) {
          setEditingId(null);
        }
        // The focused Delete button unmounts with its row; without this,
        // keyboard focus falls back to <body>.
        setActivity(`Removed ${symbol} from your holdings.`);
      } catch (err) {
        if (redirectIfUnauthorized(err, router)) return;
        setError(
          err instanceof AtlasApiError
            ? err.message
            : "Unable to delete holding.",
        );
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

  const holdings = portfolio?.holdings ?? [];
  const concentration = portfolio?.totals.concentration;

  return (
    <AppShell user={auth.user}>
      <h1 className={styles.headline}>Portfolio</h1>
      <p className={styles.framingBadge}>{PORTFOLIO_FRAMING}</p>
      <p className={styles.support}>
        Long-only USD book. Values use the latest available quote. Missing
        prices are excluded from weight calculations. {PORTFOLIO_PNL_LABEL}.
      </p>
      <p className={styles.support}>{PORTFOLIO_CORPORATE_ACTIONS_NOTE}</p>

      {/* Persistent live regions: a message that changes from one error to
          another must still be announced, which a conditionally mounted
          container cannot guarantee. */}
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

      {!portfolio && !error ? (
        <p className={styles.note} role="status">
          Loading portfolio…
        </p>
      ) : null}

        {portfolio ? (
          <section className={styles.summary} aria-labelledby="portfolio-summary-heading">
            <h2 id="portfolio-summary-heading" className="visually-hidden">
              Portfolio summary
            </h2>
            <div>
              <div className={styles.summaryLabel}>Total priced market value</div>
              <div>
                {formatUsdPrice(portfolio.totals.total_priced_market_value)}
              </div>
            </div>
            <div>
              <div className={styles.summaryLabel}>Largest holding weight</div>
              <div>
                {formatConcentration(concentration?.largest_weight ?? null)}
              </div>
            </div>
            <div>
              <div className={styles.summaryLabel}>Holdings</div>
              <div>
                {concentration?.holding_count ?? 0}
                {concentration
                  ? ` (${concentration.priced_holding_count} priced)`
                  : null}
              </div>
            </div>
            {portfolio.as_of ? (
              <p className={styles.note}>
                Valuation as of {formatAsOf(portfolio.as_of)} (latest available
                quote across priced holdings).
              </p>
            ) : (
              <p className={styles.note}>No priced holdings yet.</p>
            )}
            <p className={styles.note}>{portfolio.valuation_note}</p>
          </section>
        ) : null}

        {holdings.length === 0 && !error ? (
          <div className={styles.empty}>
            <h2 className={styles.emptyTitle}>{PORTFOLIO_EMPTY_HEADLINE}</h2>
            <p className={styles.note}>{PORTFOLIO_EMPTY_SUPPORT}</p>
            <p className={styles.note}>{PORTFOLIO_CORPORATE_ACTIONS_NOTE}</p>
          </div>
        ) : null}

        {holdings.length > 0 ? (
          // A horizontally scrollable region must be keyboard-reachable and
          // have an accessible name.
          <div
            className={styles.tableWrap}
            role="region"
            aria-label="Holdings table (scrollable)"
            tabIndex={0}
          >
            <table className={styles.table}>
              <caption className="visually-hidden">
                Holdings: ticker, name, type, quantity, price, market value,
                weight, {PORTFOLIO_PNL_LABEL}, data status, and row actions.
              </caption>
              <thead>
                <tr>
                  <th scope="col">Ticker</th>
                  <th scope="col">Name</th>
                  <th scope="col">Type</th>
                  <th scope="col">Qty</th>
                  <th scope="col">Price</th>
                  <th scope="col">Market value</th>
                  <th scope="col">Weight</th>
                  <th scope="col">{PORTFOLIO_PNL_LABEL}</th>
                  <th scope="col">Data status</th>
                  <th scope="col">Actions</th>
                </tr>
              </thead>
              <tbody>
                {holdings.map((holding) => (
                  <tr key={holding.id}>
                    <td>
                      <Link
                        className={styles.symbol}
                        href={`/instruments/${encodeURIComponent(holding.instrument.symbol)}`}
                      >
                        {holding.instrument.symbol}
                      </Link>
                    </td>
                    <td>{holding.instrument.name}</td>
                    <td>
                      {instrumentTypeLabel(holding.instrument.instrument_type)}
                    </td>
                    <td>{formatQuantity(holding.quantity)}</td>
                    <td
                      className={
                        isMissingPrice(holding.pricing_status)
                          ? styles.missing
                          : undefined
                      }
                    >
                      {isMissingPrice(holding.pricing_status)
                        ? "—"
                        : formatUsdPrice(holding.price?.value ?? null)}
                    </td>
                    <td>
                      {holding.market_value == null
                        ? "—"
                        : formatUsdPrice(holding.market_value)}
                    </td>
                    <td>{formatWeight(holding.weight)}</td>
                    <td>{formatPnl(holding.unrealised_pnl)}</td>
                    <td
                      className={
                        isMissingPrice(holding.pricing_status)
                          ? styles.missing
                          : undefined
                      }
                    >
                      {pricingStatusLabel(
                        holding.pricing_status,
                        holding.pricing_reason,
                      )}
                      {holding.price?.as_of ? (
                        <>
                          <br />
                          <span className={styles.note}>
                            {formatAsOf(holding.price.as_of)}
                          </span>
                        </>
                      ) : null}
                    </td>
                    <td>
                      <div className={styles.rowActions}>
                        <button
                          type="button"
                          className={`${styles.button} ${styles.buttonSecondary}`}
                          onClick={() => startEdit(holding)}
                          disabled={pending}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className={`${styles.button} ${styles.buttonSecondary}`}
                          onClick={() =>
                            onDelete(holding.id, holding.instrument.symbol)
                          }
                          disabled={pending}
                        >
                          Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}

        {editingId ? (
          <form className={styles.form} onSubmit={onSaveEdit}>
            <h2 className={styles.formTitle}>
              Edit holding ({editForm.symbol})
            </h2>
            <p className={styles.note}>
              Instrument identity is fixed for this holding. Change quantity,
              optional average cost, or acquired-on date only.
            </p>
            <div className={styles.fields}>
              <div className={styles.field}>
                <label htmlFor="edit-quantity">Quantity</label>
                <input
                  id="edit-quantity"
                  type="text"
                  inputMode="decimal"
                  required
                  value={editForm.quantity}
                  onChange={(e) =>
                    setEditForm((prev) => ({
                      ...prev,
                      quantity: e.target.value,
                    }))
                  }
                />
              </div>
              <div className={styles.field}>
                <label htmlFor="edit-cost">Average cost (USD, optional)</label>
                <input
                  id="edit-cost"
                  type="text"
                  inputMode="decimal"
                  value={editForm.averageCost}
                  onChange={(e) =>
                    setEditForm((prev) => ({
                      ...prev,
                      averageCost: e.target.value,
                    }))
                  }
                />
              </div>
              <div className={styles.field}>
                <label htmlFor="edit-acquired">Acquired on (optional)</label>
                <input
                  id="edit-acquired"
                  type="date"
                  value={editForm.acquiredOn}
                  onChange={(e) =>
                    setEditForm((prev) => ({
                      ...prev,
                      acquiredOn: e.target.value,
                    }))
                  }
                />
              </div>
            </div>
            <div className={styles.actions}>
              <button type="submit" className={styles.button} disabled={pending}>
                {pending ? "Saving…" : "Save changes"}
              </button>
              <button
                type="button"
                className={`${styles.button} ${styles.buttonSecondary}`}
                onClick={() => setEditingId(null)}
                disabled={pending}
              >
                Cancel
              </button>
            </div>
          </form>
        ) : null}

        <form className={styles.form} onSubmit={onAdd}>
          <h2 className={styles.formTitle}>Add holding</h2>
          <div className={styles.fields}>
            <div className={styles.field}>
              <label htmlFor="add-symbol">Ticker</label>
              <input
                id="add-symbol"
                type="text"
                required
                autoComplete="off"
                placeholder="e.g. AAPL"
                value={form.symbol}
                onChange={(e) =>
                  setForm((prev) => ({ ...prev, symbol: e.target.value }))
                }
              />
            </div>
            <div className={styles.field}>
              <label htmlFor="add-quantity">Quantity</label>
              <input
                id="add-quantity"
                type="text"
                inputMode="decimal"
                required
                placeholder="> 0"
                value={form.quantity}
                onChange={(e) =>
                  setForm((prev) => ({ ...prev, quantity: e.target.value }))
                }
              />
            </div>
            <div className={styles.field}>
              <label htmlFor="add-cost">Average cost (USD, optional)</label>
              <input
                id="add-cost"
                type="text"
                inputMode="decimal"
                value={form.averageCost}
                onChange={(e) =>
                  setForm((prev) => ({
                    ...prev,
                    averageCost: e.target.value,
                  }))
                }
              />
            </div>
            <div className={styles.field}>
              <label htmlFor="add-acquired">Acquired on (optional)</label>
              <input
                id="add-acquired"
                type="date"
                value={form.acquiredOn}
                onChange={(e) =>
                  setForm((prev) => ({
                    ...prev,
                    acquiredOn: e.target.value,
                  }))
                }
              />
            </div>
          </div>
          <div className={styles.actions}>
            <button type="submit" className={styles.button} disabled={pending}>
              {pending ? "Saving…" : "Add holding"}
            </button>
            <Link className={styles.note} href="/instruments">
              Search instruments
            </Link>
          </div>
        </form>
    </AppShell>
  );
}
