# Hearing tools

Measure how well Starfall hears **your** voice on **your** PC, and tune it. Everything runs locally; recordings stay
in `state/hearing/` and are never part of the repository.

## 1. Record (about 10 minutes)
Double-click `hearing\Record.cmd`. Pick the microphone you really use. First 10 s of room quiet, then 41 lines
(`prompts.txt`): Space to record, Space to stop; it moves to the next line by itself; ← to redo; P to play back.
Speak as you normally talk to Starfall. The newest complete recording also becomes your voiceprint.

## 2. Score speech engines
```
hearing\Bench.cmd --fix                       local engines on your latest recording, with Starfall's word fixes
.venv\Scripts\python.exe hearing\bench.py --cloud   also OpenAI gpt-4o-transcribe (sends the recordings to OpenAI)
```
Comparison engines need `setup.ps1 -BenchModels` (Moonshine base and tiny, Whisper base.en). Parakeet is the one
Starfall uses.

| Column | Meaning |
|---|---|
| word errors | share of words wrong, missing or extra (lower is better) |
| commands | short commands, "open …" and "Starfall, …" heard exactly |
| names | LinkedIn, MrBeast, WhatsApp… heard right |
| median / slowest | time to turn one line into text on this CPU |

## 3. More benches
- `noise_bench.py`: the live pipeline (speech detector, voiceprint, Parakeet, word fixes) with fan noise, hiss and
  other voices mixed in at set signal-to-noise ratios.
- `voiceprint_bench.py`: your voice versus other speakers, clean and noisy. "Other speakers" are Windows' own voices
  (`tts_voices.py` makes them once) plus any WAVs you put in `hearing/impostors/<set>/`.
- `live_report.py`: what happened in your real sessions (from `state/session-log.jsonl`).

Every bench writes a JSON report with every transcript next to the recordings.
