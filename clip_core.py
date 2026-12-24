"""Shared, offline primitives for cuts, captions and fixed vertical layouts."""
import re

_WIDE = re.compile(r'[ᄀ-ᇿ⺀-〿぀-ヿ㄀-ㇿ㐀-䶿一-鿿'
                   r'가-힯豈-﫿︰-﹏＀-￯]')


def is_wide(char):
    return bool(char) and bool(_WIDE.match(char))


def has_wide(text):
    return bool(_WIDE.search(text or ''))


def separator(before, after):
    """The space between two words: none beside a character of a language written without spaces."""
    before, after = before.rstrip(), after.lstrip()
    return '' if (before and is_wide(before[-1])) or (after and is_wide(after[0])) else ' '


def join_words(texts, pieces=None):
    """Join word texts (or the decorated `pieces` drawn for them) with the spaces the words call for."""
    texts = [text.strip() for text in texts]
    pieces = texts if pieces is None else list(pieces)
    out = []
    for index, piece in enumerate(pieces):
        if index:
            out.append(separator(texts[index - 1], texts[index]))
        out.append(piece)
    return ''.join(out)


# Letters of scripts written right to left (Hebrew, Arabic, Syriac, Thaana, N'Ko and their presentation forms).
_RTL = re.compile('[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff]')


def is_rtl(text):
    """Whether a caption reads right to left: its first letter is a right-to-left one (the rule browsers follow for
    dir="auto", so the web captions and the burned ones agree)."""
    first = next((char for char in text or '' if char.isalpha()), '')
    return bool(_RTL.match(first))


def ass_join(texts, pieces=None):
    """`join_words` for libass, which lays the runs a highlight splits a line into left to right: a right-to-left
    caption's words are given in reading order reversed, so each word still shapes on its own and the line reads
    from the right."""
    texts = [text.strip() for text in texts]
    pieces = texts if pieces is None else list(pieces)
    if is_rtl(' '.join(texts)):
        texts, pieces = texts[::-1], pieces[::-1]
    return join_words(texts, pieces)


def display_width(text):
    """Caption width in Latin characters: a wide character takes two."""
    return sum(2 if is_wide(char) else 1 for char in text)


ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResY: 288
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,Anton,37,&H00FFFFFF,&H00FFFFFF,&H00000000,&HFF000000,1,0,0,0,100,100,0,0,1,4,0,2,10,10,43,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
HIGHLIGHT = r'{\c&H00E5FF&\fscx90\fscy90\t(0,110,\fscx108\fscy108)}'


def caption_words(line):
    if line.get('words'):
        return line['words']
    tokens = line['text'].split()
    step = (line['end'] - line['start']) / len(tokens) if tokens else 0
    return [dict(start=line['start'] + i * step, end=line['start'] + (i + 1) * step,
                 text=token) for i, token in enumerate(tokens)]


def ass_timestamp(seconds):
    centis = round(seconds * 100)
    return f'{centis // 360000}:{centis // 6000 % 60:02}:{centis // 100 % 60:02}.{centis % 100:02}'


def ass_text(text):
    return (text.replace('\\', r'\\').replace('{', r'\{').replace('}', r'\}')
            .replace('\r', ' ').replace('\n', ' '))


def normalized_cuts(start, end, cuts):
    result = []
    for cut in sorted(cuts or [], key=lambda c: c['start']):
        first, last = max(start, cut['start']), min(end, cut['end'])
        if last <= first:
            continue
        if result and first <= result[-1]['end'] + 0.000001:
            result[-1]['end'] = max(result[-1]['end'], last)
        else:
            result.append(dict(start=first, end=last))
    return result


def kept_ranges(start, end, cuts=None):
    result, cursor = [], start
    for cut in normalized_cuts(start, end, cuts):
        if cut['start'] > cursor:
            result.append(dict(start=cursor, end=cut['start']))
        cursor = cut['end']
    if cursor < end:
        result.append(dict(start=cursor, end=end))
    return result


def source_to_output(time, start, end, cuts=None):
    return round(sum(max(0, min(time, r['end']) - r['start'])
                     for r in kept_ranges(start, end, cuts)), 6)


def retime_captions(lines, start, end, cuts=None):
    if not cuts:
        return lines
    offset, ranges = 0, []
    for segment in kept_ranges(start,end,cuts):
        ranges.append(dict(segment,output=offset))
        offset += segment['end']-segment['start']
    result = []
    for line in lines:
        for index, segment in enumerate(ranges):
            words = []
            for word in caption_words(line):
                if (word['start'] + start >= segment['start'] - 0.000001
                        and word['end'] + start <= segment['end'] + 0.000001):
                    mapped = dict(word, start=round(segment['output']+word['start']+start-segment['start'],6),
                                  end=round(segment['output']+word['end']+start-segment['start'],6))
                    if mapped['end'] > mapped['start']:
                        words.append(mapped)
            if words:
                result.append(dict(line, id=f"{line['id']}:{index}", start=words[0]['start'],
                                   end=words[-1]['end'], words=words,
                                   text=join_words(w['text'] for w in words)))
    return result


