import asyncio
import json
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient

from app.config import Glossary, Settings
from app.server import create_app
from app.zoom import ZoomPoster, chunk, mask

FAKE_URL = "https://wmcc.zoom.us/closedcaption?id=123&ns=abc&expire=999&signature=SECRET"


def settings(**kw) -> Settings:
    base = dict(port=0, stt_engine="stub", translate_engine="stub", google_project="", stt_language="en-US",
                target_language="th", zoom_lang="th-TH", zoom_max_chars=40, zoom_cc_url="", transcript_dir="",
                glossary=Glossary())
    base.update(kw)
    return Settings(**base)


def recording_poster(sent: list) -> ZoomPoster:
    def handler(req: httpx.Request) -> httpx.Response:
        q = parse_qs(urlparse(str(req.url)).query)
        sent.append({"seq": int(q["seq"][0]), "lang": q["lang"][0], "body": req.content.decode("utf-8")})
        return httpx.Response(200, text="2026-11-20T10:00:00.000")
    return ZoomPoster("th-TH", 40, client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))


def test_mask_hides_secrets():
    m = mask(FAKE_URL)
    assert "SECRET" not in m and "123" not in m


def test_chunk_respects_limit_and_keeps_text():
    text = "อุตสาหกรรมอิเล็กทรอนิกส์และเซมิคอนดักเตอร์เป็นอุตสาหกรรมเป้าหมาย of Thailand and the EEC region"
    parts = chunk(text, 30)
    assert all(len(p) <= 30 for p in parts)
    assert "".join(parts).replace(" ", "") == text.replace(" ", "")


def test_inject_reaches_display_and_zoom_in_order():
    sent: list = []
    app = create_app(settings(), zoom=recording_poster(sent))
    with TestClient(app) as c:
        assert c.post("/api/zoom", json={"url": FAKE_URL}).json()["ok"]
        with c.websocket_connect("/ws/events") as ws:
            for line in ["Hello everyone", "Welcome students", "Thank you"]:
                c.post("/api/inject", json={"text": line})
            finals = []
            while len(finals) < 3:
                d = json.loads(ws.receive_text())
                if d["type"] == "final":
                    finals.append(d)
        assert [f["en"] for f in finals] == ["Hello everyone", "Welcome students", "Thank you"]
        assert finals[0]["th"].startswith("[TH] สวัสดี")
        for _ in range(50):
            if len(sent) >= 3:
                break
            asyncio.run(asyncio.sleep(0.02))
        assert [s["seq"] for s in sent] == [1, 2, 3]
        assert all(s["lang"] == "th-TH" for s in sent)
        assert "สวัสดี" in sent[0]["body"]
        st = c.get("/api/status").json()
        assert "SECRET" not in json.dumps(st)


def test_rejects_non_https_zoom_url():
    app = create_app(settings())
    with TestClient(app) as c:
        assert not c.post("/api/zoom", json={"url": "hello"}).json()["ok"]


def test_audio_socket_accepts_pcm():
    app = create_app(settings())
    with TestClient(app) as c:
        with c.websocket_connect("/ws/audio") as ws:
            ws.send_bytes(b"\x00\x00" * 1600)
        assert c.get("/api/status").json()["audio_bytes"] == 3200


async def test_openrouter_translator_prompt_and_context():
    from app.engines.openrouter import OpenRouterTranslator

    calls = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        calls.append((req.headers["authorization"], body))
        return httpx.Response(200, json={"choices": [{"message": {"content": "สวัสดีครับ"}}]})

    tr = OpenRouterTranslator("sk-test", "some/model", ["PCBA", "IPC-A-610"],
                              client=httpx.AsyncClient(transport=httpx.MockTransport(handler)))
    assert await tr.translate("Hello", final=True) == "สวัสดีครับ"
    await tr.translate("draft words", final=False)
    await tr.translate("Next line")
    auth, body = calls[-1]
    assert auth == "Bearer sk-test" and body["model"] == "some/model"
    assert "PCBA" in body["messages"][0]["content"]
    user = body["messages"][1]["content"]
    assert "Hello" in user and "draft words" not in user and user.endswith("Next line")


