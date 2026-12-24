"""Resolve local edit decisions against the same clocks and cuts as the editor."""
import json
import math
from pathlib import Path
import subprocess

from engine import LAYOUTS, group_words
from clip_core import kept_ranges, retime_captions

STYLES = ('plain', 'highlight', 'none')


def interval(item, entries, duration, label):
    if isinstance(item, dict) and set(item) == {'fromLine', 'toLine'}:
        a, b = item['fromLine'], item['toLine']
        if type(a) is not int or type(b) is not int or not 1 <= a <= b <= len(entries):
            raise ValueError(f'{label} needs inclusive line numbers within 1–{len(entries)}.')
        start, end = entries[a-1][0] / 1000, min(duration, entries[b-1][1] / 1000)
    elif isinstance(item, dict) and set(item) == {'start', 'end'}:
        start, end = item['start'], item['end']
    else:
        raise ValueError(f'{label} needs start/end or fromLine/toLine.')
    if (any(type(t) not in (int, float) or not math.isfinite(t) for t in (start, end))
            or not 0 <= start < end <= duration or round((end-start)*1000) < 100):
        raise ValueError(f'{label} needs at least 0.1s within 0–{duration}s.')
    return dict(start=round(start, 3), end=round(end, 3))


def speech_cuts(words, segments, fillers, pauses):
    if not words or any(a['end'] > b['start'] for a, b in zip(words, words[1:])):
        raise ValueError('Speech cleanup requires a nonempty, ordered, non-overlapping transcript.')
    data = dict(words=words, segments=segments, removeFillers=fillers, shortenPauses=pauses)
    adapter = Path(__file__).with_name('speech.mjs')
    result = subprocess.run(['node', adapter], input=json.dumps(data), capture_output=True, text=True)
    if result.returncode:
        raise ValueError(f'Speech cleanup needs Node.js 22.12+ and the editor rules. {result.stderr[:300]}')
    return json.loads(result.stdout)


def plan_clip(clip, label, info, entries, words, args):
    options = {'title', 'framing', 'captions', 'removeFillers', 'shortenPauses'}
    if not isinstance(clip, dict) or not isinstance(clip.get('title'), str) or not clip['title'].strip():
        raise ValueError(f'{label} needs a title.')
    fields = set(clip) - options
    if fields == {'start', 'end'}:
        items = [dict(start=clip['start'], end=clip['end'])]
    elif fields == {'segments'} and isinstance(clip['segments'], list) and clip['segments']:
        items = clip['segments']
    else:
        raise ValueError(f'{label} needs start/end or nonempty segments. Check for unknown fields.')
    segments = [interval(item, entries, info['duration'], f'{label}.segments[{i}]')
                for i, item in enumerate(items)]
    layout, style = clip.get('framing', args.layout), clip.get('captions', 'plain')
    if layout not in LAYOUTS or style not in STYLES:
        raise ValueError(f'{label} expects framing in {LAYOUTS} and captions in {STYLES}.')
    fillers, pauses = clip.get('removeFillers', False), clip.get('shortenPauses', False)
    if type(fillers) is not bool or type(pauses) is not bool:
        raise ValueError(f'{label} expects booleans for removeFillers and shortenPauses.')
    if fillers or pauses:
        if not info['audio']:
            raise ValueError(f'{label} needs audio for speech cleanup.')
        for segment, cuts in zip(segments, speech_cuts(words, segments, fillers, pauses)):
            segment['cuts'] = cuts
    offset = 0
    split = False
    for segment in segments:
        start, end = segment['start'], segment['end']
        split |= any(w['start'] < t < w['end'] for w in words for t in (start, end))
        ranges = kept_ranges(start, end, segment.get('cuts'))
        length = round(sum(r['end']-r['start'] for r in ranges), 6)
        if length < .1:
            raise ValueError(f'{label} has less than 0.1s left in a segment after cleanup.')
        segment.update(outputStart=offset, duration=length)
        offset = round(offset + length, 6)
    return dict(title=clip['title'], segments=segments, duration=offset, splitCue=split,
                framing=layout, captionStyle='none' if args.no_captions else style,
                **({k: clip[k] for k in ('start', 'end')} if 'start' in clip else {}))


def captions_for(segment, words, timed):
    start, end = segment['start'], segment['end']
    visible = [dict(start=round(max(0, w['start'] - start), 6),
                    end=round(min(end, w['end']) - start, 6), text=w['text'])
               for w in words if w['end'] > start and w['start'] < end]
    # One indivisible unit per SRT cue. Only the highlight effect may estimate word times.
    lines = group_words(visible) if timed else [
        dict(w, id=str(i), words=[w]) for i, w in enumerate(visible)]
    lines = retime_captions(lines, start, end, segment.get('cuts'))
    if not timed:
        for line in lines:
            del line['words']
    return lines
