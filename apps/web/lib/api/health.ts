import { atlasFetch } from "./client";

export type HealthResponse = {
  status: string;
};

export type ReadyResponse = {
  status: string;
  database: string;
  app_env?: string;
};

/** Liveness probe against the FastAPI process. */
export function fetchHealth(): Promise<HealthResponse> {
  return atlasFetch<HealthResponse>("/health", { cache: "no-store" });
}

/** Readiness probe (includes DB status; never returns secrets). */
export function fetchReady(): Promise<ReadyResponse> {
  return atlasFetch<ReadyResponse>("/ready", { cache: "no-store" });
}
