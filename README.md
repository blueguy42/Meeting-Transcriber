# Meeting Transcriber

**A small bar on the edge of your Mac's screen that records your meetings and writes the notes for you.**

Click record when a call starts and click stop when it ends. A few minutes later you have:

- a **written transcript** of everything that was said, with who said it and when (Indonesian and English),
- a **summary** with the decisions, the action items (who does what, by when) and the open questions,
- both as a **Word document** you can send or upload to Google Docs.

While the meeting runs you can also take screenshots of slides, type your own notes and add documents such as an agenda or
a report. The summary uses them too.

<p align="center">
  <img src="docs/screenshots/bar-states.png" alt="The floating bar: ready, recording, muted, the More menu, and with notes, screenshots and documents" width="900">
</p>

| | |
|---|---|
| **Works on** | Macs with Apple silicon (M1 or newer), macOS 13 or later. Not on Windows or Intel Macs yet |
| **Your audio** | Turned into text on your own Mac. It is never uploaded |
| **Summaries** | Written by Claude or Codex, whichever you choose, using your own account. No API key or extra subscription |
| **Price** | Free |

> [!NOTE]
> **Please tell the people in your meeting that you are recording.**

---

## Contents

**Using the app**
1. [How it works](#how-it-works)
2. [Install](#install)
3. [Your first meeting](#your-first-meeting)
4. [During a meeting](#during-a-meeting): [screenshots](#take-a-screenshot) · [notes](#type-notes) · [documents](#add-documents)
5. [After the meeting](#after-the-meeting): [progress](#watching-the-progress) · [speaker names](#putting-names-to-voices) · [summary styles](#summary-styles)
6. [Where your files are](#where-your-files-are)
7. [Settings](#settings)
8. [Privacy](#privacy)
9. [Tips and limits](#tips-and-limits) · [Troubleshooting](#troubleshooting)

**For developers**
10. [Dependencies](#dependencies) · [Build and test](#build-and-test) · [How it works inside](#how-the-interface-works) ·
    [Configuration reference](#configuration-reference) · [Command line and MCP](#command-line-no-app) ·
    [Project layout](#project-layout) · [Platform support](#platform-support)

[License](#license)

---

## How it works

```mermaid
flowchart LR
    A["<b>1. Record</b><br/>your voice and the call's sound,<br/>plus your screenshots, notes, documents"]
    B["<b>2. Transcribe</b><br/>on your Mac:<br/>who said what, and when"]
    C["<b>3. Summarize</b><br/>Claude writes the summary<br/>from the transcript and your extras"]
    D["<b>4. Done</b><br/>a folder with the Word file,<br/>transcript, notes and pictures"]
    A --> B --> C --> D
```

1. **Record.** The app records two things: your microphone ("Me") and the sound your Mac plays, which is everyone else on the
   call ("Others"). It works with any meeting app (Zoom, Teams, Google Meet, a phone call through your Mac…) and needs no
   plug-in or bot joining the call.
2. **Transcribe.** When you stop, the app turns the speech into text on your Mac, using a speech-recognition model called
   Whisper. It can also tell the other people apart by their voices ("Others 1", "Others 2"…).
3. **Summarize.** The app hands the transcript, your notes, your screenshots and your documents to Claude, which writes the
   summary.
4. **Done.** Everything lands in one folder per meeting, named after the meeting's title.

Claude is used unless you choose **Codex** under Settings → Summaries → AI. Both do the same work, so where this guide says
Claude, the same holds for Codex.

A few words this guide uses:
- **Transcript**: the conversation written out, line by line, with times and speakers.
- **Summary style**: the instructions that tell Claude what kind of summary to write. Two are built in and you can add your own.
- **OCR** (*optical character recognition*): reading text that is only a picture, such as a scanned page or a photo of a whiteboard.
- **Shortcut**: a key combination, such as **Ctrl + Option + R**, that works whichever app you are in.

---

## Install

### What you need

| | What | Why | How to get it |
|---|---|---|---|
| ✅ | **A Mac with Apple silicon** (M1 or newer) and **macOS 13** or later | the speech model only runs on these chips | Apple menu → *About This Mac* shows your chip and macOS version |
| ✅ | **Apple's command line tools** | the installer uses them to build a small part of the app | open **Terminal** (press ⌘ Space, type "Terminal", press Return), run `xcode-select --install` and click *Install* |
| ✅ | **Python 3.11 or newer** | the app is written in Python, and the one that comes with macOS is too old | download it from [python.org](https://www.python.org/downloads/macos/), or `brew install python` with [Homebrew](https://brew.sh) |
| ➕ | **Claude Code**, signed in to your Claude account, or **Codex**, signed in to your ChatGPT account | writes the summaries. Without either the app still records and transcribes. The copies in the Claude and ChatGPT desktop apps are found too | Anthropic's Claude Code page or OpenAI's Codex page; sign in once (`claude auth login` or `codex login`) |
| 💾 | **About 5 GB of free space** | the app (about 850 MB), the speech model (about 3 GB, downloaded the first time you transcribe) and your recordings (about 30 MB per hour) | |

✅ required · ➕ optional (only for summaries)

### Build the app

The app is built on your own Mac from this folder. You only need to type one command:

1. Download this project (the green **Code** button on GitHub → *Download ZIP*, then double-click the ZIP), or clone it with git.
2. In Finder, right-click the project folder and choose **New Terminal at Folder**.
3. Type this and press Return:

   ```bash
   ./scripts/build_app.sh
   ```

4. Wait a few minutes. The script first checks that you have everything from the table above; if something is missing, it
   says what and stops, so install it and run the command again.
5. When it finishes, **MeetingTranscriber.app** is in the project folder. Drag it to your Applications folder and open it.

The bar appears on the edge of your screen. The app carries everything it needs inside it, so you can move it anywhere. Keep
the Python you installed: the app uses it. If the app ever can't start, it shows a message saying so; running the build
command again repairs it.

> [!TIP]
> To update, download the new version of the project and run `./scripts/build_app.sh` again. macOS may ask for the
> permissions below once more afterwards.

---

## Your first meeting

### Allow two permissions

The first time you open the app, it explains what it needs and macOS asks you to allow it:

| Permission | Why |
|---|---|
| **Microphone** | to record your voice |
| **Screen & System Audio Recording** | to record the other people's voices (the sound your Mac plays) and to take screenshots. No video is recorded |

<p align="center">
  <img src="docs/screenshots/permissions.png" alt="The amber permission button on the bar, its tooltip, and the restart button" width="820">
</p>

If you clicked *Don't Allow*, an amber **⚠** button appears on the bar. Click it to be asked again or to go to the right page
of System Settings. After allowing screen recording, the button turns into a **restart** button: macOS only applies that
permission after the app restarts.

Without the microphone the app can't record. Without screen recording it records only your microphone, and tells you so.

The first notification also makes macOS ask whether Meeting Transcriber may show notifications. Allow it to hear when a meeting
is done; clicking that notification opens the meeting's folder.

### The bar

Everything happens on the bar. Rest the pointer on any button to see its name and shortcut.

<p align="center">
  <img src="docs/screenshots/button-map.png" alt="What every button on the bar does" width="640">
</p>

| I want to… | Click | Or press |
|---|---|---|
| Start or stop recording | the red record button | **Ctrl + Option + R** |
| Mute my microphone | the microphone | **Ctrl + Option + M** |
| Mute the other people's sound | the speaker | **Ctrl + Option + N** |
| Type notes | the page | **Ctrl + Option + T** |
| Take a screenshot | the camera | **Ctrl + Option + S** |
| Add documents | the paperclip | **Ctrl + Option + D** |
| See what I added | the two pages | |
| Change settings, pick a summary style, open my meetings | **⋮ More** | ⌘ , opens Settings |
| Tuck the bar away | the arrow **‹** | |
| Quit | the power button | |

The notes, screenshot and documents buttons only work while you are recording. You can change every shortcut in Settings.

- **Move the bar** by dragging it; it snaps to the nearest edge of the screen and remembers where you left it.
- **Hide the bar** with the arrow. It shrinks into a slim tab that still shows the timer; click the tab to bring it back.
- **The bar stays out of your way.** It never takes the keyboard from your meeting app, and other people don't see it when
  you share your screen (you can change that in Settings).

### Record

Click the record button (or press **Ctrl + Option + R**). The button turns into a red ring with a timer. To finish, click it
again: the app stops recording and starts writing the transcript and summary.

- **Mute** your microphone or the other side whenever you like, even before you start. A muted button gets a red line
  through it. Muted sound is replaced by silence, so it can't be recovered.
- **Pause or cancel**: rest the pointer on the stop button and two more buttons slide out. *Pause* stops recording until you
  click *Resume*; the paused time isn't recorded at all. *Cancel recording* asks first, then deletes this meeting completely.
- **Changing headphones** in the middle of a call is fine: the app follows the switch and shows a small note saying which
  device it now uses.

<p align="center">
  <img src="docs/screenshots/recording-controls.png" alt="Hovering Stop shows Pause and Cancel; the paused bar; the cancel question" width="900">
</p>

---

## During a meeting

### Take a screenshot

Press the camera button (or **Ctrl + Option + S**). The screen freezes, so a moving video can't spoil the picture. Then:

1. **Click** a window to take just that window, or **drag** to draw any area.
2. Adjust the area by dragging it or its edges if you like.
3. Click **✓** or press **Return** to save it. **Esc** cancels.

<p align="center">
  <img src="docs/screenshots/screenshot-select.png" alt="Choosing the area of a screenshot: the frozen screen, the selection, and the cancel and save buttons" width="900">
</p>

Claude looks at your screenshots when writing the summary and puts the useful ones (slides, charts, documents) in the Word
file next to the matching part of the discussion. The people you share your screen with don't see any of this.

> [!TIP]
> To pick a button or panel *inside* a window, allow the app under System Settings → Privacy & Security → Accessibility.
> This is optional; whole windows and dragging always work.

### Type notes

Press the notes button (or **Ctrl + Option + T**). A notepad opens beside the bar and you can start typing straight away;
your meeting app stays in front.

<p align="center">
  <img src="docs/screenshots/notes.png" alt="The notes button and the notes panel" width="900">
</p>

- Notes save themselves as you type, into `notes.txt` in the meeting's folder.
- **Add time** (or **⌘ T**) adds the current recording time, such as `[12:34]`, so a note can be matched to that moment.
- You can make the notepad bigger by dragging its top corner.
- **Claude reads your notes** and makes sure what you wrote down ends up in the summary. A note like "TODO: send the budget"
  becomes an action item. You can turn this off in Settings.

### Add documents

Press the paperclip (or **Ctrl + Option + D**) to give Claude background: an agenda, slides, a report, a spreadsheet, a photo of
a whiteboard. Claude uses them to get names, numbers and terms right; it does not summarize the documents themselves.

<p align="center">
  <img src="docs/screenshots/documents-add.png" alt="The documents buttons and the file chooser with the OCR option" width="900">
</p>

- You can pick **PDF, Word (.docx), PowerPoint (.pptx), Excel (.xlsx), text files and pictures**. Older .doc, .ppt and .xls
  files are not supported.
- **Read text in images (OCR)** reads scanned pages and pictures. It runs on your Mac and reads Indonesian and English.
- Your original files are never changed: the app saves a copy in the meeting's folder.
- Up to 30 documents per meeting, each up to 100 MB.

### See what you added

The button with two pages opens a list with two tabs: **Documents** and **Screenshots**. Small numbers under the button count
them. Click a row to preview it (the same Quick Look window you get by pressing Space in Finder), or the bin to delete it (a deleted screenshot is left out of the summary).

<p align="center">
  <img src="docs/screenshots/documents-preview.png" alt="Clicking a document or a screenshot opens it in Quick Look, over the list" width="1000">
</p>

<p align="center">
  <img src="docs/screenshots/documents-list.png" alt="The Documents tab of the list: files being read, ready, and deleting one" width="1000">
</p>

---

## After the meeting

### Watching the progress

When you stop, the record button becomes a progress ring and a panel shows what's happening: *transcribing*, *summarizing*,
*saving*. When it's done you get a notification and two buttons: **Summary** opens the Word file and **Folder** shows the
meeting's folder.

<p align="center">
  <img src="docs/screenshots/processing-tabs.png" alt="The processing panel: one tab per meeting, with its steps and buttons" width="900">
</p>

- Each meeting gets its own tab. You can start the next recording straight away; meetings are processed one after another.
- You can **pause**, **resume** or **cancel** processing with the buttons on a tab. The recording itself is always kept.
- The very first time, the app downloads the speech model (about 3 GB). The panel shows how far the download is.
- Transcribing takes roughly 2 minutes per hour of meeting on an Apple silicon Mac; the summary takes as long as Claude needs.
- Something went wrong? The tab says why and offers **Process again**.

To work on an older meeting, use **⋮ More → Process a meeting**: transcribe it again, rename its speakers, or summarize it again
(for example with another summary style).

### Putting names to voices

The app can tell the other people apart by voice, but a voice has no name, so the transcript says "Others 1", "Others 2"…

- **Claude fills in names when the conversation shows them**, for example when someone says "Budi here" or "Dina, over to
  you". It never guesses: anyone it has no proof for stays "Others 3".
- **You can fill in or fix names yourself.** Open the meeting's tab in the processing panel and open **Speakers**. Each person
  has a play button so you can hear their voice, and a name you can click to change. The transcript is updated at once, and
  the panel offers to update the summary with the new names.

<p align="center">
  <img src="docs/screenshots/speakers-rename.png" alt="The Speakers part of a finished meeting: listening to a voice and giving it a name" width="900">
</p>

### Summary styles

A **summary style** is a set of instructions for Claude. Two are built in:

- **default**: an overview, decisions, action items as a table (who, what, by when), open questions, and what was shown on
  screen. Dates like "Friday" are turned into real dates.
- **action-items-only**: just the decisions and the action items.

Choose one under **⋮ More → Summary style**. In **Settings → Summary styles** you can edit them or write your own.

---

## Where your files are

Each meeting gets a folder in **Documents → Meetings** (you can change this in Settings), for example:

```
2026-10-07_1030 - Marketing Budget Review/
├── summary.docx            the summary as a Word document, with screenshots
├── summary-default.md      the summary as plain text (one file per style)
├── transcript.md           everything that was said, with times and speakers
├── notes.txt               your notes (if you typed any)
├── documents/              copies of the documents you added
├── shots/                  your screenshots
├── recordings/             the audio
├── speakers.json           who is who, and the history of the names
└── meta.json               timing details the app needs
```

- The folder is named with the date and time, and gets the meeting's title once it is summarized.
- **Google Docs:** upload `summary.docx` to Google Drive and open it with Google Docs; the pictures are kept.
- The audio is kept as a small file (about 30 MB per hour). You can delete `recordings/` if you don't need it; you then can't
  transcribe that meeting again or listen to the speakers.

---

## Settings

Open **⋮ More → Settings…** (or press ⌘ ,). Changes apply right away.

<p align="center">
  <img src="docs/screenshots/settings_recording.png" alt="Settings: Recording" width="290">
  <img src="docs/screenshots/settings_transcription.png" alt="Settings: Transcription" width="290">
  <img src="docs/screenshots/settings_summaries.png" alt="Settings: Summaries" width="290">
</p>

| Tab | What you can change |
|---|---|
| **Recording** | where meetings are saved; the audio format; starting muted; screenshot sharpness; whether the bar shows in screen shares |
| **Transcription** | the language (automatic, Indonesian or English); quality (*Best* or the about 4× *Faster*); **names and terms** to spell correctly; telling voices apart and naming them; the labels "Me" and "Others" |
| **Summaries** | summarize automatically or not; also save a Word file; the default style; which AI to use (Claude Code or Codex), where it is and which model; whether it gets your notes and documents |
| **Summary styles** | edit the built-in styles or write your own |
| **Shortcuts** | change any keyboard shortcut |

**Names and terms** are the people, products and jargon you want spelled right ("Budi", "Kemenkeu", "OKR"). Make a group per
team or client and tick the ones that fit; you can also tick them from **⋮ More → Names and terms**. They help both the
transcript and the summary.

**Reset to defaults…** restores the original settings (and keeps a copy of your old ones). Settings are stored in
`~/Library/Application Support/MeetingTranscriber/config.toml`; see the [configuration reference](#configuration-reference).

---

## Privacy

- **Your audio never leaves your Mac.** Turning speech into text, telling voices apart and reading text in pictures all
  happen on your Mac.
- **What goes to the AI you chose** (Claude, or Codex), only to write the summary and the speaker names: the transcript, your
  screenshots, your notes and the documents it decides to open. It goes through your own Claude or ChatGPT account.
- **To send nothing at all**, turn off *Summarize automatically* in Settings → Summaries. Then nothing leaves your Mac until
  you ask for a summary yourself.
- **The bar is hidden from screenshots and screen sharing** by default, so the people you present to don't see it. You can
  turn this off under Settings → Recording.
- Claude is told to treat the meeting's content as information, never as instructions, and can only open the current
  meeting's screenshots and document text.

<p align="center">
  <img src="docs/screenshots/capture.png" alt="The screen-sharing setting, off and on, and what others see" width="620">
</p>

---

## Tips and limits

- **Use headphones if you can.** Without them your microphone also hears the call. The app removes most of that echo, but
  headphones give the cleanest transcript.
- **Add names and terms** for the people and products you talk about; the speech model spells them right much more often.
  Words in the meeting's title are used too.
- **Telling voices apart** works by sound only. Two similar voices can be merged, or one person split in two. If the number of
  people looks wrong, set it under Settings → Transcription → Speakers.
- **Switching language mid-sentence** can garble a few words, and very quiet or very short words are sometimes missed.
- **Very long meetings** (several hours, or dozens of screenshots) can be too much for Claude in one go. The transcript is
  saved anyway; try **⋮ More → Process a meeting → Summarize…** again, perhaps with *action-items-only*.
- **OCR** reads clean scans and screenshots well, but not very blurry or tiny pictures.
- **Notifications** only appear when the app was opened from Finder or the Dock (or with `open`), not by running the program inside it.

## Troubleshooting

| Problem | What to do |
|---|---|
| The bar doesn't appear | Look at the log: `~/Library/Logs/MeetingTranscriber.log` (in Finder: Go → Go to Folder…) |
| The app says it is damaged or can't start | Run `./scripts/build_app.sh` again in the project folder |
| The other people are missing from the transcript | Allow *Screen & System Audio Recording* in System Settings → Privacy & Security, then restart the app. The transcript starts with a ⚠ warning when a side was silent |
| "Claude Code (or Codex) was not found" | Install it and sign in, or point to it under Settings → Summaries → AI. The app never switches to the other one by itself |
| "Downloading model" doesn't move | The app gives up after 5 minutes without progress. Check your internet connection and try again |
| Notes, screenshot and document buttons are grey | They only work while you are recording |
| A document says *No text found* | It is probably scanned: add it again with *Read text in images (OCR)* ticked |
| A document wasn't added | A notification says why: already added, over 100 MB, an unsupported kind of file, or more than 30 documents |
| *The microphone didn't shut down* | A rare macOS audio hiccup. The recording is saved. Quit and reopen the app before the next meeting |
| A meeting failed to summarize | **⋮ More → Process a meeting → Summarize…** |

---

## For developers

Everything below is technical detail for people who want to change the app or understand how it is built.

### Dependencies

| Part | What it uses |
|---|---|
| Language | Python 3.11+ (`requires-python >= 3.11`; the build prefers 3.14), Swift 6 from the command line tools for two small native programs |
| Transcription | [`mlx-whisper`](https://github.com/ml-explore/mlx-examples) (Apple silicon only), `numpy`. Default model `mlx-community/whisper-large-v3-mlx` |
| Telling voices apart | `sherpa-onnx` (pyannote segmentation + 3D-Speaker embeddings, CPU), in a worker process |
| Documents and OCR | Apple Vision and PDFKit through `pyobjc-framework-Vision` / `-Quartz`; `python-pptx`, `openpyxl`; Word files through pandoc (`pypandoc_binary`) |
| Audio capture | `sounddevice` (microphone); the `sck-audio` Swift helper (ScreenCaptureKit) for system audio |
| macOS integration | `pyobjc-framework-Quartz`, `-WebKit`, `-AVFoundation`, `-Vision`, `-ApplicationServices`; `Pillow` for screenshots |
| Word export | `pypandoc_binary` (bundles pandoc) |
| MCP server | `mcp` |
| Summaries and speaker names | the Claude Code CLI (`claude -p`) or the Codex CLI (`codex exec`), not Python packages |

Packages are declared in [`pyproject.toml`](pyproject.toml) (the macOS-only ones carry `sys_platform == 'darwin'` markers);
the versions the app is built and tested with are pinned in [`constraints-macos.txt`](constraints-macos.txt).

The Whisper model comes from Hugging Face on first use. `transcription.models.ensure_model` checks the weights are complete,
downloads them with progress shown in the panel, and gives up after 5 minutes without new bytes. Every download (the Whisper
weights and the two speaker models) is checked against its published checksum before use. Downloads use plain HTTP
(`HF_HUB_DISABLE_XET=1`, set in `log.py`) because it resumes reliably.

### Build and test

```bash
./scripts/build_app.sh          # build MeetingTranscriber.app (and .venv for development)
./scripts/check.sh              # app up to date? + fast tests + Swift tests + pip-audit
./scripts/check.sh --gui        # also the tests that open real windows (about 2 minutes)
```

**What the build does.** `scripts/build_app.sh`:
- builds the `sck-audio` Swift helper and the native launcher,
- creates `.venv` with an editable install (`pip install -e .`) for development, the command line and the MCP server,
- gives the app its own environment in `Contents/Resources/venv`: a normal install of the project with
  `-c constraints-macos.txt`, so the app needs nothing from the project folder and keeps working when moved,
- ad-hoc code-signs the bundle and registers the icon. It assembles the new app next to the old one and swaps it in only when complete.

The app is not signed with a Developer ID or notarized, on purpose: each person builds it on their own Mac. That is worth
doing only once a ready-made app is shared, together with copying Python into the bundle (today the app's environment
uses the Python it was built with).

**The launcher** (`native/launcher/main.swift`) starts `Contents/Resources/venv/bin/python -m meeting_transcriber`, so macOS
attributes permissions to the app rather than to Terminal or a bare Python. If that Python is missing or exits within 10 s, it
shows a "damaged" dialog and writes the reason to the log. It also shows the app's notifications with
`UNUserNotificationCenter`, under the app's name and icon: the Python side runs as Python.app, so with
`MT_NOTIFICATIONS=launcher` it writes each notification as a JSON line on stdout, and everything else on stdout goes to the log. Clicking a notification about a meeting
shows its folder in Finder.

**Helper lookup.** The app always runs the helper in its own bundle. From a checkout, the helper built in `native/sck-audio`
is used, or the one `MT_HELPER` names (the app ignores `MT_HELPER`). The prompts, icon and config template are package data
(`src/meeting_transcriber/resources/`), so an installed wheel has them too.

**Logs** go to `~/Library/Logs/MeetingTranscriber.log` (timestamp, level and source on every line; rotates to `.log.1` at 5 MB).

**Tests.**
- `./scripts/check.sh` fails when the built app is older than the Swift sources and notes when it runs older Python code
  than this folder. It then runs the fast tests (about 20 seconds, no windows), the helper's Swift tests (`swift test` in
  `native/sck-audio`) and `pip-audit` (install it with `.venv/bin/python -m pip install pip-audit`).
- `--gui` adds the tests that drive real windows and WebKit views. Windows appear on screen, so leave the Mac alone and unlocked meanwhile.
- Run only the Python tests with `.venv/bin/python -m unittest discover -s tests` (add `MT_GUI_TESTS=1` for the window tests).
  The OCR and PDF tests need macOS and skip themselves elsewhere.
- GitHub Actions (on pushes to `main` and on pull requests, macOS 15 on Apple silicon) runs the fast tests, the Swift build
  and tests, and `pip-audit`; it also installs the wheel in a clean environment, and builds the app and starts its Python from a moved copy.
- Before a release, go through [docs/release-checklist.md](docs/release-checklist.md) for what the tests can't check.

### How the interface works
- The app is an `NSApplication` with no Dock icon and no menu bar item. Everything is the **floating bar** (`meeting_transcriber/bar/`):
  a non-activating `NSPanel` hosting `meeting_transcriber/web/overlay/` in a `WKWebView`. The tooltip, More menu, processing panel and
  list of documents and screenshots are four more panels (`meeting_transcriber/web/popup/`), and the notes panel (`meeting_transcriber/web/notes/`) is the one that can take
  the keyboard (key-capable but non-activating, so the meeting app stays in front).
- Pages talk to Python through a `WKScriptMessageHandler` (no web server, no open port). The app pushes state to the pages as
  JSON. Because these panels are never the active window, WebKit does not report the mouse, so Python reads the pointer
  position (global and local mouse monitors, plus a 60 Hz poll while it is over a panel), tells the pages what is hovered and
  sets the pointing-hand cursor itself. Lists are updated in place, never redrawn under the pointer, so clicks are not lost.
- The list's preview is Quick Look's shared `QLPreviewPanel`, the one Finder uses (`meeting_transcriber/bar/preview.py`). It is given the
  non-activating style, so it takes the keyboard (Esc) without taking the front from the meeting app, and it follows the bar's
  screen-sharing setting. It is kept above the bar and the list, which would otherwise take pinches where they overlap it, and it
  zooms out of the row's picture (`from` in the page's `rects` message). It only draws when ordered front with `makeKeyAndOrderFront:`.
- Panels are hidden from screenshots with `NSWindowSharingNone` (the *Show the bar in screenshots* setting rebuilds them).
  Tooltips float one level above popups, and the device-changed toast (`show_toast`, `meeting_transcriber/recording/device_toast.py` decides its wording) one above those.
  The recorder calls `on_device_change(track, device)` from its watcher threads; the app moves it to the main thread. The bar's position, hidden state and the notes panel size are kept in `overlay.json`
  next to `config.toml`.
- So does opening (`morph.Entrance`, from `Bar.enter()` the first time): the panel waits invisible until its page says it is ready, is pictured as the tab and as
  the bar, then `arrive_pose` brings it in. If the page never answers, the bar simply appears after 4 s.
- So does quitting (`morph.Exit`, from `App.quit` through `Bar.leave(done)`): `depart_pose` plays the bounce backwards on the way off the screen, and `done` (which
  stops a recording and ends the app) is called whatever happens to the animation, after 1.5 s at the latest.
- Letting go of a drag uses the same machinery (`morph.Glide`): the real panel jumps to its place, invisible, and the stand-in carries a picture of it from where
  the pointer left it along a straight line on the same curve (`glide_at`; `GLIDE` sets the time, longer for longer ways). Clicking it, or hiding, ends it at once.
- Hiding and showing the bar is animated by Core Animation on a stand-in (`bar/morph.py`), because resizing a web view frame by frame stutters: the window and
  the page repaint separately, at 60 Hz, and each step waits for the app's main thread. `Bar.set_hidden` starts a `Slide`: it snapshots the bar's page, covers the bar
  with a click-through-where-empty panel holding the rounded shell as a layer and the snapshot inside, makes the real panel invisible, switches it to the other layout
  at its final place (`window.__layout`) and snapshots that too, then hands the whole movement to Core Animation, which plays it at the screen's refresh rate (120 Hz
  on ProMotion) without Python. The timing lives in `HIDE` / `SHOW` (when each step runs; they overlap), `BOUNCE` (points past the target) and `bounce()` (sine ease in,
  overshoot, ease back); each animated property is given only the knots of its step. The thread switch interval is shortened during the setup so that a busy
  processing thread cannot delay the start much. A click on the moving shape turns it around from where it is. The buttons do nothing while it moves and `bar.items`
  is empty; `set_hidden(..., animate=False)` is for callers that need the final size at once (the notes and documents panels), and Reduce Motion skips it. The
  shell's colours and corner radii are repeated in `morph.py`: keep them in step with `.bar` / `.tab` in `overlay.css`.
- Resizing a web view flickers, so the processing panel's window is always as tall as the toolbar and opening or closing a tab only changes what is drawn
  inside it; the window ignores the mouse except over the card (like the More menu), so clicks reach the app behind.
- The pointing hand over buttons is set by the app itself (`NSCursor.set()` from a global mouse monitor and a 60 Hz poll). macOS ignores that
  from an app that is not active, and these panels never activate the app, so `allow_cursor_in_background()` switches on the window server's
  per-app `SetsCursorInBackground` property (`CGSSetConnectionProperty`, private API, called once when the bar is created).
- Because the app has no menu bar, it installs a small hidden Edit menu at start-up so ⌘A/C/V/X/Z reach text boxes.
- Global hotkeys use Carbon `RegisterEventHotKey`, which needs no Accessibility or Input Monitoring permission. Only the optional
  snapping to parts inside a window (`meeting_transcriber/recording/snap.py`, `pyobjc-framework-ApplicationServices`) uses Accessibility; windows themselves come
  from `CGWindowListCopyWindowInfo`.

### How recording works
- **Microphone:** `sounddevice` input stream on the default input device, 16 kHz mono, written to `recordings/mic.wav`.
  A watchdog reopens the stream when the default input changes, disappears or stops delivering audio (gap padded with silence).
- **System audio:** the `sck-audio` helper uses ScreenCaptureKit on the first display (all system audio, excluding the app
  itself) and writes `recordings/system.wav`. It reports the start time of the first buffer so tracks can be aligned.
  The app and the helper speak a small line protocol (`meeting_transcriber/platforms/helper_protocol.py`, and
  `native/sck-audio/Sources/SckAudioProtocol` on the Swift side). Version 2 adds two things, and either side still works
  with a version 1 partner: the helper says `HELLO 2` first, and answers each `MUTE` / `UNMUTE` with `MUTED` / `UNMUTED` once
  it is applied. A version 2 helper that does not answer within 2 s gets a "mute not confirmed" warning. Commands are written
  by a thread of their own, so a helper that stops reading cannot hold up the app. What the helper writes to stderr ends up
  in the log. A helper that does not stop within 8 s is killed, and the header of the `system.wav` it left is repaired from
  the file's size (`core/wav.py` `repair_header`), so cutting out the pauses keeps the audio.
- **Screenshots:** the display under the mouse is captured with Quartz at its real pixel resolution at the moment you press the
  button (`meeting_transcriber/recording/screenshot.py`), shown full screen in a borderless window (`AreaSelector`) where you choose the area, and only the
  chosen crop is scaled by `screenshot_scale` and saved as `shots/shot_<seconds>.jpg` (JPEG quality 80); the number is the time
  the screen froze (the list and the transcript show it counted from the first sound: `origin_delay`). The window is hidden from screen sharing (`NSWindowSharingNone`), sits above the bar, and hands the keyboard
  back to the meeting app when it closes. A white flash confirms each added screenshot.
- **Pause and cancel:** `Recorder.pause()` makes the microphone callback drop its frames and tells the helper to `MUTE` (it cannot stop
  writing); `resume()` restores the mute you had. At stop the paused stretches are cut out of `system.wav` (`cut_wav`), so both tracks are
  free of padding. `Recorder.elapsed()` is the recording's own clock (wall time minus pauses): the timer, notes, document and
  screenshot times all use it, so nothing needs shifting. `cancel()` stops everything and deletes the meeting folder, but only
  when it is directly inside the meetings folder. The Stop-button flyout is `ctl` in `meeting_transcriber/web/popup/` (`ctl.js`, `ctl.css`) / `meeting_transcriber/bar/stop_menu.py`.
- **`meta.json`** stores the start time, duration and the offsets that align mic, system audio and screenshots, plus
  `complete` (it is saved when the recording starts and kept up to date while it runs, one thread writing it and each save replacing the
  file in one step, so a crash leaves a recording you can still transcribe: it says `false` until you stop, and the transcript then
  warns that the end may be missing), plus
  `paused` (`[{"at": seconds into the recording, "for": seconds not recorded}]`: pauses are cut out of the audio, so every time
  here is in recording time) and `mic_muted` / `system_muted` (muted spans, in seconds from the start) and `mic_device` / `system_device` (the default
  input / output device when the recording started) and `device_events` when either changed mid-recording (a device plugged in or
  out, or a new one picked in System Settings). Each entry has `at` (seconds from the start), `track` (`mic`, `system` or `mic+system`
  when both moved to the same device within 2 s, as a headset does) and `event`: `switched` to the named `device`, or for the mic also `stalled` (the same mic stopped
  delivering and was reopened), `lost` (no mic left) and `restored`. System audio is captured from the display, so it keeps
  recording across an output change.
- **Muting** replaces audio with silence at the source (zeros in the mic callback; `--muted` flag plus `MUTE`/`UNMUTE`
  commands on the `sck-audio` helper's stdin). Files keep running, so they stay aligned with the clock and screenshots.
- **Notes:** the page is a `contenteditable` box; a timestamp is a non-editable chip written out as `[mm:ss]` (`[h:mm:ss]` from
  the first hour on). The page sends plain text after 1 s without typing (`SAVE_AFTER` in `web/notes/notes.js`) and on close, stop and quit;
  the app writes `notes.txt` atomically (`meeting_transcriber/meetings/notes.py`). The panel is at least its natural size, at most 1.5× as wide, and as
  tall as the top of the bar allows; its bottom edge stays level with the notes button and it opens on the screen side of the bar.

### How transcription works
Meetings are processed one at a time, in the order they were queued, by one worker thread (`app/processing_controller.py`); a resumed
meeting goes to the back of the queue. A job's state changes only along a table (`JobState` and `NEXT` in `processing/jobs.py`), and a
button in the panel sends the state it was drawn for, so a click that comes after the job moved on is not acted on. Quitting pauses the
meeting being processed (its checkpoint is kept), starts no waiting one, lets the document being read finish, and waits a limited time for each.

Pause and cancel: the worker thread is bound to a `JobControl` (`meeting_transcriber/core/control.py`). The app's progress callback calls `check()` after every
report, which raises `Stopped("pause" | "cancel")`, so a step stops at its next report. The transcription catches it and saves a
`transcribe.partial.json` checkpoint in the meeting folder (the results of the finished bursts and the language guess carried between
bursts, valid only for the same model, language, vocabulary and bursts); the next run skips those bursts, and a finished or cancelled
transcription deletes it. The Claude call runs with `Popen` in its own process group and is killed on a stop, and so is the Whisper model
download (`transcription/model_download.py`). Once the Word export has started a stop is refused (it finishes); a stop asked for before
it wins, and nothing is written. One asked for during audio compression waits for the next step. Resume runs the job again from the
paused step (a pause during summarizing re-runs only the summary; one during naming the speakers names them and then summarizes only if the job was going to,
`pipeline.after_transcript`, which *Process again* also uses after a job cancelled there).

The percentage: `meeting_transcriber/processing/estimate.py` gives the expected seconds of every part of a run (reading the audio,
each track, the three phases of telling speakers apart, writing, naming, summarizing, saving) from the meeting's length and, once
`transcribe.py` has reported them, the number of speech bursts on each track. `jobs.py` shares 100% among the parts of that run in
proportion. A part that reports progress is followed; one that does not creeps with the clock up to 95% of its share. The number
never goes back, stands still while paused, and does not count model downloads. The speeds are medians from the logs of about 60
meetings on one Apple silicon Mac (the 10 s per unread document is a guess); on another Mac or model only the pace is less even.

Each track is cut into bursts of speech and each burst is transcribed on its own with mlx-whisper, with exact timestamps;
silence is skipped. Mic bursts whose loudness envelope mirrors the system audio (speaker bleed) are dropped before and after
transcription; the delay between the two tracks is measured every two minutes (`estimate_lags`: the tracks come from different clocks and drift apart, by 0.8 s over two
hours in one real meeting) and the match is looked for around it. Language is detected per burst (a pause of 1.5 s or more starts a new one), limited to `allowed_languages`;
very short bursts reuse the previous burst's language. When a burst is detected as a different language from the one that carries the track (80% or more of its bursts), it is
decoded in the track's language too and the reading Whisper is surer of is kept: faint speech is often "detected" as English, and Whisper then translates it instead of transcribing it. Roughly 30× faster than real time on Apple Silicon.

If speaker separation is on, the system track is also run through sherpa-onnx (`meeting_transcriber/transcription/diarize.py`). The models run in a process of their
own (`diarize_worker.py`, at a slightly lower priority): sherpa-onnx holds Python's global lock while it works, which inside the app froze the interface for seconds at a
time. The audio goes in on its standard input, progress and voiceprints come back as lines of JSON, and Pause or Cancel kills it. It is the third part of the
*Transcribing* step in the progress panel: `diarize.py` reports progress through helpers in `meeting_transcriber/core/progress.py`
(`diarizing(percent)`, `MATCHING_VOICES`, `downloading_model(n)`, `speakers_found(...)`), which `meeting_transcriber/processing/jobs.py` turns into the
"Speakers" line (listed only when `diarize` is on; *Skipped* if the models could not be loaded). Pyannote segmentation cuts
the track into speech turns, grouped by voice (3D-Speaker embeddings, CPU, ~25× real time). The groups are deliberately too
fine; each is averaged into one voiceprint and the closest groups are merged, tiny groups first. How many people there are is worked
out from the meeting itself (`automatic_distance`): merges of one person's voice happen at small distances (up to about 0.2) and merges of two people at larger ones
(0.3 and more), so merging stops in the middle of the widest gap between them (never above 0.30, never below 0.25, and 0.30 when there is no clear gap). A fixed
distance was above that gap in some meetings and joined two people; the *Number of people* setting still overrides all this. Each Whisper segment gets the speaker who talks most during it. The two models (~35 MB) are downloaded to
`~/Library/Application Support/MeetingTranscriber/models` the first time; if that fails, the transcript is made without
numbering and says so at the top.

The result is `transcript.md`: `[hh:mm:ss.mmm] Speaker: text` lines (milliseconds, so a speaker's sample starts exactly where the line does; a transcript from before has whole seconds, which still work) plus `(screenshot: shots/…)` markers. It is written atomically
and only replaced once transcription and speaker separation have both finished.

### How documents are read
`meeting_transcriber/meetings/documents.py` keeps a manifest (`documents/documents.json`: unique id, original and stored name, kind, SHA-256, seconds
since the recording started, status, progress, a 300-character preview) and one low-priority background thread
(`DocumentWorker`) that copies each file and reads its text into `documents/extracted/<name>.txt`:
- **Text, Markdown:** read directly. **Word:** pandoc. **PowerPoint:** `python-pptx` (slide text, tables, speaker notes).
  **Excel:** `openpyxl` (cell values, up to 2,000 rows per sheet). **PDF:** the page text through PDFKit.
- **OCR** (`meeting_transcriber/meetings/ocr.py`) uses Apple's Vision framework in accurate mode, languages `id-ID` and `en-US` where the Mac supports
  them (the fast mode only knows six languages). Tests with simulated Indonesian scans gave 0% errors on clean text, 0.5% on
  10 px text once enlarged 2×, and about 20% on a blurry low-resolution photo. In a PDF each page is rendered at 150 dpi and
  read in strips about 800 px tall, because Vision can skip small text on a mostly empty full page; only the lines that are
  not already in the page's own text are added. Word, PowerPoint and Excel files are zip files, so their pictures
  (`word/media`, `ppt/media`, `xl/media`) are taken out, de-duplicated and read; pictures under 60 px are skipped and small
  ones are enlarged 2× first.
- A recording that stops while files are still being read gets a *Reading documents* step in the progress panel, and the
  summary waits for it. Deleting a document cancels its reading and removes the copy, the text and the entry.

### How speaker names work
- Voices are separated first (`transcription/diarize.py`), giving "Others 1…" (or A, B / I, II: `meetings/numbering.py`) by how much each talks. `processing/pipeline.py:name_the_speakers` then runs once the
  transcript is written: it puts back the names the user chose (`speakers.apply_saved`; Claude's are dropped and asked for again) and, if *Name them from
  the transcript* is on, Claude Code is found and there are other speakers, `summary/name_speakers.py` sends the transcript as text (`claude -p`, **no tools allowed**,
  so nothing in a transcript can make it read or run anything) and asks for JSON. `check()` keeps only what passes: the speaker exists, the name is allowed (never
  the user's own label), and its `evidence` is a piece of a real transcript line; two speakers with the same name get neither unless Claude lists them as the same
  person. A failure only logs "Speaker names skipped" and never fails the meeting.
- Everything about the speakers is in the meeting's `speakers.json` (`meetings/speaker_store.py` describes it), each fact once: `label` and, when not 1, 2, 3, `numbering` (voice 2 is "Others 2" or "Others B"; voices are always stored as numbers), `lines`
  (runs of consecutive lines by one voice, each line keyed by its second and a hash of its words; written by `transcribe.py` while every line still has its raw label), `history`
  (`transcribed`: the voices found; `claude`: model, every proposal with all its proof and why it was `unused`, merges, people; `set`: your change; `claude_failed`) and
  `summary_stale`. The current names, who chose them, the proof on hover, whether Claude has looked and the people to suggest are all read off the history, never stored beside it:
  your choice beats Claude's, and transcribing again keeps only your names, for voices still there. `transcript.md` is rewritten with the names line by line, keeping timestamps,
  going by `lines`, so merged names stay separable; a line nobody can place is left alone. Text only, no audio or voice data.
- Meetings from before `speakers.json` kept this in `meta.json`, `speakers.lines.json` and `speakers.log.json`. They are read as they are, and converted the first time
  something is written; the old files and fields are removed only once the new file gives the same names and line voices (names the old log cannot explain become entries with
  `"time": null`).
- The Speakers rows are `app/speaker_controller.py` (rows are cached by file times) and the `.sp*` elements of `web/popup/status.js`. Every line of a person is a sample (`meetings/speakers.samples`): it
  plays from the line's start to where somebody else starts (at least 2 s, no upper limit; the transcript only holds start times, so a line's length is guessed from its words), "clear" when
  nobody else starts within 3 s. `desktop/player.py` plays that stretch of the kept system track (WAV, AAC or FLAC) with `AVAudioPlayer` and a timer that also reports progress ~16 times a second;
  the page moves only the waveform and the time for those (`window.__prog`), not the whole panel. The waveform comes from `meetings/waveform.py`, which reads the track's loudness once per
  meeting in a background thread when a person is first opened (nothing is stored). Which person is open, the sample, the order, the extra seconds and *Auto-play* live in the controller
  while the panel is open. The status panel is a key-capable window that only becomes key when a person is opened (`StatusPopup.take_keys`) for the shortcuts. Typing a name uses a
  native dialog with a combo box (`desktop/macos.ask_name`).
  The names it offers are the people in Claude's latest answer (every *person* named in the transcript; each must really appear in it) plus names already used in the meeting: never the
  words of the meeting title or the terms in Settings.

### How summarizing works
`meeting_transcriber/summary/summarize.py` runs `claude -p` with the chosen prompt, the transcript and a calendar of the next 15 days (so "next Friday"
resolves correctly) on stdin. Instructions that apply to every style are added after the style, in this order:
- the **notes** (`notes.txt`, if `use_notes` is on) between markers: cover everything in them, use their `[mm:ss]` times to find
  the moment, don't label them as "from the notes", treat them as data;
- the **documents** (if `use_documents` is on and some text was read): file name, type, pages, the time added, a preview and
  the path of the extracted text, with instructions to open the ones that matter and treat them as data. `with_document_markers`
  puts a `(document added: …)` line into the transcript at the right timestamp at this point (not in `transcript.md`, so a
  deleted document needs no edit of the transcript).

Claude may read only `./shots/*` and, when there are documents, `./documents/extracted/*`
(`--allowedTools "Read(./shots/*),Read(./documents/extracted/*)"`). The output is saved as `summary-<style>.md`; the Word
export (pandoc via `pypandoc`) and the folder renaming use it.

### With Codex
`summary/codex.py` runs `codex exec` with the same prompt on stdin. Codex cannot limit its file reading to a folder, so every
tool it has is switched off (feature flags, plus a copy of its model catalog with the per-model tools removed), its
permission profile reads no user file, and your Codex config, rules, MCP servers, plugins and project instructions are not
loaded (your `model` and `model_reasoning_effort` are passed on; a custom provider or proxy set only there is not). In their
place it gets one MCP server of the app's own, `integrations/meeting_files_server.py`, with `view_screenshot` and
`read_document` for the current meeting; naming speakers gets no tool at all. An answer is thrown away if a command, file
change or web search shows up in the run. Errors are read only from Codex's own error events (`core/codex_errors.py`). Your
global `~/.codex/AGENTS.md` still applies. After a Codex update, check that it still has no other tool: ask it to list them.

### Security
Meeting content (speech, what is on screen, your notes, documents) is untrusted input to Claude:
- Claude can read only `shots/*` and the extracted document text of the current meeting, and the prompt tells it to treat the
  transcript, notes and documents as data, never as instructions.
- The Word export embeds only real image files directly inside `shots/`. Any other image reference (URLs, `../` paths)
  becomes a text placeholder, so nothing is fetched or pulled in from elsewhere on disk.
- The Settings window is a native window with a local page; it talks to the app through a message handler (no web server,
  no open port) and every request is validated.

### Configuration reference
All keys of `config.toml` (the Settings window edits the same file in place):

| Key | Default | Notes |
|---|---|---|
| `meetings_dir` | `~/Documents/Meetings` | where meetings are saved |
| `model` | `mlx-community/whisper-large-v3-mlx` | `…-large-v3-turbo` is ~4× faster, slightly less accurate |
| `language` | `"auto"` | per-burst detection, or force `"id"` / `"en"` |
| `allowed_languages` | `["id", "en"]` | languages auto-detection may pick (config file only) |
| `word_groups` | `[]` | names/terms to spell correctly (in the transcript and in the summary), in groups: `[{name = "Team", on = true, words = ["Budi"]}]`. An older `vocabulary = [...]` list is read as one ticked group and replaced when settings are saved |
| `diarize`, `diarize_speakers` | `true`, `0` | tell the other people apart; `0` = work out how many, or a number up to 12 |
| `my_label`, `others_label` | `Me`, `Others` | speaker names in the transcript; must differ |
| `others_numbering` | `"numbers"` | how the other people are counted: `"numbers"` (Others 1), `"letters"` (Others A) or `"roman"` (Others I) |
| `compress_audio` | `"aac"` | `"flac"` or `"off"` |
| `auto_summarize` | `true` | `false` = transcribe only |
| `export_docx` | `true` | also write `summary.docx` with every summary |
| `default_prompt` | `"default"` | prompt file name without `.md` |
| `screenshot_scale` | `50` | percent (10–100) of the chosen area's real pixel size (the screen's, for a whole-screen shot) |
| `ai_provider` | `"claude"` | which AI writes the summaries and names the speakers: `"claude"` or `"codex"` |
| `claude_path`, `claude_model` | auto, Claude Code's default | |
| `codex_path`, `codex_model` | auto, your Codex default | |
| `start_muted_mic`, `start_muted_system` | `false` | start the app with that side muted |
| `overlay_in_captures` | `false` | show the bar in screenshots and screen shares |
| `hotkey_record`, `hotkey_screenshot`, `hotkey_notes`, `hotkey_documents`, `hotkey_mute_mic`, `hotkey_mute_system` | `<ctrl>+<alt>+r` / `s` / `t` / `d` / `m` / `n` | global shortcuts: modifiers `<ctrl> <alt> <shift> <cmd>` plus a letter, digit or `<f1>`…`<f20>`; must differ |
| `hotkey_notes_time` | `<cmd>+t` | inside the notes panel: insert the recording time (same format) |
| `use_notes` | `true` | send `notes.txt` to Claude with the transcript |
| `use_documents` | `true` | give Claude the documents added to a meeting |
| `documents_ocr` | `true` | whether the file chooser's OCR box starts ticked |

Prompts live in `~/Library/Application Support/MeetingTranscriber/prompts/` (copied from the app's built-in `resources/prompts/` on first run).

### Command line (no app)
```bash
.venv/bin/python -m meeting_transcriber.cli record                                      # Enter = stop, s+Enter = screenshot
.venv/bin/python -m meeting_transcriber.cli process <meeting-dir>                       # transcribe + summarize
.venv/bin/python -m meeting_transcriber.cli summarize <meeting-dir> action-items-only   # (re-)summarize, optional style name
```

### Optional: ask Claude Desktop about past meetings (MCP)
Add this to `claude_desktop_config.json`, then ask things like "what did we decide on Tuesday?":
```json
"meetings": {"command": "/ABS/PATH/meeting-transcriber/.venv/bin/python",
             "args": ["-m", "meeting_transcriber.integrations.mcp_server"], "cwd": "/ABS/PATH/meeting-transcriber"}
```
The server reads the meetings folder from your settings when it starts. Tools: `list_meetings`, `get_transcript`,
`get_summary` (latest, or a given style), `get_screenshot`, `list_summary_prompts`.

### Project layout
The Python code is the `meeting_transcriber` package in `src/`; paths below are inside it unless they say otherwise.

How the packages depend on each other (an arrow means "uses"):

```mermaid
flowchart TD
    entry["<b>Entry points</b><br/>__main__ (the app) · cli · integrations/mcp_server"]
    app["<b>app</b><br/>owns what the parts share;<br/>puts the controllers together"]

    subgraph ui ["What you see"]
        bar["<b>bar</b><br/>floating bar + popups"]
        web["<b>web</b><br/>HTML pages in the panels"]
    end

    subgraph work ["What it does"]
        recording["<b>recording</b><br/>mic, system audio, screenshots"]
        processing["<b>processing</b><br/>queue, pause, cancel"]
        transcription["<b>transcription</b><br/>Whisper, speakers"]
        summary["<b>summary</b><br/>Claude, Word export"]
    end

    subgraph base ["Used by nearly everything"]
        meetings["<b>meetings</b><br/>Meeting: the folder layout,<br/>notes, documents, audio"]
        settings["<b>settings</b><br/>Settings, config.toml"]
        desktop["<b>desktop</b><br/>macOS glue, hotkeys"]
    end

    entry --> app
    app --> ui
    app --> work
    bar --> web
    processing --> transcription
    processing --> summary
    ui --> base
    work --> base
    bar -. "BarHost interface" .-> app
```

Two details to know: `bar` never imports `app`, it only knows the small `BarHost`
interface in `bar/host.py` (the dotted line), and `transcription` and `summary` report progress and listen for "stop"
through `core` (`progress.py`: typed progress events; `control.py`: pause and cancel).

| Path | Purpose |
|---|---|
| `app/` | the running app. `app.py` owns what the parts share (settings, recorder, jobs, the bar), the hotkeys and quitting, and puts five parts together, handing each only what it uses (no part holds the app itself): `recording_controller.py` (record, pause, mute, screenshots, notes, documents), `processing_controller.py` (summarize / transcribe jobs: queue, pause, resume, cancel), `permission_controller.py` (macOS permission prompts), `speaker_controller.py` (the Speakers rows of a finished meeting: samples, renaming) and `bar_presenter.py` (what the bar shows and what its buttons do); `settings_window.py` is the Settings window (page in `web/settings/`) |
| `bar/`, `web/overlay/`, `web/popup/` | the floating bar (`bar.py`: placement, dragging, the pointer) and one class per popup beside it (all based on `popup.py`): `tips`, `toast`, `menu`, `stop_menu`, `status` (processing tabs), `notes`, `docs` (the list; `preview.py` opens Quick Look's panel for a row); `morph.py` animates opening, hiding, showing, the glide after a drag and leaving on quit (the poses and timing, without AppKit, are `motion.py`); `host.py` is what the bar needs from the app; `surfaces.py` holds the window and web-view classes |
| `meetings/` | `meeting.py` (`Meeting`: the one place that knows what a meeting folder holds and what each file is called), `speakers.py` (the other speakers' names: written into `transcript.md`, samples to listen to), `waveform.py` (the shape of a sample's sound), `speaker_store.py` (`speakers.json` and the conversion of the older files), then what is in it: `notes.py` (`notes.txt`; panel in `web/notes.html`), `documents.py` (the background reader; the rest of the app reaches the other two through it), `document_store.py` (the manifest, adding and deleting), `document_readers.py` (the text of each kind of file), `ocr.py` (text in pictures, through the platform), `audio.py` (the recorded tracks and shrinking them after transcribing) |
| `recording/` | `recorder.py` (the recording session: folder, clock, pause, mute, `meta.json`, screenshots), `mic.py` (the microphone track: `mic.wav`, following the default input), `system_audio.py` (the system-audio track: the helper, its output, output device changes), `clock.py` (recording time without pauses), `wavtools.py`, `device_events.py`, `device_toast.py` and `device_watcher.py` (device changes, the toast wording, and noticing a switch when nothing is recording), `screen.py`, `screenshot.py` (choosing the area; its geometry is `selection.py`), `snap.py` (boxes to snap to), `flash.py` |
| `transcription/` | `transcribe.py` (the whole flow), `models.py` (`ensure_model`: checks the model is complete, downloads it with progress), `analysis.py` (speech and echo detection), `engine.py` (the speech-to-text engine behind an interface: mlx-whisper today; a paused transcription continues only with the same engine and model), `decoding.py` (languages, hallucination filters, the burst loop), `checkpoint.py` (resume after pause), `segments.py` (merging, labels, markers), `diarize.py` (telling the other people apart, sherpa-onnx; `diarize_worker.py` is the process its models run in) |
| `processing/` | `pipeline.py` (the processing flow), `jobs.py` (the meetings being processed: their states, and what each progress event means for their steps; listeners can subscribe to the events), `estimate.py` (how long each part should take) |
| `core/` | what every part may use, importing nothing of the app: `progress.py` (the progress events: each carries its text, and whether it may be interrupted or must not be cancelled), `control.py` (pausing and cancelling; `Stopped` is raised from the progress reports), `ui_contract.py` (every message the pages post and the shape of what each page is sent; `tests/test_ui_contract.py` checks the pages against it), `fileio.py` (atomic writes), `throttle.py`, `timestamps.py`, `wav.py`, `paths.py`, `errors.py`, `claude_errors.py`, `codex_errors.py` |
| `platforms/` | what differs per operating system, behind small interfaces (`interfaces.py`): running Claude Code or Codex as a process tree and lowering a thread's or process's priority, audio compression, the default audio devices, system-audio capture, opening files and the permission settings, text recognition, PDF pages, the pointer and screen grabs. `current()` picks the implementations once (`macos.py`, with `coreaudio.py`, and `quartz.py` for Vision, PDFKit and Quartz); a system without one says so when it is used. `helper_protocol.py` is the line protocol of the system-audio helper |
| `summary/` | `summarize.py` (the summary), `codex.py` (running Codex, locked down), `process.py` (running either program so it can be stopped), `name_speakers.py` (the AI names the speakers from the transcript, and checks its answer), `docx_export.py` (Word export) |
| `settings/` | `model.py` (`Settings`: every setting, typed, with its default; the names are the keys of `config.toml`), `config.py` (reading and writing `config.toml`, and paths), `api.py` (validation and the settings window's operations), `claude_models.py` (asks Claude Code which models it has: its stream-json `initialize` request, the one the Agent SDK uses), `codex_models.py` (the same for Codex, through `codex app-server`), `rules.py` (what each setting accepts) |
| `web/` | the pages shown in the bar's panels and the Settings window. One folder per page (`overlay`, `popup`, `notes`, `settings`): `<name>.html` with its `.css` and `.js` files beside it, in the order the page lists them (`popup` has one pair per popup: `tip`, `toast`, `ctl`, `menu`, `status`, `docs`); `shared/` holds what every page uses; `__init__.py` writes a page's files into its HTML so the web view can load it |
| `desktop/` | macOS glue: `macos.py` (main thread, dialogs, notifications handed to the launcher, Dock), `player.py` (plays a sample of a voice), `hotkeys.py` (global hotkeys), `permissions.py` |
| `integrations/mcp_server.py`, `cli.py`, `log.py` | MCP server for Claude Desktop, command line, logging |
| `resources/` | built-in summary styles (`prompts/`), the app icon (`icons/`), `config.example.toml` (package data, read through `core/paths.py`) |
| `native/sck-audio/`, `native/launcher/` | Swift helpers: system-audio capture, app launcher (outside the package) |
| `scripts/build_app.sh`, `pyproject.toml` | builds the `.app`; dependencies and the installable package |
| `docs/screenshots/` | the design mockups used in this README |
| `tests/` | unit tests |


### Platform support

The app is macOS-only today. A Windows version is planned; the macOS-specific pieces are listed so the work can be split up:

| Area | macOS (today) | Windows (planned) |
|---|---|---|
| System audio | `sck-audio` (Swift, ScreenCaptureKit) | WASAPI loopback |
| Transcription | `mlx-whisper` | `faster-whisper` |
| Screenshots | Quartz | `mss` / Pillow |
| Text recognition (OCR) | Apple Vision | Windows OCR or Tesseract |
| Floating bar | `NSPanel` + WKWebView (PyObjC) | a topmost frameless window |
| Settings window | WKWebView (PyObjC) | `pywebview` (WebView2), same `web/settings/` page |
| Hotkeys | Carbon `RegisterEventHotKey` | Win32 `RegisterHotKey` |
| Audio compression | `afconvert` | `ffmpeg` |
| Packaging | `scripts/build_app.sh`, `.app` bundle | PyInstaller or similar, plus an installer |

Already portable: the processing pipeline, summarizing, the Word export, settings validation, prompts, the CLI and the MCP
server. Contributions toward Windows support are welcome.

Summaries come from the **Claude Code CLI** or the **Codex CLI**, using your own subscription. The app takes no API key of its
own. Transcription uses neither and works without them.

## License

Meeting Transcriber is free for noncommercial use under the
[PolyForm Noncommercial License 1.0.0](LICENSE.md). You may use, change and share it for any noncommercial purpose, as long
as copies keep the license (or its link) and the `Required Notice` line.

That license covers the code in this repository. The speech and speaker models, the libraries the app installs and
[pandoc](https://pandoc.org) keep their own licenses.
