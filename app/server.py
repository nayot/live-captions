"""FastAPI app: audio websocket in, events websocket out, small JSON control API."""
from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
import segno
from fastapi import Query
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

from . import __version__
from .config import Glossary, Settings
from .engines.stub import StubStt, StubTranslator
from .engines.base import SttResult
from .pipeline import Pipeline
from .recorder import Recordings
from .tunnel import Tunnel
from .zoom import ZoomPoster

log = logging.getLogger("live_captions")
STATIC = Path(__file__).parent / "static"


class Inject(BaseModel):
    text: str
    final: bool = True


class Switch(BaseModel):
    on: bool


class ZoomUrl(BaseModel):
    url: str
    reset_seq: bool = False


class GlossaryUpload(BaseModel):
    text: str


# How many speech hints each engine takes (the rest are left out; the uploaded glossary comes first).
STT_TERM_LIMITS = {"assemblyai": 100, "google": 500}


def build_engines(s: Settings):
    if s.stt_engine == "google":
        from .engines.google import GoogleStt

        stt = GoogleStt(s.stt_language, s.glossary.phrases)
    elif s.stt_engine == "assemblyai":
        from .engines.assemblyai import AssemblyAIStt

        stt = AssemblyAIStt(s.assemblyai_api_key, s.glossary.phrases, s.stt_model)
    elif s.stt_engine == "soniox":
        from .engines.soniox import SonioxStt

        stt = SonioxStt(s.soniox_api_key, s.glossary.phrases, s.soniox_model, s.max_line_chars)
    else:
        stt = StubStt()
    if s.translate_engine == "google":
        from .engines.google import GoogleTranslator

        tr = GoogleTranslator(s.google_project, s.target_language, s.glossary.keep)
    elif s.translate_engine == "openrouter":
        from .engines.openrouter import OpenRouterTranslator

        tr = OpenRouterTranslator(s.openrouter_api_key, s.translate_model, s.glossary.keep,
                                  speaker=s.speaker_gender)
    else:
        tr = StubTranslator()
    return stt, tr


LAN_PATHS = ("/display", "/view", "/ws/events", "/static/")
LOCAL_CLIENTS = {"127.0.0.1", "::1", "testclient"}
# Requests through the Cloudflare tunnel (or any proxy) arrive from 127.0.0.1 but carry these headers:
# they are internet visitors and must get the caption pages only.
PROXY_HEADERS = {b"cf-connecting-ip", b"cf-ray", b"x-forwarded-for", b"forwarded"}


class LanDisplayOnly:
    """Other machines (HOST=0.0.0.0) get the display page only; the control page, audio and the
    Zoom API stay on this machine, so nobody on the network can read or change the caption URL."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            client = (scope.get("client") or ("127.0.0.1",))[0]
            proxied = any(k.lower() in PROXY_HEADERS for k, _ in scope.get("headers") or [])
            path = scope["path"]
            if (client not in LOCAL_CLIENTS or proxied) and not (path in ("/display", "/view") or path.startswith(LAN_PATHS)):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                    return
                await send({"type": "http.response.start", "status": 403,
                            "headers": [(b"content-type", b"text/plain; charset=utf-8")]})
                await send({"type": "http.response.body",
                            "body": b"Only /display and /view are available from other machines."})
                return
        await self.app(scope, receive, send)


def lan_ip() -> str:
    """This machine's address on the local network (re-read each call: the network can change)."""
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sk:
        try:
            sk.connect(("10.255.255.255", 1))  # no packet sent; picks the outgoing interface
            return sk.getsockname()[0]
        except OSError:
            return ""