async def test_assemblyai_turn_handling():
    from app.engines.assemblyai import AssemblyAISession

    s = AssemblyAISession.__new__(AssemblyAISession)  # no network: test the message handler only
    s._out, s._pending, s._finalised = asyncio.Queue(), {}, set()
    await s._handle({"type": "Turn", "turn_order": 0, "transcript": "hello every", "end_of_turn": False})
    await s._handle({"type": "Turn", "turn_order": 0, "transcript": "hello everyone", "end_of_turn": True,
                     "turn_is_formatted": False})
    await s._handle({"type": "Turn", "turn_order": 0, "transcript": "Hello, everyone.", "end_of_turn": True,
                     "turn_is_formatted": True})
    got = [s._out.get_nowait() for _ in range(3)]
    assert [g.final for g in got] == [False, False, True] and got[-1].text == "Hello, everyone."
    await asyncio.sleep(1.6)
    assert s._out.empty()  # fallback cancelled, no duplicate final


def test_lan_clients_get_display_only():
    from app.server import create_app as mk
    app = mk(Settings.from_env())
    with TestClient(app, client=("10.0.0.9", 5000)) as c:
        assert c.get("/display").status_code == 200
        assert c.get("/view").status_code == 200
        assert c.get("/").status_code == 403
        assert c.post("/api/translate", json={"on": False}).status_code == 403
        assert c.get("/api/status").status_code == 403
        assert c.post("/api/zoom", json={"url": "https://x"}).status_code == 403
    with TestClient(app) as c:
        assert c.get("/").status_code == 200


def test_detect_lang():
    from app.engines.base import detect_lang
    assert detect_lang("Hello everyone") == "en"
    assert detect_lang("สวัสดีครับ วันนี้จะพูดเรื่อง IPC-A-610") == "th"   # English terms inside Thai stay Thai
    assert detect_lang("We follow มาตรฐาน IPC Class 3 for medical devices") == "en"


def test_thai_speech_is_translated_to_english():
    app = create_app(settings())
    with TestClient(app) as c:
        with c.websocket_connect("/ws/events") as ws:
            c.post("/api/inject", json={"text": "สวัสดีครับ"})
            c.post("/api/inject", json={"text": "Hello everyone"})
            finals = []
            while len(finals) < 2:
                d = json.loads(ws.receive_text())
                if d["type"] == "final":
                    finals.append(d)
    th_line, en_line = finals
    assert th_line["lang"] == "th" and th_line["th"] == "สวัสดีครับ" and th_line["en"] == "[EN] สวัสดีครับ"
    assert en_line["lang"] == "en" and en_line["en"] == "Hello everyone" and en_line["th"].startswith("[TH]")


def test_soniox_tokens_become_lines():
    from app.engines.soniox import SonioxSession

    async def run():
        s = SonioxSession.__new__(SonioxSession)  # no network: feed messages straight to the parser
        s._out, s._final, s._last_interim, s._max = asyncio.Queue(), "", "", 80
        await s.handle({"tokens": [{"text": "สวัส", "is_final": True}, {"text": "ดีครับ", "is_final": False}]})
        await s.handle({"tokens": [{"text": "ดี", "is_final": True}, {"text": "ครับ", "is_final": True},
                                   {"text": "<end>", "is_final": True}, {"text": " Hello", "is_final": False}]})
        await s.handle({"tokens": [], "error_code": 503, "error_type": "service_unavailable"})
        out = []
        while not s._out.empty():
            r = s._out.get_nowait()
            out.append((r.text, r.final))
        return out

    assert asyncio.run(run()) == [("สวัสดีครับ", False), ("สวัสดีครับ", True), ("Hello", False)]


