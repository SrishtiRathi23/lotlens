import { describe, expect, it } from "vitest";
import { carName, fmtDate, fmtMoney, fmtPct, fmtRate, pricePhrase, wordCount } from "./format";
import { carStatusLook, evidenceLook, isSimulated, stepLook } from "./status";

describe("format", () => {
  it("formats dates as 'Dec 4, 2026'", () => {
    expect(fmtDate("2026-12-04")).toBe("Dec 4, 2026");
    expect(fmtDate("2026-01-31T09:00:00+05:30")).toBe("Jan 31, 2026");
    expect(fmtDate(null)).toBe("–");
  });
  it("formats money and percentages", () => {
    expect(fmtMoney(720)).toBe("$720");
    expect(fmtMoney(27450)).toBe("$27,450");
    expect(fmtPct(-1.2)).toBe("-1.2%");
    expect(fmtRate(0.873)).toBe("87%");
  });
  it("describes price position without suggesting a price", () => {
    expect(pricePhrase(-1.2)).toBe("1.2% below similar cars");
    expect(pricePhrase(7.5)).toBe("7.5% above similar cars");
    expect(pricePhrase(null)).toBe("Not enough comparables");
  });
  it("names cars and counts words", () => {
    expect(carName({ year: 2021, make: "Honda", model: "CR-V", trim: "EX AWD" })).toBe("2021 Honda CR-V EX AWD");
    expect(wordCount("  two   words ")).toBe(2);
  });
});

describe("status mapping", () => {
  it("shows weak step 1 as Slow and others as Weak", () => {
    expect(stepLook("weak", 1)).toEqual({ label: "Slow", tone: "warn" });
    expect(stepLook("weak", 4)).toEqual({ label: "Weak", tone: "warn" });
    expect(stepLook("failing", 4).label).toBe("Failing");
    expect(stepLook("not_reached").label).toBe("Not reached");
    expect(stepLook("insufficient").label).toBe("Not enough evidence");
  });
  it("maps evidence and car statuses", () => {
    expect(evidenceLook("well_above").tone).toBe("bad");
    expect(evidenceLook("in_line").label).toBe("In line");
    expect(carStatusLook("at_risk").label).toBe("At risk");
  });
  it("matches simulated field paths", () => {
    expect(isSimulated(["steps", "evidence.photo_quality.count"], "steps")).toBe(true);
    expect(isSimulated(["evidence.photo_quality.count"], "evidence.photo_quality")).toBe(true);
    expect(isSimulated(["timeline"], "evidence.price_position")).toBe(false);
  });
});
