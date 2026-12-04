# live-captions

Live English ↔ Thai captions for hybrid events: room audio is transcribed and translated, then shown on
screens in the room and as Zoom closed captions (via Zoom's third-party caption API). The language of each
line is detected automatically: English is shown in Thai, Thai in English.

See [PLAN.md](PLAN.md) for background.

## Quick start

```
./run.sh
```

`run.sh` creates `.env` from `.env.example` on first run, checks the port is free, prints which page to open
and starts the server (the same as `uv run python -m app`). On Windows, double-click `run.bat` instead.

**In the background:** `./run.sh start` (Windows: `run.bat start`) starts the server without keeping a window open
and opens the control page in Chrome; `stop` stops it and `status` says whether it runs. Messages go to
`captions.log`. On a Mac the computer is kept awake while it runs (closing the lid can still sleep it). On Windows,
`stop` ends the server at once: the transcript is complete and the recording plays up to its last 2 seconds.

Open http://localhost:8765 (control page: pick the audio input, start, optionally paste the Zoom caption
URL) and http://localhost:8765/display on the caption screen. With the default stub engines you can type
lines to test the whole path without any cloud account.

For live speech, set in `.env`:

| Setting | Engine | Notes |
|---|---|---|
| `STT_ENGINE=soniox` + `SONIOX_API_KEY` | Soniox speech-to-text | English and Thai in one stream (recommended) |
| `STT_ENGINE=assemblyai` + `ASSEMBLYAI_API_KEY` | AssemblyAI | English only |
| `TRANSLATE_ENGINE=openrouter` + `OPENROUTER_API_KEY`, `TRANSLATE_MODEL` | any chat model on OpenRouter | e.g. a Claude Haiku model |
| `STT_ENGINE=google`, `TRANSLATE_ENGINE=google` + `GOOGLE_CLOUD_PROJECT` | Google Cloud | needs `uv sync --extra google`; untested |

Other useful settings: `SPEAKER_GENDER` (ครับ/ผม or ค่ะ/ดิฉัน in Thai), `MAX_LINE_CHARS` (caption line
length), `HOST=0.0.0.0` (let other machines on the network open the display). Event terms that must stay in
English go in `config/glossary.yaml`; private names in `config/glossary.local.yaml` (git-ignored).

**Glossary for a class or event** (e.g. the DCI glossary): on the control page, **4. Glossary → Upload glossary
file…** takes a YAML file with `phrases:` (speech-recognition hints) and `keep:` (stays in English in the
translation). It is saved as `config/glossary.local.yaml` on that computer only, never in the repository; the
previous one is kept as `config/glossary.prev.local.yaml`. Its terms come before the base list, because AssemblyAI
takes only the first 100 phrases (the page says how many are left out). Translation uses a new upload at once,
speech recognition from the next **Start listening**. Download and Remove are on the same page.

## Caption screen

The control page builds the display link with your choices; the same link works on other machines on the
network (they get the display only). Options: text size, number of lines, alignment, background
(black/green/blue/custom, for chroma key), text colour, header on/off, show original + translation, the translation
only or the original only, and the **live** style (otherwise lines appear once, finished). Live writes the original as
it is heard and the translation as a changing draft, whether translation is on or off.

Defaults are set for the classroom screen: **live, original only, 4 lines, no header, previous line kept**, while
participants read translations on `/view`. A bare `/display` link without options still shows both languages.

**Audio input:** a USB input (mixer, USB microphone) is chosen by default when one is plugged in; one plugged in
while not listening is picked up. Choosing another input by hand keeps that choice.

## Recording

Each **Start listening** records the room audio to `recordings/recording-YYYYMMDD-HHMMSS.wav` until **Stop**
or until the server shuts down; a short network drop continues the same file. The file stays playable even if
the server is killed. About 115 MB per hour (16 kHz mono). Set `RECORD_AUDIO=0` in `.env` to stop recording
the sound but keep the transcripts below; `RECORD_DIR=` (empty) turns off both.
Next to each recording, the text is saved as it is spoken: a readable `.txt` (time of day, English and Thai)
and an `.srt` subtitle file timed to the recording, so the WAV plays back with captions. The control page
has download links for the current session. A running log of all lines also goes to `transcripts/`.
Both folders are git-ignored.

## Participants' own view and the internet link

`/view` is a caption page for each participant's phone or laptop: they pick Thai, English or both, live or
finished lines, and the text size. On the room network it works like the display link. For people outside the room (e.g. Zoom
attendees), press **Start internet link** on the control page: it starts a Cloudflare quick tunnel and shows
a public `https://….trycloudflare.com/view` address (new on each start, no Cloudflare account needed).
Internet visitors get the caption pages only; the control page, audio and settings answer 403.
Needs `cloudflared`: `brew install cloudflared` (Mac) or `winget install --id Cloudflare.cloudflared` (Windows).

**📱 Show students' link** on the control page opens the link with a QR code in big type for the room screen
(Full screen button), using the internet link when it runs.

The control page can also turn translation off: captions then show what was said, in the spoken language.
To keep translation for participants but not on the room screen, leave translation on and set the display's
**show** to **original only** (`?tr=0`), with **live** ticked to write the words as they are heard.

## Windows

1. Install [Google Chrome](https://www.google.com/chrome/) and [Git](https://git-scm.com/download/win)
   (or download this repo as a ZIP from GitHub).
2. Install [uv](https://docs.astral.sh/uv/) in PowerShell; it installs Python for you:
   ```
   powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
   ```
   Then open a new PowerShell window so `uv` is on the PATH.
3. Get the code and install the dependencies:
   ```
   git clone https://github.com/nayot/live-captions.git
   cd live-captions
   uv sync
   ```
4. Create `.env`: `copy .env.example .env`, then edit it in Notepad (engines and API keys). If you
   already have a working `.env` on another machine, copy that file over instead, by USB or a password
   manager — not by email or chat. Do the same for an event glossary in `config\glossary.local.yaml`.
5. Start the app: double-click `run.bat` (or `uv run python -m app`) and open http://localhost:8765 in
   Chrome. Allow the microphone when Chrome asks. `run.bat` also creates `.env` if it is missing and says
   if the server is already running.
6. Other screens on the network (`HOST=0.0.0.0` in `.env`): set the Windows network to **Private**
   (Settings → Network & internet → your connection) and click **Allow** when Windows Firewall asks
   about Python. The control page shows the link to open on the other screens.

## Licence

MIT