def test_soniox_breaks_long_lines_at_word_boundaries():
    from app.engines.soniox import SonioxSession

    async def run():
        s = SonioxSession.__new__(SonioxSession)
        s._out, s._final, s._last_interim, s._max = asyncio.Queue(), "", "", 20
        words = ["อ่า", " ก็เพราะว่า", "อะไร", " เพราะว่า", "ไอ้ส่วน", "นั้นน่ะ", " แก๊ส", "แค่ตัวเดียว", "นี่แหละ"]
        await s.handle({"tokens": [{"text": w, "is_final": True} for w in words] + [{"text": "<end>", "is_final": True}]})
        out = []
        while not s._out.empty():
            r = s._out.get_nowait()
            if r.final:
                out.append(r.text)
        return out

    lines = asyncio.run(run())
    assert len(lines) > 1 and "".join(lines).replace(" ", "") == "อ่าก็เพราะว่าอะไรเพราะว่าไอ้ส่วนนั้นน่ะแก๊สแค่ตัวเดียวนี่แหละ"
    assert all(len(x) <= 30 + 11 for x in lines)   # 1.5 x 20, plus at most one more token


def test_translation_can_be_turned_off():
    app = create_app(settings())
    with TestClient(app) as c:
        assert c.get("/api/status").json()["translate_on"] is True
        assert c.post("/api/translate", json={"on": False}).json()["translate_on"] is False
        with c.websocket_connect("/ws/events") as ws:
            c.post("/api/inject", json={"text": "Hello everyone"})
            while (d := json.loads(ws.receive_text()))["type"] != "final":
                pass
        assert d["src"] == "Hello everyone" and d["tr"] == "" and d["th"] == ""
        assert c.get("/api/status").json()["translate_on"] is False
        c.post("/api/translate", json={"on": True})
        with c.websocket_connect("/ws/events") as ws:
            c.post("/api/inject", json={"text": "Good morning"})
            while (d := json.loads(ws.receive_text()))["type"] != "final" or d["src"] != "Good morning":
                pass
        assert d["tr"]


def test_tunnel_visitors_get_captions_only():
    """Through the Cloudflare tunnel requests come from 127.0.0.1 with Cloudflare headers: treat as internet."""
    app = create_app(settings())
    cf = {"cf-connecting-ip": "203.0.113.7", "cf-ray": "abc"}
    with TestClient(app) as c:
        assert c.get("/view", headers=cf).status_code == 200
        assert c.get("/display", headers=cf).status_code == 200
        assert c.get("/", headers=cf).status_code == 403
        assert c.get("/api/status", headers=cf).status_code == 403
        assert c.post("/api/tunnel", json={"on": False}, headers=cf).status_code == 403
        assert c.post("/api/inject", json={"text": "x"}, headers={"x-forwarded-for": "1.2.3.4"}).status_code == 403
        assert c.get("/", headers={}).status_code == 200


def test_one_version_everywhere():
    """pyproject.toml sets the version; the app reports it and CHANGELOG.md's newest entry is that version."""
    import re
    import tomllib
    from pathlib import Path
    from app import __version__
    root = Path(__file__).resolve().parent.parent
    v = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", v) and __version__ == v
    newest = re.search(r"^## \[?(\d+\.\d+\.\d+)\]? ", (root / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    assert newest and newest.group(1) == v
    with TestClient(create_app(settings())) as c:
        assert c.get("/api/status").json()["version"] == v


def test_students_link_page_and_qr_stay_local():
    """/join and its QR code are for this machine (the room screen); other machines and internet visitors get 403."""
    app = create_app(settings())
    with TestClient(app) as c:
        assert c.get("/join").status_code == 200 and "Live captions on your phone" in c.get("/join").text
        r = c.get("/api/qr", params={"text": "https://example-words.trycloudflare.com/view"})
        assert r.status_code == 200 and r.headers["content-type"].startswith("image/svg+xml") and "<svg" in r.text
        tag = r.text[:r.text.index(">")]
        assert "viewBox=" in tag and "width=" not in tag, "the QR code must scale to its box, never be cropped"
        assert c.get("/api/qr", params={"text": "javascript:alert(1)"}).status_code == 400
        assert c.get("/api/qr", params={"text": "https://x.invalid/" + "a" * 400}).status_code == 422
        assert c.get("/join", headers={"cf-connecting-ip": "203.0.113.5"}).status_code == 403
    with TestClient(create_app(settings()), client=("10.0.0.9", 5000)) as c:
        assert c.get("/join").status_code == 403 and c.get("/api/qr", params={"text": "https://a.invalid"}).status_code == 403
