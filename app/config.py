"""Settings from environment (and an optional .env file)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
BASE_GLOSSARY = ROOT / "config/glossary.yaml"
LOCAL_GLOSSARY = ROOT / "config/glossary.local.yaml"   # git-ignored; uploaded from the control page
MAX_GLOSSARY_BYTES = 256 * 1024
MAX_GLOSSARY_TERMS = 2000


def _load_dotenv(path: Path) -> None:
    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        v = v.split(" #", 1)[0].strip()  # inline comments need a space before '#'
        os.environ.setdefault(k.strip(), v)


@dataclass
class Glossary:
    phrases: list[str] = field(default_factory=list)
    keep: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, *paths: Path) -> "Glossary":
        """Files in order of priority: the first file's phrases come first (engines cap the speech hints,
        e.g. AssemblyAI at 100), so the event / uploaded glossary is passed before the base list."""
        g = cls()
        for p in paths:
            if p.exists():
                d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
                g.phrases += [str(x) for x in d.get("phrases") or []]
                g.keep += [str(x) for x in d.get("keep") or []]
        g.phrases = list(dict.fromkeys(g.phrases))
        g.keep = sorted(set(g.keep), key=len, reverse=True)  # longest first for matching
        return g

    @classmethod
    def parse(cls, text: str) -> "Glossary":
        """An uploaded glossary file: YAML with `phrases:` and/or `keep:` lists of terms. Raises ValueError
        with a message for the control page."""
        if len(text.encode("utf-8")) > MAX_GLOSSARY_BYTES:
            raise ValueError(f"The file is larger than {MAX_GLOSSARY_BYTES // 1024} KB.")
        try:
            d = yaml.safe_load(text)
        except yaml.YAMLError as e:
            raise ValueError(f"Not a valid YAML file: {str(e).splitlines()[0]}") from None
        if not isinstance(d, dict) or not ({"phrases", "keep"} & set(d)):
            raise ValueError("The file needs a `phrases:` list and/or a `keep:` list (see the example).")
        unknown = set(d) - {"phrases", "keep"}
        if unknown:
            raise ValueError(f"Unknown section(s): {', '.join(sorted(map(str, unknown)))}. Use `phrases:` and `keep:`.")
        g = cls()
        for k in ("phrases", "keep"):
            items = d.get(k) or []
            if not isinstance(items, list):
                raise ValueError(f"`{k}:` must be a list, one term per line starting with '- '.")
            if len(items) > MAX_GLOSSARY_TERMS:
                raise ValueError(f"`{k}:` has {len(items)} terms; at most {MAX_GLOSSARY_TERMS}.")
            for x in items:
                if not isinstance(x, (str, int, float)) or not str(x).strip() or len(str(x)) > 100:
                    raise ValueError(f"`{k}:` has an empty, nested or too long (over 100 characters) entry: {str(x)[:40]!r}")
            getattr(g, k).extend(dict.fromkeys(str(x).strip() for x in items))
        return g


@dataclass
class Settings:
    port: int
    stt_engine: str
    translate_engine: str
    google_project: str
    stt_language: str
    target_language: str
    zoom_lang: str
    zoom_max_chars: int
    zoom_cc_url: str
    transcript_dir: str
    glossary: Glossary
    record_dir: str = ""  # from_env defaults to "recordings"
    record_audio: bool = True  # RECORD_AUDIO=0: no WAV; the .txt/.srt transcripts are still saved in record_dir
    openrouter_api_key: str = ""
    translate_model: str = ""
    assemblyai_api_key: str = ""
    stt_model: str = ""
    host: str = "127.0.0.1"
    speaker_gender: str = ""
    soniox_api_key: str = ""
    soniox_model: str = ""
    max_line_chars: int = 50
    glossary_base: str = ""   # files the glossary is (re)loaded from; from_env sets them, tests use temp files
    glossary_local: str = ""

    @classmethod
    def from_env(cls) -> "Settings":
        _load_dotenv(ROOT / ".env")
        e = os.environ.get
        return cls(
            port=int(e("PORT", "8765")),
            stt_engine=e("STT_ENGINE", "stub"),
            translate_engine=e("TRANSLATE_ENGINE", "stub"),
            google_project=e("GOOGLE_CLOUD_PROJECT", ""),
            stt_language=e("STT_LANGUAGE", "en-US"),
            target_language=e("TARGET_LANGUAGE", "th"),
            zoom_lang=e("ZOOM_LANG", "th-TH"),
            zoom_max_chars=int(e("ZOOM_MAX_CHARS", "120")),
            zoom_cc_url=e("ZOOM_CC_URL", ""),
            transcript_dir=e("TRANSCRIPT_DIR", "transcripts"),
            record_dir=e("RECORD_DIR", "recordings"),
            record_audio=e("RECORD_AUDIO", "1").strip().lower() not in ("0", "off", "false", "no"),
            glossary=Glossary.load(LOCAL_GLOSSARY, BASE_GLOSSARY),
            glossary_base=str(BASE_GLOSSARY),
            glossary_local=str(LOCAL_GLOSSARY),
            openrouter_api_key=e("OPENROUTER_API_KEY", ""),
            translate_model=e("TRANSLATE_MODEL", ""),
            assemblyai_api_key=e("ASSEMBLYAI_API_KEY", ""),
            stt_model=e("STT_MODEL", ""),
            host=e("HOST", "127.0.0.1"),
            speaker_gender=e("SPEAKER_GENDER", ""),
            soniox_api_key=e("SONIOX_API_KEY", ""),
            soniox_model=e("SONIOX_MODEL", ""),
            max_line_chars=int(e("MAX_LINE_CHARS", "50")),
        )
