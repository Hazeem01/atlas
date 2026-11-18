"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

import { AtlasApiError, fetchCurrentUser, type AuthUser } from "@/lib/api";

export type AuthGateState =
  | { status: "loading" }
  | { status: "authenticated"; user: AuthUser };

/**
 * Client-side session gate for authenticated research surfaces.
 * Backend authorization remains authoritative — this only drives UX.
 */
export function useRequireAuth(): AuthGateState {
  const router = useRouter();
  const [state, setState] = useState<AuthGateState>({ status: "loading" });

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const user = await fetchCurrentUser();
        if (cancelled) return;
        if (!user) {
          router.replace("/login");
          return;
        }
        setState({ status: "authenticated", user });
      } catch (err) {
        if (cancelled) return;
        if (err instanceof AtlasApiError && err.status === 401) {
          router.replace("/login");
          return;
        }
        router.replace("/login");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [router]);

  return state;
}

/** Redirect to login on 401 from protected API calls. */
export function redirectIfUnauthorized(
  err: unknown,
  router: { replace: (href: string) => void },
): boolean {
  if (err instanceof AtlasApiError && err.status === 401) {
    router.replace("/login");
    return true;
  }
  return false;
}
