import spec from './fillers.json' with { type: 'json' };

export const FILLER_WORDS = spec.fillers;
const round = (n) => Math.round(n * 1000000) / 1000000;
export function normalizeCuts(cuts, start, end) {
  const result = [];
  for (const cut of cuts
    .map((c) => ({
      start: Math.max(start, c.start),
      end: Math.min(end, c.end),
    }))
    .filter((c) => c.end > c.start)
    .sort((a, b) => a.start - b.start)) {
    const previous = result.at(-1);
    if (previous && cut.start <= previous.end + 0.000001)
      previous.end = Math.max(previous.end, cut.end);
    else result.push({ start: round(cut.start), end: round(cut.end) });
  }
  return result;
}
export const isFiller = (text) =>
  FILLER_WORDS.includes(
    text.toLowerCase().replace(/^[\p{P}\p{S}\s]+|[\p{P}\p{S}\s]+$/gu, '')
  );
export function fillerCuts(words, start, end) {
  return normalizeCuts(
    words.filter((w) => w.start >= start && w.end <= end && isFiller(w.text)),
    start,
    end
  );
}
export function pauseCuts(words, start, end) {
  const visible = words.filter((w) => w.end > start && w.start < end);
  const gaps = visible.length
    ? [
        { start, end: visible[0].start },
        ...visible
          .slice(1)
          .map((w, i) => ({ start: visible[i].end, end: w.start })),
        { start: visible.at(-1).end, end },
      ]
    : [{ start, end }];
  return normalizeCuts(
    gaps.flatMap((gap) =>
      round(gap.end - gap.start) > 0.6
        ? [{ start: gap.start + 0.125, end: gap.end - 0.125 }]
        : []
    ),
    start,
    end
  );
}
