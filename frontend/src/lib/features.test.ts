import { describe, expect, it } from "vitest";
import { featuresInText } from "./features";

const syn = { AWD: ["awd", "all-wheel drive", "all wheel drive"], Sunroof: ["sunroof", "moonroof"], "Apple CarPlay": ["carplay", "apple carplay"] };

describe("feature matching (mirrors the backend rule)", () => {
  it("matches synonyms on word boundaries", () => {
    expect([...featuresInText("Sure-footed All-Wheel Drive and a power moonroof.", syn)].sort()).toEqual(["AWD", "Sunroof"]);
    expect(featuresInText("all wheel  drive", syn).has("AWD")).toBe(true);
    expect(featuresInText("awdx", syn).size).toBe(0);
    expect(featuresInText("Apple CarPlay", syn).has("Apple CarPlay")).toBe(true);
  });
  it("escapes regex characters in phrases", () => {
    expect(featuresInText("Has a 3.5L V6 (turbo)", { Turbo: ["(turbo)"], Engine: ["3.5l"] }).size).toBe(2);
    expect(featuresInText("3x5l", { Engine: ["3.5l"] }).size).toBe(0);
  });
});
