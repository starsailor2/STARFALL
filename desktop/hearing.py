"""Starfall's hearing, all on this PC: microphone → Silero VAD (when you start and stop speaking)
→ Parakeet (exact words) → hearing_fix (wake word and names).

Runs warm under .venv (sherpa-onnx); the models load once. The microphone is open only
between "listen" and "pause".
stdin (JSON lines):  {"type": "listen", "device": "<name or empty>"}  ·  {"type": "pause"}  ·  EOF quits
With idle_names, only matched shortcut names or a pause request leave the local recognizer.
"""
from collections import deque
import json
from pathlib import Path
import queue
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / 'hearing/models'
VOICEPRINT = ROOT / 'state/hearing/voiceprint.npy'
SPEAKER_MODEL = MODELS / 'speaker/wespeaker_en_voxceleb_CAM++_LM.onnx'
# Your voice scores 0.57+ clean (0.35+ with a fan or quiet TV); 35 other people scored at most 0.24.
SAME_VOICE = .35
NEW_MIC_VOICE = .30           # on a microphone it has not learned yet, until it has 5 sentences of you on it
LEARN_VOICE = .50             # a sentence this sure to be you teaches the voiceprint for this microphone
VOICEPRINTS = ROOT / 'state/hearing/voiceprints.json'  # learned per microphone, from your own sentences
MIC_CHECK_SECONDS = 2.0       # how often it checks which microphone Windows is using
RATE = 16000
BLOCK = 512                   # 32 ms: the size Silero VAD works on
PREROLL = int(.25 * RATE)     # audio kept from before speech was detected, so first sounds are not clipped
TAIL = int(.3 * RATE)         # and after it ended, so last sounds are not clipped ("YouTube", not "you too")
END_SILENCE = .5              # how long a pause ends a sentence (measured on your recordings: no splits)
GATE_DB = 8                   # you are close to the mic: only sound this far above the room's background counts as you
ROOM_SECONDS = 8              # the background is the quiet end (20th percentile) of the last 8 s of sound
LOCK = threading.Lock()


def emit(kind, **data):
    with LOCK:
        sys.stdout.write(json.dumps({'type': kind, **data}, ensure_ascii=True) + '\n')
        sys.stdout.flush()


def load():
    import sherpa_onnx
    parakeet = next(MODELS.glob('sherpa-onnx-nemo-parakeet-tdt-0.6b-v2*'))
    recognizer = sherpa_onnx.OfflineRecognizer.from_transducer(
        encoder=str(parakeet / 'encoder.int8.onnx'), decoder=str(parakeet / 'decoder.int8.onnx'),
        joiner=str(parakeet / 'joiner.int8.onnx'), tokens=str(parakeet / 'tokens.txt'),
        model_type='nemo_transducer', num_threads=4)
    config = sherpa_onnx.VadModelConfig()
    config.silero_vad.model = str(MODELS / 'silero_vad.onnx')
    config.silero_vad.threshold = .5
    config.silero_vad.min_silence_duration = END_SILENCE
    config.silero_vad.min_speech_duration = .25
    config.silero_vad.max_speech_duration = 20
    config.sample_rate = RATE
    return recognizer, config, sherpa_onnx


def room_tone(samples, level_db=-65):
    """Fill digital silence with a faint hiss. The voiceprint model scores real speech padded with exact
    zeros (what this PC's microphone array sends between words) around 0.2 instead of 0.7."""
    import numpy as np
    quiet = np.abs(samples) < 10 ** (level_db / 20)
    if not quiet.any():return samples
    out = samples.copy()
    out[quiet] += np.random.default_rng(len(samples)).normal(0, 10 ** (level_db / 20) / 2, int(quiet.sum())).astype(np.float32)
    return out


class Commands:
    """Starfall's commands on stdin, read without ever leaving a read pending. On Windows a pending read on
    the stdin pipe makes other threads' library loading wait for the next line (the audio system loads on
    the first microphone open, so "listen" would wait for the next command)."""
    def __init__(self):
        import ctypes, msvcrt
        from ctypes import wintypes
        self.handle = msvcrt.get_osfhandle(sys.stdin.fileno())
        self.peek = ctypes.windll.kernel32.PeekNamedPipe
        self.peek.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.DWORD, ctypes.c_void_p,
                              ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
        self.available = wintypes.DWORD
        self.pending = b''

    def get_nowait(self):
        """The next command, None when Starfall has closed the pipe; raises queue.Empty when nothing came."""
        import ctypes, os
        while b'\n' not in self.pending:
            count = self.available()
            if not self.peek(self.handle, None, 0, None, ctypes.byref(count), None):return None  # pipe closed
            if not count.value:raise queue.Empty
            self.pending += os.read(sys.stdin.fileno(), count.value)
        line, self.pending = self.pending.split(b'\n', 1)
        try:return json.loads(line)
        except ValueError:return {}


