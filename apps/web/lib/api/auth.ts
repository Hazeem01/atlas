import { atlasFetch } from "./client";

export type AuthUser = {
  id: string;
  email: string;
};

export type AuthUserResponse = {
  user: AuthUser;
};

export type AuthCredentials = {
  email: string;
  password: string;
};

/** Register and establish an httpOnly session cookie on the API origin. */
export function register(credentials: AuthCredentials): Promise<AuthUserResponse> {
  return atlasFetch<AuthUserResponse>("/api/v1/auth/register", {
    method: "POST",
    body: credentials,
    cache: "no-store",
  });
}

/** Login and establish an httpOnly session cookie on the API origin. */
export function login(credentials: AuthCredentials): Promise<AuthUserResponse> {
  return atlasFetch<AuthUserResponse>("/api/v1/auth/login", {
    method: "POST",
    body: credentials,
    cache: "no-store",
  });
}

/** Revoke the current server-side session and clear the cookie. */
export function logout(): Promise<void> {
  return atlasFetch<void>("/api/v1/auth/logout", {
    method: "POST",
    cache: "no-store",
  });
}

/** Current authenticated user, or null when unauthenticated. */
export async function fetchCurrentUser(): Promise<AuthUser | null> {
  try {
    const response = await atlasFetch<AuthUserResponse>("/api/v1/auth/me", {
      method: "GET",
      cache: "no-store",
    });
    return response.user;
  } catch (error) {
    if (
      error instanceof Error &&
      "status" in error &&
      (error as { status: number }).status === 401
    ) {
      return null;
    }
    throw error;
  }
}
