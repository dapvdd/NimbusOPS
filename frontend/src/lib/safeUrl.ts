/**
 * Validation for URLs and return paths that originate outside the frontend
 * (agent/API payloads, router state). Anything that does not pass is shown
 * as inert text or replaced with the console root — never rendered as a
 * navigable link/redirect.
 */

const CONTROL_OR_SPACE_OR_BACKSLASH = /[\u0000-\u0020\u007f\\]/;

/**
 * Return the value unchanged when it is an absolute http(s) URL with a host
 * and no embedded credentials; otherwise null. The original string is kept
 * (not URL-normalised) so the access URL the API reported is shown as-is.
 * Control characters, whitespace and backslashes are rejected outright:
 * browsers strip/translate some of them, which is how `java\tscript:` or
 * `/\evil.example` style payloads slip past naive prefix checks.
 */
export function safeHttpUrl(value: unknown): string | null {
  if (typeof value !== "string" || value.length === 0) return null;
  if (CONTROL_OR_SPACE_OR_BACKSLASH.test(value)) return null;
  let parsed: URL;
  try {
    parsed = new URL(value);
  } catch {
    return null;
  }
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
  if (!parsed.hostname) return null;
  if (parsed.username || parsed.password) return null;
  return value;
}

/**
 * Validate a post-login return path. Only same-origin absolute paths are
 * accepted: exactly one leading slash, no backslash anywhere (raw or
 * percent-encoded), no scheme, no control characters, and never back to
 * /login (redirect loop). Everything else falls back to "/".
 */
export function safeReturnPath(value: unknown): string {
  if (typeof value !== "string" || value.length === 0) return "/";
  if (CONTROL_OR_SPACE_OR_BACKSLASH.test(value)) return "/";
  if (!value.startsWith("/") || value.startsWith("//")) return "/";
  // Percent-encoded separators/controls must not decode into //, /\ or a
  // control character once the router/browser normalises the path.
  let decoded = value;
  for (let i = 0; i < 3; i += 1) {
    try {
      const next = decodeURIComponent(decoded);
      if (next === decoded) break;
      decoded = next;
    } catch {
      return "/";
    }
    if (CONTROL_OR_SPACE_OR_BACKSLASH.test(decoded)) return "/";
    if (decoded.startsWith("//")) return "/";
  }
  const pathname = value.split(/[?#]/, 1)[0];
  if (pathname === "/login") return "/";
  return value;
}
