# Starfall architecture

For developers who want to understand, debug or extend the code. Daily use is in
[STARFALL-GUIDE.md](../STARFALL-GUIDE.md), install in [README.md](../README.md), tests and benches in
[TESTING.md](../TESTING.md), third-party sources in [PROVENANCE.md](../PROVENANCE.md), hearing tools in
[hearing/README.md](../hearing/README.md).

Line references are to the current `main`. Engine modules (`freefall.*`) are not in this repository: `setup.ps1`
extracts them to `runtime/PFiles64/Freefall/brain/python/Lib/site-packages/freefall/`, so they are named here
but not linked.

## 1. Processes and Pythons

Starfall runs in two Python installs, because the engine ships its own Python and the hearing stack
(sherpa-onnx, sounddevice) lives in Starfall's venv.

| Process | Entry file | Interpreter | Started by |
|---|---|---|---|
| App (Tk, star, HUD, hotkeys, routing) | [starfall.py](../desktop/starfall.py) | `.venv\Scripts\pythonw.exe` (3.12) | [Starfall.cmd](../Starfall.cmd) |
| Hearing worker | [hearing.py](../desktop/hearing.py) | `.venv\Scripts\python.exe -B` | `ensure_hearing` [starfall.py:265](../desktop/starfall.py#L265), 1.5 s after start |
| Chat worker | [worker.py](../desktop/worker.py) `--chat-server` → [conversation.py](../desktop/conversation.py) | `runtime\PFiles64\Freefall\brain\python\python.exe -I -B` (3.13) | `ensure_chat_worker` [starfall.py:665](../desktop/starfall.py#L665), 0.9 s after start |
| Desktop worker | [worker.py](../desktop/worker.py) `--desktop-server` → [live_desktop.py](../desktop/live_desktop.py) | same engine Python | `ensure_desktop_worker` [starfall.py:676](../desktop/starfall.py#L676), when a session grants control |
| Codex app-server | `codex.exe` (found by [windows_codex.py](../desktop/windows_codex.py)) | native | engine `chatgpt` provider, inside either engine worker |
| UI Automation helper | `Starfall.BrowserControls.exe` (built from [BrowserControls.cs](../desktop/BrowserControls.cs)) | .NET Framework 4 | `BrowserBridge.exchange` [browser_controls.py:81](../desktop/browser_controls.py#L81), inside the desktop worker |

Interpreter paths are constants at [starfall.py:34-36](../desktop/starfall.py#L34). The engine workers run with `-I`
(isolated), so [worker.py:22](../desktop/worker.py#L22) puts `desktop/` on `sys.path` itself, then patches the engine
for Windows Codex discovery (`windows_codex.install`) and Claude request tuning (`providers.install`).
Worker environments come from `providers.worker_env()` so saved API keys reach them
([starfall.py:644](../desktop/starfall.py#L644)).

**Transport.** Every app-to-worker link is newline-delimited JSON over the child's stdin/stdout pipes (UTF-8, line
buffered, stderr to `DEVNULL`, `CREATE_NO_WINDOW`). Each message is one object with a `type` field. The app writes
with `Starfall.write` ([starfall.py:657](../desktop/starfall.py#L657)); a reader thread per child parses lines into
`self.events` ([starfall.py:645](../desktop/starfall.py#L645), [starfall.py:278](../desktop/starfall.py#L278)), and the
Tk loop drains that queue every 30 ms in `poll`/`handle`
([starfall.py:704](../desktop/starfall.py#L704), [starfall.py:713](../desktop/starfall.py#L713)). Engine workers
write with `emit` ([worker.py:38](../desktop/worker.py#L38)) and read stdin on a thread into `INBOX`
([worker.py:44](../desktop/worker.py#L44)); EOF becomes `{"type": "shutdown"}`. The hearing worker reads stdin with
`PeekNamedPipe` so that no read is ever left pending ([hearing.py:71](../desktop/hearing.py#L71)). Worker replies
that carry a `req` get `_run_id = req` added by the app, except ids starting `test-`, `stt-` or `int-`
([starfall.py:649](../desktop/starfall.py#L649)). The UIA helper uses the same JSON-lines scheme with an `op` field
(`snapshot`, `frame`, `focused`, `click`, `focus`, `fill`).

**Single instance.** `main` holds the mutex `Local\StarfallPersonalAssistant`; a second launch touches
`state/starfall-open.request` and exits, and the running app treats a newer mtime as a star click
([starfall.py:907](../desktop/starfall.py#L907), [starfall.py:191](../desktop/starfall.py#L191)).

```mermaid
flowchart LR
  subgraph VENV[".venv, Python 3.12"]
    APP["starfall.py: Tk app, HUD, hotkeys"]
    HEAR["hearing.py: mic, VAD, voiceprint, Parakeet"]
  end
  subgraph ENGINE["runtime: Freefall Python 3.13"]
    CHAT["worker.py --chat-server"]
    DESK["worker.py --desktop-server"]
  end
  CODEX["codex.exe app-server"]
  UIA["Starfall.BrowserControls.exe"]
  API["Model APIs over HTTPS"]
  APP <-->|JSON lines| HEAR
  APP <-->|JSON lines| CHAT
  APP <-->|JSON lines| DESK
  CHAT --> CODEX
  DESK --> CODEX
  CHAT --> API
  DESK --> API
  DESK <-->|JSON lines| UIA
```

**Lifetimes.** Hearing and chat workers stay warm for the life of the app; the microphone is open only between
`listen` and `pause`. The desktop worker is started when a session grants control and is shut down by
`end_session` ([starfall.py:237](../desktop/starfall.py#L237), [starfall.py:694](../desktop/starfall.py#L694)). If a
worker exits, the app synthesizes `hearing_exited` / `chat_worker_exited` / `desktop_worker_exited`, fails the current
task, and restarts hearing after 1 s ([starfall.py:742-756](../desktop/starfall.py#L742)).

**Files in `state/`** (never committed): `settings.json`, `session-log.jsonl` (section 6), `starfall-error.log`,
`starfall-open.request`, `hearing/voiceprint.npy` and `hearing/voiceprints.json` (per-microphone learning), and the
engine's `runs/`.

## 2. Messages

### App and hearing worker ([hearing.py](../desktop/hearing.py))

| Direction | `type` | Key fields | Where |
|---|---|---|---|
| app → hearing | `listen` | `device` (name prefix, empty = follow Windows) | [starfall.py:289](../desktop/starfall.py#L289) |
| app → hearing | `pause` | | [starfall.py:292](../desktop/starfall.py#L292) |
| hearing → app | `ready` | `ms`, `voiceprint` (bool) | [hearing.py:127](../desktop/hearing.py#L127) |
| hearing → app | `listening` | `device`, `switched` | [hearing.py:153](../desktop/hearing.py#L153) |
| hearing → app | `paused` | | [hearing.py:181](../desktop/hearing.py#L181) |
| hearing → app | `audio_level` | `level` 0-100, about 10/s | [hearing.py:193](../desktop/hearing.py#L193) |
| hearing → app | `speaking` | `on` | [hearing.py:206](../desktop/hearing.py#L206) |
| hearing → app | `ignored` | `why` ("not your voice"), `score`, `seconds`, `device`, `after` | [hearing.py:277](../desktop/hearing.py#L277) |
| hearing → app | `transcript` | `text` (after `hearing_fix`), `raw`, `confidence` (.95), `grammar` ("neural"), `voice`, `device`, `after`, `seconds`, `ms`, `speech_db`, `noise_db`, `snr_db` | [hearing.py:294](../desktop/hearing.py#L294) |
| hearing → app | `error` | `message` | [hearing.py:149](../desktop/hearing.py#L149), [hearing.py:325](../desktop/hearing.py#L325) |

Pipeline inside `Hearing.step`/`transcribe`: 32 ms blocks, an 8 dB loudness gate over the room's 20th percentile feeds
Silero VAD ([hearing.py:184](../desktop/hearing.py#L184)); a finished sentence (0.25 s pre-roll, 0.3 s tail) is scored
against the CAM++ voiceprint and dropped below 0.35 (0.30 on a microphone with fewer than 5 learned sentences), then
decoded by Parakeet ([hearing.py:266](../desktop/hearing.py#L266)). Every 2 s it follows the Windows default
microphone ([hearing.py:164](../desktop/hearing.py#L164)).

### App and chat worker ([conversation.py](../desktop/conversation.py) `serve_chat`)

| Direction | `type` | Key fields | Where |
|---|---|---|---|
| app → chat | `warm` | `provider` | [starfall.py:671](../desktop/starfall.py#L671) |
| app → chat | `intent` | `req` (`int-…`), `text`, `context`, `provider` (always the fast model) | [starfall.py:394](../desktop/starfall.py#L394) |
| app → chat | `chat` | `req`, `text`, `provider`, `providers` (chain), `messages` (last 20, memory only), `share_screen` | [starfall.py:475](../desktop/starfall.py#L475) |
| app → chat | `stop` | `req` | [starfall.py:496](../desktop/starfall.py#L496) |
| chat → app | `chat_ready` | `provider`, `error` | [conversation.py:218](../desktop/conversation.py#L218) (ignored by the app) |
| chat → app | `intent` | `req`, `ms`, `for_me`, `route` (act/guide/answer/none), `request`, `timing` (now/after), `depth` (fast/deep), `steps` (≤6), or `error` | [conversation.py:228](../desktop/conversation.py#L228) |
| chat → app | `screen_captured` | `width`, `height` | [conversation.py:65](../desktop/conversation.py#L65) (ignored) |
| chat → app | `status` | `text` ("Thinking", "X unavailable, asking Y") | [conversation.py:156](../desktop/conversation.py#L156) |
| chat → app | `chat_partial` | `text` (whole reply so far, throttled to 60 ms) | [conversation.py:163](../desktop/conversation.py#L163) |
| chat → app | `result` | `status` (done/error/stopped), `summary`, `provider`, `fallback_from`, `first_text_s`, `total_s`, `partial` | [conversation.py:173](../desktop/conversation.py#L173) |

The intent prompt and JSON parser are in [intent.py:8](../desktop/intent.py#L8) and
[intent.py:43](../desktop/intent.py#L43). A chat reply that starts `ACT:` is not shown; the app turns it into a drive
task ([starfall.py:566](../desktop/starfall.py#L566), instructions at [conversation.py:18](../desktop/conversation.py#L18)).

### App and desktop worker ([live_desktop.py](../desktop/live_desktop.py) `serve_desktop`, [worker.py](../desktop/worker.py) `run_task`)

| Direction | `type` | Key fields | Where |
|---|---|---|---|
| app → desktop | `start` | `screen` (capture allowed), `provider` (deep model, warmed) | [starfall.py:682](../desktop/starfall.py#L682) |
| app → desktop | `screen` | `enabled` | [starfall.py:692](../desktop/starfall.py#L692) |
| app → desktop | `run` | `req`, `text`, `provider`, `providers`, `mode` (drive/guide), `target_app`, `target_hwnd`, `session_context` (last 4), `last_scroll`, plan fields `goal`, `steps`, `step` | [starfall.py:480](../desktop/starfall.py#L480) |
| app → desktop | `stop` | `req` | [starfall.py:497](../desktop/starfall.py#L497) |
| app → desktop | `confirm` | `id`, `approved`, `surface` ("hud"), `req` | [starfall.py:598](../desktop/starfall.py#L598) |
| app → desktop | `shutdown` | | [starfall.py:698](../desktop/starfall.py#L698) |
| desktop → app | `desktop_ready`, `desktop_warm`, `desktop_warm_error` | `fps`, `provider`, `message` | [live_desktop.py:199](../desktop/live_desktop.py#L199), [worker.py:802](../desktop/worker.py#L802) (ignored) |
| desktop → app | `status` | `text` ("Planning", "Working", "Switching to …") | [worker.py:600](../desktop/worker.py#L600) |
| desktop → app | `log` | `message` (logged as `worker` in the session log) | many |
| desktop → app | `command` | `line`, `verb` (every executed line) | [worker.py:477](../desktop/worker.py#L477) |
| desktop → app | `target` | `x`, `y`, `width`, `height`, `display`, `lead` (the HUD star flies near it) | [worker.py:532](../desktop/worker.py#L532) |
| desktop → app | `drawing` | `verb`, `args`, `width`, `height`, `display` | [worker.py:526](../desktop/worker.py#L526) |
| desktop → app | `say` | `text` (from `say`/`answer` lines) | [worker.py:519](../desktop/worker.py#L519) |
| desktop → app | `confirm` / `confirm_closed` | `id`, `summary`, `reason` / `id` | [worker.py:291](../desktop/worker.py#L291), [worker.py:306](../desktop/worker.py#L306) |
| desktop → app | `provider`, `browser_action` | `name` / `action`, `verified` | [worker.py:663](../desktop/worker.py#L663), [worker.py:515](../desktop/worker.py#L515) (ignored) |
| desktop → app | `result` | `status` (done, unverified, asked, stuck, timeout, stopped, error), `summary`, `error`, `commands`, `turns`, `app_response_ms` | [worker.py:780](../desktop/worker.py#L780) |
| desktop → app | `exited` | `code` (always sent after `result`) | [live_desktop.py:191](../desktop/live_desktop.py#L191) |

One task runs at a time; a `run` while one is stopping gets an immediate error ([live_desktop.py:219](../desktop/live_desktop.py#L219)).
`LiveCapture` grabs the monitor under the foreground window at 3 fps idle and 10 fps during a task, downscaled to
1280 px, and tags each frame with the foreground `hwnd` ([live_desktop.py:16](../desktop/live_desktop.py#L16)).

## 3. Life of one request

```mermaid
sequenceDiagram
  actor U as User
  participant A as starfall.py
  participant H as hearing.py
  participant C as chat worker
  participant D as desktop worker
  U->>A: click star, Ctrl+Space or relaunch
  A->>A: toggle_session, start_session (one-time Allow card)
  A->>A: begin_listening, grant_takeover, sync_desktop_screen
  A->>D: start (screen true)
  A->>H: listen
  U->>H: speaks
  H-->>A: transcript (text, voice score, after)
  A->>A: handle, on_words (stop / approval reply), next_utterance, understand
  alt instant, quick_plan or tab_request or window_command matched
    A->>A: session_submit(kind act, depth fast)
  else local rules, short action or local_answer or understanding rules
    A->>A: addressed, session_submit
  else model intent
    A->>C: intent (req int-..., text, context, fast provider)
    C->>C: intent.classify, 7 s limit
    C-->>A: intent (for_me, route, steps, timing, depth)
    A->>A: understood, decide, session_submit(kind, depth, steps)
  end
  alt kind act with several steps
    A->>A: plan = goal, steps, index 0 and start_task(step 1, drive)
  else kind answer
    A->>C: chat (providers chain, messages, share_screen)
    C-->>A: chat_partial ... result
    Note over A: a reply starting with ACT becomes a drive task
  end
  A->>D: run (text, providers, mode drive, goal, steps, step)
  D->>D: run_task, instant or quick plan, else Brain with model chain
  loop each brain turn
    D->>D: fresh frame, UIA element table, model writes command lines
    D->>D: SafetyGate checks each line
    opt gate verdict is confirm
      D-->>A: confirm (id, summary, reason)
      A->>U: approval card, Allow / Cancel or yes / no
      U->>A: yes
      A->>D: confirm (id, approved true, surface hud)
      D-->>A: confirm_closed
    end
    D-->>A: command, target, status, say
  end
  D-->>A: result (status, summary)
  D-->>A: exited
  A->>A: task_event, finish_task, then retry once, next step, pending correction or queue
```

Details worth knowing when debugging:

- `on_words` ([starfall.py:296](../desktop/starfall.py#L296)) handles "stop" and "stop listening" before anything
  else and, while an approval card is open, treats short replies as the answer (`approval_reply`,
  [starfall.py:312](../desktop/starfall.py#L312)).
- `understand` ([starfall.py:355](../desktop/starfall.py#L355)) checks, in order: a reply to a question the last task
  asked (`answer_to_question`), a bare wake word, fillers, instant commands (needs `grammar == 'neural'` or confidence
  ≥ .85, and two or more words or a wake word), a single explicit browser action (`browser_request`), non-ASCII
  chatter, local rules, then the model. A model intent that does not answer within 8 s, or errors, falls back to the
  local rules in `decide` ([starfall.py:415](../desktop/starfall.py#L415)).
- Sentences are understood strictly in order: `next_utterance` waits while an intent is pending
  ([starfall.py:323](../desktop/starfall.py#L323)).
- While a task runs, `session_submit` queues a request (`when='after'`) or, for a correction ("no", "actually",
  "instead"), stores it in `pending` and interrupts ([starfall.py:434](../desktop/starfall.py#L434),
  `timing` at [starfall.py:333](../desktop/starfall.py#L333)).
- `finish_task` ([starfall.py:499](../desktop/starfall.py#L499)) runs pending work, retries a plan step once after
  `error`, advances the plan after `done` or `unverified`, and otherwise stops the plan and says where.
- A result with status `asked` ("Play it?") sets `awaiting_reply`; a yes/no or short reply within 120 s continues the
  task with the answer appended ([starfall.py:337](../desktop/starfall.py#L337)).
- Inside `run_task` ([worker.py:227](../desktop/worker.py#L227)), `freefall.instant.match` and
  `quick_commands.quick_plan` produce scripted lines run through an offline `FakeProvider` with no model call
  ([worker.py:668](../desktop/worker.py#L668)); window and tab requests are turned into clicks on the real buttons
  read through UI Automation (`cursor_plan`, [worker.py:332](../desktop/worker.py#L332)). Otherwise the engine
  `Brain` gets hints: the two knowledge files, open apps, installed apps, the window's tabs and buttons, the plan
  context and the last four requests ([worker.py:696-738](../desktop/worker.py#L696)).

## 4. The worker's command language and the safety gate

The model writes one command per line; each line runs as soon as its newline arrives. The grammar is the engine's
(`freefall.commands`, `parse_line`). Coordinates are screenshot pixels of the 1280 px frame (Gemini-style providers
use a 0-1000 grid that the engine converts). Starfall's `DesktopExecutor.execute`
([worker.py:471](../desktop/worker.py#L471)) wraps the engine executor.

| Line | Does |
|---|---|
| `click X Y [left\|right\|middle] [x2\|x3]`, `double X Y`, `move X Y`, `drag X1 Y1 X2 Y2` | Real pointer input. `GlidingBackend` glides the pointer there over 0.2-0.45 s and rests before clicking; moving the mouse yourself cancels the glide ([worker.py:111](../desktop/worker.py#L111)). Refused if the foreground window changed since the frame ([worker.py:535](../desktop/worker.py#L535)). |
| `scroll X Y DX DY` | Wheel notches, one at a time over ≤0.45 s ([worker.py:132](../desktop/worker.py#L132)). |
| `type "text"` | Types up to 2000 characters. |
| `press KEY[+KEY]` | Key chord, e.g. `press control+t`; `cmd` is the Windows key, `option` is Alt. |
| `hold KEY`, `release KEY`, `hold mouse`, `release mouse` | Held keys or buttons; all are released when a task ends. |
| `wait MS` | 0-10000 ms. |
| `open "name"` | `open_smart` ([worker.py:412](../desktop/worker.py#L412)): an open tab for a known site, a known site/app/settings page (`daily_commands.resolve`), an already open window, Windows search (Win, type, Enter), then the Start-menu shortcut. `open_target` refuses shells and interpreters and any non-http(s) link ([worker.py:168](../desktop/worker.py#L168)). A run-together `open "X"wait 600` is split ([worker.py:550](../desktop/worker.py#L550)). |
| `press #N`, `click #N`, `type #N "text"`, `focus #N` | Act on element N of the UI Automation table (Chrome and Edge only). In drive mode Starfall clicks the element's centre with the real pointer, and for `type #N` then presses Ctrl+A and types ([worker.py:484](../desktop/worker.py#L484)). |
| `inspect X Y W H` | Engine zoom into part of the frame. |
| `copy X Y W H` | Copies that part of the screenshot to the clipboard as an image. |
| `say "…"`, `answer "…"` | Shown in the HUD note (`say` event). |
| `done "summary"` | Ends the task; the summary becomes the result. |
| `task add/activate/done`, `note "…"` | Engine bookkeeping. |
| `point X Y "label"`, `point #N`, `circle`, `arrow`, `highlight`, `box`, `ellipse`, `line`, `stroke`, `step`, `label`, `card`, `text`, `pen`, `marker`, `erase`, `clear` | Drawings on Starfall's overlay ([overlay.py](../desktop/overlay.py)), never input. Guide mode allows only these plus `say`, `done`, `note`, `task`, `wait`, `inspect`. |

**Safety gate.** Every mutating line passes `freefall.safety.SafetyGate(LocalDecider(), confirm=…, platform='windows')`
([worker.py:581](../desktop/worker.py#L581)). Its order: hard deny (dangerous shell text typed anywhere, Windows shell
rules); always-confirm (Shift+Delete; close shortcuts Alt+F4, Ctrl+F4, Ctrl+W, Ctrl+Q; send shortcuts Ctrl+Enter,
Alt+S; system combos; typed text containing a line break); then a risk score from the local decider for sending,
deleting, purchases and payments, and credentials; and a floor that asks whenever the target element's own name is a
risky word ("Send", "Delete", "Submit", "Pay"). Plain one-line typing into an ordinary named search or text field
takes a fast path with no question.

Starfall's additions around that gate:

| Rule | Where |
|---|---|
| A verdict of `confirm` emits `confirm` and waits up to 60 s; no answer is "no". The HUD card itself cancels after 55 s. | [worker.py:281](../desktop/worker.py#L281), [starfall.py:590](../desktop/starfall.py#L590) |
| A HUD approval counts only if the same window is still in front; the next command is checked against it again. | [worker.py:295](../desktop/worker.py#L295), [worker.py:472](../desktop/worker.py#L472) |
| Your own exact close command ("close this tab", "close the window") does not ask again for its Ctrl+W / Alt+F4. | `direct_close` [worker.py:267](../desktop/worker.py#L267), [quick_commands.py:104](../desktop/quick_commands.py#L104) |
| Enter in a focused search box does not ask. | [worker.py:390](../desktop/worker.py#L390), [worker.py:271](../desktop/worker.py#L271) |
| Mouse movement while a card is open is you answering, not a takeover; keys still count. | `answering_aware` [worker.py:102](../desktop/worker.py#L102) |
| Any user input pauses or interrupts the brain; Esc twice ends the session. | `UserInputMonitor` [worker.py:740](../desktop/worker.py#L740), hotkey thread [starfall.py:764](../desktop/starfall.py#L764) |
| The answering path cannot act: Codex tool or approval requests stop the reply, and an API reply containing any command other than `say`/`answer` is rejected. | [conversation.py:91](../desktop/conversation.py#L91), [conversation.py:129](../desktop/conversation.py#L129) |
| Voice answers to a card: short yes/no phrases without the wake word. | `approval_reply` [starfall.py:312](../desktop/starfall.py#L312) |

## 5. Model routing

| Piece | Behaviour | Where |
|---|---|---|
| Defaults | `fast_model` = `openai:gpt-6-luna`, `deep_model` = `chatgpt:default` (Codex) | [starfall.py:40](../desktop/starfall.py#L40) |
| Fast model | The chosen fast model if it is an API vendor with a key; else the first API model in `CATALOG` with a key; else the deep model | `fast_model` [starfall.py:616](../desktop/starfall.py#L616) |
| Depth | From the intent reply; otherwise `session_router.depth` (regex: research, analyse, compare, write an essay…) | [starfall.py:464](../desktop/starfall.py#L464), [session_router.py:27](../desktop/session_router.py#L27) |
| Chain | fast: `[fast, deep]`; deep: `[deep, fast]`; duplicates removed | `chain` [starfall.py:623](../desktop/starfall.py#L623) |
| Intent | Always the fast model alone, no fallback chain; on error or timeout the local rules decide | [starfall.py:394](../desktop/starfall.py#L394) |
| Chat fallback | Next provider only if the failing one wrote nothing and the error matches `should_fall_back` | `chat_turn` [conversation.py:149](../desktop/conversation.py#L149) |
| Desktop fallback | `FallbackProvider`: same rule, sticky for the rest of the task; the coordinate space is re-derived on switch | [providers.py:140](../desktop/providers.py#L140), [worker.py:659](../desktop/worker.py#L659) |
| Fallback errors | usage/rate limits, 429/5xx, auth/401/403, missing key, quota, network, Codex not found | [providers.py:128](../desktop/providers.py#L128) |
| Claude tuning | Claude 5 models get `max_tokens` ≥ 8000 and `effort` = `STARFALL_ANTHROPIC_EFFORT` (default `low`) | `install` [providers.py:179](../desktop/providers.py#L179) |
| Warm-up | Chat worker warms every spec in both chains; the desktop worker warms the deep model | [starfall.py:671](../desktop/starfall.py#L671), [starfall.py:682](../desktop/starfall.py#L682) |

**API keys.** Saved from the Settings window ([starfall.py:829](../desktop/starfall.py#L829)) to Windows Credential
Manager as generic credentials `Starfall/<ENV_NAME>` ([providers.py:63](../desktop/providers.py#L63)). At worker
spawn, `worker_env` copies the app's environment and fills each key variable that is not already set from the
Credential Manager ([providers.py:100](../desktop/providers.py#L100)), so an environment variable wins. Key variables:
`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `GEMINI_API_KEY`, `OPENROUTER_API_KEY`, `DEEPSEEK_API_KEY`. Codex needs no
key: `codex.exe` is taken from `desktop/codex` or the npm global install (or `FREEFALL_CODEX_BIN`) only if its ACL
lets no one else write it ([windows_codex.py:92](../desktop/windows_codex.py#L92)), and you sign in once with
`codex login`.

## 6. Session log

`Starfall.slog` ([starfall.py:134](../desktop/starfall.py#L134)) appends one JSON object per line to
`session-log.jsonl` next to `settings.json` (normally `state/`). Every row has `t` (epoch seconds) and `step`. It is
on unless `"session_log": false` (forced on by `STARFALL_SESSION_LOG=1`) and rotates to `session-log.old.jsonl` past
2 MB.

| `step` | Fields | Written at |
|---|---|---|
| `session_started` | `microphone`, `fast` | [starfall.py:234](../desktop/starfall.py#L234) |
| `session_ended` | `reason` | [starfall.py:239](../desktop/starfall.py#L239) |
| `hearing_ready` | `ms`, `voiceprint` | [starfall.py:737](../desktop/starfall.py#L737) |
| `listening` | `device`, `switched` | [starfall.py:729](../desktop/starfall.py#L729) |
| `heard` | `text`, `raw`, `seconds`, `ms`, `after`, `voice`, `snr_db`, `noise_db`, `busy` | [starfall.py:722](../desktop/starfall.py#L722) |
| `ignored` | `why`, `score`, `seconds` (hearing dropped it) | [starfall.py:738](../desktop/starfall.py#L738) |
| `hearing_error` | `message` | [starfall.py:740](../desktop/starfall.py#L740) |
| `ignored_as_chatter` | `text` | [starfall.py:352](../desktop/starfall.py#L352) |
| `understand` | `text`, `path` (instant / local / model) | [starfall.py:370](../desktop/starfall.py#L370), [starfall.py:382](../desktop/starfall.py#L382) |
| `decided` | `text`, `for_me`, `route`, `depth`, `ms` | [starfall.py:421](../desktop/starfall.py#L421) |
| `queued` | `text`, `behind` | [starfall.py:445](../desktop/starfall.py#L445) |
| `plan` | `goal`, `steps` | [starfall.py:456](../desktop/starfall.py#L456) |
| `task` | `mode`, `depth`, `model`, `text`, `plan_step` ("2/3" or null) | [starfall.py:470](../desktop/starfall.py#L470) |
| `retry_step` | `number` | [starfall.py:517](../desktop/starfall.py#L517) |
| `command` | `line` (first 200 chars) | [starfall.py:544](../desktop/starfall.py#L544) |
| `worker` | `message` (desktop/chat `log` events for the current task) | [starfall.py:758](../desktop/starfall.py#L758) |
| `approval_asked` | `summary`, `reason` | [starfall.py:593](../desktop/starfall.py#L593) |
| `approval_reply` | `text`, `action` | [starfall.py:301](../desktop/starfall.py#L301) |
| `result` | `mode`, `status`, `text` | [starfall.py:563](../desktop/starfall.py#L563) |
| `handed_over` | `text` (an `ACT:` chat reply turned into a task) | [starfall.py:569](../desktop/starfall.py#L569) |

[hearing/live_report.py](../hearing/live_report.py) groups rows into sessions from `session_started` to
`session_ended` ([live_report.py:17](../hearing/live_report.py#L17)), prints a timeline of `heard`, `ignored`,
`understand`, `decided`, `plan`, `task`, `command`, `worker`, `approval_asked`, `approval_reply`, `handed_over`,
`result`, `hearing_error`, and ends with medians: `after` (words ready after you stop), `snr_db`, `voice`, heard →
`task` and `task` → `result` ([live_report.py:92](../hearing/live_report.py#L92)). `listening`, `hearing_ready`,
`queued`, `retry_step` and `ignored_as_chatter` are logged but not printed. Run it with
`.venv\Scripts\python.exe hearing\live_report.py [--last N] [--log PATH]`.

## 7. Extension points

| To add | Edit | Notes | Guarded by |
|---|---|---|---|
| A website name | `SITES` [daily_commands.py:8](../desktop/daily_commands.py#L8) | "open X" becomes instant (`quick_plan` page match, [quick_commands.py:126](../desktop/quick_commands.py#L126)) and `open "X"` opens the URL or switches to its tab. Names also join the hearing vocabulary. | `test_smart_actions.py` `test_names_resolve_to_fixed_targets`, `test_instant_phrases` |
| A Store app or Settings page | `WINDOWS_APPS` [daily_commands.py:35](../desktop/daily_commands.py#L35), `SETTINGS_PAGES` [daily_commands.py:44](../desktop/daily_commands.py#L44) | URIs like `ms-clock:`; "bluetooth settings" maps to `ms-settings:bluetooth`. | same |
| An app alias | `ALIASES` [app_launcher.py:16](../desktop/app_launcher.py#L16) | spoken name → (process stems, Start-menu names); used by `find_window`, `find_shortcut`, `search_term`. Shortcuts matching `_NEVER` (uninstallers, shells) are never chosen. | `test_smart_actions.py` `Launcher` tests |
| An instant key phrase | `_KEYS` [quick_commands.py:8](../desktop/quick_commands.py#L8); patterns in `quick_plan` [quick_commands.py:101](../desktop/quick_commands.py#L101) | Whole-phrase match only; multi-step sentences (`multi_step`) always go to the planner. | `test_interactivity.py` `test_new_local_chords`, `test_only_exact_phrases`; `test_voice.py`; `test_smart_actions.py` `test_instant_phrases` |
| Window and tab phrases | `window_request` [quick_commands.py:56](../desktop/quick_commands.py#L56), `tab_request` [quick_commands.py:41](../desktop/quick_commands.py#L41) | Done with the cursor on real buttons read from UI Automation. | `test_smart_actions.py` `test_named_tabs_go_to_the_cursor`, `test_window_and_tab_commands_go_to_the_cursor` |
| A flow (recipe) | [knowledge/flows.md](../desktop/knowledge/flows.md), method in [knowledge/windows_playbook.md](../desktop/knowledge/windows_playbook.md) | Read at the start of every model-planned task, first 12000 characters of each ([worker.py:707](../desktop/worker.py#L707)); no restart. Write commands in backticks. | `test_smart_actions.py` `test_every_flow_command_parses`, `test_every_playbook_command_parses`, `test_playbook_only_names_supported_keys` |
| A word fix | `ALIASES`, `NAMES`, `WAKE`, `CONTEXT` [hearing_fix.py:10-27](../desktop/hearing_fix.py#L10) | Names are fixed only after "open", "switch to", "on" and similar, and only to known names; applied in the hearing worker ([hearing.py:288](../desktop/hearing.py#L288)). | No unit test. Check with `hearing\Bench.cmd --fix` and `hearing\noise_bench.py` on your recordings |
| A local answer | `local_answer` [session_router.py:113](../desktop/session_router.py#L113) | Time, date, arithmetic; no model, no screen. | `test_session_router.py` |
| A voice control phrase | `live_intent` [live_voice.py:41](../desktop/live_voice.py#L41) | stop, stop listening, wake-word variants. | `test_voice.py`, `test_interactivity.py` |
| A model in Settings | `CATALOG` [providers.py:20](../desktop/providers.py#L20) | Any `vendor:model` the engine supports; add the key variable to `KEY_VARS`. | `test_providers.py` |

Python edits need a Starfall restart (the hearing vocabulary is built once at worker start; the desktop worker is
restarted per session). Run the unit tests on the engine's Python as in [TESTING.md](../TESTING.md).

## 8. Overlay windows

Every Starfall window except Settings is topmost, has no taskbar button, never takes focus, and is excluded from
screen capture.

| Window | Created | Clicks | Capture exclusion |
|---|---|---|---|
| Launcher star (bottom right) | `LayeredWindow(root)` [starfall.py:151](../desktop/starfall.py#L151) | Clickable: click, drag, right-click menu | [layered.py:87](../desktop/layered.py#L87) |
| HUD star (floating) | `LayeredWindow(root, click_through=True)` [hud.py:112](../desktop/hud.py#L112) | Click-through; ignores the pointer; draws its state and label with `layered.presence` | [layered.py:87](../desktop/layered.py#L87) |
| HUD note | [hud.py:120](../desktop/hud.py#L120), styled at [hud.py:141](../desktop/hud.py#L141) | Click-through | `style` → [hud.py:44](../desktop/hud.py#L44) |
| Approval card | [hud.py:126](../desktop/hud.py#L126) | The only clickable panel, only while it asks | `style` → [hud.py:44](../desktop/hud.py#L44) |
| Control glow (screen border) | [glow.py:25](../desktop/glow.py#L25) | Click-through | `style` |
| Drawing overlay | [starfall.py:103](../desktop/starfall.py#L103), styled at [starfall.py:613](../desktop/starfall.py#L613) | Click-through | [starfall.py:112](../desktop/starfall.py#L112) |

How it is done:

- Extended styles: `WS_EX_TOOLWINDOW` (no taskbar button), `WS_EX_NOACTIVATE` (never focused), and for click-through
  `WS_EX_LAYERED | WS_EX_TRANSPARENT` (`style`, [hud.py:37](../desktop/hud.py#L37); `LayeredWindow._prepare`,
  [layered.py:78](../desktop/layered.py#L78)). Tk rewrites the style when it sets `-alpha`, so `set_note_alpha`
  re-applies click-through on every fade step ([hud.py:190](../desktop/hud.py#L190)). Because overlays are tool
  windows, `app_launcher.app_windows` never lists them as apps ([app_launcher.py:56](../desktop/app_launcher.py#L56)).
- The star artwork is a premultiplied BGRA bitmap drawn with `UpdateLayeredWindow` for real per-pixel transparency
  ([layered.py:45](../desktop/layered.py#L45), [layered.py:90](../desktop/layered.py#L90)).
- Capture exclusion: `SetWindowDisplayAffinity(hwnd, 0x11)` (`WDA_EXCLUDEFROMCAPTURE`, Windows 10 2004 or later)
  in `exclude_from_capture` ([hud.py:48](../desktop/hud.py#L48)) and `LayeredWindow._prepare`
  ([layered.py:86](../desktop/layered.py#L86)). The model never sees Starfall's own star, note, card or drawings.
  The affinity applies to every capture path, not only Starfall's: PrintScreen, Snipping Tool, screen recorders
  and meeting screen-share also show whatever is behind these windows. That is why the star does not appear in
  ordinary screenshots or recordings.
- `STARFALL_CAPTURE_OVERLAY=1` skips the affinity call in both places, so the overlays show up in any capture
  (demo screenshots, recordings). It is read when each window is first styled, so set it before launching, for
  example in PowerShell `$env:STARFALL_CAPTURE_OVERLAY='1'; .\.venv\Scripts\pythonw.exe desktop\starfall.py`.
  With it on, the model's screenshots include the overlays too. [tests/check_simple_ui.py:37](../tests/check_simple_ui.py#L37)
  sets it only when given a screenshot folder.

## 9. The native face (face/, Rust)

When `desktop/starfall-face.exe` exists (setup.ps1 builds it if Rust is installed), [Starfall.cmd](../Starfall.cmd)
starts it instead of the Python app. The face draws everything on screen and starts the brain, which is the same
Python app in face mode (`starfall.py --face`). Without the exe, the app draws its own star with Tk and Pillow, as
in section 8.

```mermaid
flowchart LR
  FACE["starfall-face.exe (Rust)<br/>button, star, note, card, glow,<br/>hotkeys, Esc twice"]
  BRAIN["starfall.py --face (.venv)<br/>sessions, understanding, plans"]
  HEAR["hearing.py"]
  CHAT["chat worker"]
  DESK["desktop worker"]
  FACE <-->|JSON lines| BRAIN
  BRAIN <--> HEAR
  BRAIN <--> CHAT
  BRAIN <--> DESK
```

| Part | File | What it does |
|---|---|---|
| Entry, modes | [main.rs](../face/src/main.rs) | single instance (`Local\StarfallFace`; a second launch touches `state/starfall-open.request`), DPI awareness, starts the brain; `--pipe` and `--render <folder>` |
| Loop and state | [app.rs](../face/src/app.rs) | messages from the brain, mouse input, hotkeys and Esc twice, star motion, note fading, approval deadline, glow animation; one frame per screen refresh (`DwmFlush`) while anything moves, otherwise it waits on input (30 ms) |
| Artwork | [art.rs](../face/src/art.rs) | tiny-skia port of `layered.py` and `hud.py`: the button, the four states and their label, the note, the card, the edge glow |
| Text | [text.rs](../face/src/text.rs) | Segoe UI from `C:\Windows\Fonts` via fontdue; wrapping, drawing |
| Windows | [win.rs](../face/src/win.rs) | layered windows (per-pixel alpha, `WS_EX_NOACTIVATE`, click-through except the button and card, `WDA_EXCLUDEFROMCAPTURE` unless `STARFALL_CAPTURE_OVERLAY=1`) |
| Brain link | [brain.rs](../face/src/brain.rs) | starts `.venv\Scripts\python.exe -B desktop\starfall.py --face` (`STARFALL_PYTHON`, `STARFALL_ROOT` override), reads its lines on a thread and wakes the loop |
| Brain side | [face_link.py](../desktop/face_link.py) | `FaceLink` (the real stdout is kept for the protocol; `print` goes to stderr), `RemoteHud` and `RemoteGlow` with the interfaces of `hud.Hud` and `glow.ControlGlow` |

Brain to face (`t`):

| `t` | Fields | Effect |
|---|---|---|
| `button` | `state`: idle, listening, working | the button's ring |
| `open` / `close` | `from_button` | show the star (flying out of the button) / hide star, note and card |
| `state` | `state`: ready, listening, hearing, thinking, working, idle; `step` ("2/4" or null) | the star's look and label |
| `level` | `level` 0..100 | how loud you are (Hearing rings) |
| `busy` | `busy` | when false the star returns home after 2.5 s and the note may fade |
| `note` / `note_hide` | `text`, `seconds`, `error`, `hold` | the note beside the star; it fades after `seconds` unless busy |
| `ask` / `ask_close` | `id`, `title`, `summary`, `reason`, `voice`, `timeout_s` | the approval card; unanswered by the deadline it answers no |
| `near` | `x`, `y` (screen pixels) | rest the star beside where Starfall acts |
| `glow` | `on` | bloom then steady, or fade out |
| `probe` | | the face replies `face_status` (open, state, step, note, ask, glow, star, fps) |
| `quit` | | the face exits |

Face to brain (`type`): `face_ready`; `toggle` (button click or a hotkey); `emergency_stop` (Esc twice);
`face_answer` (`id`, `value`: Allow / Cancel, or false at the deadline); `face_menu` (`item`: settings, quit). When
the face closes, the brain's stdin ends and it quits; when the brain exits, the face exits.

Build and checks: `cargo build --release` and `cargo test --release` in `face/` (the GNU toolchain is pinned in
`face/rust-toolchain.toml`; its bundled `dlltool` is not needed because windows-sys 0.59 ships import libraries),
then `tests/check_face.py` (the brain against a fake face, the real face against a scripted brain, and the pipes).

## Other settings and environment variables

| Name | Effect | Where |
|---|---|---|
| `settings.json` `fast_model`, `deep_model`, `input_device_name`, `all_allowed` | Set by the Settings window and the first Allow | [starfall.py:40](../desktop/starfall.py#L40) |
| `settings.json` `session_log` | `false` turns the session log off | [starfall.py:137](../desktop/starfall.py#L137) |
| `settings.json` `understanding` | `"rules"` skips the intent model and uses local rules only | [starfall.py:381](../desktop/starfall.py#L381) |
| `STARFALL_CAPTURE_OVERLAY=1` | Overlays visible to screen capture | [hud.py:50](../desktop/hud.py#L50), [layered.py:86](../desktop/layered.py#L86) |
| `STARFALL_SESSION_LOG=1` | Session log on regardless of settings | [starfall.py:137](../desktop/starfall.py#L137) |
| `STARFALL_SHARE_MAX_EDGE` | Max edge of the screenshot sent with chat answers (default 2560) | [conversation.py:61](../desktop/conversation.py#L61) |
| `STARFALL_ANTHROPIC_EFFORT` | Claude 5 effort (default `low`) | [providers.py:192](../desktop/providers.py#L192) |
| `FREEFALL_CODEX_BIN` | Explicit `codex.exe` path (still ACL-checked) | [windows_codex.py:117](../desktop/windows_codex.py#L117) |
