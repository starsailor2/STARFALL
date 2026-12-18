"""Can a voiceprint tell you from other people? Enrolls you from some of your recordings, then scores
your other lines (clean and with noise) against other speakers.

    .venv\\Scripts\\python.exe hearing\\voiceprint_bench.py [recordings folder]

Other speakers: any WAVs you put in hearing/impostors/<set>/ (real people), Windows' own voices (made once in
state/hearing/tts-set) and the speech models' sample clips.
"""
import json
from pathlib import Path
import sys
import time

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path[:0] = [str(HERE)]
import noise_bench as nb  # noqa: E402

RATE = 16000
MODELS = sorted((HERE / 'models/speaker').glob('*.onnx'))


def extractor(path):
    import sherpa_onnx
    config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=str(path), num_threads=2)
    return sherpa_onnx.SpeakerEmbeddingExtractor(config)


def embed(ex, audio):
    stream = ex.create_stream()
    stream.accept_waveform(RATE, audio)
    stream.input_finished()
    v = np.array(ex.compute(stream), dtype=np.float32)
    return v / (np.linalg.norm(v) + 1e-9)


def main():
    roots = sorted((ROOT / 'state/hearing/recordings').glob('*/manifest.json'))
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else roots[-1].parent
    clips = json.loads((folder / 'manifest.json').read_text(encoding='utf-8'))['clips']
    mine = [(c, sf.read(folder / c['file'], dtype='float32')[0]) for c in clips]
    enroll = [a for i, (c, a) in enumerate(mine) if i % 4 == 0]        # 11 lines, about 40 s
    test = [(c, a) for i, (c, a) in enumerate(mine) if i % 4 != 0]     # the other 30, never seen
    others = []
    for path in sorted((HERE / 'impostors').glob('*/*.wav')):others.append(('real person', sf.read(path, dtype='float32')[0]))
    from tts_voices import tts_set
    tts = tts_set()
    for path in sorted(tts.glob('*.wav'))[:20]:
        if path.name != 'noise.wav':others.append(('Windows voice', sf.read(path, dtype='float32')[0]))
    for path in sorted((HERE / 'models').glob('*/test_wavs/[01].wav')):others.append(('sample clip', sf.read(path, dtype='float32')[0]))
    rng = np.random.default_rng(3)
    babble = nb.babble_source(str(tts), rng) if tts.exists() else None
    def noisy(audio, kind, snr):
        noise = nb.pink(len(audio), rng) if kind == 'fan' else babble(len(audio))
        noise *= nb.active_rms(audio) / (np.sqrt(np.mean(noise ** 2)) * 10 ** (snr / 20))
        return np.clip(audio + noise, -1, 1).astype(np.float32)
    print(f'you: {len(enroll)} lines to enroll, {len(test)} to test  ·  others: {len(others)} clips '
          f'({sum(k == "real person" for k, _ in others)} real people)\n')
    for model in MODELS:
        ex = extractor(model)
        t = time.perf_counter()
        voiceprint = np.mean([embed(ex, a) for a in enroll], axis=0); voiceprint /= np.linalg.norm(voiceprint)
        ms = (time.perf_counter() - t) * 1000 / len(enroll)
        score = lambda a: float(embed(ex, a) @ voiceprint)
        me = {c['text']: score(a) for c, a in test}
        short = [me[c['text']] for c, a in test if len(a) / RATE < 3.2]
        fan = [score(noisy(a, 'fan', 10)) for c, a in test]
        talk = [score(noisy(a, 'talk', 10)) for c, a in test] if babble else []
        them = [score(a) for _, a in others]
        # The threshold that keeps 97% of your clean lines; how many others get past it?
        threshold = float(np.percentile(list(me.values()), 3))
        let_in = sum(s >= threshold for s in them)
        print(f'{model.stem}  ({ms:.0f} ms per line)')
        print(f'   you, clean:        min {min(me.values()):.2f}  median {np.median(list(me.values())):.2f}   (short lines: min {min(short):.2f})')
        print(f'   you, fan 10 dB:    min {min(fan):.2f}  median {np.median(fan):.2f}')
        if talk:print(f'   you, talk 10 dB:   min {min(talk):.2f}  median {np.median(talk):.2f}')
        print(f'   other people:      max {max(them):.2f}  median {np.median(them):.2f}')
        print(f'   threshold {threshold:.2f} keeps 97% of you; lets in {let_in}/{len(them)} others; '
              f'keeps {sum(s >= threshold for s in fan)}/{len(fan)} of you with fan'
              + (f', {sum(s >= threshold for s in talk)}/{len(talk)} with room talk' if talk else '') + '\n')


if __name__ == '__main__':
    main()
