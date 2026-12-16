// Build identity injected at Vite build/dev time (see vite.config.ts).
// The `typeof` guard keeps this safe if the define is absent: `typeof` on an
// undeclared identifier returns "undefined" instead of throwing.
declare const __NIMBUSOPS_BUILD_SHA__: string | undefined;
declare const __NIMBUSOPS_BUILD_BRANCH__: string | undefined;
declare const __NIMBUSOPS_FRONTEND_VERSION__: string | undefined;

export const DEV_UNBUILT = "dev — unbuilt";

export const injectedBuildSha: string =
  typeof __NIMBUSOPS_BUILD_SHA__ === "string" && __NIMBUSOPS_BUILD_SHA__.trim() !== ""
    ? __NIMBUSOPS_BUILD_SHA__
    : DEV_UNBUILT;

export const injectedBuildBranch: string =
  typeof __NIMBUSOPS_BUILD_BRANCH__ === "string" ? __NIMBUSOPS_BUILD_BRANCH__ : "";

/** Normalise a backend-reported build for display: never a bare "unknown". */
export function displayBuild(build: string | null | undefined, branch?: string | null): string {
  const raw = (build ?? "").trim();
  const sha = raw === "" || raw === "unknown" ? injectedBuildSha : raw;
  const br = (branch ?? "").trim();
  if (br && br !== "HEAD" && sha !== DEV_UNBUILT) return `${sha} (${br})`;
  return sha;
}

/**
 * Frontend package version, injected from package.json at build time so the
 * UI can never drift from the shipped package version.
 */
export const frontendVersion: string =
  typeof __NIMBUSOPS_FRONTEND_VERSION__ === "string" && __NIMBUSOPS_FRONTEND_VERSION__.trim() !== ""
    ? __NIMBUSOPS_FRONTEND_VERSION__
    : "unknown";
