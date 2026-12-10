# Meeting Transcriber

**A small floating bar for your Mac that listens to your meetings and writes the notes for you.**

Press a shortcut to start recording. While the meeting runs you can grab a screenshot of a slide, type your own notes
and add documents (an agenda, a report, a spreadsheet) for background. When you stop, the app turns the conversation
into a written transcript (Indonesian and English) and asks Claude to write a tidy summary with the decisions and action
items. You get a Word document and a text file, ready to share.

<p align="center">
  <img src="docs/screenshots/bar-states.png" alt="The floating bar: idle, recording, muted, the More menu, and with notes, screenshots and documents" width="900">
</p>

| | |
|---|---|
| **Works on** | macOS 13 or newer, Apple Silicon (M1 or later). Windows is planned, not available yet |
| **Transcription** | Done on your own Mac with Whisper. Your audio never leaves your computer |
| **Summaries** | Written by Claude, using your own Claude subscription. No API key needed |
| **Cost** | Free app. Summaries use your existing Claude plan |

> **Privacy.** To write the summary, the app sends Claude the *transcript*, the *screenshots you took*, *your notes*
> and the *documents you added* (Claude only opens the ones it finds relevant). **Audio is never uploaded**, and reading
> text inside documents and pictures (OCR) happens on your Mac. If you turn off *Summarize automatically with Claude* in
> Settings, nothing is sent anywhere until you choose to summarize a meeting yourself.
> Please tell the people in your meeting that you are recording.

---

