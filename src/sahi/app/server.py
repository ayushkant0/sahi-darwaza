"""Sahi Darwaza web app: FastAPI server.

Run:  source env.sh && uvicorn sahi.app.server:app --host 127.0.0.1 --port 8000
Build in tests:  create_app(engine=MockEngine(), store=MockStore())

The app makes NO model calls itself. Each citizen/desk analysis calls Engine.analyze once (inside it,
Param 2 Embedding via sahi.embed: one POST /v1/embeddings per analysis, cached). An officer override
calls Engine.add_example (one embedding of the corrected example). Nothing else.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import secrets
import threading
import time
import unicodedata
from collections import OrderedDict
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .adapters import EngineAdapter, MockStoreAdapter, now_utc, parse_ts, to_dict
from .mock import MockEngine, MockStore
from .packs import ICON_CATEGORIES, INPUT_LANG_CODES, INPUT_LANGS, LANG_NAMES, UI_LANGS, Packs, pick
from .render import Templates, json_for_html
from .security import DEFAULT_LIMITS, RateLimiter, SecurityMiddleware

log = logging.getLogger("sahi.app")

ROOT = Path(os.environ.get("SAHI_ROOT", Path(__file__).resolve().parents[3]))
APP_DIR = Path(__file__).resolve().parent
STATUSES = ("new", "assigned", "escalated", "resolved")  # same vocabulary as sahi.linking
MAX_TEXT = 5000
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_ID = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
_VOICE_ID = re.compile(r"^[a-f0-9]{32}$")

AUDIO_TYPES = {  # allowlist: mime -> (extension, magic-check)
    "audio/ogg": ("ogg", lambda b: b[:4] == b"OggS"),
    "audio/opus": ("opus", lambda b: b[:4] == b"OggS"),
    "audio/webm": ("webm", lambda b: b[:4] == b"\x1a\x45\xdf\xa3"),
    "audio/mpeg": ("mp3", lambda b: b[:3] == b"ID3" or (len(b) > 1 and b[0] == 0xFF and (b[1] & 0xE0) == 0xE0)),
    "audio/mp3": ("mp3", lambda b: b[:3] == b"ID3" or (len(b) > 1 and b[0] == 0xFF and (b[1] & 0xE0) == 0xE0)),
    "audio/wav": ("wav", lambda b: b[:4] == b"RIFF" and b[8:12] == b"WAVE"),
    "audio/x-wav": ("wav", lambda b: b[:4] == b"RIFF" and b[8:12] == b"WAVE"),
    "audio/wave": ("wav", lambda b: b[:4] == b"RIFF" and b[8:12] == b"WAVE"),
    "audio/mp4": ("m4a", lambda b: b[4:8] == b"ftyp"),
    "audio/x-m4a": ("m4a", lambda b: b[4:8] == b"ftyp"),
    "audio/m4a": ("m4a", lambda b: b[4:8] == b"ftyp"),
    "audio/aac": ("aac", lambda b: b[:4] == b"ADIF" or (len(b) > 1 and b[0] == 0xFF and (b[1] & 0xF6) == 0xF0)),
    "audio/3gpp": ("3gp", lambda b: b[4:8] == b"ftyp"),
    "audio/amr": ("amr", lambda b: b[:5] == b"#!AMR"),
}


# ----------------------------------------------------------------------------- request models
def _clean_text(v: str) -> str:
    v = unicodedata.normalize("NFC", _CTRL.sub(" ", v or "")).strip()
    return v


class ClarifyAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pair: list[str] = Field(min_length=2, max_length=2)
    door: str | None = None


class AnalyzeIn(BaseModel):
    model_config = ConfigDict(extra="ignore")
    text: str = Field(min_length=1, max_length=MAX_TEXT * 2)
    lang_hint: str | None = Field(default=None, max_length=16)
    ui_lang: Literal["en", "hi"] = "en"
    channel: Literal["citizen", "assisted", "desk"] = "citizen"
    clarify_answer: ClarifyAnswer | None = None

    @field_validator("text")
    @classmethod
    def _text(cls, v: str) -> str:
        v = _clean_text(v)
        if not v:
            raise ValueError("empty")
        if len(v) > MAX_TEXT:
            raise ValueError(f"text longer than {MAX_TEXT} characters")
        return v

    @field_validator("lang_hint")
    @classmethod
    def _hint(cls, v):
        if v in (None, "", "auto"):
            return None
        if v not in INPUT_LANG_CODES:
            raise ValueError("unknown language")
        return v


class ComplaintIn(AnalyzeIn):
    complainant_ref: str | None = Field(default=None, max_length=80)
    location: str | None = Field(default=None, max_length=160)
    result_id: str | None = Field(default=None, max_length=64)
    voice_note_id: str | None = Field(default=None, max_length=32)
    channel: Literal["citizen", "assisted", "desk"] = "assisted"

    @field_validator("complainant_ref", "location")
    @classmethod
    def _short(cls, v):
        v = _clean_text(v or "")
        return v or None


class OverrideIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    complaint_id: str = Field(min_length=1, max_length=64)
    door_id: str = Field(min_length=1, max_length=64)
    learn: bool = True


class StatusIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    complaint_id: str = Field(min_length=1, max_length=64)
    status: Literal["new", "assigned", "escalated", "resolved"]


class LoginIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    pin: str = Field(min_length=1, max_length=64)


# ----------------------------------------------------------------------------- state
class AppState:
    def __init__(self, *, engine, store, pack_dir: Path, runtime_dir: Path, desk_pin: str | None):
        self.pack_dir = pack_dir
        self.runtime = runtime_dir
        self.packs = Packs(pack_dir)
        self.templates = Templates(APP_DIR / "templates")
        self._engine_in = engine
        self._store_in = store
        self.engine: EngineAdapter | None = None
        self.store = None
        self.engine_error: str | None = None
        self.store_note = ""
        self.lock = threading.Lock()
        self.recent: OrderedDict[str, dict] = OrderedDict()
        self.audit: dict[str, list[dict]] = {}
        self.voice: dict[str, dict] = {}
        self.voice_by_complaint: dict[str, str] = {}
        self.desk_pin = desk_pin
        self.secret = (os.environ.get("SAHI_SECRET") or secrets.token_hex(32)).encode()
        self.asset_v = self._asset_version()
        self._calls_cache: tuple[Any, dict] | None = None
        self._inbox_cache: tuple[Any, list] | None = None
        self.started = time.time()

    def _asset_version(self) -> str:
        h = hashlib.sha256()
        for p in sorted((APP_DIR / "static").rglob("*")):
            if p.is_file():
                h.update(p.name.encode())
                h.update(str(p.stat().st_mtime_ns).encode())
        return h.hexdigest()[:10]

    # -- lazy init of engine / store -----------------------------------------------------------
    def get_engine(self) -> EngineAdapter | None:
        if self.engine is not None or self.engine_error:
            return self.engine
        with self.lock:
            if self.engine is not None or self.engine_error:
                return self.engine
            eng = self._engine_in
            if eng is not None:
                self.engine = EngineAdapter(eng, is_mock=bool(getattr(eng, "is_mock", False)))
                return self.engine
            if os.environ.get("SAHI_APP_MOCK") == "1":
                self.engine = EngineAdapter(MockEngine(self.packs.doors), is_mock=True, note="forced by SAHI_APP_MOCK=1")
                return self.engine
            try:
                from sahi.embed import get_client  # type: ignore
                from sahi.engine import Engine  # type: ignore
            except ImportError as e:
                log.warning("real engine not importable (%s): using MOCK engine", e)
                self.engine = EngineAdapter(MockEngine(self.packs.doors), is_mock=True, note="engine module not importable")
                return self.engine
            try:
                client = get_client()
                if getattr(client, "backend", "") == "fake" and os.environ.get("SAHI_ALLOW_FAKE") != "1":
                    raise RuntimeError("refusing to serve with the fake embedding backend (set SAHI_EMBED_BACKEND=local or api)")
                t0 = time.time()
                self.engine = EngineAdapter(Engine.load(pack_dir=str(self.pack_dir), client=client), is_mock=False)
                log.info("engine loaded in %.1fs (backend=%s)", time.time() - t0, self.engine.backend)
            except Exception as e:  # do NOT silently fall back to the mock: show an honest error
                log.exception("engine failed to load")
                self.engine_error = f"{type(e).__name__}: {str(e)[:200]}"
            return self.engine

    def get_store(self):
        if self.store is not None:
            return self.store
        with self.lock:
            if self.store is not None:
                return self.store
            st = self._store_in
            if st is not None:
                self.store = st if hasattr(st, "all") else (MockStoreAdapter(st) if getattr(st, "is_mock", False) else _real_store_adapter(st))
                return self.store
            if os.environ.get("SAHI_APP_MOCK") == "1":
                self.store, self.store_note = MockStoreAdapter(MockStore()), "forced by SAHI_APP_MOCK=1"
                return self.store
            try:
                from sahi.linking import ComplaintStore  # type: ignore  # noqa: F401
            except ImportError:
                self.store, self.store_note = MockStoreAdapter(MockStore()), "linking module not importable"
                return self.store
            self.runtime.mkdir(parents=True, exist_ok=True)
            self.store = _real_store_adapter(ComplaintStore(path=str(self.runtime / "complaints.sqlite")))
            return self.store

    # -- audit ---------------------------------------------------------------------------------
    def log_audit(self, cid: str, action: str, **kw) -> dict:
        ev = {"ts": now_utc().isoformat(), "complaint_id": cid, "action": action, "actor": "desk", **kw}
        self.audit.setdefault(cid, []).append(ev)
        try:
            self.runtime.mkdir(parents=True, exist_ok=True)
            with (self.runtime / "audit.jsonl").open("a", encoding="utf-8") as f:
                f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        except OSError as e:  # pragma: no cover
            log.warning("audit write failed: %s", e)
        return ev

    # -- recent analyses (lets /api/complaints reuse a result without a second model call) -----
    def remember(self, text: str, result: dict, vector) -> None:
        rid = str(result.get("id") or "")
        if not rid:
            return
        with self.lock:
            self.recent[rid] = {"sha": hashlib.sha256(text.encode()).hexdigest(), "result": result, "vector": vector, "t": time.time()}
            self.recent.move_to_end(rid)
            while len(self.recent) > 500:
                self.recent.popitem(last=False)

    def recall(self, rid: str | None, text: str) -> dict | None:
        if not rid:
            return None
        with self.lock:
            e = self.recent.get(rid)
        if not e or time.time() - e["t"] > 1800 or e["sha"] != hashlib.sha256(text.encode()).hexdigest():
            return None
        return e

    # -- desk session --------------------------------------------------------------------------
    def make_token(self) -> str:
        exp = str(int(time.time()) + 12 * 3600)
        sig = hmac.new(self.secret, ("desk|" + exp).encode(), hashlib.sha256).hexdigest()
        return exp + "." + sig

    def check_token(self, tok: str | None) -> bool:
        if not self.desk_pin:
            return True
        if not tok or "." not in tok:
            return False
        exp, sig = tok.split(".", 1)
        good = hmac.new(self.secret, ("desk|" + exp).encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, good) and exp.isdigit() and int(exp) > time.time()


def _real_store_adapter(store):
    """Wrap the real sahi.linking store. Imported lazily so the app works before linking exists."""
    from .store_adapter import RealStoreAdapter  # noqa: WPS433
    return RealStoreAdapter(store)


# ----------------------------------------------------------------------------- helpers
def _ui_lang(request: Request) -> str:
    q = request.query_params.get("ui")
    if q in UI_LANGS:
        return q
    c = request.cookies.get("sahi_ui")
    if c in UI_LANGS:
        return c
    al = (request.headers.get("accept-language") or "").lower()
    return "hi" if al.startswith("hi") else "en"


def _lang_label(code: str | None) -> dict:
    code = code or "und"
    auto, en = LANG_NAMES.get(code, (code, code))
    return {"code": code, "autonym": auto, "en": en}


VOICE_MAX_FILES = int(os.environ.get("SAHI_VOICE_MAX_FILES", "500"))
VOICE_MAX_TOTAL = int(os.environ.get("SAHI_VOICE_MAX_MB", "200")) * 1024 * 1024

def _err(status: int, msg: str) -> JSONResponse:
    return JSONResponse({"error": msg}, status_code=status)


def _door_meta(packs: Packs, door_id: str | None) -> dict:
    d = packs.doors.get(door_id or "") or {}
    return {"group": d.get("group"), "police_side": bool(d.get("police_side")), "icon": d.get("icon"),
            "sensitive": bool(d.get("sensitive")), "crisis": bool(d.get("crisis")),
            "escalate_above_station": bool(d.get("escalate_above_station")), "name": d.get("name"),
            "ivr_path": d.get("ivr_path")}


def _enrich(packs: Packs, res: dict, ui: str) -> dict:
    """Add display-only fields (no model involved): language label, door metadata, crisis text fallback."""
    res = dict(res)
    lang = res.get("lang") if isinstance(res.get("lang"), dict) else {"lang": res.get("lang")}
    res["lang_label"] = _lang_label(lang.get("lang"))
    door_ids = [d.get("door_id") for d in res.get("doors") or [] if isinstance(d, dict)]
    for m in res.get("multi_door") or []:
        door_ids.extend(m.get("doors") or [])
    if isinstance(res.get("clarify"), dict):
        door_ids.extend(res["clarify"].get("pair") or [])
    res["door_meta"] = {i: _door_meta(packs, i) for i in door_ids if i}
    crisis = []
    for c in res.get("crisis") or []:
        c = dict(c) if isinstance(c, dict) else {"id": str(c)}
        cid = c.get("id") or c.get("category")
        base = packs.crisis.get(cid or "", {})
        if not c.get("banner") and base.get("banner"):
            c["banner"] = base["banner"]
        if not c.get("helplines") and base.get("helplines"):
            c["helplines"] = base["helplines"]
        crisis.append(c)
    res["crisis"] = crisis
    res["is_mock"] = bool(res.get("mock"))
    return res


def _age_hours(ts) -> float | None:
    d = parse_ts(ts)
    return None if d is None else round((now_utc() - d).total_seconds() / 3600, 1)


# ----------------------------------------------------------------------------- app factory
def create_app(engine=None, store=None, *, pack_dir: str | Path | None = None, runtime_dir: str | Path | None = None,
               rate_limits: dict | None = None, desk_pin: str | None = None, trust_proxy: bool | None = None) -> FastAPI:
    pack_dir = Path(pack_dir or os.environ.get("SAHI_PACK_DIR") or ROOT / "data/packs/core")
    runtime_dir = Path(runtime_dir or os.environ.get("SAHI_RUNTIME_DIR") or ROOT / "data/runtime")
    if desk_pin is None:
        desk_pin = os.environ.get("SAHI_DESK_PIN") or None
    if trust_proxy is None:
        trust_proxy = os.environ.get("SAHI_TRUST_PROXY") == "1"
    S = AppState(engine=engine, store=store, pack_dir=pack_dir, runtime_dir=runtime_dir, desk_pin=desk_pin)

    @asynccontextmanager
    async def lifespan(_app):
        S.get_engine()
        S.get_store()
        yield

    app = FastAPI(title="Sahi Darwaza", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.sahi = S
    limits = dict(DEFAULT_LIMITS)
    limits.update(rate_limits or {})
    app.add_middleware(SecurityMiddleware, limiter=RateLimiter(limits), trust_proxy=trust_proxy)
    app.mount("/static", StaticFiles(directory=APP_DIR / "static"), name="static")

    @app.exception_handler(RequestValidationError)
    async def _validation(_req, exc: RequestValidationError):
        fields = [".".join(str(p) for p in e.get("loc", [])[1:]) for e in exc.errors()]
        msgs = [str(e.get("msg", ""))[:120] for e in exc.errors()]
        return JSONResponse({"error": "invalid input", "fields": fields, "messages": msgs}, status_code=422)

    @app.exception_handler(HTTPException)
    async def _http(_req, exc: HTTPException):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code, headers=getattr(exc, "headers", None))

    def _is_local(request: Request) -> bool:
        # No PIN configured => the desk is open ONLY to the machine itself (a judge running it locally).
        # Behind a proxy every request looks local, so a forwarded header means "not local".
        if any(h in request.headers for h in ("x-forwarded-for", "forwarded", "x-real-ip")):
            return False
        host = request.client.host if request.client else ""
        return host in ("127.0.0.1", "::1", "localhost", "testclient")

    def desk_ok(request: Request) -> bool:
        if not S.desk_pin:
            return _is_local(request)
        return S.check_token(request.cookies.get("sahi_desk"))

    def require_desk(request: Request):
        if not desk_ok(request):
            raise HTTPException(status_code=401, detail="desk login required")

    def engine_or_503() -> EngineAdapter:
        eng = S.get_engine()
        if eng is None:
            raise HTTPException(status_code=503, detail="routing engine unavailable, please try again later")
        return eng

    # ------------------------------------------------------------------------- pages
    def page(request: Request, name: str, title_key: str, page_id: str, extra_boot: dict | None = None) -> HTMLResponse:
        ui = _ui_lang(request)
        strings = S.packs.strings(ui)
        eng = S.get_engine()
        st = S.get_store()
        is_mock = bool(eng and eng.is_mock) or bool(getattr(st, "is_mock", False)) or S.packs.doors_source == "mock"
        boot = {"ui": ui, "page": page_id, "strings": strings, "mock": is_mock,
                "engine_mock": bool(eng and eng.is_mock), "store_mock": bool(getattr(st, "is_mock", False)),
                "engine_error": bool(S.engine_error), "desk_locked": not desk_ok(request),
                "input_langs": [{"code": c, "autonym": a, "en": e} for c, a, e in INPUT_LANGS]}
        alt = S.packs.strings("hi" if ui == "en" else "en")
        boot["strings_alt"] = {k: v for k, v in alt.items() if k.startswith(("slip.", "common.not_legal"))}
        boot.update(extra_boot or {})
        ctx = {"ui_lang": ui, "other_lang": "hi" if ui == "en" else "en", "v": S.asset_v, "page": page_id,
               "title": strings.get(title_key, title_key), "boot_json": json_for_html(boot),
               "mock_class": "" if is_mock else "hidden", "nav_" + page_id: "page"}
        body = S.templates.render(name, strings, ctx)
        resp = HTMLResponse(body)
        resp.headers["cache-control"] = "no-store"
        if request.query_params.get("ui") in UI_LANGS:
            resp.set_cookie("sahi_ui", ui, max_age=365 * 86400, samesite="lax", httponly=True)
        return resp

    @app.get("/", response_class=HTMLResponse)
    def citizen_page(request: Request):
        return page(request, "citizen.html", "page.citizen.title", "citizen")

    @app.get("/assist", response_class=HTMLResponse)
    def assist_page(request: Request):
        return page(request, "assist.html", "page.assist.title", "assist")

    @app.get("/desk", response_class=HTMLResponse)
    def desk_page(request: Request):
        return page(request, "desk.html", "page.desk.title", "desk")

    @app.get("/radar", response_class=HTMLResponse)
    def radar_page(request: Request):
        return page(request, "radar.html", "page.radar.title", "radar")

    @app.get("/ivr", response_class=HTMLResponse)
    def ivr_page(request: Request):
        return page(request, "ivr.html", "page.ivr.title", "ivr")

    @app.get("/about", response_class=HTMLResponse)
    def about_page(request: Request):
        return page(request, "about.html", "page.about.title", "about")

    @app.get("/favicon.ico")
    def favicon():
        return FileResponse(APP_DIR / "static/img/favicon.svg", media_type="image/svg+xml")

    @app.get("/robots.txt")
    def robots():
        return Response("User-agent: *\nDisallow: /desk\nDisallow: /radar\nDisallow: /api/\n", media_type="text/plain")

    # ------------------------------------------------------------------------- citizen API
    @app.post("/api/analyze")
    def api_analyze(body: AnalyzeIn):
        if body.clarify_answer is not None:
            pair = body.clarify_answer.pair
            if not all(S.packs.is_door(p) for p in pair) or (body.clarify_answer.door is not None and body.clarify_answer.door not in pair):
                return _err(422, "invalid clarify answer")
        eng = engine_or_503()
        payload = body.model_dump()
        try:
            res, vec = eng.analyze(payload)
        except HTTPException:
            raise
        except Exception as e:
            log.exception("analyze failed")
            name = type(e).__name__
            if name == "BudgetExceeded":
                return _err(503, "the model budget is used up; the demo is in offline mode")
            return _err(500, "could not analyse this text, please try again")
        S.remember(body.text, res, vec)
        return _enrich(S.packs, res, body.ui_lang)

    @app.post("/api/complaints")
    def api_complaints(body: ComplaintIn):
        if body.voice_note_id and (not _VOICE_ID.match(body.voice_note_id) or body.voice_note_id not in S.voice):
            return _err(422, "unknown voice note")
        cached = S.recall(body.result_id, body.text)
        if cached:
            res, vec = cached["result"], cached["vector"]
        else:
            eng = engine_or_503()
            try:
                res, vec = eng.analyze(body.model_dump(include={"text", "lang_hint", "ui_lang", "channel", "clarify_answer"}))
            except Exception:
                log.exception("analyze failed (complaint)")
                return _err(500, "could not analyse this text, please try again")
        st = S.get_store()
        try:
            cid = st.add(body.text, res, vec, complainant_ref=body.complainant_ref, location=body.location, ts=now_utc(), status="new")
        except Exception:
            log.exception("store add failed")
            return _err(500, "could not save the complaint")
        S._inbox_cache = None
        S.log_audit(cid, "created", channel=body.channel, door=_top_door(res))
        if body.voice_note_id:
            S.voice_by_complaint[cid] = body.voice_note_id
            _save_voice_link(S, cid, body.voice_note_id)
        reps = _safe(lambda: st.repeats(cid), [])
        dups = _safe(lambda: st.duplicates(cid), [])
        return {"complaint_id": cid, "door_id": _top_door(res), "urgency": (res.get("urgency") or {}).get("level", 0),
                "repeats": len(reps), "duplicates": len(dups), "result": _enrich(S.packs, res, body.ui_lang)}

    @app.post("/api/voice-note")
    async def api_voice_note(request: Request):
        mime = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
        if mime not in AUDIO_TYPES:
            return _err(415, "only audio files are accepted")
        data = await request.body()
        if not data:
            return _err(400, "empty file")
        ext, check = AUDIO_TYPES[mime]
        if not check(data[:16]):
            return _err(415, "file content does not look like " + mime)
        vid = secrets.token_hex(16)
        up = S.runtime / "uploads"
        up.mkdir(parents=True, exist_ok=True)
        # Disk guard: total size and count caps for unauthenticated uploads.
        files = [f for f in up.iterdir() if f.suffix != ".json" and f.name != "links.jsonl"]
        if len(files) >= VOICE_MAX_FILES or sum(f.stat().st_size for f in files) + len(data) > VOICE_MAX_TOTAL:
            return _err(507, "voice-note storage is full; please type the complaint instead")
        (up / f"{vid}.{ext}").write_bytes(data)
        meta = {"id": vid, "mime": mime, "ext": ext, "bytes": len(data), "ts": now_utc().isoformat()}
        (up / f"{vid}.json").write_text(json.dumps(meta), encoding="utf-8")
        S.voice[vid] = meta
        return {"voice_note_id": vid, "bytes": len(data), "mime": mime}

    @app.get("/api/doors")
    def api_doors():
        return {"source": S.packs.doors_source, "doors": S.packs.doors_public(),
                "icon_categories": [{"id": i, "doors": [d for d in ds if d in S.packs.doors]} for i, ds in ICON_CATEGORIES]}

    @app.get("/api/card/{door_id}/{lang}")
    def api_card(door_id: str, lang: str):
        if lang not in UI_LANGS or not S.packs.is_door(door_id):
            return _err(404, "unknown door or language")
        card = S.packs.card(door_id, lang)
        if card is None:
            return _err(404, "unknown door or language")
        resp = JSONResponse(card)
        resp.headers["cache-control"] = "public, max-age=600"
        return resp

    @app.get("/api/ivr")
    def api_ivr():
        tree = S.packs.ivr
        source = "pack"
        if not tree:
            tree, source = _generated_ivr(S.packs), "generated"
        return {"source": source, "tree": _sanitize_ivr(tree, S.packs, 0)}

    @app.get("/api/places")
    def api_places():
        resp = JSONResponse({"states": S.packs.places})
        resp.headers["cache-control"] = "public, max-age=3600"
        return resp

    @app.get("/api/health")
    def api_health():
        eng = S.get_engine()
        st = S.get_store()
        return {"status": "ok" if eng is not None else "degraded",
                "engine": "mock" if (eng and eng.is_mock) else ("real" if eng else "error"),
                "engine_note": (eng.note if eng else "") or None, "engine_error": bool(S.engine_error),
                "embed_backend": eng.backend if eng else None, "model": eng.model_id if eng else None,
                "store": "mock" if getattr(st, "is_mock", False) else "real", "store_note": S.store_note or None,
                "doors": len(S.packs.doors), "doors_source": S.packs.doors_source,
                "packs_missing": S.packs.missing, "uptime_s": int(time.time() - S.started), "desk_pin": bool(S.desk_pin)}

    @app.get("/api/model-calls")
    def api_model_calls():
        return _model_call_aggregates(S)

    # ------------------------------------------------------------------------- desk API
    @app.post("/api/desk/login")
    def api_login(body: LoginIn, request: Request):
        if not S.desk_pin:
            if _is_local(request):
                return {"ok": True, "open": True}
            return _err(403, "desk is disabled: set SAHI_DESK_PIN on the server to enable it")
        if not hmac.compare_digest(body.pin.encode(), S.desk_pin.encode()):
            return _err(401, "wrong PIN")
        resp = JSONResponse({"ok": True})
        resp.set_cookie("sahi_desk", S.make_token(), max_age=12 * 3600, httponly=True, samesite="strict",
                        secure=request.url.scheme == "https", path="/")
        return resp

    @app.post("/api/desk/logout")
    def api_logout():
        resp = JSONResponse({"ok": True})
        resp.delete_cookie("sahi_desk", path="/")
        return resp

    @app.get("/api/inbox")
    def api_inbox(request: Request, door: str | None = Query(None, max_length=64), urgency: int | None = Query(None, ge=0, le=3),
                  status: str | None = Query(None, max_length=20), limit: int = Query(200, ge=1, le=1000), ui: str = Query("en")):
        require_desk(request)
        if door and door != "_unmatched" and not S.packs.is_door(door):
            return _err(422, "unknown door")
        if status and status not in STATUSES and status != "open":
            return _err(422, "unknown status")
        ui = ui if ui in UI_LANGS else "en"
        rows = _inbox_rows(S)
        out = []
        for r in rows:
            if door == "_unmatched" and r["door_id"]:
                continue
            if door and door != "_unmatched" and r["door_id"] != door:
                continue
            if urgency is not None and r["urgency"] != urgency:
                continue
            if status == "open" and r["status"] == "resolved":
                continue
            if status and status != "open" and r["status"] != status:
                continue
            out.append(r)
        by_door: dict[str, int] = {}
        for r in rows:
            by_door[r["door_id"] or "_unmatched"] = by_door.get(r["door_id"] or "_unmatched", 0) + 1
        return {"total": len(rows), "count": len(out), "items": [_row_public(S, r, ui) for r in out[:limit]],
                "by_door": by_door, "mock": bool(getattr(S.get_store(), "is_mock", False))}

    @app.get("/api/complaint/{cid}")
    def api_complaint(cid: str, request: Request, officer_lang: str = Query("en"), ui: str = Query("en")):
        require_desk(request)
        if not _ID.match(cid):
            return _err(404, "not found")
        officer_lang = officer_lang if officer_lang in UI_LANGS else "en"
        ui = ui if ui in UI_LANGS else "en"
        st = S.get_store()
        it = _safe(lambda: st.get(cid), None)
        if not it:
            return _err(404, "not found")
        return _complaint_detail(S, st, it, officer_lang, ui)

    @app.post("/api/override")
    def api_override(body: OverrideIn, request: Request):
        require_desk(request)
        if not S.packs.is_door(body.door_id):
            return _err(422, "unknown door")
        st = S.get_store()
        it = _safe(lambda: st.get(body.complaint_id), None) if _ID.match(body.complaint_id) else None
        if not it:
            return _err(404, "not found")
        old = it.get("door_id")
        if old == body.door_id:
            return {"ok": True, "unchanged": True}
        st.set_door(body.complaint_id, body.door_id)
        learned = False
        if body.learn and body.door_id != "not_a_complaint":
            eng = S.get_engine()
            if eng is not None:
                try:
                    # learn from the MASKED text so no personal data enters the knowledge base
                    eng.add_example(body.door_id, it.get("text_masked") or "", it.get("lang") or "und")
                    learned = True
                except Exception:
                    log.exception("add_example failed")
        S._inbox_cache = None
        ev = S.log_audit(body.complaint_id, "override", door_from=old, door_to=body.door_id, learned=learned)
        return {"ok": True, "learned": learned, "audit": ev}

    @app.post("/api/status")
    def api_status(body: StatusIn, request: Request):
        require_desk(request)
        st = S.get_store()
        it = _safe(lambda: st.get(body.complaint_id), None) if _ID.match(body.complaint_id) else None
        if not it:
            return _err(404, "not found")
        old = it.get("status")
        if old == body.status:
            return {"ok": True, "unchanged": True}
        st.set_status(body.complaint_id, body.status)
        S._inbox_cache = None
        ev = S.log_audit(body.complaint_id, "status", status_from=old, status_to=body.status)
        return {"ok": True, "audit": ev}

    @app.get("/api/campaigns")
    def api_campaigns(request: Request):
        require_desk(request)
        st = S.get_store()
        return {"campaigns": [_campaign_public(c) for c in _safe(st.campaigns, [])]}

    @app.get("/api/radar")
    def api_radar(request: Request, weeks: int = Query(8, ge=2, le=26)):
        require_desk(request)
        st = S.get_store()
        r = to_dict(_safe(lambda: st.radar(weeks), {})) or {}
        r = _radar_public(r)
        r["campaigns"] = [_campaign_public(c) for c in _safe(st.campaigns, [])]
        r["unmatched"] = [_cluster_public(c) for c in _safe(st.unmatched, [])]
        r["mock"] = bool(getattr(st, "is_mock", False))
        return r

    @app.get("/api/voice-note/{vid}")
    def api_voice_get(vid: str, request: Request):
        require_desk(request)
        if not _VOICE_ID.match(vid):
            return _err(404, "not found")
        meta = S.voice.get(vid) or _load_voice_meta(S, vid)
        if not meta:
            return _err(404, "not found")
        p = (S.runtime / "uploads" / f"{vid}.{meta['ext']}").resolve()
        if (S.runtime / "uploads").resolve() not in p.parents or not p.is_file():
            return _err(404, "not found")
        resp = FileResponse(p, media_type=meta["mime"])
        resp.headers["content-security-policy"] = "default-src 'none'; sandbox"
        resp.headers["cache-control"] = "private, no-store"
        return resp

    @app.get("/api/{rest:path}")
    def api_404(rest: str):
        return _err(404, "not found")

    @app.get("/index.html")
    def index_redirect():
        return RedirectResponse("/", status_code=301)

    return app


# ----------------------------------------------------------------------------- helpers (module level)
def _safe(fn, default):
    try:
        v = fn()
        return default if v is None else v
    except Exception:
        log.exception("store/linking call failed")
        return default


def _top_door(res: dict) -> str | None:
    if res.get("abstain"):
        return None
    ds = res.get("doors") or []
    return ds[0].get("door_id") if ds and isinstance(ds[0], dict) else None


def _save_voice_link(S: AppState, cid: str, vid: str) -> None:
    try:
        with (S.runtime / "uploads" / "links.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"complaint_id": cid, "voice_note_id": vid}) + "\n")
    except OSError:  # pragma: no cover
        pass


def _load_voice_meta(S: AppState, vid: str) -> dict | None:
    p = S.runtime / "uploads" / f"{vid}.json"
    if p.is_file():
        try:
            meta = json.loads(p.read_text(encoding="utf-8"))
            if meta.get("mime") in AUDIO_TYPES and meta.get("ext") == AUDIO_TYPES[meta["mime"]][0]:
                S.voice[vid] = meta
                return meta
        except ValueError:
            return None
    return None


def _voice_for(S: AppState, cid: str) -> str | None:
    if cid in S.voice_by_complaint:
        return S.voice_by_complaint[cid]
    p = S.runtime / "uploads" / "links.jsonl"
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("complaint_id") and _VOICE_ID.match(str(e.get("voice_note_id", ""))):
                S.voice_by_complaint[e["complaint_id"]] = e["voice_note_id"]
    return S.voice_by_complaint.get(cid)


def _inbox_rows(S: AppState) -> list[dict]:
    """All complaints with link badges. Cached until the store changes."""
    st = S.get_store()
    ver = _safe(st.version, None) if hasattr(st, "version") else None
    if S._inbox_cache is not None and ver is not None and S._inbox_cache[0] == ver:
        return S._inbox_cache[1]
    items = _safe(st.all, [])
    camp_of: dict[str, str] = {}
    for c in _safe(st.campaigns, []):
        c = to_dict(c)
        for i in c.get("complaint_ids") or c.get("members") or []:
            camp_of[str(i)] = str(c.get("id"))
    rows = []
    for it in items:
        it = dict(it)
        cid = str(it.get("id"))
        reps = it["repeats"] if "repeats" in it else _safe(lambda: st.repeats(cid), [])
        dups = it["duplicates"] if "duplicates" in it else _safe(lambda: st.duplicates(cid), [])
        n_rep = reps if isinstance(reps, int) else len(reps)
        n_dup = dups if isinstance(dups, int) else len(dups)
        dmeta = S.packs.doors.get(it.get("door_id") or "") or {}
        it["escalate"] = bool(it.get("escalate")) or bool(dmeta.get("escalate_above_station")) or it.get("status") == "escalated"
        it["sensitive"] = bool(it.get("sensitive")) or bool(dmeta.get("sensitive"))
        it["badges"] = {"repeat": n_rep + 1 if n_rep else 0, "duplicate": n_dup, "campaign": camp_of.get(cid),
                        "sensitive": it["sensitive"], "escalate": it["escalate"] or n_rep + 1 >= 3}
        rows.append(it)
    rows.sort(key=lambda r: (-(r.get("urgency") or 0) - (1 if r["badges"]["escalate"] else 0),
                             -(parse_ts(r.get("ts")) or now_utc()).timestamp()))
    S._inbox_cache = (ver, rows) if ver is not None else None
    return rows


def _row_public(S: AppState, r: dict, ui: str) -> dict:
    door = r.get("door_id")
    sensitive = bool(r.get("sensitive"))
    snippet = "" if sensitive else (r.get("text_masked") or "")[:160]
    return {"id": r.get("id"), "ts": r.get("ts"), "age_hours": _age_hours(r.get("ts")), "lang": r.get("lang"),
            "lang_label": _lang_label(r.get("lang")), "door_id": door,
            "door_name": pick((S.packs.doors.get(door or "") or {}).get("name"), ui) if door else None,
            "urgency": r.get("urgency") or 0, "status": r.get("status") or "new", "badges": r.get("badges") or {},
            "snippet": snippet, "location": r.get("location"), "synthetic": bool(r.get("synthetic"))}


def _complaint_detail(S: AppState, st, it: dict, officer_lang: str, ui: str) -> dict:
    cid = str(it.get("id"))
    res = it.get("result") or {}
    door = it.get("door_id")
    reps = [to_dict(x) for x in _safe(lambda: st.repeats(cid), [])]
    dups = [to_dict(x) for x in _safe(lambda: st.duplicates(cid), [])]
    camp = None
    for c in _safe(st.campaigns, []):
        c = to_dict(c)
        if cid in [str(x) for x in (c.get("complaint_ids") or c.get("members") or [])]:
            camp = _campaign_public(c)
            break
    masked = it.get("text_masked") or ""
    # meaning bridge (no translation, no extra model call)
    bridge_examples = None
    eng = S.get_engine()
    if eng is not None and it.get("vector") is not None:
        bridge_examples = eng.nearest_examples(text=masked, vector=it.get("vector"), lang=officer_lang, k=3, door_id=None)
    source = "nearest"
    if not bridge_examples:
        reasons = [r for d in (res.get("doors") or []) for r in (d.get("reasons") or [])
                   if r.get("kind") == "example" and r.get("lang") == officer_lang]
        bridge_examples = [{"text": r.get("text"), "lang": r.get("lang"), "score": r.get("score")} for r in reasons[:3]]
    if not bridge_examples:
        source = "typical"
        bridge_examples = [{"text": e.get("text"), "lang": e.get("lang"), "door": e.get("door")}
                           for e in S.packs.examples_for(door, officer_lang, 3)]
    translit, translit_note = _transliterate(masked, officer_lang, it.get("lang"))
    vid = _voice_for(S, cid)
    lang = it.get("lang")
    return {
        "id": cid, "ts": it.get("ts"), "age_hours": _age_hours(it.get("ts")), "status": it.get("status") or "new",
        "door_id": door, "door_name": pick((S.packs.doors.get(door or "") or {}).get("name"), ui) if door else None,
        "door_ids": it.get("door_ids") or [d.get("door_id") for d in res.get("doors") or []],
        "lang": lang, "lang_label": _lang_label(lang), "urgency": it.get("urgency") or 0,
        "urgency_reasons": (res.get("urgency") or {}).get("reasons") or [],
        "text_masked": masked, "location": it.get("location"), "sensitive": bool(it.get("sensitive")),
        "escalate": bool(it.get("escalate")), "synthetic": bool(it.get("synthetic")),
        "entities": _entities_public(it.get("entities") or res.get("entities") or {}),
        "reasons": [r for d in (res.get("doors") or [])[:1] for r in (d.get("reasons") or [])][:5],
        "bridge": {"officer_lang": officer_lang, "examples": bridge_examples, "source": source,
                   "transliteration": translit, "transliteration_note": translit_note},
        "linked": {"repeats": reps[:20], "duplicates": dups[:20], "campaign": camp},
        "audit": S.audit.get(cid, []), "voice_note_id": vid,
    }


def _entities_public(ent: dict) -> dict:
    ent = to_dict(ent) or {}
    keep = ("phones", "upi_ids", "urls", "domains", "emails", "bank_accounts", "ifsc", "amounts_inr", "card_last4", "aadhaar_like", "time_refs", "apps")
    out = {}
    for k in keep:
        v = ent.get(k)
        if v:
            out[k] = [x if isinstance(x, (str, int, float)) else to_dict(x) for x in v][:20]
    return out


_SCRIPT_OF_LANG = {"hi": "Devanagari", "mr": "Devanagari", "ne": "Devanagari", "mai": "Devanagari", "kok": "Devanagari",
                   "doi": "Devanagari", "brx": "Devanagari", "sa": "Devanagari", "bn": "Bengali", "as": "Bengali",
                   "pa": "Gurmukhi", "gu": "Gujarati", "or": "Oriya", "ta": "Tamil", "te": "Telugu", "kn": "Kannada",
                   "ml": "Malayalam", "en": "Latin", "hi-Latn": "Latin", "sat": "Ol_Chiki", "mni": "Meetei_Mayek",
                   "ur": "Arabic", "ks": "Arabic", "sd": "Arabic"}


def _transliterate(text: str, officer_lang: str, src_lang: str | None) -> tuple[str | None, str | None]:
    target = "Devanagari" if officer_lang == "hi" else "Latin"
    if _SCRIPT_OF_LANG.get(src_lang or "", None) == target:
        return None, "same_script"
    try:
        from sahi.text import transliterate  # type: ignore
    except ImportError:
        return None, "unavailable"
    try:
        out = transliterate(text, target)
    except Exception:  # contract says never raises; be safe anyway
        return None, "unavailable"
    if not out or out == text:
        return None, "unsupported_script"
    return out[:6000], None


def _keys_of(x) -> list:
    if isinstance(x, dict):
        return [k for k, _ in sorted(x.items(), key=lambda kv: -(kv[1] if isinstance(kv[1], (int, float)) else 0))]
    return list(x or [])


def _campaign_public(c) -> dict:
    c = to_dict(c) or {}
    ids = c.get("complaint_ids") or c.get("members") or []
    ev = []
    for k in c.get("shared_keys") or []:  # prefer masked display keys
        ev.append(str(k.get("display") or k.get("key")) if isinstance(k, dict) else str(k))
    for b in c.get("brands") or []:
        ev.append("'" + str(b.get("brand") if isinstance(b, dict) else b) + "'")
    if not ev:
        for e in c.get("evidence") or c.get("keys") or []:
            ev.append(str(e.get("text") or e.get("key")) if isinstance(e, dict) else str(e))
    return {"id": c.get("id"), "size": c.get("size") or len(ids), "victims": c.get("victims") or c.get("n_complainants") or len(ids),
            "languages": _keys_of(c.get("languages")), "states": _keys_of(c.get("states")),
            "total_inr": c.get("total_inr") or c.get("total_amount") or c.get("total_loss_inr") or 0, "evidence": ev[:12],
            "doors": _keys_of(c.get("doors")), "first_seen": c.get("first_seen"), "last_seen": c.get("last_seen"),
            "label": c.get("label"), "complaint_ids": [str(x) for x in ids][:200]}


def _cluster_public(c) -> dict:
    c = to_dict(c) or {}
    ids = c.get("complaint_ids") or c.get("members") or []
    ex = []
    for r in (c.get("examples") or c.get("representatives") or [])[:5]:
        ex.append(str(r.get("text_masked") or r.get("text") or "")[:200] if isinstance(r, dict) else str(r)[:200])
    return {"id": c.get("id"), "size": c.get("size") or len(ids), "examples": ex,
            "languages": _keys_of(c.get("languages")), "suggested_doors": _keys_of(c.get("suggested_doors"))[:3],
            "complaint_ids": [str(x) for x in ids][:100]}


def _radar_public(r: dict) -> dict:
    counts = r.get("counts") or r.get("doors") or r.get("counts_per_door") or r.get("per_door") or {}
    weeks = r.get("weeks") or [str(w)[:10] for w in (r.get("week_starts") or [])]
    if isinstance(counts, list):  # list of {door_id, counts}
        counts = {x.get("door_id") or x.get("door"): x.get("counts") or [] for x in counts if isinstance(x, dict)}
    reps = r.get("top_repeats") or r.get("repeats") or r.get("top_unresolved_repeats") or []
    if isinstance(reps, dict):
        reps = reps.get("top") or reps.get("items") or reps.get("chains") or []
    rising = r.get("rising") or r.get("rising_doors") or []
    if isinstance(rising, dict):
        rising = rising.get("top") or rising.get("items") or []
    out_reps = []
    for x in reps if isinstance(reps, list) else []:
        if isinstance(x, dict):
            out_reps.append({"complaint_id": x.get("complaint_id") or x.get("id") or (x.get("chain_ids") or [""])[-1],
                             "door_id": x.get("door_id") or x.get("door"), "count": x.get("count") or len(x.get("chain_ids") or []),
                             "first_seen": x.get("first_seen"), "status": x.get("status") or "new"})
    out_rise = []
    for x in rising if isinstance(rising, list) else []:
        if isinstance(x, dict):
            out_rise.append({"door_id": x.get("door_id") or x.get("door"), "this_week": x.get("this_week") or x.get("last") or x.get("count"),
                             "prev_avg": x.get("prev_avg") or x.get("baseline") or x.get("avg")})
    return {"weeks": weeks, "counts": counts, "rising": out_rise, "top_repeats": out_reps, "totals": r.get("totals")}


def _model_call_aggregates(S: AppState) -> dict:
    p = Path(os.environ.get("SAHI_CALL_LOG") or ROOT / "data/runtime/model_calls.jsonl")  # written by sahi.embed
    key = None
    if p.is_file():
        stt = p.stat()
        key = (stt.st_size, stt.st_mtime_ns)
        if S._calls_cache and S._calls_cache[0] == key:
            return S._calls_cache[1]
    groups: dict[tuple, dict] = {}
    total = {"calls": 0, "inputs": 0, "errors": 0}
    first = last = None
    if p.is_file():
        with p.open(encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                k = (str(e.get("backend")), str(e.get("endpoint")), str(e.get("purpose")))
                g = groups.setdefault(k, {"backend": k[0], "endpoint": k[1], "purpose": k[2], "calls": 0, "inputs": 0, "errors": 0, "latency_ms_sum": 0.0})
                g["calls"] += 1
                g["inputs"] += int(e.get("n_inputs") or 0)
                ok = str(e.get("status", "ok")).lower() in ("ok", "200", "success", "cached")
                g["errors"] += 0 if ok else 1
                g["latency_ms_sum"] += float(e.get("latency_ms") or 0)
                total["calls"] += 1
                total["inputs"] += int(e.get("n_inputs") or 0)
                total["errors"] += 0 if ok else 1
                ts = e.get("ts")
                if ts:
                    first = ts if first is None else min(first, ts)
                    last = ts if last is None else max(last, ts)
    rows = []
    for g in groups.values():
        g["avg_latency_ms"] = round(g.pop("latency_ms_sum") / g["calls"], 1) if g["calls"] else None
        rows.append(g)
    rows.sort(key=lambda g: -g["calls"])
    eng = S.get_engine()
    out = {"total": total, "groups": rows, "first_ts": first, "last_ts": last,
           "model": eng.model_id if eng else None, "backend": eng.backend if eng else None,
           "endpoints_allowed": ["/v1/embeddings"]}
    if key:
        S._calls_cache = (key, out)
    return out


def _generated_ivr(packs: Packs) -> dict:
    """If ivr.yaml is missing, build a 2-level DTMF tree from the icon categories (no AI)."""
    labels = {"money": ("Money lost or cheated", "पैसे गए या धोखा"), "threat": ("Threat, violence or danger", "धमकी, हिंसा या ख़तरा"),
              "online": ("Phone or online problem", "फ़ोन या ऑनलाइन समस्या"), "missing": ("Someone is missing", "कोई लापता है"),
              "home": ("Home, land or rent", "घर, ज़मीन या किराया"), "work": ("Work or wages", "काम या मज़दूरी"),
              "shop": ("Shop, order or service", "दुकान, ऑर्डर या सेवा"), "govt": ("Government office or officials", "सरकारी दफ़्तर या अधिकारी"),
              "civic": ("Street, water, power or traffic", "सड़क, पानी, बिजली या यातायात"), "family": ("Family matter", "पारिवारिक मामला")}
    opts = []
    for n, (cat, doors) in enumerate(ICON_CATEGORIES[:9], start=1):
        sub = []
        for m, d in enumerate([x for x in doors if x in packs.doors][:8], start=1):
            sub.append({"key": str(m), "label": packs.doors[d].get("name"), "door": d})
        en, hi = labels[cat]
        opts.append({"key": str(n), "label": {"en": en, "hi": hi},
                     "next": {"prompt": {"en": "Choose the closest match.", "hi": "सबसे मिलता-जुलता चुनें।"}, "options": sub}})
    return {"prompt": {"en": "Welcome to Sahi Darwaza. In danger now? Hang up and dial 112. Otherwise choose:",
                       "hi": "सही दरवाज़ा में स्वागत है। अभी ख़तरे में हैं? फ़ोन रखकर 112 डायल करें। नहीं तो चुनें:"},
            "options": opts}


def _sanitize_ivr(node, packs: Packs, depth: int):
    if depth > 6 or not isinstance(node, dict):
        return None
    out = {"prompt": node.get("prompt")}
    opts = []
    for o in (node.get("options") or [])[:12]:
        if not isinstance(o, dict):
            continue
        key = str(o.get("key", ""))[:2]
        if not re.fullmatch(r"[0-9*#]{1,2}", key):
            continue
        item = {"key": key, "label": o.get("label")}
        if o.get("door") and packs.is_door(str(o["door"])):
            item["door"] = o["door"]
        elif isinstance(o.get("next"), dict):
            nxt = _sanitize_ivr(o["next"], packs, depth + 1)
            if nxt:
                item["next"] = nxt
        else:
            continue
        opts.append(item)
    out["options"] = opts
    return out


app = create_app()
