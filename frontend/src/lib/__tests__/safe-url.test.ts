import { describe, expect, it } from "vitest";
import { safeHttpUrl, safeReturnPath } from "../safeUrl";

describe("safeHttpUrl", () => {
  it("accepts http/https URLs unchanged (shown as the API reported them)", () => {
    expect(safeHttpUrl("http://localhost:18080/")).toBe("http://localhost:18080/");
    expect(safeHttpUrl("https://apps.example.test:8443/path?q=1")).toBe(
      "https://apps.example.test:8443/path?q=1",
    );
  });

  it.each([
    "javascript:alert(1)",
    "JaVaScRiPt:alert(1)",
    "data:text/html,<script>alert(1)</script>",
    "vbscript:msgbox(1)",
    "file:///etc/passwd",
    "//evil.example/path",
    "/relative/path",
    "http://user:pass@evil.example/",
    " http://example.test/",
    "http://example.test/\\@evil.example",
    "java\tscript:alert(1)",
    "",
    null,
    undefined,
    42,
  ])("rejects %j", (value) => {
    expect(safeHttpUrl(value)).toBeNull();
  });
});

describe("safeReturnPath", () => {
  it("accepts internal absolute paths", () => {
    expect(safeReturnPath("/servers")).toBe("/servers");
    expect(safeReturnPath("/servers/abc?tab=Activity")).toBe("/servers/abc?tab=Activity");
    expect(safeReturnPath("/")).toBe("/");
  });

  it.each([
    "/\\evil.example",
    "//evil.example",
    "///evil.example",
    "https://evil.example",
    "http:evil.example",
    "javascript:alert(1)",
    "\\\\evil.example",
    "/%2fevil.example",
    "/%5cevil.example",
    "/%252fevil.example",
    "/servers\\@evil.example",
    "/\tevil.example",
    "servers",
    "",
    null,
    undefined,
    { pathname: "/servers" },
  ])("rejects %j back to root", (value) => {
    expect(safeReturnPath(value)).toBe("/");
  });

  it("never returns to /login (redirect loop)", () => {
    expect(safeReturnPath("/login")).toBe("/");
    expect(safeReturnPath("/login?from=/servers")).toBe("/");
  });
});