def build_cut_filter(clip, audio_fade):
    """Hard video splices; short audio fades without changing the output clock."""
    ranges = kept_ranges(clip['sourceStart'], clip['sourceEnd'], clip.get('cuts'))
    if not ranges:
        raise ValueError('The clip must keep some media.')
    selections = '+'.join(f"gte(t,{r['start']-clip['sourceStart']:.6f})*lt(t,{r['end']-clip['sourceStart']:.6f})" for r in ranges)
    removed = '+'.join(f"if(gte(T,{c['end']-clip['sourceStart']:.6f}),{c['end']-c['start']:.6f},0)"
                       for c in normalized_cuts(clip['sourceStart'], clip['sourceEnd'], clip.get('cuts'))) or '0'
    # Clock video directly: AV concat would pad each audio segment to a rounded video frame.
    parts = [f"[0:v:0]select='{selections}',setpts='PTS-({removed})/TB'[cutvideo]"]
    audio_inputs = ''.join(f'[audio{i}]' for i in range(len(ranges)))
    parts.append(f'[0:a:0]aresample=async=1:first_pts=0,apad,asplit={len(ranges)}{audio_inputs}')
    for index, segment in enumerate(ranges):
        start, end = segment['start'] - clip['sourceStart'], segment['end'] - clip['sourceStart']
        duration = end - start
        fade = min(audio_fade, duration / 2)
        parts.append(f'[audio{index}]atrim=start={start:.6f}:end={end:.6f},asetpts=PTS-STARTPTS,'
                     f'afade=t=in:st=0:d={fade:.6f},afade=t=out:st={duration-fade:.6f}:d={fade:.6f}[a{index}]')
    inputs = ''.join(f'[a{i}]' for i in range(len(ranges)))
    return ';'.join(parts) + f';{inputs}concat=n={len(ranges)}:v=0:a=1[cutaudio];', round(sum(r['end']-r['start'] for r in ranges), 6)


def re_label(graph, prefix):
    return re.sub(r'\[([a-zA-Z0-9]+)\]', lambda match: '['+prefix+match[1]+']', graph)


def vertical_filter(width, height, framing, fit, dim):
    if framing['layout'] == 'fill':
        return ('split=2[background][picture];'
                '[background]scale=216:384:force_original_aspect_ratio=increase,'
                f'crop=216:384,gblur=sigma=12{dim},scale=1080:1920:flags=bilinear[blurred];'
                f'[picture]{fit}[foreground];'
                '[blurred][foreground]overlay=(W-w)/2:(H-h)/2:shortest=1,setsar=1')
    if width / height > 9 / 16:
        return ("crop=w='trunc(ih*9/16/2)*2':h=ih:"
                f"x='(iw-ow)*{framing['cropX']}':y=0,scale=1080:1920,setsar=1")
    return fit + ',pad=1080:1920:(ow-iw)/2:(oh-ih)/2,setsar=1'


def highlight_document(lines, geometry, group_words):
    header, position = ASS_HEADER, ''
    if geometry:
        width, height = geometry['width'], geometry['height']
        size = geometry['font_size']
        outline = size * 4 / 37
        vertical = geometry['vertical']
        header = header.replace('PlayResY: 288', f'PlayResX: {width}\nPlayResY: {height}')
        header = header.replace('Default,Anton,37,', f'Default,Anton,{size:.3f},')
        margin = 0 if vertical else height * 43 / 288
        side = geometry.get('side', width * .05)
        header = header.replace(',1,4,0,2,10,10,43,1',
                                f',1,{outline:.3f},0,{5 if vertical else 2},'
                                f"{side:.3f},{side:.3f},{margin:.3f},1")
        if vertical:
            position = rf"{{\pos({width / 2:.3f},{geometry['caption_y']:.3f})}}"
    events = []
    for line in lines:
        for group in group_words(caption_words(line)):
            words = group['words']
            for current, word in enumerate(words):
                text = ass_join((w['text'] for w in words),
                                  (HIGHLIGHT + ass_text(w['text'].upper()) + r'{\r}'
                                   if i == current else ass_text(w['text'].upper())
                                   for i, w in enumerate(words)))
                events.append(f"Dialogue: 0,{ass_timestamp(word['start'])},"
                              f"{ass_timestamp(word['end'])},Default,,0,0,0,,{position}{text}")
    return header + '\n'.join(events) + '\n'
