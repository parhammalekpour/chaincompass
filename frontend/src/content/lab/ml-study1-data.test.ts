import { execFileSync } from "node:child_process";
import { describe, expect, it } from "vitest";

describe("published Lab study data", () => {
  it("matches the output of the JSON synchronization script", () => {
    const output = execFileSync(
      process.execPath,
      ["scripts/sync-lab-data.mjs", "--check"],
      { cwd: process.cwd(), encoding: "utf8" },
    );

    expect(output).toContain("Lab content is synchronized");
  });
});
