"""Glossary upload from the control page: checked, kept in the local file only, first in priority, reloaded."""
from fastapi.testclient import TestClient

import pytest

from app.config import Glossary
from app.server import create_app
from tests.test_pipeline import settings

BASE = "phrases:\n  - base one\n  - shared\nkeep:\n  - BASE\n"
GOOD = "phrases:\n  - PUE\n  - hot aisle\n  - shared\nkeep:\n  - PUE\n  - UPS\n"


@pytest.fixture
def app_and_files(tmp_path):
    base, local = tmp_path / "glossary.yaml", tmp_path / "glossary.local.yaml"
    base.write_text(BASE, encoding="utf-8")
    s = settings(glossary=Glossary.load(local, base), glossary_base=str(base), glossary_local=str(local))
    return create_app(s), s, local


def test_parse_checks_the_file():
    g = Glossary.parse(GOOD)
    assert g.phrases == ["PUE", "hot aisle", "shared"] and g.keep == ["PUE", "UPS"]
    for bad, msg in [
        ("just: [a]", "needs a `phrases:`"),
        ("phrases: [a]\nnotes: x\n", "Unknown section"),
        ("- a\n- b\n", "phrases"),
        ("phrases: PUE\n", "must be a list"),
        ("phrases:\n  - [nested]\n", "nested"),
        ("phrases:\n  - " + "x" * 101 + "\n", "too long"),
        ("phrases: [a\n", "Not a valid YAML"),
        ("phrases:\n" + "  - t\n" * 2001, "at most 2000"),
    ]:
        with pytest.raises(ValueError, match=msg):
            Glossary.parse(bad)


def test_upload_saves_locally_first_and_reloads(app_and_files):
    app, s, local = app_and_files
    c = TestClient(app)
    g = c.get("/api/glossary").json()
    assert g["uploaded"]["exists"] is False and g["total"] == {"phrases": 2, "keep": 1}
    assert c.get("/api/glossary.yaml").status_code == 404

    r = c.post("/api/glossary", json={"text": "phrases: oops\n"}).json()
    assert r["ok"] is False and "must be a list" in r["error"] and not local.exists()

    r = c.post("/api/glossary", json={"text": GOOD}).json()
    assert r["ok"] and r["uploaded"] == {"exists": True, "phrases": 3, "keep": 2}
    assert local.read_text(encoding="utf-8") == GOOD
    assert s.glossary.phrases == ["PUE", "hot aisle", "shared", "base one"], "uploaded terms first, no duplicates"
    assert set(s.glossary.keep) == {"PUE", "UPS", "BASE"}
    assert c.get("/api/glossary.yaml").text == GOOD

    c.post("/api/glossary", json={"text": "keep:\n  - DCIM\n"})
    assert (local.parent / "glossary.prev.local.yaml").read_text(encoding="utf-8") == GOOD, "one step back is kept"
    assert "DCIM" in s.glossary.keep and "PUE" not in s.glossary.keep

    r = c.delete("/api/glossary").json()
    assert r["uploaded"]["exists"] is False and not local.exists()
    assert s.glossary.phrases == ["base one", "shared"]


def test_backup_name_is_git_ignored():
    import fnmatch
    from pathlib import Path
    ignore = (Path(__file__).resolve().parent.parent / ".gitignore").read_text(encoding="utf-8").splitlines()
    for name in ("config/glossary.local.yaml", "config/glossary.prev.local.yaml"):
        assert any(fnmatch.fnmatch(name, pat) for pat in ignore if pat and not pat.startswith("#")), name


def test_speech_limit_is_reported(tmp_path):
    local = tmp_path / "glossary.local.yaml"
    app = create_app(settings(glossary=Glossary(), glossary_local=str(local)))
    app.state.settings.stt_engine = "assemblyai"   # only the reported limit is read; the stub engines stay
    c = TestClient(app)
    many = "phrases:\n" + "".join(f"  - term {i}\n" for i in range(120))
    local.write_text(many, encoding="utf-8")
    app.state.settings.glossary = Glossary.load(local)
    g = c.get("/api/glossary").json()
    assert g["speech_limit"] == 100 and g["speech_used"] == 100 and g["total"]["phrases"] == 120


def test_other_machines_cannot_upload(app_and_files):
    app, _, local = app_and_files
    c = TestClient(app, client=("192.168.1.50", 5000))
    assert c.post("/api/glossary", json={"text": GOOD}).status_code == 403
    assert c.get("/api/glossary").status_code == 403
    assert not local.exists()
