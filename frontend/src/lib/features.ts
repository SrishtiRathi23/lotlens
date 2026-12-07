// Same matching rule as backend/app/core/features.py: tokens split on spaces or hyphens, joined
// by optional spaces/hyphens, case-insensitive, with letter/digit boundaries on both sides.
const SPECIAL = /[.*+?^${}()|[\]\\]/g;

export function phrasePattern(phrase: string): RegExp {
  const tokens = phrase.toLowerCase().split(/[\s-]+/).filter(Boolean).map((t) => t.replace(SPECIAL, "\\$&"));
  return new RegExp(`(?<![a-z0-9])${tokens.join("[\\s-]*")}(?![a-z0-9])`);
}

export function featuresInText(text: string, synonyms: Record<string, string[]>): Set<string> {
  const lower = (text || "").toLowerCase();
  const found = new Set<string>();
  for (const [feature, list] of Object.entries(synonyms)) {
    if (list.some((s) => phrasePattern(s).test(lower))) found.add(feature);
  }
  return found;
}
