/**
 * Server/client boundary for Atlas web ↔ FastAPI.
 *
 * - Prefer Server Components / server-side fetches for authenticated data (later stages).
 * - Never put market-data, LLM, or session secrets in client bundles.
 * - Session credentials live in httpOnly cookies on the API origin — use credentials: "include".
 * - Portfolio maths must not be implemented in the browser (FR-15, NFR-16).
 * - This module is the single place to configure the API base URL.
 */

const DEFAULT_API_BASE_URL = "http://localhost:8000";

/**
 * Base URL for the Atlas FastAPI process.
 * Server: ATLAS_API_BASE_URL (preferred) or NEXT_PUBLIC_ATLAS_API_BASE_URL.
 * Browser: NEXT_PUBLIC_ATLAS_API_BASE_URL only (public origin, not a secret).
 */
export function getAtlasApiBaseUrl(): string {
  if (typeof window === "undefined") {
    return (
      process.env.ATLAS_API_BASE_URL ??
      process.env.NEXT_PUBLIC_ATLAS_API_BASE_URL ??
      DEFAULT_API_BASE_URL
    );
  }
  return process.env.NEXT_PUBLIC_ATLAS_API_BASE_URL ?? DEFAULT_API_BASE_URL;
}

export type AtlasApiErrorBody = {
  error?: {
    code?: string;
    message?: string;
  };
};

export class AtlasApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(message: string, status: number, code = "HTTP_ERROR") {
    super(message);
    this.name = "AtlasApiError";
    this.status = status;
    this.code = code;
  }
}

export type AtlasFetchOptions = Omit<RequestInit, "body"> & {
  body?: unknown;
};

/**
 * Thin JSON fetch helper for the Atlas API.
 * Sends cookies (credentials: "include") for session auth with the API origin.
 */
export async function atlasFetch<T>(
  path: string,
  options: AtlasFetchOptions = {},
): Promise<T> {
  const { body, headers, credentials, ...rest } = options;
  const url = `${getAtlasApiBaseUrl().replace(/\/$/, "")}${path.startsWith("/") ? path : `/${path}`}`;

  const response = await fetch(url, {
    ...rest,
    credentials: credentials ?? "include",
    headers: {
      Accept: "application/json",
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...headers,
    },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  if (!response.ok) {
    let message = `Atlas API request failed (${response.status})`;
    let code = "HTTP_ERROR";
    try {
      const payload = (await response.json()) as AtlasApiErrorBody;
      if (payload.error?.message) {
        message = payload.error.message;
      }
      if (payload.error?.code) {
        code = payload.error.code;
      }
    } catch {
      // Non-JSON error body — keep generic message.
    }
    throw new AtlasApiError(message, response.status, code);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return (await response.json()) as T;
}
