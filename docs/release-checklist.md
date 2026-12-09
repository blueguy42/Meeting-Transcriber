# Release checklist

The automated tests cover the logic, the Swift helper protocol and the window code. They cannot press the bar's buttons
with your real microphone, a real call and macOS's permission prompts, so do these steps by hand before a release.
They take about 10 minutes.

## Before

- [ ] `./scripts/check.sh` passes: the app is up to date with the Swift sources, the tests pass, and there are no known
      vulnerabilities.
- [ ] `./scripts/check.sh --gui` passes (windows appear on screen for about 2 minutes; don't use the Mac meanwhile).
- [ ] `./scripts/build_app.sh` finishes without errors and you open **MeetingTranscriber.app** from the project folder.
- [ ] If macOS asks for **Microphone** or **Screen Recording** again (it can after a rebuild), allow it and restart the app
      when asked.

## Recording

Play something with speech in another app (a video, or a call with someone) and speak yourself.

- [ ] **Ctrl + Option + R** starts a recording; the bar shows the timer.
- [ ] **Ctrl + Option + M** mutes your microphone, and again unmutes it. Say "muted test" while muted.
- [ ] **Ctrl + Option + N** mutes the other people, and again unmutes them, while the speech plays.
- [ ] Hover **Stop**, choose **Pause**, speak, then **Resume**: the transcript shows `(Recording paused)` and `(Recording resumed)`
      and nothing said in between.
- [ ] **Ctrl + Option + T** opens notes; type a line, press **⌘ T** to add the time, close the panel.
- [ ] **Ctrl + Option + S** takes a screenshot of an area; **Ctrl + Option + D** adds a document (a PDF or a `.docx`).
- [ ] Connect or unplug headphones (or switch microphone): a notice beside the bar names the new device, and recording
      continues.
- [ ] Stop with **Ctrl + Option + R**.

## After stopping

- [ ] Processing runs to the end and opens or offers the summary.
- [ ] The transcript has **your** lines and **the other people's** lines, at the right times.
- [ ] Nothing you said while muted is in the transcript; neither is what played while the other side was muted.
- [ ] Your notes, the screenshot and the document are in the meeting folder and were used in the summary.
- [ ] `summary.docx` opens in Word or Pages.
- [ ] The `recordings` folder has `mic.m4a` and `system.m4a` (the WAV files are gone after compression).
- [ ] **Read the summary before sharing it.** It was written by Claude from what other people said and from your
      documents, so its wording can be influenced by them.

## Stopping the app

- [ ] Start a second recording and press the **power button** at the bottom of the bar: the app asks first, then the bar
      leaves the screen and the meeting is saved (`meta.json` says `"complete": true`).
- [ ] Start the app again: no error message, and the quit meeting's folder is in your meetings folder (**⋮ More** opens it).
- [ ] `~/Library/Logs/MeetingTranscriber.log` has no `ERROR` or `Traceback` lines from this session.
