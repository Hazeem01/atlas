/**
 * Map backend error codes to honest, user-facing copy (J9).
 * Never invent instrument profiles, quotes, or research for missing data.
 */

export type ApiErrorLike = {
  status?: number;
  code?: string;
  message?: string;
};

export function instrumentErrorHeadline(error: ApiErrorLike): string {
  switch (error.code) {
    case "NOT_IN_UNIVERSE":
      return "Not in Atlas v0.1 universe";
    case "UNSUPPORTED_INSTRUMENT":
      return "Unsupported instrument";
    case "NO_DATA":
      return "Market data unavailable";
    case "NOT_FOUND":
      return "Instrument not found";
    case "PROVIDER_UNAVAILABLE":
      return "Market data provider unavailable";
    default:
      if (error.status === 404) {
        return "Instrument not found";
      }
      return "Unable to load instrument";
  }
}

export function instrumentErrorSupport(error: ApiErrorLike): string {
  switch (error.code) {
    case "NOT_IN_UNIVERSE":
      return "This ticker is not in the current Atlas fixture universe. Unknown tickers are not fabricated.";
    case "UNSUPPORTED_INSTRUMENT":
      return "Atlas v0.1 supports US equities and ETFs only. Other instrument classes are not shown as if supported.";
    case "NO_DATA":
      return "The instrument may exist, but no quote or history is available from the current market-data provider.";
    case "PROVIDER_UNAVAILABLE":
      return "The market-data provider did not respond. Try again later — Atlas will not invent prices.";
    default:
      return (
        error.message ??
        "Something went wrong loading this instrument. No fabricated profile or quote is shown."
      );
  }
}

export function searchEmptySupport(): string {
  return "No supported instruments matched that query. Unsupported classes and unknown tickers are not fabricated.";
}
