import { describe, expect, it } from "vitest";
import { displayBuild, injectedBuildSha } from "../buildInfo";

describe("displayBuild", () => {
  it("passes a real build through, with its branch when known", () => {
    expect(displayBuild("abc1234")).toBe("abc1234");
    expect(displayBuild("abc1234", "main")).toBe("abc1234 (main)");
    expect(displayBuild("abc1234", "")).toBe("abc1234");
  });

  it("never shows a bare unknown: falls back to the injected build", () => {
    for (const bad of ["unknown", "", "  ", null, undefined]) {
      const shown = displayBuild(bad);
      expect(shown).not.toBe("unknown");
      expect(shown).toBe(injectedBuildSha);
    }
  });

  it("injected build is a real SHA or an explicit dev marker", () => {
    expect(injectedBuildSha).toMatch(/^[0-9a-f]{7,40}$|^dev — unbuilt$/);
  });
});
