import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  transpilePackages: [
    "@bottleos/design-tokens",
    "@bottleos/shared-utils",
    "@bottleos/api-client",
  ],
};

export default nextConfig;
