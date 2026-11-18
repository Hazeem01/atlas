"use client";

import type { HistoryPoint } from "@/lib/api";
import { formatUsdPrice } from "@/lib/instruments/display";
import {
  chartPath,
  chartRangeLabel,
  toChartPoints,
} from "@/lib/instruments/chart";
import styles from "./PriceHistoryChart.module.css";

type PriceHistoryChartProps = {
  points: HistoryPoint[];
  currency?: string;
  source?: string;
  adjustmentPolicy?: string;
};

/**
 * Simple SVG close-price chart for instrument history.
 * Renders nothing inventable — empty when no points.
 */
export function PriceHistoryChart({
  points,
  currency = "USD",
  source,
  adjustmentPolicy,
}: PriceHistoryChartProps) {
  const chartPoints = toChartPoints(points);
  if (chartPoints.length === 0) {
    return (
      <p className={styles.empty} role="status">
        No historical closes are available for the selected range.
      </p>
    );
  }

  const width = 640;
  const height = 180;
  const path = chartPath(chartPoints, width, height);
  const first = chartPoints[0]!;
  const last = chartPoints[chartPoints.length - 1]!;

  return (
    <figure className={styles.figure}>
      <figcaption className={styles.caption}>
        Close prices ({currency}) · {chartRangeLabel(chartPoints)}
        {adjustmentPolicy ? ` · Adjustment: ${adjustmentPolicy}` : null}
        {source ? ` · Source: ${source}` : null}
      </figcaption>
      <svg
        className={styles.svg}
        viewBox={`0 0 ${width} ${height}`}
        role="img"
        aria-label={`Price history from ${first.session_date} to ${last.session_date}`}
      >
        <path className={styles.line} d={path} fill="none" />
      </svg>
      <p className={styles.meta}>
        {first.session_date}: {formatUsdPrice(String(first.close))} →{" "}
        {last.session_date}: {formatUsdPrice(String(last.close))}
      </p>
      {/* The SVG conveys shape only. Assistive technology and keyboard users
          get the same closes as an equivalent table. */}
      <details className={styles.details}>
        <summary>View close prices as a table</summary>
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <caption className="visually-hidden">
              Daily close prices in {currency} for the selected range.
            </caption>
            <thead>
              <tr>
                <th scope="col">Session date</th>
                <th scope="col">Close ({currency})</th>
              </tr>
            </thead>
            <tbody>
              {chartPoints.map((point) => (
                <tr key={point.session_date}>
                  <td>{point.session_date}</td>
                  <td>{formatUsdPrice(String(point.close))}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
