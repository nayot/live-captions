#!/usr/bin/env bash
# Start the live-captions server and say which page to open.
# Usage: ./run.sh            in this window (Ctrl-C to stop; recordings and transcripts are saved on the way out)
#        ./run.sh start      in the background (the window can be closed; on a Mac the computer is kept awake)
#        ./run.sh stop       stop the background server (recording and transcript saved)
#        ./run.sh status     is it running?
# Background messages go to captions.log.
set -euo pipefail
cd "$(dirname "$0")"

MODE="${1:-run}"
case "$MODE" in run|start|stop|status) ;; *) echo "Usage: ./run.sh [start|stop|status]" >&2; exit 2 ;; esac
PIDFILE=.server.pid
LOG=captions.log

port_open() { (exec 3<>"/dev/tcp/127.0.0.1/$PORT") 2>/dev/null; }
bg_running() { [ -f "$PIDFILE" ] && kill -0 "$(cat "$PIDFILE")" 2>/dev/null; }

# Read a setting from .env (ignores comments); fall back to a default.
setting() {
  local v
  v=$(grep -E "^$1=" .env 2>/dev/null | tail -1 | cut -d= -f2- | sed 's/[[:space:]]#.*//; s/^[[:space:]]*//; s/[[:space:]]*$//')
  echo "${v:-$2}"
}
PORT=$(setting PORT 8765)

if [ "$MODE" = status ]; then
  if bg_running; then echo "Running in the background (PID $(cat "$PIDFILE")): http://localhost:$PORT/   messages: $LOG"
  elif port_open; then echo "A server is answering on port $PORT, started in a window (stop it there with Ctrl-C)."
  else echo "Not running."; fi
  exit 0
fi

if [ "$MODE" = stop ]; then
  if ! bg_running; then
    rm -f "$PIDFILE"
    if port_open; then echo "No background server, but port $PORT is in use: stop that one with Ctrl-C in its window."
    else echo "Not running."; fi
    exit 0
  fi
  pid=$(cat "$PIDFILE")
  pkill -TERM -P "$pid" 2>/dev/null || true   # the app itself (uv runs it as a child): saves recording and transcript
  kill -TERM "$pid" 2>/dev/null || true
  for _ in $(seq 1 30); do kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
  if kill -0 "$pid" 2>/dev/null; then
    pkill -KILL -P "$pid" 2>/dev/null || true; kill -KILL "$pid" 2>/dev/null || true
    echo "Stopped (forced after 15 s; the recording is still playable)."
  else
    echo "Stopped. The recording and transcript are saved."
  fi
  rm -f "$PIDFILE"
  exit 0
fi

if [ "$MODE" = start ] && bg_running; then
  echo "Already running in the background: http://localhost:$PORT/   (./run.sh stop to stop it)"
  exit 0
fi

if ! command -v uv >/dev/null 2>&1; then
  echo "uv is not installed. Install it first: https://docs.astral.sh/uv/getting-started/installation/" >&2
  exit 1
fi

if [ ! -f .env ]; then
  cp .env.example .env
  echo "Created .env from .env.example (stand-in engines, no cloud). Add your API keys to .env for real captions."
fi

PORT=$(setting PORT 8765)   # again: .env may have just been created
HOST=$(setting HOST 127.0.0.1)
STT=$(setting STT_ENGINE stub)
TR=$(setting TRANSLATE_ENGINE stub)

if port_open; then
  echo "Port $PORT is already in use: the server may already be running. Open http://localhost:$PORT/" >&2
  exit 1
fi

echo
echo "  live-captions — speech: $STT, translation: $TR"
echo
echo "  ▶ Open the control page in Chrome on THIS computer:"
echo "      http://localhost:$PORT/"
echo "    Pick the mixer input, press Start listening, paste the Zoom caption link if needed,"
echo "    then open the caption window from there."
if [ "$HOST" = "0.0.0.0" ]; then
  echo "    Other machines on the network can open the caption display; the control page shows the link."
fi
if [ "$STT" = "stub" ] || [ "$TR" = "stub" ]; then
  echo
  echo "  Note: stand-in engines are on (no real speech recognition or translation)."
  echo "        Set STT_ENGINE / TRANSLATE_ENGINE and the API keys in .env for the real thing."
fi
echo

if [ "$MODE" = start ]; then
  echo "=== $(date '+%d.%m.%Y %H:%M:%S') started in the background ===" >>"$LOG"
  nohup uv run python -m app >>"$LOG" 2>&1 </dev/null &
  pid=$!
  echo "$pid" >"$PIDFILE"
  # Mac: keep the computer from sleeping while the server runs (closing the lid can still sleep it).
  if command -v caffeinate >/dev/null 2>&1; then nohup caffeinate -i -w "$pid" >/dev/null 2>&1 & fi
  for _ in $(seq 1 120); do port_open && break; kill -0 "$pid" 2>/dev/null || break; sleep 0.5; done
  if port_open; then
    echo "  Running in the background. This window can be closed."
    echo "  Stop: ./run.sh stop    Check: ./run.sh status    Messages: $LOG"
    echo
    # Open the control page: Chrome (the microphone works there), else the default browser.
    url="http://localhost:$PORT/"
    if [ "$(uname)" = Darwin ]; then open -a "Google Chrome" "$url" 2>/dev/null || open "$url" 2>/dev/null || true
    elif command -v xdg-open >/dev/null 2>&1; then (google-chrome "$url" || xdg-open "$url") >/dev/null 2>&1 & fi
    exit 0
  fi
  echo "  The server did not start. Last lines of $LOG:" >&2
  tail -n 20 "$LOG" >&2
  kill "$pid" 2>/dev/null || true
  rm -f "$PIDFILE"
  exit 1
fi

echo "  Ctrl-C stops the server (the current recording and transcript are saved)."
echo "  To run it in the background instead: ./run.sh start"
echo

exec uv run python -m app
