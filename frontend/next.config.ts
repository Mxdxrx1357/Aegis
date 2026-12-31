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
  experimental: {
    agentUpgrade: false,
    // Batch backtests (sweeps, walk-forward) queue a worker task and answer at
    // once in production. In local runs Celery executes the task inside the
    // request, which can take longer than the 30 second proxy default; give
    // slow upstream responses time to finish instead of turning them into a
    // 500 at the Next.js proxy.
    proxyTimeout: 180000,
  },
  // Next.js buffers proxied responses when it compresses them, which stops
  // server-sent events (the live paper account stream) from reaching the
  // browser. Leave compression to the HTTPS reverse proxy in front of the app.
  compress: false,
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
