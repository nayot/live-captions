# CLAUDE.md — live-captions

Live English ↔ Thai captions: room audio → speech-to-text → translation → Zoom closed captions
(third-party caption API) + a second-screen display page. See `PLAN.md` for scope, phases and open decisions.

## Rules for this repo (public)

- **This repo is public.** Never commit secrets, Zoom caption tokens/URLs, meeting IDs or passcodes,
  cloud credentials, email addresses, or names of event staff. Config that holds any of these goes in
  `.env` (git-ignored); keep `.env.example` with placeholders only.
- The Zoom caption URL/token is passed at runtime (control page or `ZOOM_CC_URL`) and must never be
  logged or written to disk. Mask it in any log line (`…token=****`).
- Keep it cross-platform: Python (run with `uv`) + Chrome. No native audio dependencies; audio is
  captured in the browser and streamed to the local server.
- STT and translation sit behind small interfaces (`engines/`), with a stub engine so the whole path
  can be tested without cloud billing.
- Thai text: UTF-8 everywhere; display font Sarabun (Google Fonts) with a system Thai fallback.

## Layout

```
app/            FastAPI server: websocket audio in, broadcaster, Zoom poster, tunnel.py (Cloudflare quick tunnel)
app/engines/    base.py (interfaces, detect_lang), stub.py, assemblyai.py (STT, English only), soniox.py (STT, EN+TH), openrouter.py (translation), google.py (both)
app/static/     control.html (/), display.html (/display, room screen), view.html (/view, participants' own page)
config/         glossary.yaml, settings
scripts/        zoom_probe.py (one-off caption API test)
```

## Run

```
cp .env.example .env            # stub engines by default (no cloud needed)
uv sync                         # add --extra google for the Google engines
uv run python -m app            # http://localhost:8765  (control)  /display (second screen)
uv run pytest -q                # tests (stub engines + mocked Zoom endpoint)
uv run python scripts/zoom_probe.py   # Phase 1: post test lines to a live meeting's caption URL
```

## Versions

- Semantic versioning, set **only** in `pyproject.toml` (`uv.lock` follows; run `uv lock` after a bump). The app reads
  it (`app/__init__.py`) and shows it on the control page, in `/api/status` and at start-up.
- Each release: bump the version (PATCH fix, MINOR new feature or option, MAJOR a change that breaks how it is used),
  add the entry at the top of `CHANGELOG.md`, and tag the merged commit `vX.Y.Z`. `test_one_version_everywhere`
  checks that pyproject, the app and the newest CHANGELOG entry agree.

## Status

- 20.11.2026 — repo created; plan written.
- 20.11.2026 — Phase 2 done: server, control page (mic capture → 16 kHz PCM over websocket), display page,
  Zoom poster (ordered, increasing seq, token masked), stub engines, tests passing. Google engines written
  (streaming STT v1 `latest_long` + phrase hints; Translation v3 with translate="no" for glossary terms)
  but **untested** — waiting for a cloud project. Zoom probe script ready but **not yet run against a real
  meeting** (Thai rendering, seq start, length limit unconfirmed). Overlay (Phase 5) not started.
- 20.11.2026 — Cheaper engines added and chosen as default for the event: **AssemblyAI** Universal-Streaming
  (STT, keyterms from glossary) + **OpenRouter** chat model for translation (model id in
  `TRANSLATE_MODEL`; prompt keeps glossary terms in English, 2 previous lines as context). Unit-tested with
  mocks only; **not yet run against the live services** (waiting for keys in `.env`).
- 20.11 (evening) — Both keys in `.env` and tested live (speech clip → Thai, no Zoom needed). Pinned
  `STT_MODEL=assemblyai-stt-3-7-realtime-agent` (USD 0.45/h; AssemblyAI's default when unset, so pinned to stop
  silent changes); translation `anthropic/claude-haiku-5.5`. Card added to AssemblyAI (lifts 5 new sessions/min
  limit). Reconnect is immediate, backs off only on repeated failures. Draft Thai updates ~1 s while speaking
  (display + control page); Zoom gets finished lines only. Display options: size, lines, align, previous line,
  background (black/green/blue/custom), header on/off. Event glossary (speakers, companies) in
  `config/glossary.local.yaml` — git-ignored, copy it to the captions laptop.
- 23.11.2026 — `HOST=0.0.0.0` in `.env` lets other machines on the network open `http://<ip>:8765/display`.
  Other machines get the display only (control page, audio and Zoom API return 403 to non-local clients).
- 24.11.2026 — Control page shows the display link for other machines with the chosen options (incl. `fg` text
  colour). `SPEAKER_GENDER=male|female` sets ครับ/ผม or ค่ะ/ดิฉัน in the translation. GEA seminar terms added
  (standards in `glossary.yaml`; names/companies in the git-ignored `glossary.local.yaml` on the MacBook).
  STT keyterms are capped at 100 (base list first) — currently 92.
- 24.11.2026 (branch `dev`) — Two-way: each line's language is detected from its script (Thai letters → th);
  English → Thai, Thai → English. Display keeps Thai large / English small; Zoom still gets the Thai line.
  AssemblyAI streaming can't do Thai (tested: rejects `th`, garbles Thai), so **Soniox** (`STT_ENGINE=soniox`,
  `stt-rt-v6`, USD 0.12/h, EN+TH in one stream) was added. TH→EN translation tested live. Soniox since used live
  on the MacBook (works; long lines split at ~50 characters, `MAX_LINE_CHARS`). Merged into `main`.
- 24–27.11.2026 — Subtitle style by default: finished lines only, never rewritten; translation prompt treats lines
  as pieces of continuous speech (context: last 4 lines with their translations). English on the display ~70% of
  the Thai size. `?orig=0` shows the translation only.
