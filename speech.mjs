import { readFileSync } from 'node:fs';
import { fillerCuts, normalizeCuts, pauseCuts } from './speech-cuts.mjs';

const { words, segments, removeFillers, shortenPauses } = JSON.parse(
  readFileSync(0, 'utf8')
);
const cuts = segments.map(({ start, end }) => {
  const spoken = words.filter((w) => w.end > start && w.start < end);
  // A missing transcript before or after a selection is not evidence of silence.
  const covered =
    spoken.length && start >= words[0].start && end <= words.at(-1).end;
  return normalizeCuts(
    [
      ...(removeFillers ? fillerCuts(spoken, start, end) : []),
      ...(shortenPauses && covered ? pauseCuts(spoken, start, end) : []),
    ],
    start,
    end
  );
});
process.stdout.write(JSON.stringify(cuts));
