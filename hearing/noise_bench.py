"""How noise affects hearing: your recordings with fan hum, room talk or hiss mixed in at set signal-to-noise
ratios, run through Starfall's real live pipeline (Silero VAD → Parakeet → hearing_fix), noise playing
continuously before, during and after each line as in a room.

    .venv\\Scripts\\python.exe hearing\\noise_bench.py [recordings folder] [--babble folder-of-other-voices]

SNR: how much louder your speech is than the noise (20 dB: quiet room; 10 dB: TV nearby; 5 dB: loud; 0 dB: as loud).
"""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(ROOT / 'desktop'), str(HERE)]
import bench  # noqa: E402  (scoring helpers)
import hearing  # noqa: E402  (the live pipeline)

RATE = 16000


def active_rms(audio):
    """Loudness of the speech itself, ignoring the silent parts of the take."""
    frames = audio[:len(audio) // 512 * 512].reshape(-1, 512)
    rms = np.sqrt(np.mean(frames ** 2, axis=1))
    loud = rms[rms > max(rms.max() * .1, 1e-5)]
    return float(np.sqrt(np.mean(loud ** 2))) if loud.size else 1e-5


def pink(n, rng):
    """Fan / air-conditioner hum: most energy in low frequencies."""
    spectrum = np.fft.rfft(rng.normal(size=n))
    f = np.arange(len(spectrum)); f[0] = 1
    return np.fft.irfft(spectrum / np.sqrt(f), n).astype(np.float32)


def babble_source(folder, rng):
    """Room talk / TV: three other voices talking over each other."""
    clips = [sf.read(p, dtype='float32')[0] for p in sorted(Path(folder).glob('*.wav')) if p.name != 'noise.wav']
    def make(n):
        mix = np.zeros(n, np.float32)
        for _ in range(3):
            track = np.concatenate([clips[i] for i in rng.permutation(len(clips))])
            start = rng.integers(0, max(1, len(track) - n))
            part = np.resize(track[start:start + n], n)
            mix += part
        return mix
    return make


def run(h, stream):
    """Feed audio 32 ms at a time, as the microphone does; returns the transcripts."""
    out = []
    hearing.emit = lambda kind, **d: out.append(d) if kind == 'transcript' else None
    h.vad.reset(); h.history.clear(); h.room.clear(); h.position = 0; h.speaking = False; h.noise_floor = None
    for i in range(0, len(stream) - 511, 512):h.step(stream[i:i + 512])
    return out


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('folder', nargs='?')
    parser.add_argument('--babble', default=None, help='folder of other voices (default: made with Windows voices)')
    parser.add_argument('--snr', default='20,10,5,0')
    args = parser.parse_args()
    roots = sorted((ROOT / 'state/hearing/recordings').glob('*/manifest.json'))
    folder = Path(args.folder) if args.folder else roots[-1].parent
    clips = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))['clips']
    rng = np.random.default_rng(7)
    noises = {'fan': lambda n: pink(n, rng), 'hiss': lambda n: rng.normal(size=n).astype(np.float32)}
    from tts_voices import tts_set
    noises['room talk'] = babble_source(args.babble or tts_set(), rng)
    h = hearing.Hearing()
    conditions = [('clean', None, None)] + [(kind, kind, int(s)) for kind in noises for s in args.snr.split(',')]
    print(f'{len(clips)} lines from {folder.name}\n')
    header = f'{"noise":10} {"SNR":>5} {"word errors":>11} {"commands":>9} {"names":>6} {"exact":>6} {"split/missed":>12} {"phantom":>8}'
    print(header); print('-' * len(header))
    report = []
    for label, kind, snr in conditions:
        errors = words = exact = commands = names = name_total = split = missed = 0
        lines = []
        for clip in clips:
            speech, _ = sf.read(folder / clip['file'], dtype='float32')
            lead, tail = 3 * RATE, int(1.5 * RATE)  # the room was noisy before you spoke
            clean = np.concatenate([np.zeros(lead, np.float32), speech, np.zeros(tail, np.float32)])
            stream = clean
            if kind:
                noise = noises[kind](len(clean))
                noise *= active_rms(speech) / (np.sqrt(np.mean(noise ** 2)) * 10 ** (snr / 20))
                stream = np.clip(clean + noise, -1, 1).astype(np.float32)
            got = run(h, stream)
            text = ' '.join(g['text'] for g in got)
            ref, hyp = bench.normalize(clip['text']), bench.normalize(text)
            errors += bench.edit_distance(ref, hyp); words += len(ref); exact += ref == hyp
            commands += ref == hyp and clip['kind'] in ('command', 'open', 'wake')
            wanted = [n for n in bench.NAMES if n in ref]; name_total += len(wanted); names += sum(n in hyp for n in wanted)
            split += len(got) > 1; missed += not got
            lines.append({'text': clip['text'], 'heard': text, 'pieces': len(got)})
        # Noise alone: does Starfall "hear" words in it?
        phantom = 0
        if kind:
            quiet_room = noises[kind](10 * RATE)
            level = np.mean([active_rms(sf.read(folder / c['file'], dtype='float32')[0]) for c in clips[:10]])
            quiet_room *= level / (np.sqrt(np.mean(quiet_room ** 2)) * 10 ** (snr / 20))
            phantom = len(run(h, quiet_room.astype(np.float32)))
        command_total = sum(c['kind'] in ('command', 'open', 'wake') for c in clips)
        row = {'noise': label, 'snr': snr, 'word_error_rate': round(errors / words, 3), 'commands': f'{commands}/{command_total}',
               'names': f'{names}/{name_total}', 'exact': f'{exact}/{len(clips)}', 'split': split, 'missed': missed,
               'phantom_sentences_in_10s_noise': phantom, 'lines': lines}
        report.append(row)
        print(f'{label:10} {"-" if snr is None else snr:>5} {errors / words:>10.1%} {row["commands"]:>9} {row["names"]:>6} '
              f'{row["exact"]:>6} {f"{split}/{missed}":>12} {phantom:>8}', flush=True)
    out = folder / 'noise-report.json'
    out.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding='utf-8')
    print('\nsplit/missed: lines cut in two / not heard at all. phantom: sentences "heard" in 10 s of that noise alone.')
    print(f'Every transcript: {out}')


if __name__ == '__main__':
    main()
