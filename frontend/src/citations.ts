export type AnswerSegment =
  | { type: "text"; text: string }
  | { type: "cite"; index: number };

// Matches [1], [12], and grouped forms like [1, 2] or [1][2].
const MARKER = /\[(\d+(?:\s*,\s*\d+)*)\]/g;

/**
 * Split an answer into plain-text and citation segments.
 * "[1, 3]" yields two cite segments. Adjacent text segments are merged.
 * If `validIndices` is given, markers that reference unknown indices are kept as text.
 */
export function parseAnswer(answer: string, validIndices?: Iterable<number>): AnswerSegment[] {
  const valid = validIndices ? new Set(validIndices) : null;
  const out: AnswerSegment[] = [];
  const pushText = (text: string) => {
    if (!text) return;
    const last = out[out.length - 1];
    if (last && last.type === "text") last.text += text;
    else out.push({ type: "text", text });
  };

  let cursor = 0;
  for (const match of answer.matchAll(MARKER)) {
    const start = match.index ?? 0;
    const nums = match[1].split(",").map((n) => parseInt(n.trim(), 10));
    if (valid && !nums.every((n) => valid.has(n))) continue;
    pushText(answer.slice(cursor, start));
    for (const n of nums) out.push({ type: "cite", index: n });
    cursor = start + match[0].length;
  }
  pushText(answer.slice(cursor));
  return out;
}

/** Ordered unique citation indices referenced in an answer. */
export function citedIndices(answer: string): number[] {
  const seen: number[] = [];
  for (const seg of parseAnswer(answer)) {
    if (seg.type === "cite" && !seen.includes(seg.index)) seen.push(seg.index);
  }
  return seen;
}
