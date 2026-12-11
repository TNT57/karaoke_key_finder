import type { NextConfig } from "next";

// FastAPI backend. The browser (laptop or phone) only talks to Next.js; /api/* is forwarded here.
const API = process.env.KKF_API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/:path*` }];
  },
  experimental: {
    // Rewrites time out after 30 s by default. Long work runs as background jobs,
    // but a recording may wait for a running job (one heavy job at a time).
    proxyTimeout: 300_000,
  },
};

export default nextConfig;
