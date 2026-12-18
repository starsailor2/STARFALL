"""Score speech engines on your own recordings (from record.py).

    .venv\\Scripts\\python.exe hearing\\bench.py [recordings folder] [--engines a,b] [--threads N] [--cloud] [--fix]

Local engines run on this PC (setup.ps1 -BenchModels downloads the comparison models). --cloud adds OpenAI
gpt-4o-transcribe for comparison: your recordings are then sent to OpenAI, so it is off unless asked.
Prints a table and writes report.json (every transcript) next to the recordings.
"""
import argparse
import ctypes
from ctypes import wintypes
import json
from pathlib import Path
import re
import statistics
import sys
import time

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
MODELS = HERE / 'models'
RATE = 16000

# ---- scoring ---------------------------------------------------------------------
_ONES = 'zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen ' \
        'seventeen eighteen nineteen'.split()
_TENS = 'twenty thirty forty fifty sixty seventy eighty ninety'.split()


def words_for(n):
    if n < 20:return _ONES[n]
    if n < 100:return _TENS[n // 10 - 2] + ('' if n % 10 == 0 else ' ' + _ONES[n % 10])
    if n < 1000:return _ONES[n // 100] + ' hundred' + ('' if n % 100 == 0 else ' ' + words_for(n % 100))
    if n < 1000000:return words_for(n // 1000) + ' thousand' + ('' if n % 1000 == 0 else ' ' + words_for(n % 1000))
    return str(n)


CONTRACTIONS = {"what's": 'what is', "i'm": 'i am', "i'll": 'i will', "it's": 'it is', "that's": 'that is',
                "don't": 'do not', "can't": 'cannot', "let's": 'let us', "where's": 'where is'}
# Spoken names that engines write in several ways; both sides are mapped before comparing.
COMPOUNDS = {'mr beast': 'mrbeast', 'mr. beast': 'mrbeast', 'chat gpt': 'chatgpt', 'vs code': 'vscode',
             'v s code': 'vscode', 'linked in': 'linkedin', 'whats app': 'whatsapp', 'you tube': 'youtube',
             'g mail': 'gmail', 'note pad': 'notepad', 'star fall': 'starfall', 'blue tooth': 'bluetooth',
             'down loads': 'downloads', 'okay': 'ok'}


def normalize(text):
    text = text.lower().replace('’', "'")
    text = re.sub(r'(\d),(\d)', r'\1\2', text)
    text = re.sub(r'\b(\d+)k\b', lambda m: m[1] + '000', text)
    text = re.sub(r'\d+', lambda m: words_for(int(m[0])), text)
    for short, full in CONTRACTIONS.items():text = text.replace(short, full)
    text = re.sub(r"'s\b", '', text)  # possessives: "MrBeast's channel" = "MrBeast channel"
    text = re.sub(r"[^a-z0-9' ]+", ' ', text).replace("'", '')
    text = ' '.join(text.split())
    for spoken, single in COMPOUNDS.items():text = re.sub(rf'\b{re.escape(spoken)}\b', single, text)
    return text.split()


def edit_distance(a, b):
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


NAMES = ['linkedin', 'whatsapp', 'mrbeast', 'claude', 'chatgpt', 'notion', 'youtube', 'gmail', 'notepad',
         'vscode', 'hyderabad', 'delhi', 'starfall']


# ---- engines ---------------------------------------------------------------------
def find(folder, pattern):
    hits = sorted(Path(folder).glob(pattern))
    if not hits:raise FileNotFoundError(f'{pattern} in {folder}')
    return str(hits[0])


def model_dir(prefix):
    hits = sorted(p for p in MODELS.glob(prefix + '*') if p.is_dir())
    if not hits:raise FileNotFoundError(f'model {prefix}* not downloaded into {MODELS}')
    return hits[0]


def sherpa_engine(kind, threads):
    import sherpa_onnx
    if kind == 'parakeet':
        d = model_dir('sherpa-onnx-nemo-parakeet-tdt-0.6b-v2')
        return sherpa_onnx.OfflineRecognizer.from_transducer(
            encoder=find(d, 'encoder*.onnx'), decoder=find(d, 'decoder*.onnx'), joiner=find(d, 'joiner*.onnx'),
            tokens=find(d, 'tokens.txt'), model_type='nemo_transducer', num_threads=threads)
    if kind.startswith('moonshine'):
        d = model_dir('sherpa-onnx-moonshine-' + kind.split('-')[1])
        return sherpa_onnx.OfflineRecognizer.from_moonshine(
            preprocessor=find(d, 'preprocess*.onnx'), encoder=find(d, 'encode*.onnx'),
            uncached_decoder=find(d, 'uncached_decode*.onnx'), cached_decoder=find(d, 'cached_decode*.onnx'),
            tokens=find(d, 'tokens.txt'), num_threads=threads)
    if kind.startswith('whisper'):
        size = kind.split('-')[1]
        d = model_dir(f'sherpa-onnx-whisper-{size}')
        return sherpa_onnx.OfflineRecognizer.from_whisper(
            encoder=find(d, '*encoder.int8.onnx'), decoder=find(d, '*decoder.int8.onnx'), tokens=find(d, '*tokens.txt'),
            language='en', task='transcribe', num_threads=threads)
    raise ValueError(kind)


def sherpa_transcribe(recognizer, audio):
    stream = recognizer.create_stream()
    stream.accept_waveform(RATE, audio)
    recognizer.decode_stream(stream)
    return stream.result.text.strip()


def cloud_transcribe(path, key):
    import urllib.request, uuid
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in (('model', 'gpt-4o-transcribe'), ('language', 'en')):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="a.wav"\r\n'
                 f'Content-Type: audio/wav\r\n\r\n'.encode() + Path(path).read_bytes() + b'\r\n')
    parts.append(f'--{boundary}--\r\n'.encode())
    request = urllib.request.Request('https://api.openai.com/v1/audio/transcriptions', data=b''.join(parts),
                                     headers={'Authorization': 'Bearer ' + key,
                                              'Content-Type': f'multipart/form-data; boundary={boundary}'})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read())['text'].strip()


def peak_memory_mb():
    class Counters(ctypes.Structure):
        _fields_ = [('cb', wintypes.DWORD), ('PageFaultCount', wintypes.DWORD)] + \
                   [(n, ctypes.c_size_t) for n in ('PeakWorkingSetSize', 'WorkingSetSize', 'QuotaPeakPagedPoolUsage',
                    'QuotaPagedPoolUsage', 'QuotaPeakNonPagedPoolUsage', 'QuotaNonPagedPoolUsage', 'PagefileUsage',
                    'PeakPagefileUsage')]
    c = Counters(); c.cb = ctypes.sizeof(c)
    kernel = ctypes.windll.kernel32
    kernel.GetCurrentProcess.restype = wintypes.HANDLE
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    kernel.K32GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(c), c.cb)
    return c.WorkingSetSize / 1e6


