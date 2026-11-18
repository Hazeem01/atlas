import type { NextConfig } from "next";

/**
 * Baseline browser security headers for the Atlas web app.
 *
 * CSP notes (Stage 11):
 * - Next.js App Router commonly needs 'unsafe-inline' for styles and, in
 *   development, 'unsafe-eval' for tooling. Production still uses
 *   'unsafe-inline' for styles; script-src omits 'unsafe-eval'.
 * - connect-src includes the configured API origin so credentialed fetch works.
 * - This is a baseline hardening set, not a complete security certification.
 */
const apiOrigin = (
  process.env.NEXT_PUBLIC_ATLAS_API_BASE_URL ??
  process.env.ATLAS_API_BASE_URL ??
  "http://localhost:8000"
).replace(/\/$/, "");

const contentSecurityPolicy = [
  "default-src 'self'",
  "base-uri 'self'",
  "form-action 'self'",
  "frame-ancestors 'none'",
  "object-src 'none'",
  "img-src 'self' data: blob:",
  "font-src 'self' data:",
  "style-src 'self' 'unsafe-inline'",
  process.env.NODE_ENV === "development"
    ? "script-src 'self' 'unsafe-inline' 'unsafe-eval'"
    : "script-src 'self' 'unsafe-inline'",
  `connect-src 'self' ${apiOrigin}`,
].join("; ");

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=()",
  },
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
];

const nextConfig: NextConfig = {
  poweredByHeader: false,
  async headers() {
    return [
      {
        source: "/:path*",
        headers: securityHeaders,
      },
    ];
  },
};

export default nextConfig;