def create_app(settings: Settings | None = None, zoom: ZoomPoster | None = None) -> FastAPI:
    s = settings or Settings.from_env()
    stt, translator = build_engines(s)
    eng = {"stt": stt}   # replaced when a glossary is uploaded; a listening session keeps the one it opened
    zoom = zoom or ZoomPoster(s.zoom_lang, s.zoom_max_chars)
    if s.zoom_cc_url:
        zoom.set_url(s.zoom_cc_url)
    pipe = Pipeline(translator, zoom, s.transcript_dir)
    state = {"audio_clients": 0, "audio_bytes": 0}
    recordings = Recordings(s.record_dir, s.record_audio)
    pipe.position, pipe.on_line = recordings.position, recordings.add_line
    tunnel = Tunnel(s.port)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        pipe.start()
        try:
            yield
        finally:
            await tunnel.stop()
            recordings.close_all()  # server shutdown: finalise any recording still open
            await zoom.stop()

    app = FastAPI(title="live-captions", lifespan=lifespan)
    app.add_middleware(LanDisplayOnly)
    app.state.pipeline, app.state.zoom, app.state.settings = pipe, zoom, s

    @app.get("/")
    async def control():
        return FileResponse(STATIC / "control.html")

    @app.get("/display")
    async def display():
        return FileResponse(STATIC / "display.html")

    @app.get("/view")
    async def view():
        """Participants' own caption page (phone/laptop): each picks Thai, English or both."""
        return FileResponse(STATIC / "view.html")

    @app.get("/join")
    async def join():
        """The students' link, big, with a QR code, for the room screen (this machine only)."""
        return FileResponse(STATIC / "join.html")

    @app.get("/api/qr")
    async def qr(text: str = Query(..., max_length=300)):
        """A QR code (SVG) for a caption-page link. This machine only, like every /api path."""
        if not text.startswith(("http://", "https://")):
            return Response(status_code=400)
        svg = segno.make(text, error="m").svg_inline(border=4, omitsize=True, dark="#000", light="#fff")   # viewBox: scales to the box; 4-module quiet zone
        return Response(svg, media_type="image/svg+xml", headers={"Cache-Control": "no-store"})

    @app.post("/api/translate")
    async def set_translate(body: Switch):
        pipe.translate_on = body.on
        return {"ok": True, "translate_on": pipe.translate_on}

    @app.post("/api/tunnel")
    async def set_tunnel(body: Switch):
        """Internet link for participants outside the room (Cloudflare quick tunnel); on/off."""
        await (tunnel.start() if body.on else tunnel.stop())
        return {"ok": not tunnel.error, **tunnel.status()}

    @app.get("/static/{name}")
    async def static(name: str):
        p = (STATIC / name).resolve()
        if p.parent != STATIC.resolve() or not p.exists():
            return {"error": "not found"}
        return FileResponse(p)

    @app.websocket("/ws/events")
    async def events(ws: WebSocket):
        await ws.accept()
        await pipe.bus.add(ws)
        try:
            while True:
                await ws.receive_text()  # keepalive pings from the page
        except WebSocketDisconnect:
            pipe.bus.remove(ws)

    @app.websocket("/ws/audio")
    async def audio(ws: WebSocket):
        await ws.accept()
        session = await eng["stt"].open()
        state["audio_clients"] += 1
        sid = ws.query_params.get("sid", "")
        rec = recordings.attach(sid)
        final = True  # Stop pressed or server going down, unless we see a dropped connection

        async def pump():
            async for r in session.results():
                await pipe.on_stt(r)

        task = asyncio.create_task(pump())
        try:
            while True:
                pcm = await ws.receive_bytes()
                state["audio_bytes"] += len(pcm)
                if rec:
                    rec.write(pcm)
                await session.push_audio(pcm)
        except WebSocketDisconnect as e:
            final = e.code == 1000  # the control page closes with 1000 on Stop; drops are 1001/1006
        finally:
            recordings.detach(sid, final)
            state["audio_clients"] -= 1
            await session.close()
            task.cancel()

    @app.post("/api/inject")
    async def inject(body: Inject):
        """Typed English goes through the same path as speech (for tests and as a manual fallback)."""
        await pipe.on_stt(SttResult(body.text.strip(), body.final))
        return {"ok": True}

    @app.post("/api/zoom")
    async def set_zoom(body: ZoomUrl):
        if not body.url.strip().startswith("https://"):
            return {"ok": False, "error": "Expected the caption API URL copied from Zoom (https://...)"}
        zoom.set_url(body.url, body.reset_seq)
        return {"ok": True, "zoom": zoom.status()}

    @app.delete("/api/zoom")
    async def clear_zoom():
        zoom.clear()
        return {"ok": True}

    @app.post("/api/zoom/test")
    async def zoom_test():
        zoom.enqueue("ทดสอบคำบรรยาย (caption test)")
        return {"ok": True}

    @app.get("/api/transcript.{ext}")
    async def transcript(ext: str):
        """The current (or last) listening session's transcript, as .txt or .srt."""
        t = recordings.last_text
        path = {"txt": t.txt, "srt": t.srt}.get(ext) if t else None
        if not path or not path.exists():
            return Response("No transcript yet: press Start listening first.", status_code=404,
                            media_type="text/plain; charset=utf-8")
        return FileResponse(path, filename=path.name, media_type="text/plain; charset=utf-8")

    # ---- glossary: upload a file to config/glossary.local.yaml (this machine only, git-ignored) ----
    def glossary_info(note: str = "") -> dict:
        local = Path(s.glossary_local) if s.glossary_local else None
        mine = Glossary.load(local) if local and local.exists() else Glossary()
        limit = STT_TERM_LIMITS.get(s.stt_engine)
        return {
            "ok": True, "note": note,
            "uploaded": {"exists": bool(local and local.exists()), "phrases": len(mine.phrases), "keep": len(mine.keep)},
            "total": {"phrases": len(s.glossary.phrases), "keep": len(s.glossary.keep)},
            "speech_limit": limit,
            "speech_used": min(len(s.glossary.phrases), limit) if limit else len(s.glossary.phrases),
            "listening": state["audio_clients"] > 0,
        }

    def reload_glossary() -> None:
        base = [Path(s.glossary_base)] if s.glossary_base else []
        s.glossary = Glossary.load(*([Path(s.glossary_local)] if s.glossary_local else []), *base)
        eng["stt"], pipe.translator = build_engines(s)

    @app.get("/api/glossary")
    async def glossary_get():
        return glossary_info()

    @app.get("/api/glossary.yaml")
    async def glossary_download():
        p = Path(s.glossary_local) if s.glossary_local else None
        if not p or not p.exists():
            return Response("No glossary uploaded.", status_code=404, media_type="text/plain; charset=utf-8")
        return FileResponse(p, filename="glossary.local.yaml", media_type="text/yaml; charset=utf-8")

    @app.post("/api/glossary")
    async def glossary_upload(body: GlossaryUpload):
        if not s.glossary_local:
            return {"ok": False, "error": "No place to keep a glossary on this server."}
        try:
            Glossary.parse(body.text)
        except ValueError as e:
            return {"ok": False, "error": str(e)}
        p = Path(s.glossary_local)
        if p.exists():  # one step back: the previous file is kept next to it (also git-ignored)
            p.replace(p.with_name("glossary.prev.local.yaml"))
        tmp = p.with_name("glossary.tmp.local.yaml")   # git-ignored name, even if left behind
        tmp.write_text(body.text, encoding="utf-8")
        tmp.replace(p)
        try:
            reload_glossary()
        except Exception as e:  # an engine that cannot be rebuilt here: the file is saved, a restart loads it
            log.exception("glossary reload")
            return {"ok": False, "error": f"Saved, but the engines could not reload it ({e}). Restart the app to use it."}
        live = state["audio_clients"] > 0
        return glossary_info("Saved. Translation uses it now; speech recognition from the next Start listening."
                             if live else "Saved. It is used from the next Start listening.")

    @app.delete("/api/glossary")
    async def glossary_remove():
        p = Path(s.glossary_local) if s.glossary_local else None
        if p and p.exists():
            p.replace(p.with_name("glossary.prev.local.yaml"))
        reload_glossary()
        return glossary_info("Removed (kept as glossary.prev.local.yaml). The base list stays.")

    @app.get("/api/status")
    async def status():
        return {
            "version": __version__,
            "stt": eng["stt"].name,
            "translate": pipe.translator.name,
            "translate_on": pipe.translate_on,
            "tunnel": tunnel.status(),
            "audio_clients": state["audio_clients"],
            "audio_bytes": state["audio_bytes"],
            "display_clients": len(pipe.bus.clients),
            "finals": pipe.finals,
            "translate_errors": pipe.errors,
            "zoom": zoom.status(),
            "recording": recordings.status(),
            "lan_base": (f"http://{ip}:{s.port}" if s.host not in ("127.0.0.1", "localhost", "::1")
                         and (ip := lan_ip()) else ""),
        }

    return app
