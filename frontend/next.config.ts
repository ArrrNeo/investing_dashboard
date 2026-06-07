import type { NextConfig } from "next";

// In Docker the backend is reachable via the service name on the internal network.
// In dev (no env var) it falls back to localhost.
const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";

const nextConfig: NextConfig = {
  allowedDevOrigins: ["192.168.4.42"],
  // Enables the self-contained server.js needed by the Docker runner stage.
  // Has no effect on `npm run dev`.
  output: "standalone",
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `${BACKEND_URL}/api/:path*`,
      },
    ];
  },
};

export default nextConfig;
