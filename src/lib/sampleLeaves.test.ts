import { existsSync, readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import { CROPS } from "./crops";
import { SAMPLE_LEAVES } from "./sampleLeaves";

const publicFile = (url: string) => new URL(`../../public${url}`, import.meta.url);

describe("sample leaves", () => {
  it("each has a photo that exists, a known crop, and text in both languages", () => {
    const crops = new Set(CROPS.map((c) => c.id));
    for (const leaf of SAMPLE_LEAVES) {
      expect(existsSync(publicFile(leaf.file)), leaf.file).toBe(true);
      expect(crops.has(leaf.crop), leaf.crop).toBe(true);
      for (const text of [leaf.name, leaf.expect]) {
        expect(text.en.length).toBeGreaterThan(10);
        expect(text.bn.length).toBeGreaterThan(10);
      }
    }
    expect(new Set(SAMPLE_LEAVES.map((l) => l.id)).size).toBe(SAMPLE_LEAVES.length);
  });

  it("every photo added for the samples is credited with its author and licence", () => {
    const credits: { file: string; artist: string; license: string; source: string }[] = JSON.parse(
      readFileSync(publicFile("/photos/credits.json"), "utf-8"),
    );
    for (const leaf of SAMPLE_LEAVES.filter((l) => l.file.startsWith("/photos/samples/"))) {
      const entry = credits.find((c) => `/photos/${c.file}` === leaf.file);
      expect(entry, `${leaf.file} is missing from credits.json`).toBeDefined();
      expect(entry!.artist).toBeTruthy();
      expect(entry!.license).toBeTruthy();
      expect(entry!.source).toMatch(/^https:\/\/commons\.wikimedia\.org\//);
    }
  });
});
