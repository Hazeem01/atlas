export { AtlasApiError, atlasFetch, getAtlasApiBaseUrl } from "./client";
export type { AtlasApiErrorBody, AtlasFetchOptions } from "./client";
export { fetchHealth, fetchReady } from "./health";
export type { HealthResponse, ReadyResponse } from "./health";
export { fetchCurrentUser, login, logout, register } from "./auth";
export type { AuthCredentials, AuthUser, AuthUserResponse } from "./auth";
export {
  fetchHistory,
  fetchInstrument,
  fetchQuote,
  searchInstruments,
} from "./instruments";
export type {
  HistoryPoint,
  HistoryResponse,
  InstrumentDetail,
  InstrumentListItem,
  InstrumentSearchResponse,
  InstrumentType,
  QuoteResponse,
  QuoteSummary,
} from "./instruments";
export {
  addToWatchlist,
  fetchWatchlist,
  removeFromWatchlist,
} from "./watchlist";
export type { WatchlistItem, WatchlistResponse } from "./watchlist";
export {
  addHolding,
  deleteHolding,
  fetchPortfolio,
  patchHolding,
} from "./portfolio";
export type {
  AddHoldingInput,
  PatchHoldingInput,
  PortfolioConcentration,
  PortfolioHolding,
  PortfolioPrice,
  PortfolioResponse,
} from "./portfolio";
export {
  fetchArtifactEvidence,
  fetchEvidence,
  fetchResearchLens,
  fetchResearchLenses,
  generateResearch,
} from "./research";
export type {
  ArtifactEvidenceResponse,
  EvidenceDetail,
  EvidenceItem,
  GenerateResearchResponse,
  ResearchHorizon,
  ResearchLens,
  ResearchLensStatus,
  ResearchLensesResponse,
} from "./research";
export {
  createInstrumentNote,
  deleteNote,
  fetchInstrumentNotes,
  updateNote,
} from "./notes";
export type { Note, NotesListResponse } from "./notes";
