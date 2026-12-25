# Starfall guide: daily use and how it thinks

## Every day
1. Start **`Starfall.cmd`**. A star sits at the bottom right of the screen.
2. Click the star (or press **Ctrl + Space**). The screen's edges light up with a warm glow and a small star flies out
   to the top right ("Getting ready"). The glow settles to a soft edge that stays while Starfall has your mouse and
   keyboard. The floating star always says what it is doing, in a label under it:

   | State | Looks like | When |
   |---|---|---|
   | **Listening** | warm, slowly breathing | waiting for you to talk |
   | **Hearing you** | rings that grow with your voice | while you speak |
   | **Thinking** | cool blue, turning, dots circling | the moment you stop, while it understands, and while the model looks at the screen |
   | **Working** | deep orange, a spinning arc | acting on screen |

   During longer tasks a small checklist appears next to the star. A green check marks a completed step,
   a warm highlight marks the current action, and gray dots show what comes next. A hollow circle means
   the action could not be verified. Short commands skip the checklist.

   ![An example showing the current search highlighted between completed and upcoming steps](docs/assets/step-checklist.png)

3. The very first time only: click **Allow** (microphone, screen, mouse and keyboard). It never asks again.
4. Just talk: "open YouTube", "close the LinkedIn tab", "search for MrBeast on YouTube and open his channel",
   "what's the capital of Japan". A note beside the floating star shows what it heard, each step and short answers.
5. Watch it work: your own pointer glides to each button and clicks; the floating star moves near the work without
   covering it. Moving your mouse pauses Starfall. **Esc twice** stops everything.
6. Approvals (sending, deleting, buying, posting): a card asks; say **"yes"** or **"no"**, or click Allow / Cancel.
7. Click the star again (or Ctrl + Space) to stop. This clears the conversation and any unsaved steps.

Right-click the star for Start / Stop, idle listening, **Memory**, **Settings** (models, keys, microphone) and Quit.
Ctrl + Shift + L, Ctrl + Alt + S and Ctrl + Alt + Shift + Space do the same as clicking the star.

## Open a set of Chrome tabs by voice

1. Right-click the star and choose **Memory → New**. Enter **Wake up** as the spoken name.
2. Check **Say “Starfall” + name for Chrome tabs**. Put one command on each line.

   ```text
   Open LinkedIn in Chrome
   Open Gmail in Chrome
   Open WhatsApp Web in Chrome
   Open YouTube in Chrome
   ```

3. Click **Save routine** and close Memory. To use the phrase outside Live, right-click the star and
   choose **Enable idle listening**. If the menu says **Pause idle listening**, it is already enabled.
4. When the green microphone badge appears, say **“Starfall, wake up”** in one breath. The checklist
   shows the tabs being requested. Chrome uses its regular profile and may ask you to sign in.

Idle listening processes speech on this PC. Only saved Chrome shortcuts for built-in sites can run this way.
Starfall does not share the screen or send idle speech to a model service. Opening Memory pauses the microphone.
Clicking the star starts Live. Closing Live returns to idle listening if enabled. To switch idle listening off,
say **“Starfall, stop listening”**, press **Esc twice** or choose **Pause idle listening**.
To change the sites or phrase, open **Memory**, select the routine and choose **Edit**.

## Teach a short routine

1. In Live, finish a task such as “Open Chrome.” Say **“Starfall, remember that as morning.”**
2. Check the preview and click **Allow**. This saves the last completed task, including its planned steps if it had several.
3. In another session, say **“Starfall, run routine morning.”** Use the exact name. The regular approval checks
   still apply. A failed or unverified step stops the routine.

Say **“Starfall, review memory”** or right-click the star and choose **Memory**. This stops Live for editing.
Use **New** to enter up to eight steps, one command per line. Close Memory before starting Live again.
Starfall reviews usage locally. After 30 days without use, a reminder appears during Live at most once a week.
**Keep** defers review for 30 days. **Forget** asks for confirmation. Ignoring a reminder leaves everything in place.

Names, steps, usage counts and dates are saved in plain text in `state/routines.json`. Leave sensitive details out.
Running a routine may send its steps and the current screen to the configured model. The review itself needs no model.

## From your voice to an action

