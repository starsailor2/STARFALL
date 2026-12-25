# Provenance and third-party components

Starfall is MIT-licensed (see [LICENSE](LICENSE)). It builds on the open-source projects and models below.
Nothing in this table is stored in the repository: `setup.ps1` downloads each item from the address given, and
checks the Freefall package's SHA-256 before using it.

## Engine

| Component | Version | Where it comes from | Licence | Used for |
|---|---|---|---|---|
| Freefall (engine, its bundled Python and packages) | 0.3.0 | [github.com/walidboulanouar/freefall](https://github.com/walidboulanouar/freefall), release asset `Freefall-windows-x64.msi`, SHA-256 `3d8e58fe9de50db96f83176f8855cac56ed002b3a0c885660820832f03c96da9` | MIT | seeing the screen, planning and safely executing mouse and keyboard steps, model providers |

Starfall's own code adapts parts of Freefall's Windows desktop app and its Codex provider integration
(`desktop/worker.py`, `desktop/windows_codex.py`, `desktop/live_desktop.py`, `desktop/conversation.py`,
`desktop/browser_controls.py`). Freefall's notice:

```
MIT License

Copyright (c) 2026 Freefall contributors

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

The any-window reader (`ReadWindow` / `ReadText` in `desktop/BrowserControls.cs`, `desktop/window_reader.py`) is
Starfall's own code. Its approach follows ideas from OpenUltron's `desktop_control.py` and `screen_text.py`
([github.com/codeWithNitish01/OpenUltron](https://github.com/codeWithNitish01/OpenUltron), Apache-2.0, a fork of
OpenJarvis): one cached UI Automation read of the raw view filtered to on-screen elements, short Text controls as
readable results, unnamed video groups named "Video", and Windows' built-in OCR for windows UI Automation cannot
read. No code was copied.

## Hearing (local speech)

| Component | Where it comes from | Licence | Used for |
|---|---|---|---|
| sherpa-onnx | [k2-fsa/sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx) (PyPI `sherpa-onnx`) | Apache-2.0 | running the speech models on the CPU (ONNX Runtime, MIT) |
| NVIDIA Parakeet-TDT 0.6B v2, int8 ONNX | sherpa-onnx `asr-models` release, from [nvidia/parakeet-tdt-0.6b-v2](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v2) | CC-BY-4.0 | speech to text (English) |
| Silero VAD | sherpa-onnx `asr-models` release, from [snakers4/silero-vad](https://github.com/snakers4/silero-vad) | MIT | when you start and stop speaking |
| WeSpeaker CAM++ (VoxCeleb, large-margin) ONNX | sherpa-onnx `speaker-recongition-models` release, from [wenet-e2e/wespeaker](https://github.com/wenet-e2e/wespeaker) | Apache-2.0 (toolkit; see WeSpeaker for the pretrained-model terms) | your voiceprint |
| Bench only: Moonshine base/tiny, Whisper base.en, WeSpeaker ResNet34, NVIDIA TitaNet-small | sherpa-onnx releases | MIT / MIT / Apache-2.0 / CC-BY-4.0 | comparing engines on your recordings (`setup.ps1 -BenchModels`) |
| sounddevice, PortAudio | PyPI | MIT | microphone capture |
| soundfile, libsndfile | PyPI | BSD-3-Clause, LGPL-2.1 | WAV files |
| NumPy | PyPI | BSD-3-Clause | audio maths |
| Pillow | PyPI | MIT-CMU | the star and notes artwork |

## Native face (face/, built from source by setup.ps1)

`starfall-face.exe` is built on your PC from Starfall's own Rust code in `face/`; no binary is distributed. Its
Rust packages come from [crates.io](https://crates.io) at the versions locked in `face/Cargo.lock`.

| Component | Licence | Used for |
|---|---|---|
| Rust toolchain (`stable-x86_64-pc-windows-gnu`, via [rustup](https://rustup.rs)) | MIT / Apache-2.0 | building the face; its bundled MinGW linker means no Visual Studio is needed |
| [tiny-skia](https://github.com/linebender/tiny-skia) 0.12 (and tiny-skia-path) | BSD-3-Clause | drawing the star, the notes, the card and the glow |
| [fontdue](https://github.com/mooman219/fontdue) 0.9 | MIT / Apache-2.0 / Zlib | text, in the Segoe UI font that ships with Windows (read from `C:\Windows\Fonts`, not copied) |
| [serde_json](https://github.com/serde-rs/json) 1 | MIT / Apache-2.0 | the JSON messages between the face and the brain |
| [windows-sys](https://github.com/microsoft/windows-rs) 0.59 (and windows-targets) | MIT / Apache-2.0 | Windows API bindings: layered windows, hotkeys, menus |
| png 0.18, and the small crates these pull in (`face/Cargo.lock`) | MIT / Apache-2.0 | `--render` writes PNG files |

## Optional

| Component | Where it comes from | Licence | Used for |
|---|---|---|---|
| OpenAI Codex CLI | `npm install -g @openai/codex` ([openai/codex](https://github.com/openai/codex)) | Apache-2.0 | the "deep" model through your ChatGPT plan (`setup.ps1 -Codex` copies it into `desktop/codex` with locked permissions) |
| Model APIs (OpenAI, Anthropic, Google Gemini, OpenRouter) | your own API keys | their terms | understanding requests and planning steps |

## Starfall's own artwork
The star (`desktop/layered.py`, `desktop/starfall.ico`) is drawn by Starfall's code; no third-party artwork is used.

## Data that is never part of the project
Your voice recordings, voiceprints, settings and session logs live in `state/` on your PC only and are excluded
from the repository (`.gitignore`). The hearing benches can compare you with other speakers: put any WAV files of
other people in `hearing/impostors/<set>/` yourself (for example from LibriSpeech, CC-BY-4.0, or Mozilla Common
Voice, CC0); they are not distributed here.
