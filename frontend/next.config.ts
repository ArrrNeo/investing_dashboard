import type { NextConfig } from "next";

// In Docker the backend is reachable via the service name on the internal network.
// In dev (no env var) it falls back to localhost.
const BACKEND_URL = process.env.BACKEND_URL ?? "http://localhost:8000";
const IS_DEMO = process.env.NEXT_PUBLIC_DEMO_MODE === "true";
const BASE_PATH = process.env.NEXT_PUBLIC_BASE_PATH || "";

const ALLOWED_DEV_ORIGINS = ["192.168.4.42", "192.168.4.45"];

const nextConfig: NextConfig = IS_DEMO
  ? {
      allowedDevOrigins: ALLOWED_DEV_ORIGINS,
      output: "export",
      trailingSlash: true,
      images: { unoptimized: true },
      ...(BASE_PATH ? { basePath: BASE_PATH } : {}),
    }
  : {
      allowedDevOrigins: ALLOWED_DEV_ORIGINS,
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
