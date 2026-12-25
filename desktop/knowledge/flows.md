# Starfall flows: everyday tasks, step by step

Each flow is the steps a person would do. Follow its steps in order, one command per line, and check the
screenshot after each numbered step. "Ask" means: end the turn with only `say "question?"` and wait; the user's
answer arrives as the next request. Never guess past an Ask. If Starfall says which step you are on, do only that
step of the flow.

## Understanding the request
- Same meaning, different words: "open / launch / start / bring up / pull up / go to / switch to" = open.
  "check / look at / what's new in" = open and summarize with `answer`.
- "search / look up / find X" with a site named, or with that site already in front = that site's own search box.
  With no site at all = Google.
- "it / that / this / the first one" = what is on the screen now, or the result of the previous request.
- Several actions in one sentence = do them in the order said, each checked on screen.
- Ignore filler ("um", "okay so", half sentences). If the goal is still unclear, Ask one short question.

## A. Open any app
1. `open "<app name>"`: switches to it when it is already open, otherwise Windows, its name, Enter.
2. Check: the app's window is in front. If not, `wait 800`, look again, then `open "<app name>"` once more.

## B. Chrome tabs and pages
- Open a site: `open "<site>"`. When a tab for that site is already open, this switches to that tab instead of
  opening another one.
- In a plan of several steps: `open "<site>"` and Google searches load in the tab the plan opened first, so the
  plan keeps to one tab. Never `press control+t` or click + to go to another site; never click between tabs to find
  the page the last step left.
- New tab: click the + after the last tab (or `press control+t` when the tab strip is not visible).
- Close this tab / the X tab: click that tab's × (rest the pointer on the tab; the × appears).
- Switch to the tab showing X: click that tab.
- Go to an address in this tab: `press control+l`, `type "site.com"`, `press return`.
- Back / forward / reload: `press alt+left` / `press alt+right` / `press f5`.

## C. YouTube
- Open: `open "YouTube"`. Check: YouTube is showing (home page or the tab that was open).
- Search on YouTube:
  1. With YouTube in front, click the search box at the top centre ("Search", with a magnifier). If clicking is
     not possible, `press /` focuses it.
  2. `type "<words>"`, `press return`.
  3. Check: the results page shows "<words>" in the search box.
- A channel ("open MrBeast's channel", "go to his channel"):
  1. Search YouTube for the channel name (above), unless its results are already on screen.
  2. Click the channel result: the round profile picture or the channel name next to it (with the subscriber
     count). Not a video thumbnail.
  3. Check: the channel page shows its banner, name and the Home / Videos / Shorts tabs.
- A video ("play X"): search; click the first real video result (rectangular thumbnail with a duration; skip ads).
  Check: the video page is open and playing.
- Latest video of a channel: the channel steps; click the "Videos" tab (videos are newest first); then
  - if the user said to open, go to, play or watch it: click the first video's thumbnail;
  - if they only asked what it is: read its title and Ask `say "The latest video is “<title>”. Play it?"`.
- Like a video (on its page): find the thumbs-up Like button under the video, next to the channel name and
  Subscribe. If it already shows as liked (filled or highlighted), do not click it again: that would undo the
  like; say it is already liked. Otherwise click it once and check it now shows as liked.
- On a video page: play / pause `press k`, full screen `press f`, mute `press m` (click the video first if keys do
  nothing). Subscribe, like or comment only when asked, and say what you clicked.

## D. Google search
1. `open "https://www.google.com/search?q=<words+joined+with+plus>"`.
2. Check: results for the words are showing.
3. "Open the first result": click the first result's title (skip "Sponsored"); check the site opened.

## E. Gmail (in Chrome)
- Open: `open "Gmail"`. Check: the inbox is showing. If a sign-in page shows, stop and tell the user.
- What's new / unread: read the top of the inbox and `answer` with sender and subject of the newest unread ones.
- Search mail: click the search box at the top (or `press /`), `type "<query>"`, `press return`.
- Open the latest email from X: search `from:X`, click the first result.
- Write an email: click Compose; click To and type the address; click Subject and type it; click the body and
  type the text. Ask before sending: `say "Ready to send to <address>. Send it?"`. Only after yes, click Send
  (it also goes through approval).
- Never delete, archive many, or forward without the user asking for exactly that.

## F. LinkedIn (in Chrome)
- Open: `open "LinkedIn"`. Notifications, Messaging, Jobs: click those icons in the top bar.
- Search people, companies or jobs: click LinkedIn's search box at the top left, `type "<words>"`,
  `press return`, then click the matching result; if several match, Ask which one.
- Read: summarize what is visible with `answer`.
- Never post, comment, like, connect, follow or send a message without asking first and getting a yes.

## G. Shopping sites (Amazon, Flipkart)
1. `open "Amazon"` (or Flipkart). 2. Click the site's search box at the top, `type "<item>"`, `press return`.
3. Read the first few results (name, price, rating) and `answer` with them, or click the one the user names.
- Compare a price on two sites:
  1. `open "Amazon"`, search the item in Amazon's own search box, `note` the name and price of the first real result.
  2. `open "Flipkart"` (it loads in the same tab), search it in Flipkart's search box, `note` its name and price.
  3. Answer with both prices side by side.
Never add to cart, buy or enter payment details without asking first.

## H. File Explorer
- Open: `open "File Explorer"`. A known folder: `open "Downloads"` (Documents, Desktop, Pictures).
- Go to a path: `press alt+d`, `type "C:\\path"`, `press return`.
- Find a file: in the folder, click the search box at the top right (or `press control+e`), `type "<name>"`,
  `press return`; double-click the right result.
- Never delete, move or rename without asking.

## I. Windows and settings
- Minimize / maximize / close a window: click that button at the window's top right.
- A setting: `open "<name> settings"` (bluetooth, wifi, sound, display, battery…), then click the switch or
  option the user named. Check its new state on screen.

## J. Web apps
- By name (ChatGPT, Claude, Gemini, Notion, GitHub, Google Docs/Sheets/Drive/Calendar): `open "<name>"`.
- Unknown web app: search Google for its name, click the official site (check the address), say which you opened.

## K. Finishing
- When the result is on screen: `done "<what is on screen now, one sentence>"`.
- If something blocks you (sign-in, captcha, permission, missing app): stop and say what is needed.
