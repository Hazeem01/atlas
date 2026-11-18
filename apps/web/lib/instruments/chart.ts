/**
 * SVG price history chart helpers — display only, no invented points.
 */

import type { HistoryPoint } from "@/lib/api";

export type ChartPoint = {
  session_date: string;
  close: number;
};

export function toChartPoints(points: HistoryPoint[]): ChartPoint[] {
  return points
    .map((point) => {
      const close = Number(point.close);
      if (Number.isNaN(close)) {
        return null;
      }
      return { session_date: point.session_date, close };
    })
    .filter((point): point is ChartPoint => point !== null);
}

export function chartPath(
  points: ChartPoint[],
  width: number,
  height: number,
  padding = 8,
): string {
  if (points.length === 0) {
    return "";
  }
  const closes = points.map((p) => p.close);
  const min = Math.min(...closes);
  const max = Math.max(...closes);
  const span = max - min || 1;
  const innerW = width - padding * 2;
  const innerH = height - padding * 2;

  return points
    .map((point, index) => {
      const x =
        points.length === 1
          ? padding + innerW / 2
          : padding + (index / (points.length - 1)) * innerW;
      const y = padding + (1 - (point.close - min) / span) * innerH;
      return `${index === 0 ? "M" : "L"}${x.toFixed(2)} ${y.toFixed(2)}`;
    })
    .join(" ");
}

export function chartRangeLabel(points: ChartPoint[]): string {
  if (points.length === 0) {
    return "No history";
  }
  const first = points[0]!.session_date;
  const last = points[points.length - 1]!.session_date;
  return first === last ? first : `${first} → ${last}`;
}
