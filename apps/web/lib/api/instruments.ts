import { atlasFetch } from "./client";

export type InstrumentType = "EQUITY" | "ETF" | string;

export type InstrumentListItem = {
  id: string;
  symbol: string;
  name: string;
  instrument_type: InstrumentType;
};

export type InstrumentSearchResponse = {
  items: InstrumentListItem[];
};

export type QuoteSummary = {
  availability: "AVAILABLE" | "MISSING" | "STALE" | string;
  price: string | null;
  currency: string | null;
  as_of: string | null;
  cadence: "DELAYED" | "EOD" | string | null;
  is_delayed: boolean | null;
  source: string | null;
  stale: boolean;
};

/**
 * Provider source/capability metadata from the API.
 *
 * `non_production_notice` is server-driven: it is present only while the
 * selected provider declares itself non-production. The UI must never infer
 * this from a provider name.
 */
export type MarketDataProviderSummary = {
  source: string;
  is_production: boolean;
  non_production_notice: string | null;
};

export type InstrumentDetail = {
  id: string;
  symbol: string;
  name: string;
  instrument_type: InstrumentType;
  exchange: string | null;
  currency: string;
  profile: Record<string, unknown> | null;
  quote: QuoteSummary;
  market_data_provider: MarketDataProviderSummary;
};

export type QuoteResponse = {
  instrument_id: string;
  symbol: string;
  price: string;
  currency: string;
  as_of: string;
  is_delayed: boolean;
  cadence: string;
  availability: string;
  source: string;
  stale: boolean;
};

export type HistoryPoint = {
  session_date: string;
  close: string;
  open: string | null;
  high: string | null;
  low: string | null;
  volume: string | null;
};

export type HistoryResponse = {
  instrument_id: string;
  symbol: string;
  currency: string;
  adjustment_policy: string;
  source: string;
  range_start: string;
  range_end: string;
  points: HistoryPoint[];
};

/** Authenticated instrument search (ticker or name). */
export function searchInstruments(
  query: string,
  limit = 25,
): Promise<InstrumentSearchResponse> {
  const params = new URLSearchParams({
    query,
    limit: String(limit),
  });
  return atlasFetch<InstrumentSearchResponse>(
    `/api/v1/instruments?${params.toString()}`,
    { method: "GET", cache: "no-store" },
  );
}

/** Authenticated instrument detail by id or symbol. */
export function fetchInstrument(idOrSymbol: string): Promise<InstrumentDetail> {
  const encoded = encodeURIComponent(idOrSymbol);
  return atlasFetch<InstrumentDetail>(`/api/v1/instruments/${encoded}`, {
    method: "GET",
    cache: "no-store",
  });
}

/** Authenticated latest quote. */
export function fetchQuote(idOrSymbol: string): Promise<QuoteResponse> {
  const encoded = encodeURIComponent(idOrSymbol);
  return atlasFetch<QuoteResponse>(
    `/api/v1/market-data/quotes/${encoded}`,
    { method: "GET", cache: "no-store" },
  );
}

/** Authenticated historical prices for a labelled range. */
export function fetchHistory(
  idOrSymbol: string,
  from: string,
  to: string,
): Promise<HistoryResponse> {
  const encoded = encodeURIComponent(idOrSymbol);
  const params = new URLSearchParams({ from, to });
  return atlasFetch<HistoryResponse>(
    `/api/v1/market-data/history/${encoded}?${params.toString()}`,
    { method: "GET", cache: "no-store" },
  );
}