# ---- voice activity detection on your room ----------------------------------------
def vad_check(clips, noise, folder):
    """Does the speech detector find each line as one piece, and stay quiet on the room noise?"""
    import sherpa_onnx
    config = sherpa_onnx.VadModelConfig()
    config.silero_vad.model = str(MODELS / 'silero_vad.onnx')
    config.silero_vad.min_silence_duration = .5
    config.silero_vad.min_speech_duration = .2
    config.silero_vad.threshold = .5
    config.sample_rate = RATE
    def segments(audio):
        vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=60)
        found, step = [], 512
        for i in range(0, len(audio) - step + 1, step):
            vad.accept_waveform(audio[i:i + step])
            while not vad.empty():
                found.append((vad.front.start / RATE, len(vad.front.samples) / RATE)); vad.pop()
        vad.flush()
        while not vad.empty():
            found.append((vad.front.start / RATE, len(vad.front.samples) / RATE)); vad.pop()
        return found
    room = noise if noise is not None else np.zeros(RATE, np.float32)
    pad = np.resize(room, RATE)  # a second of your room before and after each line
    whole = split = missed = 0
    for clip in clips:
        audio = np.concatenate([pad, sf.read(folder / clip['file'], dtype='float32')[0], pad])
        n = len(segments(audio))
        whole += n == 1; split += n > 1; missed += n == 0
    false = sum(length for _, length in segments(room)) if noise is not None else None
    return {'one_piece': whole, 'split': split, 'missed': missed, 'lines': len(clips),
            'speech_found_in_room_noise_s': None if false is None else round(false, 2)}


def level_db(audio):
    rms = float(np.sqrt(np.mean(np.square(audio)))) if audio.size else 0
    return round(20 * np.log10(max(rms, 1e-7)), 1)


