"""Internet link for participants outside the room: a Cloudflare quick tunnel (cloudflared, no account).

`cloudflared tunnel --url http://127.0.0.1:PORT` gives a random https://….trycloudflare.com address that
changes on every start. Requests through it arrive from 127.0.0.1, so the server must not trust the client
address for them: LanDisplayOnly treats any request carrying Cloudflare / proxy headers as remote, which
limits internet visitors to the caption pages (/view, /display) and the caption feed.
"""
from __future__ import annotations

import asyncio
import logging
import re
import shutil

log = logging.getLogger("live_captions.tunnel")

URL_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")
INSTALL_HINT = ("cloudflared is not installed. Mac: brew install cloudflared · "
                "Windows: winget install --id Cloudflare.cloudflared — then restart the app.")


class Tunnel:
    def __init__(self, port: int, exe: str = "cloudflared") -> None:
        self.port, self.exe = port, exe
        self.url = ""
        self.error = ""
        self._proc: asyncio.subprocess.Process | None = None
        self._reader: asyncio.Task | None = None

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    def status(self) -> dict:
        return {"running": self.running, "url": self.url if self.running else "", "error": self.error}

    async def start(self) -> None:
        if self.running:
            return
        exe = shutil.which(self.exe) or shutil.which("/opt/homebrew/bin/cloudflared")
        if not exe:
            self.error = INSTALL_HINT
            return
        self.url, self.error = "", ""
        self._proc = await asyncio.create_subprocess_exec(
            exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{self.port}",
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        self._reader = asyncio.create_task(self._read(self._proc))
        for _ in range(100):  # the address usually appears within a few seconds
            if self.url or not self.running:
                break
            await asyncio.sleep(0.2)
        if not self.running and not self.error:
            self.error = "cloudflared stopped; is the internet connection up?"

    async def _read(self, proc: asyncio.subprocess.Process) -> None:
        assert proc.stderr
        async for raw in proc.stderr:
            line = raw.decode("utf-8", "replace")
            if not self.url and (m := URL_RE.search(line)):
                self.url = m.group(0)
                log.warning("Internet link ready: %s/view", self.url)
            elif " ERR " in line and not self.url:
                self.error = line.strip()[-200:]

    async def stop(self) -> None:
        proc, self._proc = self._proc, None
        if proc and proc.returncode is None:
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), 5)
            except asyncio.TimeoutError:
                proc.kill()
        if self._reader:
            self._reader.cancel()
        self.url = ""
