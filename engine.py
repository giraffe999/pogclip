"""Local renderer for fixed layouts. Only the standard library and clip_core are required."""
from pathlib import Path

from clip_core import (ASS_HEADER, ass_text, ass_timestamp, build_cut_filter,
                       display_width, highlight_document, join_words, vertical_filter)

LAYOUTS = ('fit', 'crop')
SIZE = (1080, 1920)
FPS = 30
FONT = Path(__file__).resolve().parent / 'fonts/anton-latin-400-normal.woff'


def framing_plans(source, info, clip, words):
    layout = 'fill' if clip['framing'] == 'fit' else 'crop'
    return [dict(layout=layout, cropX=.5) for _ in clip['segments']]


def picture(width, height, part):
    fit = 'scale=1080:1920:force_original_aspect_ratio=decrease:force_divisible_by=2'
    return f'fps={FPS}:start_time=0,' + vertical_filter(width, height, part['framing'], fit, '')


def cut_filter(part):
    return build_cut_filter(part, audio_fade=.015)


def audio_filter(source, start, end):
    return 'anull'


def group_words(words):
    groups = []
    for word in words:
        group = groups[-1] if groups else []
        if (not group or group[-1]['text'].endswith(('.', '!', '?', '。', '！', '？'))
                or word['start'] - group[-1]['end'] >= .6
                or display_width(join_words(w['text'] for w in [*group, word])) > 16):
            groups.append([word])
        else:
            group.append(word)
    return [dict(id=str(i), start=g[0]['start'], end=g[-1]['end'], words=g,
                 text=join_words(w['text'] for w in g)) for i, g in enumerate(groups)]


def subtitles(width, height, part, length):
    lines = part['captions']
    if part['captionStyle'] == 'highlight':
        geometry = dict(width=SIZE[0], height=SIZE[1], vertical=True, font_size=84, caption_y=1440)
        return highlight_document(lines, geometry, group_words)
    header = ASS_HEADER.replace('Default,Anton,37,', 'Default,Anton,12,').replace(',1,4,0,2,', ',1,1,0,2,')
    return header + ''.join(
        f"Dialogue: 0,{ass_timestamp(c['start'])},{ass_timestamp(c['end'])},Default,,0,0,0,,{ass_text(c['text'])}\n"
        for c in lines)