# ---- main --------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', nargs='?')
    parser.add_argument('--engines', default='parakeet,moonshine-base,moonshine-tiny,whisper-base')
    parser.add_argument('--threads', type=int, default=4)
    parser.add_argument('--cloud', action='store_true')
    parser.add_argument('--fix', action='store_true', help="apply Starfall's corrections (desktop/hearing_fix.py)")
    args = parser.parse_args()
    fix = lambda text: text
    if args.fix:
        sys.path.insert(0, str(ROOT / 'desktop'))
        from hearing_fix import fix
    roots = sorted((ROOT / 'state/hearing/recordings').glob('*/manifest.json'))
    folder = Path(args.folder) if args.folder else (roots[-1].parent if roots else None)
    if folder is None:sys.exit('No recordings yet: run hearing\\record.py first.')
    manifest = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))
    clips = manifest['clips']
    noise = sf.read(folder / manifest['noise'], dtype='float32')[0] if manifest.get('noise') else None
    speech_db = statistics.median(level_db(sf.read(folder / c['file'], dtype='float32')[0]) for c in clips)
    print(f'{len(clips)} lines from {folder.name}  ·  microphone: {manifest["microphone"]}')
    print(f'room noise {level_db(noise) if noise is not None else "?"} dBFS  ·  speech {speech_db} dBFS  ·  '
          f'margin {round(speech_db - level_db(noise), 1) if noise is not None else "?"} dB (above 20 dB is good)\n')

    engines = [e for e in args.engines.split(',') if e]
    key = None
    if args.cloud:
        sys.path.insert(0, str(ROOT / 'desktop'))
        import providers
        key = providers.load_key('OPENAI_API_KEY')
        if key:engines.append('openai-cloud')
        else:print('No OpenAI key saved in Starfall: skipping the cloud comparison.')

    report = {'folder': str(folder), 'microphone': manifest['microphone'], 'engines': {}}
    report['vad'] = vad = vad_check(clips, noise, folder)
    print(f'Speech detector (Silero): {vad["one_piece"]}/{vad["lines"]} lines found as one piece, {vad["split"]} split, '
          f'{vad["missed"]} missed; speech wrongly found in room noise: {vad["speech_found_in_room_noise_s"]} s\n')

    header = f'{"engine":16} {"word errors":>11} {"commands":>9} {"names":>7} {"exact":>7} {"median":>8} {"slowest":>8} {"load":>6} {"memory":>7}'
    print(header); print('-' * len(header))
    for engine in engines:
        try:
            started = time.perf_counter()
            recognizer = sherpa_engine(engine, args.threads) if engine != 'openai-cloud' else None
            load = time.perf_counter() - started
        except Exception as exc:
            print(f'{engine:16} unavailable: {exc}'); continue
        rows = []
        for clip in clips:
            path = folder / clip['file']
            audio = sf.read(path, dtype='float32')[0]
            t = time.perf_counter()
            try:
                if engine == 'openai-cloud':heard = cloud_transcribe(path, key)
                else:heard = sherpa_transcribe(recognizer, audio)
            except Exception as exc:heard = f'<error {exc}>'
            heard = fix(heard)
            ms = (time.perf_counter() - t) * 1000
            ref, hyp = normalize(clip['text']), normalize(heard)
            rows.append({**clip, 'heard': heard, 'ms': round(ms), 'errors': edit_distance(ref, hyp), 'words': len(ref),
                         'exact': ref == hyp,
                         'names': [n for n in NAMES if n in ref], 'names_heard': [n for n in NAMES if n in ref and n in hyp]})
        words = sum(r['words'] for r in rows)
        wer = sum(r['errors'] for r in rows) / max(1, words)
        commands = [r for r in rows if r['kind'] in ('command', 'open', 'wake')]
        names = sum(len(r['names']) for r in rows)
        times = sorted(r['ms'] for r in rows)
        summary = {'word_error_rate': round(wer, 3),
                   'commands_exact': f'{sum(r["exact"] for r in commands)}/{len(commands)}',
                   'names_heard': f'{sum(len(r["names_heard"]) for r in rows)}/{names}',
                   'lines_exact': f'{sum(r["exact"] for r in rows)}/{len(rows)}',
                   'median_ms': times[len(times) // 2], 'slowest_ms': times[-1], 'load_s': round(load, 1),
                   'memory_mb': round(peak_memory_mb()),
                   'word_error_rate_by_kind': {k: round(sum(r['errors'] for r in rows if r['kind'] == k) /
                                                        max(1, sum(r['words'] for r in rows if r['kind'] == k)), 3)
                                               for k in dict.fromkeys(r['kind'] for r in rows)}}
        report['engines'][engine] = {'summary': summary, 'lines': rows}
        print(f'{engine:16} {wer:>10.1%} {summary["commands_exact"]:>9} {summary["names_heard"]:>7} '
              f'{summary["lines_exact"]:>7} {summary["median_ms"]:>6}ms {summary["slowest_ms"]:>6}ms '
              f'{summary["load_s"]:>5}s {summary["memory_mb"]:>5}MB')
        del recognizer
    out = folder / 'report.json'
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print('\nword errors: lower is better. commands: short commands, "open …" and "Starfall, …" heard exactly.')
    print('memory: the bench process after loading that engine (approximate; engines load one after another).')
    print(f'Every transcript: {out}')


if __name__ == '__main__':
    main()
