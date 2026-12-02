// No @types/node in this repo (tsconfig `types` is vite/client + jest-dom
// only), so the node import below is intentionally untyped rather than
// adding a dependency just for the build identity.
// @ts-ignore - node:child_process has no type declarations here
import { execSync } from "node:child_process";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Build identity injected at build/dev time (P0-5): the git short SHA and
// branch of this checkout, so the header and Settings never show a bare
// "unknown". Env wins when the deployment injects its own identity.
function gitValue(args: string, fallback: string): string {
  try {
    const out = execSync(`git ${args}`, { encoding: "utf8", timeout: 5000 }).trim();
    return out || fallback;
  } catch {
    return fallback;
  }
}

const nodeEnv = (globalThis as { process?: { env?: Record<string, string | undefined> } }).process?.env ?? {};
const buildSha = nodeEnv.NIMBUSOPS_BUILD_SHA ?? gitValue("rev-parse --short HEAD", "dev — unbuilt");
const buildBranch = nodeEnv.NIMBUSOPS_BUILD_BRANCH ?? gitValue("rev-parse --abbrev-ref HEAD", "");

// Proxy target is configurable so the backend can run on any local port
// (default 8000). Example: API_PROXY_TARGET=http://127.0.0.1:8020 npm run dev
const proxyTarget = (globalThis as { process?: { env?: Record<string, string | undefined> } }).process?.env?.API_PROXY_TARGET ?? "http://127.0.0.1:8000";

// Serve the read-only onboarding helper from public/ as a direct download.
// The header is set before Vite's static middleware sends the file bytes.
const prepScriptDownload = () => ({
  name: "nimbusops-prep-script-download",
  configureServer(server: { middlewares: { use: (handler: (req: any, res: any, next: any) => void) => void } }) {
    server.middlewares.use((req, res, next) => {
      if (req.url?.split("?")[0] !== "/nimbusops-prep.sh") return next();
      res.setHeader("Content-Type", "text/x-shellscript; charset=utf-8");
      res.setHeader("Content-Disposition", 'attachment; filename="nimbusops-prep.sh"');
      res.setHeader("Cache-Control", "no-store");
      next();
    });
  },
});

export default defineConfig({
  define: {
    __NIMBUSOPS_BUILD_SHA__: JSON.stringify(buildSha),
    __NIMBUSOPS_BUILD_BRANCH__: JSON.stringify(buildBranch),
  },
  plugins: [react(), prepScriptDownload()],
  server: {
    port: 5173,
    allowedHosts: ["localhost", "127.0.0.1", "twice-threatened-post-spoke.trycloudflare.com", ".trycloudflare.com"],
    proxy: {
      "/api": {
        target: proxyTarget,
        changeOrigin: true,
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: "./src/test/setup.ts",
    css: false,
  },
});