- 28.11.2026 — Audio recording: one WAV per Start…Stop in `recordings/` (`RECORD_DIR`, git-ignored; ~115 MB/h).
  Reconnects with the same browser session id append to the same file; header rewritten every 2 s, so a killed
  server still leaves a playable file (tested: Ctrl-C and SIGKILL). REC timer on the control page.
- 28.11.2026 — Transcript per listening session next to the WAV: `.txt` (wall-clock time, EN/TH) and `.srt`
  (timed to the recording position, so gaps from reconnects stay aligned). Download links on the control page
  (`/api/transcript.txt|srt`, local only). Unit-tested; **live run pending** (this workstation's `.env` was found
  reset to the template at 15:54, no keys — keys are in Bitwarden item `live-caption`).
- 30.11.2026 — Glossary upload on the control page (**4. Glossary**, `/api/glossary`, local only): a YAML file with
  `phrases:`/`keep:` is checked (≤ 256 KB, ≤ 2000 terms each, ≤ 100 characters a term), saved as the git-ignored
  `config/glossary.local.yaml` (previous one → `glossary.prev.local.yaml`), and the engines are rebuilt: translation
  at once, speech from the next Start. **Priority changed:** the local/uploaded glossary now comes **before** the base
  list, so the speech-hint cap (AssemblyAI 100) keeps the event's terms. Download and Remove too. Unit-tested
  (stub engines); **not yet tried on the captions laptop.** For the DCI glossary (kept out of this public repo).
- 30.11.2026 — Display fix: the newest caption was sometimes cut off at the bottom (the caption area grew with its text
  past the screen). Now the area stays on screen, older lines that do not fit are dropped, and a single line too
  tall for the screen is drawn smaller (down to 40 %). Checked in headless Chromium at 1280×720 with long EN+TH
  lines (sizes 1–2, 1–4 lines, header on/off, English off); short lines unchanged. **Not yet seen on the classroom screen.**
- 01.12.2026 (MacBook, merged to `main`) — **Translate on/off** tick box on the control page (`/api/translate`; off =
  captions in the spoken language, no translation calls; resets to on at restart). **Participants' page `/view`**:
  phone/laptop, each picks Thai / English / Both, Live or finished lines, text size (remembered per device); open
  to other machines like `/display`. **Live style** (`?live=1` on the display, Live button on `/view`): original
  written as heard, translation as a changing draft; independent of translate on/off. Zoom still gets finished
  lines only (Nayot decided not to send live captions to Zoom). **Internet link**: control page → Start internet
  link runs a Cloudflare quick tunnel (`cloudflared`, no account; new `https://….trycloudflare.com` address each
  start). Requests with Cloudflare/proxy headers are treated as remote, so internet visitors get `/view`,
  `/display` and the caption feed only (tested through a live tunnel: control/API/audio → 403). `cloudflared` is
  installed on the MacBook (brew); Windows: `winget install --id Cloudflare.cloudflared`. Terminal prints only
  warnings/errors (`LOG_LEVEL=INFO` for the request log).
  **Open:** in Nayot's browser the `/view` page over the tunnel loaded but its live connection stayed grey (Chrome
  on the same Mac received captions fine) — probably that browser or an extension blocking the websocket. A
  plain-HTTP fallback for the caption feed was offered, not built. `/view` not yet tried by real participants.
- 02.12.2026 — Room screen **original only** (`/display?tr=0`; control page → show → original only): the display
  shows what was said, never the translation, while translation stays on for `/view` (e.g. translations for
  participants over the internet link, live captions without translation in the classroom). Finished lines show as
  soon as they are heard (`final_src`), not after the translation; header reads คำบรรยายสด · Live captions. The
  "show original" tick box became a three-way **show** list (`?orig=0` unchanged). Checked in headless Chromium
  with made-up events; **not yet seen on the classroom screen.**
- 02.12.2026 — **v1.0.0**: first numbered release (was 0.1.0). `CHANGELOG.md`, version on the control page header,
  `/api/status` and at start-up; control page footer: version · © 2026 Nayot Kurukitkoson · MIT License (his
  request; same holder as `LICENSE`). Tag `v1.0.0`. Versioning rules above.
- 02.12.2026 — **v1.1.0**: control page defaults for the classroom screen (Nayot): live, original only, 4 lines, no
  header, previous line kept; window button now "Open caption window"; the "open as a tab" link carries the options
  from the start. A USB input is chosen by default (label says USB or ends in Chrome's `(vid:pid)`); a hand-picked
  input is kept; re-listed on plug-in while not listening. Bare `/display` unchanged. **Not yet tried with the
  real USB mixer.**
- 04.12.2026 — **v1.2.0**: students' link screen `/join` (QR code + address in big type, full screen; internet link
  first, else room network; local only; QR from `/api/qr` with `segno`, a new dependency). `RECORD_AUDIO=0` keeps
  transcripts but writes no WAV (`AudioClock` keeps the .srt timing). **Not yet tried on the classroom screen.**
- 04.12.2026 — **v1.3.0**: `run.sh` / `run.bat` `start | stop | status` (background server, PID in `.server.pid`,
  log `captions.log`, control page opened in Chrome; `caffeinate -w` on macOS; Windows stop = `taskkill /T /F`).
  `run.sh start/stop/status` tested on Linux here; **`run.bat` not run on Windows, and the Mac `open`/`caffeinate`
  parts not run on a Mac yet.**
- 04.12.2026 — **v1.3.1**: QR code on `/join` was cropped (fixed 370 px SVG, no viewBox) and unscannable on smaller
  screens; now `omitsize=True` (viewBox, scales) and a 4-module quiet zone. Decoded with OpenCV at 6 sizes. Nayot found it.
