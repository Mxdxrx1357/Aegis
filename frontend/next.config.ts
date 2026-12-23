import type { NextConfig } from "next";

// The browser calls /api/v1/* on the Next.js origin. Next.js forwards those
// requests to Django, so the session cookie and CSRF token work without CORS.
const apiUrl = (process.env.AEGIS_API_URL ?? "http://127.0.0.1:8000").replace(
  /\/$/,
  "",
);

const staticExport = process.env.AEGIS_STATIC_EXPORT === "1";

const nextConfig: NextConfig = {
  output: staticExport ? "export" : undefined,
  agentRules: false,
  experimental: { agentUpgrade: false },
  // Django URLs end with a slash. Keep it instead of redirecting.
  skipTrailingSlashRedirect: true,
  ...(staticExport
    ? {}
    : {
        async rewrites() {
          return [
            {
              source: "/api/v1/:path*",
              // Django routes end with a slash. :path* drops the trailing slash,
              // so add it back on the destination.
              destination: `${apiUrl}/api/v1/:path*/`,
            },
          ];
        },
      }),
};

export default nextConfig;
