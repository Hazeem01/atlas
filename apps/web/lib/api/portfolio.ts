import { atlasFetch } from "./client";

export type PortfolioInstrument = {
  id: string;
  symbol: string;
  name: string;
  instrument_type: string;
};

export type PortfolioPrice = {
  value: string;
  currency: string;
  as_of: string;
  stale: boolean;
  cadence: string | null;
  source: string | null;
};

export type PortfolioHolding = {
  id: string;
  instrument: PortfolioInstrument;
  quantity: string;
  average_cost: string | null;
  acquired_on: string | null;
  price: PortfolioPrice | null;
  market_value: string | null;
  weight: string | null;
  unrealised_pnl: string | null;
  pricing_status: "PRICED" | "MISSING_PRICE";
  pricing_reason: string | null;
};

export type PortfolioConcentration = {
  largest_weight: string | null;
  holding_count: number;
  priced_holding_count: number;
};

export type PortfolioResponse = {
  portfolio: {
    id: string;
    base_currency: "USD";
  };
  as_of: string | null;
  holdings: PortfolioHolding[];
  totals: {
    total_priced_market_value: string;
    concentration: PortfolioConcentration;
  };
  valuation_note: string;
};

export type AddHoldingInput = {
  symbol?: string;
  instrument_id?: string;
  quantity: string;
  average_cost?: string | null;
  acquired_on?: string | null;
};

export type PatchHoldingInput = {
  quantity: string;
  average_cost?: string | null;
  acquired_on?: string | null;
};

/** Authenticated portfolio book + snapshot for the current session user. */
export function fetchPortfolio(): Promise<PortfolioResponse> {
  return atlasFetch<PortfolioResponse>("/api/v1/portfolio", {
    method: "GET",
    cache: "no-store",
  });
}

/** Add a long-only holding; returns the refreshed portfolio snapshot. */
export function addHolding(input: AddHoldingInput): Promise<PortfolioResponse> {
  return atlasFetch<PortfolioResponse>("/api/v1/portfolio/holdings", {
    method: "POST",
    body: input,
    cache: "no-store",
  });
}

/** Edit quantity / average cost / acquired-on for an owned holding. */
export function patchHolding(
  holdingId: string,
  input: PatchHoldingInput,
): Promise<PortfolioResponse> {
  return atlasFetch<PortfolioResponse>(
    `/api/v1/portfolio/holdings/${encodeURIComponent(holdingId)}`,
    {
      method: "PATCH",
      body: input,
      cache: "no-store",
    },
  );
}

/** Delete an owned holding; returns the refreshed portfolio snapshot. */
export function deleteHolding(holdingId: string): Promise<PortfolioResponse> {
  return atlasFetch<PortfolioResponse>(
    `/api/v1/portfolio/holdings/${encodeURIComponent(holdingId)}`,
    {
      method: "DELETE",
      cache: "no-store",
    },
  );
}
