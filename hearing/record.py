"""Record your voice for the hearing bench: 10 s of room noise, then each line of prompts.txt.

Space (or the Record button): start / stop. After each take it moves to the next line by itself.
←: back to redo a line · P: play the take back. Every step and any error goes to state/hearing/recorder.log.
Saved as 16 kHz mono WAV with the expected text in manifest.json, under state/hearing/recordings/.
Nothing leaves this PC.
"""
from collections import deque
import json
from pathlib import Path
import re
import time
import tkinter as tk
from tkinter import ttk

import numpy as np
import sounddevice as sd
import soundfile as sf

HERE = Path(__file__).resolve().parent
OUT_ROOT = HERE.parent / 'state/hearing/recordings'
RATE = 16000
NOISE_SECONDS = 10
LOG = HERE.parent / 'state/hearing/recorder.log'
BG, PANEL, TEXT, MUTED, ACCENT, RED = '#191919', '#242424', '#eeece8', '#a6a29b', '#f4b47e', '#ff7b7b'


def log(message):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with open(LOG, 'a', encoding='utf-8') as f:f.write(time.strftime('%H:%M:%S ') + message + '\n')


def load_prompts():
    items = []
    for line in (HERE / 'prompts.txt').read_text(encoding='utf-8').splitlines():
        if line.strip() and not line.startswith('#'):
            kind, text = (part.strip() for part in line.split('|', 1))
            items.append({'kind': kind, 'text': text})
    return items


def microphones():
    """Input devices with their full Windows names (WASAPI), default first."""
    apis = {i: a['name'] for i, a in enumerate(sd.query_hostapis())}
    wasapi = next(i for i, name in apis.items() if 'WASAPI' in name)
    default = sd.query_hostapis(wasapi)['default_input_device']
    out = [(device['name'], index) for index, device in enumerate(sd.query_devices())
           if device['max_input_channels'] > 0 and device['hostapi'] == wasapi]
    return sorted(out, key=lambda item: item[1] != default)