```mermaid
flowchart TD
  M[Microphone: the one Windows uses now; it follows changes] --> V[Silero VAD: you started / stopped speaking]
  V --> P{Voiceprint: is it you?}
  P -->|no: TV, other people| X1[Dropped before transcription]
  P -->|yes| T[Parakeet: exact words, ~0.5 s, on your PC]
  T --> F[Word fixes: Starfall, VS Code, MrBeast...]
  F --> S{stop / yes / no?}
  S -->|stop| Z[Stops the task at once]
  S -->|answer to a question or approval| C[Continues or cancels]
  S --> I{Known command?}
  I -->|open X, new tab, close this tab, minimize...| R[Runs at once, no model]
  I --> U[Fast model: for Starfall? do or answer? which steps?]
  U -->|chatter| X2[Ignored, shown as chatter]
  U -->|question| A[Answer in the note]
  U -->|do| PL[Plan: step 1, 2, 3...]
  PL --> K[Each step: screenshot, act with keyboard or pointer, check the new screenshot]
  K -->|send / delete / buy / post| Y[Asks first]
  K --> D[Next step, or done]
```

| Stage | What happens | Why |
|---|---|---|
| Hear | Silero VAD ends a sentence after a 0.5 s pause; a loudness gate keeps TV and other voices from holding it open | Shorter pauses cut sentences in two; measured on real recordings |
| Is it you | A CAM++ voiceprint compares each sentence with yours (learned per microphone) | Other people and TV never become commands |
| Words | Parakeet writes the sentence on your PC; `hearing_fix.py` repairs the wake word and app names | 19/19 commands exact on the author's recordings; audio never leaves the PC |
| Instant | Known commands run without a model: open apps and sites, tabs, window buttons, scrolling, shortcuts | ~0.1–1 s |
| Understand | The fast model decides: for Starfall or chatter, do or answer, and the ordered steps | One call, ~1.5–3 s |
| Plan | Steps run one at a time ("Step 2/4" in the note); each knows the whole goal; a failed step is retried once, then the rest waits | Like a person: look, act, check |
| Act | The planner sees a screenshot, the page's named controls and the window's tabs and buttons, and writes one action at a time | Exact positions; no blind clicking |

## How it chooses keyboard or pointer
Does the action depend on WHERE something is on screen?
- **No → keyboard:** shortcuts (new tab, back, reload, zoom, copy/paste), opening apps and sites, typing into a field
  that is already active.
- **Yes → pointer:** search boxes, results, videos, channels, buttons, links, a particular tab, a window's
  minimize/maximize/close. The pointer glides there visibly, rests a moment (so hover effects like a tab's ×
  appear) and clicks.

A search on a site you name happens in that site's own search box ("search MrBeast on YouTube" = YouTube's box,
not Google). "Open YouTube" switches to an open YouTube tab instead of opening another one.

## Speaking while it works
- A new request waits its turn ("Next: …"); a correction ("no, use Edge instead", "actually…") replaces the task;
  "stop" stops it at once.
- Sentences are handled in the order you said them.
- When a task asks you something ("Play it?"), just answer "yes" or "no".

## Microphones
Starfall listens on the microphone Windows is using. Plug in a headset, connect Bluetooth earbuds or unplug them, and
it switches within about 2 seconds ("Listening on …"). Choose the microphone in Windows (taskbar speaker icon, or
Settings → System → Sound → Input), or pin one in Starfall's Settings. The voiceprint learns your voice on each
microphone from sentences it is sure about.

## Your own flows
The planner reads [desktop/knowledge/windows_playbook.md](desktop/knowledge/windows_playbook.md) (the method) and
[desktop/knowledge/flows.md](desktop/knowledge/flows.md) (step recipes: YouTube, Google, Gmail, LinkedIn,
shopping, File Explorer, settings, web apps) before every step.
- A new site name: add it to `SITES` in [desktop/daily_commands.py](desktop/daily_commands.py), e.g.
  `'my dashboard':'https://…'`; "open my dashboard" then works instantly.
- A new flow: add a section to `flows.md` in the same style (steps, checks, when to ask). No restart needed.
- `tests\test_smart_actions.py` checks that every command written in those files is one the engine accepts.

## Speed you can expect (2-core laptop, API model)
| Request | Time |
|---|---|
| Time, date, sums | instant |
| Words ready after you stop speaking | ~1 s |
| Known commands (open, tabs, window buttons, scroll) | ~1–2 s after you stop |
| A question answered | ~3–5 s |
| A multi-step task | ~5–20 s per step on screen; most of it is the model looking at the screenshot |