## Contents
1. [What you get](#what-you-get)
2. [Get started](#get-started)
3. [Everyday use](#everyday-use)
   · [The bar](#the-bar) · [Screenshots](#taking-screenshots) · [Notes](#taking-notes) · [Documents](#adding-documents) · [The list](#the-list-of-documents-and-screenshots) · [After you stop](#after-you-stop) · [Naming the speakers](#naming-the-speakers) · [Summary styles](#summary-styles)
4. [Where your files go](#where-your-files-go)
5. [Settings](#settings)
6. [Privacy and permissions](#privacy-and-permissions)
7. [Good to know](#good-to-know)
8. [Troubleshooting](#troubleshooting)
9. [For developers](#for-developers)
10. [Platform support](#platform-support)

### A few words used in this guide
- **Transcript**: the conversation written out as text, with times and who said what.
- **Summary**: the short write-up Claude makes from the transcript (decisions, action items, open questions…).
- **Summary style**: the set of instructions that tells Claude how to write the summary.
- **OCR** (*optical character recognition*): reading the text that is only a picture, such as a scanned page.
- **Shortcut** (or *hotkey*): a key combination that works in any app, such as **Ctrl + Option + R**.

---

## What you get

After every meeting, the app makes a folder containing:

- a **summary** (Word document and Markdown file) with the key decisions and action items,
- the **full transcript**, with timestamps and who said what ("Me", "Others", or "Others 1", "Others 2"… when it can tell people apart; and their real names, when the transcript shows them),
- the **screenshots** you took. Claude picks the useful ones (slides, charts, documents) and places them in the right spot,
- the **notes you typed** (`notes.txt`), which Claude also reads when writing the summary,
- the **documents you added**, copied into the folder and used by Claude as background.

```mermaid
flowchart LR
    A["<b>Record</b><br/>your mic + the other side's audio<br/>+ notes, screenshots, documents"]
    B["<b>Transcribe</b> (on your Mac)<br/>'Me' / 'Others' with timestamps"]
    C["<b>Summarize</b> (Claude)<br/>reads the transcript, your notes,<br/>the useful screenshots and documents"]
    D["<b>Word + Markdown summary</b><br/>folder renamed with the meeting title"]
    A --> B --> C --> D
```

---

## Get started

### What you need

> [!IMPORTANT]
> Do these **before** you install. The install step stops with an error if the command line tools or Python are missing.

| | You need | What it is for | How to get it |
|---|---|---|---|
| ✅ | **A Mac with Apple Silicon** (M1 or newer), **macOS 13 or later** | the speech model only runs on Apple Silicon | (Apple menu → *About This Mac* shows your chip and macOS version) |
| ✅ | **Apple's command line tools** | the installer builds the small system-audio helper with them | Open **Terminal** (press ⌘ Space, type "Terminal", press Return) and run `xcode-select --install`. Click *Install* in the window that appears and wait for it to finish. Needed once. |
| ✅ | **Python 3.11 or newer** | the app itself is written in Python (the Python that ships with macOS is too old) | `brew install python` (needs [Homebrew](https://brew.sh)), or download it from [python.org](https://www.python.org/downloads/macos/) |
| ➕ | **Claude Code** (the app or the command-line tool), signed in to your Claude account | writes the summaries. Without it you can still record and transcribe. If you have the Claude desktop app, Meeting Transcriber finds the copy bundled with it automatically. | install it from Anthropic's Claude Code page, then sign in once |
| 💾 | **About 3 GB of free space** | the speech model, downloaded the first time you transcribe, plus room for your recordings | |

✅ required · ➕ optional (only for summaries) · 💾 disk space

### Install
Open Terminal in this project folder (in Finder, right-click the folder → *New Terminal at Folder*) and run:

```bash
./scripts/build_app.sh
```

The script first checks your Mac (Apple Silicon, the command line tools, Python 3.11 or newer). If something is missing it stops
and tells you exactly what to install; do that and run it again. Otherwise it takes a few minutes the first time and creates
**MeetingTranscriber.app** in this folder. Drag it to Applications or
the Dock, then double-click it. A small control bar appears on the edge of your screen.

- The first transcription downloads the speech model (about 3 GB, one time only). Telling people apart downloads two small
  models (about 35 MB) the first time it is used. Every downloaded file is checked against its published checksum
  before it is used (the two speaker models against the exact versions the app was tuned on).
- The app is self-contained: it carries its own copy of the code and the packages it needs (about 1.5 GB), so you can move
  it anywhere and the project folder is only needed to build it again. It does use the Python it was built with (from
  Homebrew or python.org): keep that installed. If the app cannot start, it says so in a dialog; build it again to repair it.
- After changing the code, build the app again to use the change in the app (`./scripts/check.sh` reminds you).
- Rebuilding changes the app's signature, so macOS may ask for permissions again afterwards.

### Allow two permissions
The first time you open the app it explains what it needs, and macOS then asks for each permission:

<p align="center">
  <img src="docs/screenshots/permissions.png" alt="The amber permission button, its tooltip and the restart button" width="820">
</p>

| Permission | Why the app needs it |
|---|---|
| **Microphone** | to record your voice |
| **Screen & System Audio Recording** | to record the other participants' audio and to take screenshots (no video is recorded) |

- macOS asks only once. If you said no, an amber **⚠** button appears on the bar, just above **⋮ More**. Click it and the app
  asks again or opens the right page in System Settings.
- After you switch on *Screen & System Audio Recording*, that button becomes a **restart** button. Click it and the app
  restarts itself (macOS only applies this permission after a restart).
- Without microphone access the app won't record. Without screen access it records your microphone only and tells you.

---

## Everyday use

### The bar

Everything is controlled from a small bar on the edge of your screen. Hover a button to see its name and shortcut.

<p align="center">
  <img src="docs/screenshots/button-map.png" alt="Map of every button on the bar" width="640">
</p>

From top to bottom: the **record** button with a timer, the two **mute** buttons, four buttons for adding context while you
record (**notes, screenshot, add documents, and the list of documents and screenshots**; greyed out until you record), then **⋮ More**, **Hide** and **Quit**.

| I want to… | Do this |
|---|---|
| Start or stop a recording | The record button, or **Ctrl + Option + R**. Stopping also processes the meeting |
| Mute my microphone | The mic button, or **Ctrl + Option + M** |
| Mute the other people (system audio) | The speaker button, or **Ctrl + Option + N** |
| Take notes | The notes button, or **Ctrl + Option + T**. See [Taking notes](#taking-notes) |
| Take a screenshot | The camera button, or **Ctrl + Option + S**: the screen freezes and you choose the area. See [Taking screenshots](#taking-screenshots) |
| Add documents for context | The paperclip button, or **Ctrl + Option + D**. See [Adding documents](#adding-documents) |
| See, preview or delete what you added | The list button (two pages): a tab for documents, a tab for screenshots. See [The list](#the-list-of-documents-and-screenshots) |
| Pick how the summary is written | **⋮ → Summary style** |
| Switch groups of names and terms on or off | **⋮ → Names and terms** |
| Transcribe a meeting again (new model, language or names) | **⋮ → Process a meeting → Transcribe…**, then pick its folder |
| Name or rename the speakers of a past meeting | **⋮ → Process a meeting → Name speakers…**, then pick its folder |
| Summarize or re-summarize a past meeting | **⋮ → Process a meeting → Summarize…**, then pick its folder |
| Change settings | **⋮ → Settings…** (⌘ ,) |
| Open the folder with all meetings | **⋮ → Open meetings folder** |

Shortcuts work in any app and need no extra permission. You can change them all in Settings → Shortcuts. If another app
already uses a combination, you get a notification.

**Tooltips.** Hovering a button shows what it does, beside the bar. While you are not recording, the notes, screenshot and
documents tooltips say "(while recording)" and show no shortcut. The notes tooltip shows how many lines you have, and the
list button's tooltip how many things are in the list (or how many documents are read so far). Tooltips float above every popup.

<p align="center">
  <img src="docs/screenshots/tooltips.png" alt="Every tooltip: idle, recording, and other states" width="800">
</p>

**Muting.** Works any time, even before you start recording, and carries over to the next recording. A muted button gets a
red line across it. Muted audio is replaced with silence before it is saved, so it cannot be recovered. The transcript marks
the stretch as `(Me muted)` / `(Me unmuted)`.

**Switching devices.** If your microphone or your speakers change (AirPods connect, a headset is unplugged), whether you are recording or not, a
small notice appears beside the bar for 2 seconds, always in the same spot (level with the microphone button): **Mic: MacBook Pro Microphone**,
**System: USB-C Headphones**, or **Mic and System: AirPods Pro** when one headset takes over both. If the mic and the speakers
move to different devices within 2 seconds of each other, one notice has a line for each (**Mic: …** and **System: …**). A newer notice replaces the
one showing: the old one fades out as the new one fades in. Clicks go straight through it.

<p align="center">
  <img src="docs/screenshots/device-toast.png" alt="The device-changed notice for the microphone, the system audio and both, beside the bar" width="900">
</p>

**Pausing and cancelling.** While recording, rest the pointer on the **Stop** button. A small bar slides out of the toolbar's edge beside it (and slides back when you move away; its buttons respond once it has fully slid out) with two
buttons (there are no keyboard shortcuts for these, so they can't be hit by accident):

- **Pause** (it becomes **Resume**) is a real pause: nothing is recorded, and the paused time is not counted. The timer and
  ring turn amber and stand still, the mute and screenshot buttons are greyed, and the audio simply carries on after you resume,
  with no silence in between. Notes and documents still work. The transcript shows `(Recording paused)` and `(Recording resumed)`
  where it happened. Stopping while paused is fine.
- **Cancel recording** asks "Cancel this recording?" and, if you confirm, **deletes the meeting folder** (audio, notes,
  screenshots and documents) and starts no summary. Older meetings are never touched.

<p align="center">
  <img src="docs/screenshots/recording-controls.png" alt="Hovering Stop shows Pause and Cancel; the paused bar; the cancel question; what pause does to the audio" width="900">
</p>

**Move it.** Drag the bar by its grip or any empty part. A dashed preview shows which screen edge it will snap to. When
you let go, it glides there with the same soft bounce as hiding and showing (instantly with **Reduce motion** on). It
remembers where you left it. Menus and popups open on the side facing the middle of the screen.

**Hide it.** The arrow near the bottom collapses the bar into a slim tab that still shows the timer, progress and mute
state. Click the tab to bring the bar back, or drag it elsewhere.

<p align="center">
  <img src="docs/screenshots/hidden.png" alt="The collapsed tab on the left and right edges" width="600">
</p>

The bar does not just vanish. It closes up around its middle, with the buttons gathering there, and swipes into the
screen edge as the tab; clicking the tab does the reverse, swiping out and then opening up while the buttons spread out.
The two steps flow into each other, and each eases in, goes a little too far and settles back, like a soft bounce (about
a third of a second). It stays smooth while a meeting is being processed. If you click again while it is moving, it
turns around. If macOS has **Reduce motion** turned on (System Settings → Accessibility → Display), the change is
instant.

<p align="center">
  <img src="docs/screenshots/hidden-animation.png" alt="Hiding in five steps: the bar closes up, the buttons gather in the middle, it swipes into the edge as the tab; showing is the reverse; plus the rules for clicks, popups and Reduce motion" width="900">
</p>

**Open it.** When the app starts, the bar comes in the other way round: the small tab slides in from the edge, runs a
little past its place, and opens up into the bar on the same curve. A bar you left hidden just slides in as the tab. With
**Reduce motion** on it just appears.

<p align="center">
  <img src="docs/screenshots/open-animation.png" alt="Opening: the small tab slides in from the edge and opens up into the bar; a bar left hidden just slides in" width="900">
</p>

**Quit it.** The power button at the bottom quits the app (after asking, if you are recording or a meeting is still being
processed). The bar closes up into the same small tab as when you hide it, but away from the edge, draws back a little
and slides off the screen on the same curve; then the app ends. With **Reduce motion** on it just disappears.

<p align="center">
  <img src="docs/screenshots/quit-animation.png" alt="Quitting: the bar closes up into the small tab, draws back and leaves the screen; the hidden tab just leaves" width="900">
</p>

**Private by design.** The bar never takes the keyboard from the app you are in (so it never interrupts a call), and by
default it is kept out of your screenshots and screen shares. See [Privacy and permissions](#privacy-and-permissions).

### Taking screenshots

Press the camera button (or **Ctrl + Option + S** from any app) while recording. The screen under your mouse **freezes**
into a still picture, dimmed a little, so what you see is exactly what gets saved, even if a video keeps playing. Then:

1. **Choose what to capture.** Point at something and a **blue box** shows what a click would choose (a window, the menu bar, the
   Dock, and with Accessibility allowed, a button or panel inside one), with its size. **Click** to choose it. Or **drag** to draw any area you like: its edge is a solid white line and everything
   outside is dimmed. A small label shows the size in real screen pixels. **Return** before choosing anything takes the whole
   screen.
2. **Adjust it**: drag inside to move it, or pull a corner or any part of an edge to resize it (the pointer shows the matching
   resize arrow).
3. Click **✓** (bottom right, inside the frame) or press **Return** to take the screenshot; **✕** or **Esc** cancels and saves nothing.
   **⌘ A** selects the whole screen. Point at a button and it lights up (✕ turns red, ✓ a lighter blue) with a small label
   naming it and its key.

<p align="center">
  <img src="docs/screenshots/screenshot-select.png" alt="Choosing the screenshot area: frozen screen, white selection, cancel and screenshot buttons" width="900">
</p>

- Only the area you chose is saved, as `shots/shot_<seconds>.jpg`, scaled by *Settings → Recording → Screenshots → Screen
  resolution*. The screen flashes white, and the transcript gets a `(screenshot: …)` marker at the moment
  the screen froze.
- The blue boxes only show before you have chosen anything. Once an area exists (clicked or dragged) pointing elsewhere shows nothing.
- A box you chose by clicking is final: you can still move or resize it, but to pick a different box or area you cancel
  (**Esc** or **✕**) and take the screenshot again.
- **Boxes inside windows** (buttons, panels, toolbars) need *System Settings → Privacy & Security → Accessibility* to allow the
  app, and only work in apps that describe their parts to macOS (many web pages and some apps do not). Without it you still
  get whole windows, and dragging always works.
- If the area is too small to hold the two buttons, they sit just outside it, below or above.
- Changed your mind about one? Delete it in the **Screenshots** tab of [the list](#the-list-of-documents-and-screenshots): it
  never reaches the transcript or the summary.
- With several screens, the one under your mouse freezes. The bar and its popups close while you choose, and the choosing
  window is not visible to people you share your screen with.
- If the recording stops while you are choosing, the choice is cancelled.

### Taking notes

Press the notes button (or **Ctrl + Option + T** from any app) while recording. A small panel opens beside the bar with a
plain text box, and you can start typing right away. The meeting window you are in stays in front, so you can keep an eye
on the call. Press the shortcut again, or the × on the panel, to close it. Nothing is lost when you close it.

<p align="center">
  <img src="docs/screenshots/notes.png" alt="The notes button and the notes panel" width="900">
</p>

- Notes are saved to `notes.txt` in the meeting's folder, a normal text file you can open anywhere. Saving happens when you
  stop typing for **1 second**, when you close the panel and when the recording stops (and when you quit). The panel shows
  *Saved* or *Not saved yet*.
- **Add time** (or **⌘ T** inside the panel) puts the recording time, like `[12:34]`, at the cursor, so a note can be matched
  to the moment in the transcript. A time and the space after it behave as one piece: one Backspace or Delete removes both.
- The usual editing shortcuts work: **⌘ A** (select all), **⌘ C**, **⌘ X**, **⌘ V** (pastes plain text only) and **⌘ Z** (undo).
- A blue dot on the notes button tells you this meeting already has notes.
- **Resize the panel** with the small grip in its top corner (on the side away from the bar), or by pulling its whole top
  edge or outer side edge. Drag up and outwards: it grows upwards, up to the top of the bar, and sideways up to 1.5 times its
  original width. It never gets smaller than the original size. The size is remembered when you move the bar to the other
  edge and the next time you open the app.

<p align="center">
  <img src="docs/screenshots/notes-resize.png" alt="The notes panel at its original size, enlarged, and with the bar on the other side" width="900">
</p>

- **Claude reads your notes** together with the transcript, with every summary style (also your own), and makes sure what you
  wrote down is covered: decisions, names, numbers, action items and questions. The summary does not label things as "from
  your notes"; it is one document. Summarizing a meeting again uses its notes too.
- Notes that read like to-dos for you ("try…", "TODO") become action items. The times you type can be a few minutes off, so
  Claude matches each note to the right moment by what was said.
- Don't want that? Turn off *Use my notes when summarizing* in Settings → Summaries. Notes are still saved.

<p align="center">
  <img src="docs/screenshots/notes-summary.png" alt="notes.txt in the meeting folder and how the processing panel mentions it" width="900">
</p>

### Adding documents

Press the **paperclip** button (or **Ctrl + Option + D**) while recording to give Claude background for the summary: an
agenda, slides, a report, a spreadsheet, a photo of a whiteboard.

<p align="center">
  <img src="docs/screenshots/documents-add.png" alt="The two document buttons and the file chooser with the OCR box" width="900">
</p>

- The bar's popups close and a normal Mac file chooser opens. Pick **one or more files**: PDF, Word (`.docx`), PowerPoint
  (`.pptx`), Excel (`.xlsx`), text or Markdown, and images (PNG, JPEG, HEIC, TIFF…). Old `.doc`, `.ppt` and `.xls` files are not supported.
- Under the list is **Read text in images (OCR)**. It starts ticked and remembers your last choice. It is how the app reads
  scanned pages, screenshots inside a document, or a photo of a whiteboard. It uses Apple's text recognition **on your Mac**,
  which reads Indonesian and English well.
- The files are **copied into the meeting folder straight away** (your originals are never changed or moved). Their text is
  read at once; OCR carries on in the background, one file at a time, so recording is not slowed down.
- A different file with the same name is kept too, as `name (2).pdf`. Adding the very same file twice is skipped (you get a
  notification). A meeting can have up to **30 documents**, each up to **100 MB**; OCR reads up to 300 pages or pictures per file.
**How Claude uses them.** The documents are not pasted into the request. Claude gets a list with each document's name, type,
when it was added (for example `[03:12]`) and a short preview, and the transcript has a marker `(document added: …)` at the
moment each one was added. Claude then opens the ones that matter, by file path, to get names, terms, numbers and the agenda
right. It does not summarize the documents themselves. If you stop recording while files are still being read, the progress
panel shows a **Reading documents** step first and the summary waits for it. You can turn this off in Settings → Summaries.
Summarizing a meeting again uses its documents too.

<p align="center">
  <img src="docs/screenshots/documents-summary.png" alt="The documents folder, the processing panel and what Claude receives" width="900">
</p>

### The list of documents and screenshots

While you record, small numbers appear **under the list button**: your screenshots on the left (camera icon) and your
documents on the right (page icon). Each appears once there is something to count. The documents number is **blue** when every
document has been read, and **amber `2/3`** (read so far, out of all) while some are still being read or could not be read.

Click the button for the list. It opens beside the bar with two tabs, and reopens on the one you used last:

| | **Documents** | **Screenshots** |
|---|---|---|
| Each row shows | the file's type and name, when you added it, and its status (*Reading… 40%*, *Ready*, *No text found*, *Couldn't read*) | a thumbnail in the picture's own shape, *Screenshot at 12:34* (the same time as in the transcript) and its size |
| The button at the bottom | **Add documents…** | **Take screenshot** (greyed while the recording is paused) |
| The bin on a row deletes | the copy in the meeting folder, its text and its timestamp; your original is never touched | the picture |

- **Click a row to preview it** with the Mac's Quick Look (what **Space** does in Finder): PDF, Word, PowerPoint, Excel, text
  and pictures, also while a file is still being read. The list stays open: click another row to switch, and the same row,
  **Esc** or the window's close button to close. **Open with …** in its title bar hands the file to its app. The preview closes
  with the list, and like the bar it stays out of screenshots and screen shares unless you turned that on.
- The preview window is **shaped like the file**: a picture or screenshot's own shape; the first page of a PDF or Word file,
  the slide of a PowerPoint, the page the first Excel sheet is set to print on (upright A4 if it does not say); a landscape
  window for text and Markdown. Something very tall or very flat gets a margin, so the title bar still fits.
- **Pictures, screenshots and text files can be zoomed and given any shape.** Drag the window's edge or corner to make it
  wider, taller or squarer (a PDF, Word, PowerPoint or Excel preview keeps its page's shape). Zoom with a pinch or a double
  tap on the trackpad, **⌘ +**, **⌘ −** and **⌘ 0** (back to where it began), or the **−** and **+** buttons in the title
  bar. A picture fits the window until you zoom it; text wraps at the window's edge. PDF and Office previews are Quick
  Look's own view, so they use whatever zoom it has.
- Deleting happens at once, with no questions.
- **Take screenshot** closes the list while you choose the area, then brings it back with the new picture marked (or unchanged,
  if you cancel). **Add documents…** brings the list back too, scrolled to the new files.
- The list never grows taller than the bar: with many rows they scroll, and the tabs and bottom button stay put.

<p align="center">
  <img src="docs/screenshots/documents-list.png" alt="The Documents tab: reading, delete, empty, many documents, bar on the right" width="1000">
</p>
<p align="center">
  <img src="docs/screenshots/documents-screenshots.png" alt="The Screenshots tab: the list, a new screenshot marked, delete, empty, paused, many screenshots" width="1000">
</p>
<p align="center">
  <img src="docs/screenshots/documents-preview.png" alt="Clicking a document or a screenshot opens its preview beside the list" width="900">
</p>

### After you stop

The record button turns into a progress ring and a panel lists the steps. *Transcribing* has parts of its own: your
microphone, the system audio (the other side), and, if you left it on in Settings, **Speakers**, where the app works out who
said what among the other people. Then come summarizing (it says what it uses, for example *with your notes (4 lines) and 3
documents*) and saving. When it is done you get **Summary** and **Folder** buttons. If something goes wrong, the panel says why.

**The percentage follows the time.** Each step gets a part of it according to how long it should take for this meeting: a long
meeting spends most of it transcribing, a short one mostly on Claude. A run that only names the speakers or only summarizes uses
the whole 0–100% for that. Claude does not report how far it is, so during its steps the number climbs with the clock and waits
just before the end of the step if it takes longer than usual. It is an estimate, not a countdown.

**One tab per meeting.** The processing panel is a stack of tabs, newest on top: a status icon, the meeting's name, what it is doing
("Transcribing · 62%", "Waiting…", "Done · 15:42") and small icon buttons on the right. Click a tab to open it and see its steps
(click it again to close it; only one is open at a time, and none is fine). The meeting being processed opens by itself until you open
or close a tab yourself. **×** only hides the panel: no button removes a tab except **Dismiss** (finished ones also go after 10
minutes), and the panel disappears for good only when no tab is left. The record button's ring always shows the most relevant tab (running, waiting, paused, else the latest: Done, Failed or Cancelled) and opens the
panel, so no tab is ever out of reach, even if the only meeting left was cancelled. The panel is never taller than the toolbar: with more tabs than fit, they scroll. Hover an icon for its name; rest the pointer on a tab for a moment and a hint shows the meeting's whole title (the row cuts long ones short) and when it was recorded.

| Meeting is… | Icon buttons |
|---|---|
| running | Pause, Cancel |
| paused | Resume, Cancel |
| waiting | Cancel |
| done | Open summary, Show folder, Dismiss (opening keeps the tab) |
| failed | Process again, Show folder, Dismiss |
| cancelled | Process again, Dismiss |

<p align="center">
  <img src="docs/screenshots/processing-tabs.png" alt="The processing panel as one tab per meeting: collapsed and open tabs, the icon buttons by state, and scrolling" width="900">
</p>

**Pause or cancel processing.** Pause stops the current step within a second or two and shows **Paused at <step>**; **Resume** carries on, and a paused
meeting does not hold up the next one. Transcribing keeps its place (it continues from the last speech burst); telling speakers
apart, naming the speakers and summarizing start their step again (the transcript is kept). **Cancel** asks first, because the current step's progress is
lost; the recording is always kept, and the cancelled row offers **Process again** or **Dismiss**. Saving the files can't be stopped,
it just finishes. A paused meeting is forgotten if you quit the app (the recording stays).

<p align="center">
  <img src="docs/screenshots/processing-controls.png" alt="The Cancel confirmation, and what Pause, Resume and Cancel do at each step" width="900">
</p>

You can start a new recording right away; a blue badge counts the tabs in the processing panel, and they are handled **one
at a time**. The panel also shows meetings you re-process from the menu (**Process a meeting → Transcribe…** has no "Recorded" step).

The very first time (or if a half-finished download is found), the app first checks that the speech model is on your Mac and
downloads it if not. The panel shows a **Downloading model** line with how many MB have arrived, and transcribing starts when it
is done. If nothing arrives for 5 minutes you are told to check your internet connection.

<p align="center">
  <img src="docs/screenshots/processing-queue.png" alt="What an open tab shows: two meetings in the queue, transcribing an existing meeting, summarizing an existing meeting, downloading the speech model, a failed meeting" width="900">
</p>

### Naming the speakers

The app tells the other people on a call apart by their voices, but a voice has no name: the transcript says "Others 1",
"Others 2"… (or "Others A", "Others I", as you set in Settings). So that you can tell who is who, two things help.

**Claude names the ones it has proof for.** Right after transcribing, Claude reads the transcript (text only, no audio) and names a
speaker only when the transcript itself shows the name: someone introduces themselves ("Budi here"), is addressed and answers ("Dina,
over to you"), or says their name in a roll call. Names you already gave the app (*Names and terms*, your notes, the meeting
title) help it choose between similar spellings, but are never proof on their own. Anyone it cannot prove stays "Others 3". It never
renames "Me", and never gives two people the same name. The proof for each name is kept in the meeting's `speakers.json` (it is not shown in the panel).

<p align="center">
  <img src="docs/screenshots/speakers-naming.png" alt="Claude reads the transcript and names the speakers it has proof for; the rules it follows" width="900">
</p>

**You can fix or fill in a name.** Open the finished meeting's tab in the processing panel and open **Speakers**. Each other
person has a **play button** that plays a sample of their voice from the recording, and a **⌄** that folds the person open to hear *every* line they said, not just a few:

- **Sample n/N** with **‹ ›** to move between samples, and the words of the line in full. The link under it chooses the order: *Clearest* (lines where nobody else is talking, then the
  longest ones, so a voice is easiest to recognise) or *Chronological*. Choosing keeps you on the sample you are on.
- A **strip of the meeting**, above the words, with one tick per sample (green: only this voice; amber: someone else talks too). Click it to jump to the nearest sample.
- A **player** with a play/pause button and the **sound of the sample** drawn as a waveform that fills in as it plays; click the waveform to jump within the sample.
  **‹ 3s** and **3s ›** (up to three times each) widen the clip when a sample starts too abruptly. This plays the whole recording, so other voices may be heard.
- **All**: a folded list of every line with its time and first words, and a **Auto-play** switch that plays the next sample when one ends.
- While a person is open the keyboard works: **← →** other sample, **Space** play or pause, **↑ ↓** other person, **Return** name this voice, **Esc** close. (Opening a person gives
  the panel the keyboard, without bringing the app to the front.)

<p align="center">
  <img src="docs/screenshots/speakers-listen.png" alt="A person's samples: the collapsed row, an open person with the player, waveform, strip and list of all samples, the order menu, and the keyboard shortcuts" width="900">
</p>

Click the name (or *Who is this?*, or **Name…**) to type one; the box offers the people Claude saw mentioned in the transcript, and names already used in that
meeting. Only one person is open at a time, and closing a person (or the tab) stops the sound. The transcript is rewritten at once, your choice is marked as yours and is never changed by a later run, and the summary
offers an **Update summary** button because it was written with the old names. A meeting stays in the panel for ten minutes after it
finishes; for any other one use **⋮ → Process a meeting → Name speakers…**.

<p align="center">
  <img src="docs/screenshots/speakers-rename.png" alt="The Speakers row in a finished meeting's tab: collapsed, open, listening to a sample, the name dialog, saved, and updating the summary" width="900">
</p>

- Switch the Claude step off with **Settings → Transcription → Speakers → Find names automatically**. It needs Claude Code and
  *Tell their voices apart* to be on; without them the speakers simply stay "Others N".
- If the recording was deleted, the play buttons are dimmed; the written line stays.
- The names are written into `transcript.md`, so the summary, the Word file and the MCP tools all use them. The meeting folder also keeps `speakers.json`:
  which voice every line came from (so giving two voices the same name can be undone) and the history of the names (every proof Claude offered,
  which names it was not allowed to use and why, and each change you made).

### Summary styles

A **summary style** is simply a set of instructions for Claude. Two come built in:
- **default**: overview, decisions, action items, open questions, discussion points and what was on screen. Decisions say how
  firm they were (*decided*, *leaning*, *proposed*); action items are a table (owner, task, due, status, time) with relative
  dates like "Friday" turned into real dates. Names are taken from what is visible on screen, and anything unclear in the
  recording is marked instead of guessed.
- **action-items-only**: just the decisions and a table of action items.

You can edit a style, create your own, rename or delete your own, or reset a built-in one in **Settings → Summary styles**.
Summarizing a past meeting again with another style (or to retry after an error) works any time, even after restarting the
app. Your notes and documents are added for every style, so you never have to mention them in a style.

---

## Where your files go

Each meeting gets its own folder inside `~/Documents/Meetings` (changeable in Settings):

```
2026-10-07_1030 - Marketing Budget Review/
├── summary.docx            Word version of the summary, with the used screenshots embedded
├── summary-<style>.md      the summary as text, one file per style (e.g. summary-default.md)
├── transcript.md           the full transcript, with timestamps and screenshot markers
├── notes.txt               the notes you typed (only if you took notes)
├── speakers.json           the speakers: which voice each line came from, and the history of their names
├── documents/              the documents you added (only if you added some)
│   ├── Anggaran-Q4.pdf     the copy of each file
│   ├── documents.json      what was added, and when
│   └── extracted/          the text read from each file, for Claude
├── shots/                  every screenshot you took
├── recordings/             the audio (your mic and the other participants)
└── meta.json               timing information the app needs
```

- The folder name starts as the date and time. After the first summary, the **meeting title** is added. Summarizing again
  never renames it.
- Audio is first saved as WAV (safe even if the app crashes), then shrunk to about 30 MB per hour once the transcript is
  saved and the smaller file is checked.
- **Google Docs:** upload `summary.docx` to Google Drive and open it with Google Docs. Images are kept.
- Older meetings may have `transcript/transcript.md` and the audio files next to `meta.json`. They keep working.

---

## Settings

Open **Settings…** from the ⋮ menu (or ⌘ ,). Everything is checked before it is saved, and takes effect without a restart (from the next
recording, transcript or summary where it concerns one). The one exception is **Start muted**, which is read when the app opens: after
you save it, the window offers **Restart now**. If a meeting is still being processed, restarting asks first.

### Recording

<p align="center">
  <img src="docs/screenshots/settings_recording.png" alt="Settings: Recording tab" width="560">
</p>

| Setting | What it does | Default |
|---|---|---|
| Meetings → Folder | Where meetings are saved, one folder per meeting | `~/Documents/Meetings` |
| Meetings → Audio files | AAC (smallest, ~30 MB/hour), FLAC (lossless, ~110 MB/hour) or keep the WAV (~230 MB/hour) | AAC |
| When the app opens → Start muted | Start with the microphone and/or system audio muted | both off |
| Screenshots → Size | How sharp the saved area is: a share of your screen's real resolution, shown as pixel sizes for your main display | 50% |
| Floating bar → Screen sharing | Show the bar in screenshots and screen shares | off |

### Transcription

<p align="center">
  <img src="docs/screenshots/settings_transcription.png" alt="Settings: Transcription tab" width="560">
</p>

| Setting | What it does | Default |
|---|---|---|
| Speech → Language | Detects Indonesian or English as people speak, or forces one | automatic |
| Speech → Quality | "Best" (Large v3) is the most accurate; "Faster" (turbo) is about 4× faster but slightly less accurate | best |
| Names and terms | Words to spell correctly, in groups (see below) | none |
| Speakers → Other people | Tells the other people apart by voice (Others 1, Others 2…; the hint follows your labels below). Runs on your Mac | on |
| Speakers → Names | Claude reads the transcript and names the people it finds proof for (text only; needs Claude Code) | on |
| Speakers → How many | Worked out from each meeting. Only set it if the app still merges or splits someone | automatic |
| Transcript labels → You | The label on what you say, from your own microphone (put your name here if you like) | Me |
| Transcript labels → Everyone else | The word for people whose name is not known yet (must differ from yours), and how they are counted: 1, 2, 3, or A, B, C, or I, II, III. Counts for new transcripts; meetings you already have keep their labels until you transcribe them again | Others · 1, 2, 3 |

**Names and terms** are the people, products and jargon you want spelled right. Make a group for each team, client or project
(**+ New group**), add its words, and tick the groups that fit your meetings. You can also tick them from the bar with **⋮ → Names and
terms**. The ticked words go to the speech model and to Claude. The speech model only takes a short hint (about 600 characters); if
you tick more than fits, the window says how many words it cannot use (Claude still gets them all). A list from an earlier version
appears as a group called *My words*.

### Summaries

<p align="center">
  <img src="docs/screenshots/settings_summaries.png" alt="Settings: Summaries tab" width="560">
</p>

| Setting | What it does | Default |
|---|---|---|
| Summary → After recording | Summarize automatically with Claude. If off, the app only transcribes | on |
| Summary → Word file | Also save each summary as `.docx` | on |
| Summary → Style | The style used for summaries | default |
| What Claude reads → My meeting notes | Send the notes you took to Claude with the transcript (the transcript and screenshots are always sent) | on |
| What Claude reads → Documents I add | Give Claude the documents you added (a list with previews; it opens the ones that matter) | on |
| What Claude reads → Read text inside images | Whether the file chooser's *Read text in images (OCR)* box starts ticked. Greyed out while documents are off | on |
| Claude → Claude Code | Where the `claude` command is. Found automatically; **Choose another…** to point at a different one | automatic |
| Claude → Model | Claude Code's default (shown by name), or one of the models your own Claude Code lists. The app asks it each time you open Settings (a second or two, without sending anything to a model), so updating Claude Code brings new models here | default |

### Summary styles and Shortcuts

**Summary styles** is where you edit, create, rename or delete styles (a built-in style can be reset; your own can be renamed
or deleted). **Shortcuts** holds the six global shortcuts (record, mute microphone, mute system audio, notes, screenshot, add
documents) and the one used inside the notes panel (insert the time). Click a box and press the combination you want; it
needs at least one modifier key, and the global ones must all differ.

<p align="center">
  <img src="docs/screenshots/settings_styles.png" alt="Settings: Summary styles tab, a built-in style" width="400">
  <img src="docs/screenshots/settings_styles_custom.png" alt="Settings: your own style, with the New style dialog" width="400">
</p>
<p align="center">
  <img src="docs/screenshots/settings_shortcuts.png" alt="Settings: Shortcuts tab" width="560">
</p>

**Reset to defaults…** restores the original settings and keeps your old file as `config.toml.bak`.

Settings are stored in `~/Library/Application Support/MeetingTranscriber/config.toml`. You can edit that file by hand too
(see [`config.example.toml`](src/meeting_transcriber/resources/config.example.toml)); the app keeps your comments when it saves. If the file has a typo, you get
a notification and the previous settings stay in effect.

---

## Privacy and permissions

- **What leaves your Mac:** only what Claude needs for the summary: the transcript, the screenshots you took, your notes
  and the documents Claude opens. Audio never does. Nothing is sent if automatic summaries are off, until you ask for one.
- **The bar in screenshots and screen shares.** By default the bar is hidden from screenshots, screen recordings and screen
  shares, and from the app's own screenshots, but you still see and use it. To show it there, turn on *Settings → Recording →
  Floating bar → Show the bar in screenshots and screen shares*. It applies right away.

<p align="center">
  <img src="docs/screenshots/capture.png" alt="The screen-sharing setting, off and on, and what others see" width="620">
</p>

- **Dialogs and notifications.** The app asks before it does something you can't easily undo, and tells you about results
  with normal macOS notifications. The first one makes macOS ask whether Meeting Transcriber may show notifications;
  you can change that later in System Settings > Notifications. Start the app from Finder, the Dock or `open`: started by
  running the program inside it directly, macOS refuses its notifications without asking. (Run from a terminal instead of
  the app, notifications only go to the log.)

<p align="center">
  <img src="docs/screenshots/dialogs.png" alt="The welcome dialog, the quit and restart questions, a refused permission, and notifications" width="900">
</p>

---

## Good to know

- **Very long meetings:** the whole transcript and all screenshots go to Claude in one request. The app sets no limit of its
  own (only a 30-minute timeout), but Claude's limits apply. A very long meeting or dozens of screenshots can make the summary
  fail. Your transcript and audio are already saved, so retry with **⋮ → Process a meeting → Summarize…**.
- **Microphone:** the app uses whichever microphone macOS has selected. If you switch mid-meeting (AirPods connect, a mic is
  unplugged), it follows the new default within a few seconds and fills the gap with silence. With no microphone available it keeps retrying.
- **Other participants:** the app records everything your Mac plays, from all apps mixed, whatever speakers or headphones you use.
- **Telling people apart** is by voice only, so it can't know names and it makes mistakes: two similar voices may be merged,
  one person with a varying tone may be split, and a short remark can land on the wrong person. If the count looks wrong, set
  *Number of people* under Settings → Transcription → Speakers.
- **Echo:** without headphones your mic also hears the speakers. The app drops most of this, even when the mic and the call drift apart by a second over a long
  meeting (USB and Bluetooth devices do), but headphones give cleaner results. Where you talk over the call, your own speech is kept.
- **Accuracy:** language is detected for each burst of speech, so a switch mid-sentence can garble a few words, and very
  short or quiet words are sometimes misheard. Add names to *Names and terms* to help; words from the meeting folder's title
  (after the " - ") are added automatically.
- **Made-up text:** Whisper sometimes invents "Terima kasih." or "Thank you." out of silence. Such segments are dropped, so a
  real, very quiet one-word "thank you" could occasionally go missing.
- **Reading pictures (OCR)** works well on clean scans and screenshots, in Indonesian and English. It cannot read very
  blurry or very low-resolution pictures. Documents that are only pictures need the OCR box ticked.
- **Stopping** can make the bar pause for a few seconds while the audio is closed.
- **Not yet tested** on a long real call with live system audio, hotkeys and microphone together.

---

## Troubleshooting

| Problem | What to do |
|---|---|
| "Downloading model" stays at the same number of MB | The app stops after 5 minutes without progress and says so. Check your internet connection, delete the model folder it names (under `~/.cache/huggingface`), and transcribe again |
| The bar does not appear after launch | Read `~/Library/Logs/MeetingTranscriber.log` |
| "Claude Code CLI not found" | Install Claude Code, or set its path under Settings → Summaries → Claude |
| The notes, screenshot or document buttons are greyed out | They only work while recording. Start a recording first |
| A document says *No text found* | It is probably scanned or all pictures: add it again with *Read text in images (OCR)* ticked. Very blurry or low-resolution pictures cannot be read |
| A document was not added | A notification says why: already added, too big (over 100 MB), not a supported kind of file, or the limit of 30 documents |
| No small boxes to click when pointing at buttons | Allow the app in System Settings → Privacy & Security → Accessibility (optional; whole windows and dragging work without it) |
| *The microphone didn't shut down* | A rare macOS audio hiccup. The recording is still saved (or deleted, if you cancelled). Quit the app and open it again before the next one |
| Screenshot error about Screen Recording | Allow the app in System Settings → Privacy & Security, then restart it |
| A meeting failed to process or summarize | **⋮ → Process a meeting → Summarize…**, or use the command line below |
| The summary fails on a very long meeting | See "Very long meetings" above |
| Other participants are silent in the transcript | The transcript starts with a ⚠ warning when a track was silent (stretches you muted yourself don't count). Check the Screen & System Audio Recording permission |

---

## For developers

### Dependencies

| Part | What it uses |
|---|---|
| Language | Python 3.11+, plus Swift (command line tools) for two small helpers |
| Transcription | [`mlx-whisper`](https://github.com/ml-explore/mlx-examples) (Apple Silicon), `numpy` |
| Speaker separation | `sherpa-onnx` (pyannote segmentation + 3D-Speaker embeddings, on CPU) |
| Documents and OCR | `pyobjc-framework-Vision` (Apple Vision text recognition), PDFKit through `pyobjc-framework-Quartz` (PDF text and page rendering), `python-pptx`, `openpyxl`; Word files go through pandoc (`pypandoc_binary`) |
| Audio capture | `sounddevice` (mic), the `sck-audio` Swift helper (ScreenCaptureKit, system audio) |
| macOS integration | `pyobjc-framework-Quartz`, `-WebKit`, `-AVFoundation`, `-Vision`; `Pillow` for screenshots |
| Word export | `pypandoc_binary` (bundles pandoc) |
| MCP server | `mcp` |
| Summaries | the Claude Code CLI (`claude -p`), not a Python package |

Python packages are listed in [`pyproject.toml`](pyproject.toml).

The Whisper model is fetched from Hugging Face the first time. `transcription.models.ensure_model` checks that the weights file is present and not empty (an
interrupted download used to make transcribing hang), downloads it with progress shown in the panel, and gives up after 5 minutes
without new bytes. Downloads use plain HTTP (`HF_HUB_DISABLE_XET=1`, set in `meeting_transcriber/log.py`) because they resume reliably.

### Build and test
`scripts/build_app.sh` builds the `sck-audio` Swift helper, creates `.venv` and installs the project there for development and
the command line (`pip install -e .`), compiles a small native launcher, gives the app a Python environment of its own
(`Contents/Resources/venv`, a normal install of the project with the versions in `constraints-macos.txt`), ad-hoc code-signs
it and registers the icon. It is not signed with a Developer ID or notarized, on purpose: each person builds the app on their
own Mac. That is worth doing only once a ready-made app is shared, together with copying Python into the bundle. The app is assembled next to the old one and only replaces it once it is complete. The launcher
starts `Contents/Resources/venv/bin/python -m meeting_transcriber`, so macOS attributes permissions to the app instead of to
Terminal or a bare Python binary. Notifications are shown by the launcher too (with `UNUserNotificationCenter`, under the
app's name and icon): the Python app runs as Python.app, so it hands each one to the launcher as a JSON line on its stdout,
and everything else written there goes to the log. If that Python is missing or stops while starting, it shows a dialog and writes the reason to
the log. The app runs the helper in its own bundle. From a checkout the helper built in `native/sck-audio` is used, or the one
`MT_HELPER` names; the app ignores `MT_HELPER`. The prompts, icon and config template are package data
(`src/meeting_transcriber/resources/`), so a wheel has them too. Logs go to `~/Library/Logs/MeetingTranscriber.log` (every line has a timestamp, level and source; the file rotates to `.log.1` at 5 MB).

Run the checks with `./scripts/check.sh`: it makes sure the built app is up to date with the Swift sources (and notes
when the app still runs older Python code than this folder), runs the tests
(about 20 seconds, no windows open), runs the `sck-audio` helper's Swift tests (`swift test` in `native/sck-audio`) and scans the installed packages for known vulnerabilities (needs `pip-audit`:
`.venv/bin/python -m pip install pip-audit`). `./scripts/check.sh --gui` also runs the tests that drive real windows and
WebKit views (about 2 minutes; windows appear on screen, so leave the Mac alone meanwhile, and unlocked: with the screen
locked nothing is drawn and they wait). To run only the tests:
`.venv/bin/python -m unittest discover -s tests` (add `MT_GUI_TESTS=1` for the window tests). The OCR tests need macOS and
skip themselves elsewhere. GitHub Actions runs the same fast checks on every push to `main` and on pull requests, with the
dependency versions pinned in `constraints-macos.txt`; it also installs the wheel in a fresh environment and starts the
command line, and builds the app and starts its Python from a moved copy. Before a release, also go through
[docs/release-checklist.md](docs/release-checklist.md).

### How the interface works
- The app is an `NSApplication` with no Dock icon and no menu bar item. Everything is the **floating bar** (`meeting_transcriber/bar/`):
  a non-activating `NSPanel` hosting `meeting_transcriber/web/overlay/` in a `WKWebView`. The tooltip, More menu, processing panel and
  list of documents and screenshots are four more panels (`meeting_transcriber/web/popup/`), and the notes panel (`meeting_transcriber/web/notes/`) is the one that can take
  the keyboard (key-capable but non-activating, so the meeting app stays in front).
- Pages talk to Python through a `WKScriptMessageHandler` (no web server, no open port). The app pushes state to the pages as
  JSON. Because these panels are never the active window, WebKit does not report the mouse, so Python reads the pointer
  position (global and local mouse monitors, plus a 60 Hz poll while it is over a panel), tells the pages what is hovered and
  sets the pointing-hand cursor itself. Lists are updated in place, never redrawn under the pointer, so clicks are not lost.
- The list's preview (`meeting_transcriber/bar/preview.py`) is the app's own non-activating panel holding Quick Look's `QLPreviewView`, rather than
  the shared `QLPreviewPanel`, so it opens without taking the front from the meeting app and can be hidden from screenshots like the other panels.
  `bar/shape.py` reads each file's width-to-height ratio, which sizes the window.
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
| `claude_path`, `claude_model` | auto, Claude Code's default | |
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
| `bar/`, `web/overlay/`, `web/popup/` | the floating bar (`bar.py`: placement, dragging, the pointer) and one class per popup beside it (all based on `popup.py`): `tips`, `toast`, `menu`, `stop_menu`, `status` (processing tabs), `notes`, `docs` (the list; `preview.py` is its Quick Look window, shaped by `shape.py`); `morph.py` animates opening, hiding, showing, the glide after a drag and leaving on quit (the poses and timing, without AppKit, are `motion.py`); `host.py` is what the bar needs from the app; `surfaces.py` holds the window and web-view classes |
| `meetings/` | `meeting.py` (`Meeting`: the one place that knows what a meeting folder holds and what each file is called), `speakers.py` (the other speakers' names: written into `transcript.md`, samples to listen to), `waveform.py` (the shape of a sample's sound), `speaker_store.py` (`speakers.json` and the conversion of the older files), then what is in it: `notes.py` (`notes.txt`; panel in `web/notes.html`), `documents.py` (the background reader; the rest of the app reaches the other two through it), `document_store.py` (the manifest, adding and deleting), `document_readers.py` (the text of each kind of file), `ocr.py` (text in pictures, through the platform), `audio.py` (the recorded tracks and shrinking them after transcribing) |
| `recording/` | `recorder.py` (the recording session: folder, clock, pause, mute, `meta.json`, screenshots), `mic.py` (the microphone track: `mic.wav`, following the default input), `system_audio.py` (the system-audio track: the helper, its output, output device changes), `clock.py` (recording time without pauses), `wavtools.py`, `device_events.py`, `device_toast.py` and `device_watcher.py` (device changes, the toast wording, and noticing a switch when nothing is recording), `screen.py`, `screenshot.py` (choosing the area; its geometry is `selection.py`), `snap.py` (boxes to snap to), `flash.py` |
| `transcription/` | `transcribe.py` (the whole flow), `models.py` (`ensure_model`: checks the model is complete, downloads it with progress), `analysis.py` (speech and echo detection), `engine.py` (the speech-to-text engine behind an interface: mlx-whisper today; a paused transcription continues only with the same engine and model), `decoding.py` (languages, hallucination filters, the burst loop), `checkpoint.py` (resume after pause), `segments.py` (merging, labels, markers), `diarize.py` (telling the other people apart, sherpa-onnx; `diarize_worker.py` is the process its models run in) |
| `processing/` | `pipeline.py` (the processing flow), `jobs.py` (the meetings being processed: their states, and what each progress event means for their steps; listeners can subscribe to the events), `estimate.py` (how long each part should take) |
| `core/` | what every part may use, importing nothing of the app: `progress.py` (the progress events: each carries its text, and whether it may be interrupted or must not be cancelled), `control.py` (pausing and cancelling; `Stopped` is raised from the progress reports), `ui_contract.py` (every message the pages post and the shape of what each page is sent; `tests/test_ui_contract.py` checks the pages against it), `fileio.py` (atomic writes), `throttle.py`, `timestamps.py`, `wav.py`, `paths.py`, `errors.py`, `claude_errors.py` |
| `platforms/` | what differs per operating system, behind small interfaces (`interfaces.py`): running Claude Code as a process tree and lowering a thread's or process's priority, audio compression, the default audio devices, system-audio capture, opening files and the permission settings, text recognition, PDF pages, the pointer and screen grabs. `current()` picks the implementations once (`macos.py`, with `coreaudio.py`, and `quartz.py` for Vision, PDFKit and Quartz); a system without one says so when it is used. `helper_protocol.py` is the line protocol of the system-audio helper |
| `summary/` | `summarize.py` (the Claude summary), `name_speakers.py` (Claude names the speakers from the transcript, and checks its answer), `docx_export.py` (Word export) |
| `settings/` | `model.py` (`Settings`: every setting, typed, with its default; the names are the keys of `config.toml`), `config.py` (reading and writing `config.toml`, and paths), `api.py` (validation and the settings window's operations), `claude_models.py` (asks Claude Code which models it has: its stream-json `initialize` request, the one the Agent SDK uses), `rules.py` (what each setting accepts) |
| `web/` | the pages shown in the bar's panels and the Settings window. One folder per page (`overlay`, `popup`, `notes`, `settings`): `<name>.html` with its `.css` and `.js` files beside it, in the order the page lists them (`popup` has one pair per popup: `tip`, `toast`, `ctl`, `menu`, `status`, `docs`); `shared/` holds what every page uses; `__init__.py` writes a page's files into its HTML so the web view can load it |
| `desktop/` | macOS glue: `macos.py` (main thread, dialogs, notifications handed to the launcher, Dock), `player.py` (plays a sample of a voice), `hotkeys.py` (global hotkeys), `permissions.py` |
| `integrations/mcp_server.py`, `cli.py`, `log.py` | MCP server for Claude Desktop, command line, logging |
| `resources/` | built-in summary styles (`prompts/`), the app icon (`icons/`), `config.example.toml` (package data, read through `core/paths.py`) |
| `native/sck-audio/`, `native/launcher/` | Swift helpers: system-audio capture, app launcher (outside the package) |
| `scripts/build_app.sh`, `pyproject.toml` | builds the `.app`; dependencies and the installable package |
| `docs/screenshots/` | the design mockups used in this README |
| `tests/` | unit tests |

---

## Platform support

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

Summaries come only from the **Claude Code CLI**, using your own Claude subscription. There is no API key and no other AI
provider. Transcription does not use Claude and works without it.