class Recorder:
    def __init__(self):
        self.prompts = load_prompts()
        self.steps = [{'kind': 'noise', 'text': f'Stay quiet for {NOISE_SECONDS} seconds. This measures your room.'}] + self.prompts
        self.index = 0
        self.takes = {}           # step index -> numpy int16 audio
        self.recording = False
        self.chunks = []
        self.preroll = deque(maxlen=int(.3 * RATE / 512) + 1)  # starting a moment late never cuts the first word
        self.level = 0.0
        self.stream = None
        self.folder = None

        self.root = tk.Tk()
        self.root.report_callback_exception = self.failed
        self.root.title('Starfall hearing bench: record your voice')
        self.root.configure(bg=BG)
        self.root.geometry('760x460')
        top = tk.Frame(self.root, bg=BG); top.pack(fill='x', padx=24, pady=(18, 6))
        tk.Label(top, text='Microphone', bg=BG, fg=MUTED).pack(side='left')
        self.mics = microphones()
        self.mic = ttk.Combobox(top, values=[name for name, _ in self.mics], state='readonly', width=58)
        self.mic.current(0)
        self.mic.pack(side='left', padx=10)
        self.mic.bind('<<ComboboxSelected>>', lambda e: (self.open_stream(), self.root.focus_set()))
        self.counter = tk.Label(self.root, bg=BG, fg=MUTED, font=('Segoe UI', 10)); self.counter.pack(anchor='w', padx=24, pady=(14, 0))
        self.prompt = tk.Label(self.root, bg=BG, fg=TEXT, font=('Segoe UI', 22, 'bold'), wraplength=700, justify='left')
        self.prompt.pack(anchor='w', padx=24, pady=(6, 10))
        self.meter = tk.Canvas(self.root, width=712, height=14, bg=PANEL, highlightthickness=0); self.meter.pack(padx=24)
        self.status = tk.Label(self.root, bg=BG, fg=MUTED, font=('Segoe UI', 11)); self.status.pack(anchor='w', padx=24, pady=10)
        tk.Label(self.root, bg=BG, fg=MUTED, font=('Segoe UI', 9), justify='left', text=
                 'Speak as you normally would to Starfall: your usual pace, distance and accent. Do not over-pronounce.\n'
                 'Space: record / stop (it moves to the next line by itself)   ·   ←: back to redo   ·   P: play back').pack(anchor='w', padx=24)
        buttons = tk.Frame(self.root, bg=BG); buttons.pack(side='bottom', fill='x', padx=24, pady=18)
        for text, command in (('← Back', self.back), ('Play', self.play), ('Next →', self.next)):
            tk.Button(buttons, text=text, command=command, bg=PANEL, fg=TEXT, relief='flat', padx=14, pady=6,
                      takefocus=0).pack(side='left', padx=(0, 8))
        self.record_button = tk.Button(buttons, text='● Record (Space)', command=self.toggle, bg=ACCENT, fg=BG,
                                       relief='flat', padx=18, pady=6, font=('Segoe UI', 10, 'bold'), takefocus=0)
        self.record_button.pack(side='right')
        for key, action in (('<space>', self.toggle), ('<Return>', self.next), ('<Right>', self.next),
                            ('<Left>', self.back), ('<p>', self.play), ('<P>', self.play)):
            self.root.bind_all(key, lambda e, a=action: (a(), 'break')[1])  # whatever was clicked last
        log('--- recorder opened')
        self.open_stream()
        self.show()
        # Come to the front with the keyboard, so Space reaches this window and not the app behind it.
        self.root.lift(); self.root.attributes('-topmost', True)
        self.root.after(300, lambda: self.root.attributes('-topmost', False)); self.root.focus_force()
        self.root.after(50, self.tick)
        self.root.protocol('WM_DELETE_WINDOW', self.close)

    # ---- audio -----------------------------------------------------------------
    def open_stream(self):
        if self.stream:self.stream.close()
        name, index = self.mics[self.mic.current()]
        # Windows converts the microphone's own rate to 16 kHz, the rate speech models use.
        self.stream = sd.InputStream(device=index, samplerate=RATE, channels=1, dtype='int16', blocksize=512,
                                     callback=self.audio, extra_settings=sd.WasapiSettings(auto_convert=True))
        self.stream.start()
        self.mic_name = name
        log(f'microphone: {name}')

    def failed(self, kind, value, trace):
        import traceback
        log('ERROR ' + ''.join(traceback.format_exception(kind, value, trace)))
        self.status.configure(text=f'Something went wrong: {value}. Details in state/hearing/recorder.log', fg=RED)

    def audio(self, data, frames, when, status):
        if status:self.audio_problem = str(status)
        block = data[:, 0].copy()
        self.level = max(self.level * .8, float(np.abs(block).max()) / 32768)
        if self.recording:self.chunks.append(block)
        else:self.preroll.append(block)

    def toggle(self):
        if self.steps[self.index]['kind'] == 'noise':
            if not self.recording:self.start(); self.root.after(NOISE_SECONDS * 1000, self.stop)
            return
        if self.recording:self.stop()
        else:self.start()

    def start(self):
        if getattr(self, 'stopping', False):return  # the previous take is still saving its last 0.3 s
        self.chunks = list(self.preroll)
        self.recording = True
        log(f'record line {self.index}')
        self.started = time.monotonic()
        self.record_button.configure(text='■ Stop (Space)', bg=RED)

    def stop(self):
        """Keep listening 0.3 s more for the tail of the last word, then save to the line being recorded."""
        if not self.recording or getattr(self, 'stopping', False):return
        self.stopping = True
        index = self.index
        self.root.after(300, lambda: self.finish(index))

    def finish(self, index):
        self.recording = False; self.stopping = False
        audio = np.concatenate(self.chunks) if self.chunks else np.zeros(0, np.int16)
        self.takes[index] = audio
        self.save(index)
        log(f'saved line {index}: {audio.size / RATE:.1f} s' + (f' (audio: {self.audio_problem})' if getattr(self, 'audio_problem', None) else ''))
        peak = float(np.abs(audio).max()) / 32768 if audio.size else 0
        warn = '  ·  too quiet: move closer or raise the mic level' if peak < .05 and self.steps[index]['kind'] != 'noise' else \
               '  ·  clipped: lower the mic level' if peak > .98 else ''
        if self.steps[index]['kind'] == 'noise':
            rms = float(np.sqrt(np.mean(np.square(audio / 32768.0)))) if audio.size else 0
            if 20 * np.log10(max(rms, 1e-7)) > -45:
                warn = '  ·  that was not quiet (talking or music?). Press Space to measure again.'
        if index != self.index:self.show(); return
        self.record_button.configure(text='● Record again (Space)', bg=ACCENT)
        self.status.configure(text=f'Saved {audio.size / RATE:.1f} s  ·  peak {20 * np.log10(max(peak, 1e-6)):.0f} dBFS{warn}',
                              fg=RED if warn else MUTED)
        if not warn:self.root.after(700, lambda: self.index == index and not self.recording and self.next())

    def play(self):
        audio = self.takes.get(self.index)
        if audio is not None and audio.size:sd.play(audio, RATE)

    # ---- files -------------------------------------------------------------------
    def save(self, index):
        if self.folder is None:
            slug = re.sub(r'[^a-z0-9]+', '-', self.mic_name.lower()).strip('-')[:30]
            self.folder = OUT_ROOT / (time.strftime('%Y%m%d-%H%M') + '-' + slug)
            self.folder.mkdir(parents=True, exist_ok=True)
        step = self.steps[index]
        name = 'noise.wav' if step['kind'] == 'noise' else f'{index:02d}-{step["kind"]}.wav'
        sf.write(self.folder / name, self.takes[index], RATE, subtype='PCM_16')
        manifest = {'microphone': self.mic_name, 'rate': RATE, 'noise': 'noise.wav' if 0 in self.takes else None,
                    'clips': [{'file': f'{i:02d}-{s["kind"]}.wav', 'kind': s['kind'], 'text': s['text'],
                               'seconds': round(self.takes[i].size / RATE, 2)}
                              for i, s in enumerate(self.steps) if i in self.takes and s['kind'] != 'noise']}
        (self.folder / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')

    # ---- screen -------------------------------------------------------------------
    def show(self):
        step = self.steps[self.index]
        done = len([i for i in self.takes if i > 0])
        self.counter.configure(text=('Room noise' if step['kind'] == 'noise' else
                                     f'{self.index} of {len(self.prompts)}  ·  {step["kind"]}') + f'   ·   {done} recorded')
        self.prompt.configure(text=step['text'] if step['kind'] == 'noise' else f'“{step["text"]}”')
        recorded = self.index in self.takes
        self.record_button.configure(text=('● Record again (Space)' if recorded else
                                           '● Measure noise (Space)' if step['kind'] == 'noise' else '● Record (Space)'), bg=ACCENT)
        self.status.configure(text='Recorded. Enter for the next line, or Space to redo.' if recorded else '', fg=MUTED)

    def next(self):
        if self.recording:self.stop()
        if self.index < len(self.steps) - 1:self.index += 1; self.show()
        else:self.status.configure(text=f'All done. Saved in {self.folder}. Close this window and run the bench.', fg=ACCENT)

    def back(self):
        if self.recording:self.stop()
        if self.index > 0:self.index -= 1; self.show()

    def tick(self):
        self.meter.delete('all')
        width = int(712 * min(1, self.level * 1.4))
        self.meter.create_rectangle(0, 0, width, 14, fill=RED if self.recording else ACCENT, outline='')
        if self.recording and self.steps[self.index]['kind'] == 'noise':
            self.status.configure(text=f'Measuring the room… {NOISE_SECONDS - (time.monotonic() - self.started):.0f} s', fg=MUTED)
        self.root.after(50, self.tick)

    def close(self):
        if self.recording:self.finish(self.index)
        if self.stream:self.stream.close()
        self.root.destroy()


if __name__ == '__main__':
    import ctypes
    try:ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:pass
    Recorder().root.mainloop()
