# Changelog

Versions follow [semantic versioning](https://semver.org/): MAJOR.MINOR.PATCH. The version is set once, in
`pyproject.toml`; the control page header and `/api/status` show it. Newest first.

## 1.3.1 — 2026-12-04

- **Fix:** the QR code on the students' link screen was cut off, so phones could not scan it, whenever its box was
  smaller than the picture's fixed 370 px (screens about 720 px high or less, small windows). The code now scales to
  its box and has the standard white margin of 4 modules. Checked with a QR reader at six screen sizes, 390×844 to 1920×1080.

## 1.3.0 — 2026-12-04

- **Background server:** `./run.sh start | stop | status` (Mac, Linux) and `run.bat start | stop | status` (Windows).
  `start` runs the server without a window (messages in `captions.log`), waits until it answers and opens the control
  page in Chrome (else the default browser); on a Mac it keeps the computer awake while the server runs. `stop` saves
  the recording and transcript (Mac, Linux); on Windows it ends the server at once (transcript complete, recording
  playable up to its last 2 seconds). `./run.sh` / `run.bat` with no word work as
  before.

## 1.2.0 — 2026-12-04

- **Students' link screen** (`/join`): the control page button **📱 Show students' link** opens a window with a QR code
  and the address of the participants' page in big type, and a **Full screen** button (or double-click / F). It
  shows the internet link while it runs, else the room-network link, and says what to do when there is neither.
  This machine only, like the control page. New dependency: `segno` (pure-Python QR codes).
- **`RECORD_AUDIO=0`** in `.env` stops recording the sound; the `.txt` / `.srt` transcripts are still saved in
  `RECORD_DIR` (named `transcript-…`, the `.srt` still timed to the session). On by default. `RECORD_DIR=` (empty)
  still turns off both.

## 1.1.0 — 2026-12-02

- Control page defaults for the classroom screen: live, original only (translation stays for `/view`), 4 lines,
  no header, previous line kept. The window button is now "Open caption window", and "open as a tab" carries the
  chosen options from the start. A bare `/display` link without options is unchanged.
- Audio input: a USB input (mixer, USB microphone) is chosen by default when one is plugged in, also when it is
  plugged in after the page opened (while not listening). An input chosen by hand is kept.

## 1.0.0 — 2026-12-02

First numbered release: everything built from 20.11 to 02.12.2026 (before this the project stayed at 0.1.0).

- **Captions both ways:** each line's language is detected from its script; English is translated to Thai and
  Thai to English. Speech engines: Soniox (English + Thai), AssemblyAI (English), Google; translation:
  OpenRouter chat model or Google. Stub engines for tests without cloud keys.
- **Zoom closed captions** through Zoom's caption API (finished lines, in order, token never logged).
- **Room screen** (`/display`): text size, lines, alignment, previous line, background and text colour (chroma key),
  header on/off, show original + translation / translation only / original only (`?tr=0`), live style (words
  written as heard). The newest line always stays on screen.
- **Participants' page** (`/view`) for phones and laptops: Thai, English or both, live or finished lines, text size.
- **Internet link:** a Cloudflare quick tunnel from the control page; internet visitors get the caption pages only.
- **Translation on/off** switch on the control page.
- **Glossary upload** for a class or event (kept on that computer only), speech hints and terms kept in English.
- **Recording and transcripts:** a WAV per listening session, with `.txt` and `.srt` transcripts timed to it.
- Starters for macOS/Linux (`run.sh`) and Windows (`run.bat`); quiet terminal (`LOG_LEVEL=INFO` for more).
- The app version is shown in the control page header, in `/api/status` and when the server starts; the control
  page footer shows the version and © 2026 Nayot Kurukitkoson (MIT License).
