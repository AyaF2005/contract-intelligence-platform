/**
 * The answer cites its sources by number, like [1] or [2]. Those numbers are
 * positions in the passage list it was written from, so they map straight onto
 * it. Anything pointing past the end is ignored rather than shown as a source
 * that isn't there.
 */
export function citedRanks(answer: string | null, passageCount: number): number[] {
  if (!answer) return [];

  const marks = answer.match(/\[(\d+)\]/g) ?? [];
  const ranks = marks
    .map((mark) => Number(mark.slice(1, -1)))
    .filter((rank) => rank >= 1 && rank <= passageCount);

  return Array.from(new Set(ranks)).sort((a, b) => a - b);
}
