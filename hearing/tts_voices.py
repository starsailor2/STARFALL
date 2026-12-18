"""Other voices for the benches, made on this PC with Windows' built-in text-to-speech voices: the prompts read
aloud, 16 kHz WAVs plus a manifest, in state/hearing/tts-set (local, made once). Used as "other people" and as
room talk by noise_bench.py and voiceprint_bench.py."""
import json
from pathlib import Path
import subprocess

import numpy as np
import soundfile as sf

HERE = Path(__file__).resolve().parent
FOLDER = HERE.parent / 'state/hearing/tts-set'


def tts_set(folder=FOLDER):
    """The folder of synthetic voice clips, made first if missing."""
    folder = Path(folder)
    if (folder / 'manifest.json').exists():return folder
    folder.mkdir(parents=True, exist_ok=True)
    items = []
    for line in (HERE / 'prompts.txt').read_text(encoding='utf-8').splitlines():
        if line.strip() and not line.startswith('#'):
            kind, text = (part.strip() for part in line.split('|', 1))
            items.append({'kind': kind, 'text': text})
    script = ['Add-Type -AssemblyName System.Speech', '$s=New-Object System.Speech.Synthesis.SpeechSynthesizer',
              '$f=New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,'
              '[System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen,[System.Speech.AudioFormat.AudioChannel]::Mono)',
              '$voices=@($s.GetInstalledVoices() | ForEach-Object { $_.VoiceInfo.Name })']
    clips = []
    for i, item in enumerate(items, 1):
        name = f'{i:02d}-{item["kind"]}.wav'
        clips.append({'file': name, **item})
        text = item['text'].replace('"', '').replace("'", "''")
        script.append(f"$s.SelectVoice($voices[{i} % $voices.Count]);$s.SetOutputToWaveFile('{folder / name}',$f);$s.Speak('{text}')")
    script.append('$s.Dispose()')
    subprocess.run(['powershell', '-NoProfile', '-Command', ';'.join(script)], check=True,
                   creationflags=subprocess.CREATE_NO_WINDOW)
    noise = np.random.default_rng(1).normal(0, .003, 16000 * 10).astype(np.float32)
    sf.write(folder / 'noise.wav', noise, 16000, subtype='PCM_16')
    for clip in clips:clip['seconds'] = round(sf.info(folder / clip['file']).duration, 2)
    (folder / 'manifest.json').write_text(json.dumps({'microphone': 'Windows text-to-speech voices', 'rate': 16000,
                                                      'noise': 'noise.wav', 'clips': clips}, indent=2), encoding='utf-8')
    return folder


if __name__ == '__main__':
    print(tts_set())