def microphone(name):
    """The WASAPI input device whose name matches (Windows' shorter names are prefixes), else the default."""
    import sounddevice as sd
    wasapi = next(i for i, api in enumerate(sd.query_hostapis()) if 'WASAPI' in api['name'])
    devices = [(i, d['name']) for i, d in enumerate(sd.query_devices())
               if d['hostapi'] == wasapi and d['max_input_channels'] > 0]
    for index, full in devices:
        if name and (full.startswith(name) or name.startswith(full)):return index, full
    default = sd.query_hostapis(wasapi)['default_input_device']
    return default, next((full for i, full in devices if i == default), 'default microphone')


class Hearing:
    def __init__(self, early=None):
        """early: a "listen" that was waiting when the worker started (Starfall starts it on the first click).
        The microphone then opens while the models load and keeps what you say; it is heard once they are ready."""
        started = time.perf_counter()
        self.audio = queue.Queue()
        self.stream = None
        self.idle_names = None
        self.listen_id = None
        self.vad = None
        self.history = deque(maxlen=22 * RATE // BLOCK)     # the sentence so far plus its pre-roll
        self.position = 0             # samples fed to the VAD since listening started
        self.speaking = False
        self.noise_floor = None       # loudness of the room between sentences, for each sentence's SNR
        self.room = deque(maxlen=ROOM_SECONDS * RATE // BLOCK)  # recent loudness, for the background level
        loaded = {}
        def models():   # on a side thread when the microphone opens meanwhile (PortAudio stays on this one)
            try:
                loaded['models'] = load()
                self.sherpa = loaded['models'][2]   # load_voiceprint needs it
                from hearing_fix import fix, vocabulary
                loaded['fix'] = fix
                loaded['voice'] = self.load_voiceprint()
                vocabulary()  # build the name list now, not on the first sentence
            except BaseException as exc:loaded['error'] = exc
        if early:
            loader = threading.Thread(target=models, daemon=True); loader.start()
            self.idle_names, self.listen_id = early.get('idle_names'), early.get('listen_id')
            self.listen(early.get('device', ''), early=True)
            loader.join()
        else:
            models()
            microphone('')  # start the audio system now (about 5 s the first time), so "listen" is instant
        if 'error' in loaded:raise loaded['error']
        self.recognizer, self.vad_config, self.sherpa = loaded['models']
        self.fix = loaded['fix']
        self.speaker, self.voiceprint = loaded['voice']
        self.vad = self.sherpa.VoiceActivityDetector(self.vad_config, buffer_size_in_seconds=30)
        emit('ready', ms=round((time.perf_counter() - started) * 1000), voiceprint=self.voiceprint is not None,
             kept=self.audio.qsize() * BLOCK / RATE if early else None)

    def listen(self, device, early=False):
        import numpy as np
        import sounddevice as sd
        if not early:self.pause(quiet=True)
        self.wanted = device
        # Read the microphones again every time (about 25 ms): Bluetooth or a headset may have come or gone.
        try:sd._terminate(); sd._initialize()
        except Exception:pass
        index, name = microphone(device)
        self.device_name = name
        self.windows_default = self.windows_mic()
        self.mic_checked = time.monotonic()
        def callback(data, frames, when, status):
            self.audio.put(data[:, 0].astype(np.float32) / 32768)
        try:
            self.stream = sd.InputStream(device=index, samplerate=RATE, channels=1, dtype='int16', blocksize=BLOCK,
                                         callback=callback, extra_settings=sd.WasapiSettings(auto_convert=True))
            self.stream.start()
        except Exception as exc:
            self.stream = None
            emit('error', message=f'Could not open the microphone “{name}”: {exc}', listen_id=self.listen_id)
            return
        if not early:
            self.vad.reset(); self.position = 0; self.history.clear(); self.speaking = False
            self.room.clear(); self.noise_floor = None
        emit('listening', device=name, switched=bool(getattr(self, 'switching', False)), listen_id=self.listen_id,
             warming=early or None)
        self.switching = False

    @staticmethod
    def windows_mic():
        """The recording device Windows uses right now (its short name), read live."""
        try:
            from audio_devices import default_input_name
            return default_input_name() or ''
        except Exception:return ''

    def follow_windows(self):
        """Every 2 s while listening: when Windows switched microphones (Bluetooth connected, headset plugged or
        unplugged) or this one stopped working, listen on the one Windows uses now."""
        now = time.monotonic()
        if now - getattr(self, 'mic_checked', 0) < MIC_CHECK_SECONDS:return
        self.mic_checked = now
        stopped = self.stream is not None and not self.stream.active
        changed = not getattr(self, 'wanted', '') and self.windows_mic() != getattr(self, 'windows_default', '')
        if stopped or changed:
            self.switching = True
            self.listen(getattr(self, 'wanted', ''))

    def pause(self, quiet=False):
        if self.stream is not None:
            try:self.stream.close()
            except Exception:pass
            self.stream = None
            if not quiet:emit('paused')
        while not self.audio.empty():self.audio.get_nowait()
        self.history.clear()
        self.vad.reset()

    def step(self, block):
        """One 32 ms block: level, VAD, and a finished sentence when a pause ends it."""
        import numpy as np
        rms = float(np.sqrt(np.mean(block * block))) or 1e-9
        if not self.speaking:  # the room between sentences: a slow average, so one cough does not move it
            self.noise_floor = rms if self.noise_floor is None else .97 * self.noise_floor + .03 * rms
        self.level_due = getattr(self, 'level_due', 0) - 1
        if self.level_due <= 0 and self.idle_names is None:  # about ten times a second
            self.level_due = 3
            emit('audio_level', level=int(max(0, min(100, (20 * np.log10(rms) + 60) * 2.5))))
        self.history.append((self.position, block))
        # TV, music and people talking nearby never pause, so the detector would never hear the end of your
        # sentence. Sound near the background level is given to the detector as silence; the words you say
        # (louder, closer) still reach it, and the sentence is transcribed from the full audio.
        self.room.append(rms)
        background = float(np.percentile(self.room, 20)) if len(self.room) > 30 else 0.0
        heard = block if rms >= background * 10 ** (GATE_DB / 20) else np.zeros_like(block)
        self.vad.accept_waveform(heard)
        self.position += len(block)
        speaking = self.vad.is_speech_detected()
        if speaking != self.speaking:
            self.speaking = speaking
            if self.idle_names is None:emit('speaking', on=speaking)
        while not self.vad.empty():
            # Cut the sentence from the audio history with a margin on both sides (measured on your recordings:
            # 0.25 s before and 0.3 s after gave the most exact lines).
            begin = max(0, self.vad.front.start - PREROLL)
            end = self.vad.front.start + len(self.vad.front.samples) + TAIL
            self.vad.pop()
            blocks = [(start, b) for start, b in self.history if start + len(b) > begin and start < end]
            if blocks:
                audio = np.concatenate([b for _, b in blocks])
                # how long ago you stopped speaking (the pause that ended the sentence)
                self.waited = (self.position - (end - TAIL)) / RATE
                self.transcribe(audio[begin - blocks[0][0]:end - blocks[0][0]])

    def load_voiceprint(self):
        """Your voiceprint: saved once from your recordings (hearing/record.py). None: everyone is heard."""
        if not SPEAKER_MODEL.exists():return None, None
        import numpy as np
        config = self.sherpa.SpeakerEmbeddingExtractorConfig(model=str(SPEAKER_MODEL), num_threads=2)
        speaker = self.sherpa.SpeakerEmbeddingExtractor(config)
        if VOICEPRINT.exists():return speaker, np.load(VOICEPRINT)
        manifests = sorted((ROOT / 'state/hearing/recordings').glob('*/manifest.json'))
        clips = []
        for manifest in reversed(manifests):  # the newest complete recording
            data = json.loads(manifest.read_text(encoding='utf-8'))
            if len(data.get('clips', [])) >= 20:clips = [manifest.parent / c['file'] for c in data['clips']]; break
        if not clips:return speaker, None
        import soundfile as sf
        prints = [self.embed(speaker, sf.read(path, dtype='float32')[0]) for path in clips]
        voiceprint = np.mean(prints, axis=0); voiceprint /= np.linalg.norm(voiceprint)
        np.save(VOICEPRINT, voiceprint)
        return speaker, voiceprint

    @staticmethod
    def embed(speaker, samples):
        import numpy as np
        stream = speaker.create_stream()
        stream.accept_waveform(RATE, samples)
        stream.input_finished()
        v = np.array(speaker.compute(stream), dtype=np.float32)
        return v / (np.linalg.norm(v) + 1e-9)

    def mic_prints(self):
        if not hasattr(self, '_prints'):
            try:self._prints = json.loads(VOICEPRINTS.read_text(encoding='utf-8'))
            except (OSError, ValueError):self._prints = {}
        return self._prints

    def learn(self, embedding):
        """Your voice on this microphone, from a sentence that was surely you: averaged, saved locally."""
        prints = self.mic_prints()
        entry = prints.setdefault(self.device_name, {'sum': [0.0] * len(embedding), 'n': 0})
        if entry['n'] >= 200:return  # plenty: it stays stable from here
        entry['sum'] = [a + float(b) for a, b in zip(entry['sum'], embedding)]
        entry['n'] += 1
        try:
            VOICEPRINTS.parent.mkdir(parents=True, exist_ok=True)
            VOICEPRINTS.write_text(json.dumps(prints), encoding='utf-8')
        except OSError:pass

    def transcribe(self, samples):
        began = time.perf_counter()
        idle = self.idle_names is not None
        if idle and len(samples) > 6 * RATE:return
        if self.voiceprint is not None:
            # Not your voice (TV, people nearby): dropped before transcription, so it can never become a command.
            import numpy as np
            heard = self.embed(self.speaker, room_tone(samples))
            learned = self.mic_prints().get(getattr(self, 'device_name', ''))
            score = float(heard @ self.voiceprint)
            if learned:score = max(score, float(heard @ (np.array(learned['sum']) / np.linalg.norm(learned['sum']))))
            needed = SAME_VOICE if learned and learned['n'] >= 5 else NEW_MIC_VOICE
            if score < needed:
                if idle:return
                emit('ignored', why='not your voice', score=round(score, 2), seconds=round(len(samples) / RATE, 2),
                     device=self.device_name, after=round(getattr(self, 'waited', 0) + time.perf_counter() - began, 2))
                return
            if not idle and score >= LEARN_VOICE and getattr(self, 'device_name', ''):self.learn(heard)
            self.last_score = round(score, 2)
        started = time.perf_counter()
        stream = self.recognizer.create_stream()
        stream.accept_waveform(RATE, samples)
        self.recognizer.decode_stream(stream)
        raw = stream.result.text.strip()
        if not raw:return
        if idle:
            # Do not export idle transcripts, apply fuzzy aliases, or learn a voiceprint from them.
            from routines import spoken_trigger
            if spoken_trigger(raw, ('stop listening', 'go to sleep')):
                emit('pause_idle', listen_id=self.listen_id)
                return
            key = spoken_trigger(raw, self.idle_names)
            if key:emit('shortcut', key=key, listen_id=self.listen_id)
            return
        text = self.fix(raw)
        import numpy as np
        frames = samples[:len(samples) // BLOCK * BLOCK].reshape(-1, BLOCK)
        loud = np.sqrt(np.mean(frames ** 2, axis=1)) if len(frames) else np.zeros(1)
        speech = float(np.sqrt(np.mean(np.square(loud[loud >= np.percentile(loud, 50)])))) or 1e-9
        floor = max(self.noise_floor or 1e-6, 1e-6)
        emit('transcript', text=text, raw=raw, confidence=.95, grammar='neural', listen_id=self.listen_id,
             voice=getattr(self, 'last_score', None),
             device=getattr(self, 'device_name', ''),
             after=round(getattr(self, 'waited', 0) + time.perf_counter() - began, 2),
             seconds=round(len(samples) / RATE, 2), ms=round((time.perf_counter() - started) * 1000),
             speech_db=round(20 * np.log10(speech), 1), noise_db=round(20 * np.log10(floor), 1),
             snr_db=round(20 * np.log10(speech / floor), 1))

    def run(self, commands):
        while True:
            try:
                while True:
                    message = commands.get_nowait()
                    if message is None:return
                    if message.get('type') == 'listen':
                        self.idle_names = message.get('idle_names')
                        self.listen_id = message.get('listen_id')
                        self.listen(message.get('device', ''))
                    elif message.get('type') == 'pause':self.pause()
            except queue.Empty:pass
            if self.stream is None:  # microphone closed: check for "listen" 10 times a second, not 33
                time.sleep(.1); continue
            self.follow_windows()
            try:block = self.audio.get(timeout=.1)
            except queue.Empty:continue
            self.step(block)


def first_listen(commands, wait=.3):
    """The "listen" Starfall wrote right after starting this worker, if any: the microphone can open at once."""
    end = time.monotonic() + wait
    while time.monotonic() < end:
        try:message = commands.get_nowait()
        except queue.Empty:time.sleep(.02); continue
        return message if message and message.get('type') == 'listen' else None
    return None


def main():
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        commands = Commands()
        hearing = Hearing(early=first_listen(commands))
        hearing.run(commands)
        hearing.pause(quiet=True)
    except Exception as exc:
        emit('error', message=f'Hearing stopped: {exc}')
        raise


if __name__ == '__main__':
    main()
