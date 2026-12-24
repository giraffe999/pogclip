"""Local file in, reviewable edit decisions and vertical MP4s out."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import engine  # noqa: E402
from clip_core import re_label  # noqa: E402
from local_plan import captions_for, interval, plan_clip  # noqa: E402

FPS = engine.FPS


def run(*args, cwd=None):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, errors='replace')
    if result.returncode:
        raise ValueError(f'{args[0]} failed: {result.stderr.strip()[-800:]}')
    return result.stdout


def probe(path):
    if not path.is_file():
        raise ValueError(f'Expected a local video file: {path}')
    data = json.loads(run('ffprobe', '-v', 'error', '-protocol_whitelist', 'file',
                          '-show_entries', 'format=duration:stream=codec_type,width,height,duration:stream_disposition=attached_pic:stream_side_data=rotation',
                          '-of', 'json', path))
    streams = data['streams']
    video = next((s for s in streams if s['codec_type'] == 'video'
                  and not s['disposition']['attached_pic']), None)
    if not video:
        raise ValueError('No video stream found.')
    duration = float(video.get('duration') or data['format'].get('duration', 0))
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError('Missing or invalid video duration.')
    width, height = video['width'], video['height']
    if any(s.get('rotation', 0) % 180 for s in video.get('side_data_list', [])):
        width, height = height, width
    audio = next((s for s in streams if s['codec_type'] == 'audio'), None)
    return dict(duration=duration, width=width, height=height, audio=audio is not None,
                audioDuration=float(audio['duration']) if audio and 'duration' in audio else None)


def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


@contextmanager
def new_folder(path):
    """Stage the whole batch alongside its destination, including partial FFmpeg output."""
    if path.exists() or path.is_symlink():
        raise ValueError(f'Output already exists: {path}. Choose a new -o directory.')
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=path.parent) as staging:
        yield Path(staging)
        Path(staging).rename(path)


def timestamp(ms):
    return f'{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02},{ms%1000:03}'


def millis(text):
    h, m, s, ms = map(int, re.split('[:,.]', text))
    return ((h * 60 + m) * 60 + s) * 1000 + ms


def read_srt(path):
    time = r'(\d+:[0-5]\d:[0-5]\d[.,]\d{3})'
    entries = []
    for block in re.split(r'\n[ \t]*\n+', path.read_text(encoding='utf-8-sig').strip()):
        match = re.fullmatch(r'(?:\d+\s+)?' + time + r'\s*-->\s*' + time + r'\s+(.+)', block, re.S)
        if not match or not match[3].strip() or millis(match[2]) <= millis(match[1]):
            raise ValueError(f'Invalid SRT cue {len(entries) + 1} in {path.name}')
        entries.append((millis(match[1]), millis(match[2]), match[3].strip()))
    return entries


def write_srt(path, entries):
    path.write_text(''.join(f'{i}\n{timestamp(a)} --> {timestamp(b)}\n{text}\n\n'
                             for i, (a, b, text) in enumerate(entries, 1)), encoding='utf-8')


def local_model():
    model = os.getenv('POGCLIP_WHISPER_MODEL')
    if not model:
        cache = Path.home() / '.cache/whisper-cpp'
        model = next((cache / name for name in ('ggml-base.bin', 'ggml-small.bin',
                      'ggml-large-v3-turbo.bin', 'ggml-base.en.bin') if (cache / name).is_file()), None)
    return Path(model).expanduser() if model else None


def check_install():
    missing = [tool for tool in ('ffmpeg', 'ffprobe') if not shutil.which(tool)]
    if sys.version_info < (3, 11):
        missing.append('Python 3.11+')
    if 'ffmpeg' not in missing:
        for option, features in [('-encoders', ('libx264', 'aac')), ('-filters', ('ass', 'showwavespic'))]:
            available = {s[1] for row in run('ffmpeg', '-hide_banner', option).splitlines()
                         if len(s := row.split()) > 1}
            missing.extend(f'FFmpeg {feature}' for feature in features if feature not in available)
    if 'ffprobe' not in missing:
        run('ffprobe', '-version')
    model = local_model()
    node = shutil.which('node')
    cleanup = bool(node and tuple(map(int, run(node, '-v').strip().lstrip('v').split('.')[:2])) >= (22, 12))
    return dict(ok=not missing, missing=missing, speechCleanup=cleanup,
                transcription=bool(shutil.which('whisper-cli') and model and model.is_file()))


def transcribe(source, args, folder):
    model = args.model or local_model()
    if not model or not Path(model).expanduser().is_file():
        raise ValueError('Choose a local whisper.cpp model with --model, supply --srt or use --no-transcribe.')
    if not shutil.which('whisper-cli'):
        raise ValueError('Install whisper.cpp for whisper-cli or supply --srt.')
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        wav = Path(tmp) / 'audio.wav'
        run('ffmpeg', '-nostdin', '-v', 'error', '-protocol_whitelist', 'file', '-i', source,
            '-map', '0:a:0', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', wav)
        run('whisper-cli', '-m', Path(model).expanduser().resolve(), '-l', args.language,
            '-ng', '-np', '-oj', '-ml', '1', '-sow', '-of', Path(tmp) / 'words', '-f', wav)
        data = json.loads((Path(tmp) / 'words.json').read_text(encoding='utf-8'))
        return [dict(start=w['offsets']['from']/1000, end=w['offsets']['to']/1000,
                     text=w['text'].strip()) for w in data['transcription']
                if w['text'].strip() and w['offsets']['to'] > w['offsets']['from']]


def prepare(args):
    source = args.video.resolve()
    info = probe(source)
    out = args.output.absolute()
    with new_folder(out) as folder:
        words = []
        if args.srt:
            entries = read_srt(args.srt)
        elif args.no_transcribe or not info['audio']:
            entries = []
        else:
            words = transcribe(source, args, folder)
            entries = [(round(line['start']*1000), round(line['end']*1000), line['text'])
                       for line in engine.group_words(words)]
        if entries:
            if any(a >= info['duration'] * 1000 or b > info['duration'] * 1000 + 500
                   for a, b, _ in entries):
                raise ValueError('SRT timing exceeds the source. Check the subtitle file.')
            write_srt(folder / 'transcript.srt', entries)
            if words:
                write_json(folder / 'words.json', dict(srtHash=digest(folder / 'transcript.srt'), words=words))
            # Same clock as the JSON plan. Long recordings can be read a page at a time.
            (folder / 'transcript.txt').write_text(''.join(
                f'{i} [{a/1000:.3f} - {b/1000:.3f}] {" ".join(text.split())}\n'
                for i, (a, b, text) in enumerate(entries, 1)), encoding='utf-8')
        meta = dict(source=str(source), sha256=digest(source), **info, lines=len(entries))
        write_json(folder / 'source.json', meta)
    return dict(workspace=str(out), **meta,
                transcript=str(out / 'transcript.txt') if entries else None)


def workspace(root):
    info = json.loads((root / 'source.json').read_text(encoding='utf-8'))
    source = Path(info['source'])
    if not source.is_file() or digest(source) != info['sha256']:
        raise ValueError('Source missing or changed. Run prepare again.')
    srt = root / 'transcript.srt'
    entries = read_srt(srt) if info['lines'] else []
    return source, probe(source), entries


def preview(args):
    source, info, entries = workspace(args.workspace.resolve())
    span = interval(dict(start=args.start, end=args.end), entries, info['duration'], 'preview')
    start, end = span['start'], span['end']
    out = args.output.absolute()
    with new_folder(out) as folder:
        # Decode a short lead-in so a cut between two low-rate frames still has a picture.
        seek = max(0, start - 1)
        video = (f'fps={FPS}:start_time=0,tpad=stop_mode=clone:stop_duration=1,'
                 f'trim=start={start-seek}:duration={end-start},setpts=PTS-STARTPTS,'
                 f'fps=6/{end-start},scale=400:320:force_original_aspect_ratio=decrease,'
                 'pad=400:320:(ow-iw)/2:(oh-ih)/2,tile=3x2')
        run('ffmpeg', '-nostdin', '-v', 'error', '-ss', str(seek), '-t', str(end-seek+1),
            '-protocol_whitelist', 'file', '-i', source, '-map', '0:v:0', '-vf', video,
            '-frames:v', '1', 'frames.jpg', cwd=folder)
        if not (folder / 'frames.jpg').is_file():
            raise ValueError('Cannot read frames from this range.')
        if info['audio']:
            run('ffmpeg', '-nostdin', '-v', 'error', '-ss', str(start), '-t', str(end-start),
                '-protocol_whitelist', 'file', '-i', source, '-filter_complex',
                '[0:a:0]aformat=channel_layouts=mono,showwavespic=s=1200x160:colors=cyan[wave]',
                '-map', '[wave]', '-frames:v', '1', 'wave.png', cwd=folder)
        lines = [dict(line=i, start=a/1000, end=b/1000, text=t)
                 for i, (a, b, t) in enumerate(entries, 1) if a < end*1000 and b > start*1000]
        result = dict(**span, frames=str(out / 'frames.jpg'), lines=lines,
                      waveform=str(out / 'wave.png') if (folder / 'wave.png').is_file() else None)
        write_json(folder / 'preview.json', result)
    return result


def segment_graph(index, lead, frames, info, segment, part, folder):
    width, height = info['width'], info['height']
    length = segment['duration']
    # The shared filter expects one input starting at zero. Isolate its labels per selection.
    graph = (f'[{index}:v:0]fps={FPS}:start_time=0,tpad=stop_mode=clone:stop_duration=1,'
             f'trim=start={lead:.6f},setpts=PTS-STARTPTS,settb=1/{FPS*1000}[video];')
    if info['audio']:
        graph += (f'[{index}:a:0]aresample=async=1:first_pts=0,atrim=start={lead:.6f},'
                  'asetpts=PTS-STARTPTS[audio];')
    if part['cuts']:
        cut, _ = engine.cut_filter(part)
        graph += cut.replace('[0:v:0]', '[video]').replace('[0:a:0]', '[audio]')
        graph += '[cutaudio]' + part['audioFilter'] + '[a];[cutvideo]'
    else:
        if info['audio']:
            graph += f"[audio]apad,atrim=duration={length:.6f},{part['audioFilter']}[a];"
        graph += '[video]'
    graph += engine.picture(width, height, part)
    graph += f',tpad=stop_mode=clone:stop_duration=0.1,trim=end_frame={frames},setpts=N/({FPS}*TB)'
    if part['captions']:
        document = engine.subtitles(width, height, part, length)
        (folder / f'{index}.ass').write_text(document, encoding='utf-8')
        graph += f',ass=filename={index}.ass:fontsdir=fonts'
    return re_label(graph + '[v]', f'p{index}')


def export_clip(source, info, clip, words, timed, folder, name):
    plans = engine.framing_plans(source, info, clip, words)
    inputs, graphs, cues = [], [], []
    total_frames = 0
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        stage = Path(tmp)
        (stage / 'fonts').mkdir()
        shutil.copy(engine.FONT, stage / 'fonts')
        for i, (segment, framing) in enumerate(zip(clip['segments'], plans, strict=True)):
            start, end, offset = segment['start'], segment['end'], segment['outputStart']
            seek = max(0, start-1)
            inputs.extend(['-ss', str(seek), '-t', str(end-seek+1), '-protocol_whitelist', 'file',
                           '-threads', '2', '-i', source])
            lines = [] if clip['captionStyle'] == 'none' else captions_for(segment, words, timed)
            cues.extend((round((offset+c['start'])*1000), round((offset+c['end'])*1000), c['text'])
                        for c in lines)
            part = dict(sourceStart=start, sourceEnd=end, cuts=segment.get('cuts'), framing=framing,
                        captions=lines, captionsEnabled=True, captionStyle='clean' if clip['captionStyle'] == 'plain' else clip['captionStyle'])
            if info['audio']:
                part['audioFilter'] = engine.audio_filter(source, start, end)
            # Round cumulative time, never each splice independently.
            last = math.floor((offset + segment['duration'])*FPS + .5)
            graphs.append(segment_graph(i, start-seek, last-total_frames, info, segment, part, stage))
            total_frames = last
        count = len(graphs)
        graphs.append(''.join(f'[p{i}v]' for i in range(count)) +
                      f'concat=n={count}:v=1:a=0,setpts=N/({FPS}*TB)[out]')
        audio = []
        if info['audio']:
            graphs.append(''.join(f'[p{i}a]' for i in range(count)) + f'concat=n={count}:v=0:a=1[sound]')
            audio = ['-map', '[sound]', '-c:a', 'aac']
        (stage / 'graph.txt').write_text(';'.join(graphs), encoding='utf-8')
        run('ffmpeg', '-nostdin', '-v', 'error', *inputs, '-filter_complex_script', 'graph.txt',
            '-map', '[out]', *audio, '-threads:v', '2', '-filter_complex_threads', '1',
            '-t', str(clip['duration']), '-r', str(FPS),
            '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-preset', 'veryfast', '-crf', '20',
            '-movflags', '+faststart', folder / f'{name}.mp4', cwd=stage)
    if cues:
        write_srt(folder / f'{name}.srt', cues)
    return dict(**clip, file=f'{name}.mp4', captions=len(cues))


def render(args):
    root = args.workspace.resolve()
    source, info, entries = workspace(root)
    data = json.loads(args.plan.read_text(encoding='utf-8'))
    if not isinstance(data, dict) or set(data) != {'clips'} or not isinstance(data['clips'], list) or not data['clips']:
        raise ValueError('Expected a JSON object with a nonempty clips array.')
    saved = root / 'words.json'
    timing = json.loads(saved.read_text(encoding='utf-8')) if saved.exists() else {}
    timed = bool(entries) and timing.get('srtHash') == digest(root / 'transcript.srt')
    words = timing['words'] if timed else [dict(start=a/1000, end=b/1000, text=t) for a, b, t in entries]
    clips = [plan_clip(clip, f'clips[{i}]', info, entries, words, args)
             for i, clip in enumerate(data['clips'])]
    out = (args.output or root / 'clips').absolute()
    with new_folder(out) as folder:
        results = [export_clip(source, info, clip, words, timed, folder, f'{i:02d}')
                   for i, clip in enumerate(clips, 1)]
        layouts = {clip['framing'] for clip in clips}
        manifest = dict(layout=layouts.pop() if len(layouts) == 1 else 'mixed',
                        sourceAudio=info['audio'], sourceAudioDuration=info['audioDuration'], clips=results,
                        timing='word' if timed else 'cue' if entries else 'none')
        write_json(folder / 'render.json', manifest)
    return dict(output=str(out), **manifest)


def inspect(args):
    root = args.directory.resolve()
    manifest = json.loads((root / 'render.json').read_text(encoding='utf-8'))
    out = (args.output or root / 'review').absolute()
    results = []
    with new_folder(out) as folder:
        for index, clip in enumerate(manifest['clips'], 1):
            name = f'{index:02d}'
            path = root / f'{name}.mp4'
            info = probe(path)
            expected = clip['duration'] if 'duration' in clip else round(clip['end'] - clip['start'], 3)
            issues = []
            if abs(info['duration'] - expected) > 0.08:
                issues.append('duration mismatch')
            if (info['width'], info['height']) != engine.SIZE:
                issues.append('unexpected dimensions')
            if manifest['sourceAudio'] and not info['audio']:
                issues.append('missing audio track')
            warnings = []
            if info['audioDuration'] is not None and abs(info['audioDuration'] - expected) > 0.12:
                warnings.append('audio length differs from the plan')
            if (manifest.get('sourceAudioDuration') is not None
                    and any(s['end'] > manifest['sourceAudioDuration'] + .12 for s in clip['segments'])):
                warnings.append('source audio ends before the selected video')
            if clip['splitCue']:
                warnings.append('cut inside a subtitle cue; review each splice')
            if manifest.get('timing') == 'cue' and clip.get('captionStyle') == 'highlight':
                warnings.append('highlight timing estimated within each subtitle cue')
            sheet = f'{name}.jpg'
            run('ffmpeg', '-nostdin', '-v', 'error', '-xerror', '-protocol_whitelist', 'file',
                '-i', path, '-vf', f"fps=3/{info['duration']},scale=270:480,tile=3x1",
                '-frames:v', '1', '-q:v', '2', sheet, cwd=folder)
            if not (folder / sheet).is_file():
                raise ValueError(f'Cannot read frames from {path.name}')
            results.append(dict(file=path.name, **info, expectedDuration=expected,
                                sheet=str(out / sheet), issues=issues, warnings=warnings))
        report = dict(ok=all(not c['issues'] for c in results), clips=results)
        write_json(folder / 'report.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(prog='pogclip', description=__doc__)
    parser.add_argument('--check', action='store_true', help='Check local requirements without reading media')
    commands = parser.add_subparsers(required='--check' not in sys.argv[1:])
    prep = commands.add_parser('prepare', help='Read a local video and prepare subtitles')
    prep.add_argument('video', type=Path)
    prep.add_argument('-o', '--output', type=Path, required=True, help='New workspace directory')
    choice = prep.add_mutually_exclusive_group()
    choice.add_argument('--srt', type=Path, help='Use a UTF-8 subtitle file')
    choice.add_argument('--model', type=Path, help='Local whisper.cpp ggml model')
    choice.add_argument('--no-transcribe', action='store_true')
    prep.add_argument('--language', default='auto')
    prep.set_defaults(action=prepare)
    view = commands.add_parser('preview', help='Sample six source frames, waveform and transcript')
    view.add_argument('workspace', type=Path)
    view.add_argument('--start', type=float, required=True)
    view.add_argument('--end', type=float, required=True)
    view.add_argument('-o', '--output', type=Path, required=True)
    view.set_defaults(action=preview)
    make = commands.add_parser('render', help='Validate a plan and render vertical MP4s')
    make.add_argument('workspace', type=Path)
    make.add_argument('plan', type=Path, help='JSON clips with title and segments or start/end')
    make.add_argument('-o', '--output', type=Path)
    make.add_argument('--layout', choices=engine.LAYOUTS, default='fit')
    make.add_argument('--no-captions', action='store_true')
    make.set_defaults(action=render)
    review = commands.add_parser('inspect', help='Check MP4s and write three-frame contact sheets')
    review.add_argument('directory', type=Path, help='Directory containing render.json')
    review.add_argument('-o', '--output', type=Path)
    review.set_defaults(action=inspect)
    try:
        result = parser.parse_args()
        if result.check and hasattr(result, 'action'):
            parser.error('Choose --check or one command.')
        report = check_install() if result.check else result.action(result)
        print(json.dumps(report, ensure_ascii=False))
        return 0 if report.get('ok', True) else 1
    except (OSError, ValueError, KeyError, TypeError, OverflowError, subprocess.SubprocessError) as e:
        print(json.dumps({'error': str(e)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
