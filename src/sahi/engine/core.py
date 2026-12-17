"""Sahi Darwaza routing engine (docs/CONTRACTS.md section 5, docs/DESIGN.md sections 3, 5, 6).

    from sahi.embed import get_client
    from sahi.engine import Engine, AnalyzeRequest
    eng = Engine.load("data/packs/core", client=get_client())
    res = eng.analyze(AnalyzeRequest(text="mera upi se 20000 kat gaya abhi", ui_lang="hi"))

Model use: Param 2 Embedding only, always through ``sahi.embed`` (one ``client.embed`` call per
analyze; the pack is embedded once at load; the client cache makes repeats free). Everything else
is numpy arithmetic and rules. Never calls /v1/rerank or /v1/score.
"""
from __future__ import annotations

import json
import re
import logging
import os
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

# "no money lost" / "paise nahi gaye": a fraud attempt without loss is not a golden-hour case.
_NO_MONEY_LOST = re.compile(r"(?i)\bno money (?:was )?(?:lost|deducted|debited)\b|\b(?:didn'?t|did not|have not|haven'?t) (?:lose|lost)\b"
                            r"|\bnot lost any\b|paise? nahi (?:gaye|kate|kata|nikle)|paisa nahi gaya|koi paisa nahi|"
                            r"पैसे नहीं (?:गए|कटे|निकले)|पैसा नहीं गया|कोई पैसा नहीं")

import numpy as np

from ..kb import Door, Example, Pack, Thresholds, load_pack, pick
from ..kb.loader import _DEFAULT
from .config import EngineConfig
from .index import DoorIndex, ProtoIndex, cut
from .rules import BLOCKING_FLAGS, DEFAULT_MONEY_LOST, KeywordMatcher, quality_flags, recency_hours
from .schema import (AnalyzeRequest, AnalyzeResult, Clarify, ClarifyOptionOut, CrisisHit, DoorHit, DoorScore,
                     MultiDoor, Reason, Urgency)
from .textops import TextOps, field_of

log = logging.getLogger("sahi.engine")

ESCALATION_DOORS_FALLBACK = ("complaint_against_police", "corruption_officials")
MAX_TEXT_CHARS = 5000

# Short rule-reason texts shown in the UI (curated, not generated).
_MSG = {
    "fallback": {"en": "No door matched confidently. These offices help with any problem and can guide you.",
                 "hi": "कोई दरवाज़ा पक्का मेल नहीं खाया। ये कार्यालय किसी भी समस्या में मदद और मार्गदर्शन करते हैं।"},
    "maybe": {"en": "Possible match, low confidence.", "hi": "संभावित मेल, कम भरोसा।"},
    "conflict_guard": {"en": "The complaint is about the police or an official, so it goes above the local station.",
                       "hi": "शिकायत पुलिस या किसी अधिकारी के बारे में है, इसलिए यह स्थानीय थाने से ऊपर जाती है।"},
    "crisis": {"en": "Safety first: this looks like an emergency.", "hi": "सुरक्षा पहले: यह आपात स्थिति लगती है।"},
    "clarified": {"en": "You chose this answer.", "hi": "आपने यह उत्तर चुना।"},
    "nac_skip": {"en": "Looks like a complaint despite greeting/test words.",
                 "hi": "अभिवादन/टेस्ट शब्दों के बावजूद यह शिकायत लगती है।"},
}
_URG = {
    "crisis": {"en": "safety emergency", "hi": "सुरक्षा आपात स्थिति"},
    "golden_hour": {"en": "money lost recently: report within the golden hour", "hi": "हाल में पैसा गया: गोल्डन ऑवर में रिपोर्ट करें"},
    "door": {"en": "type of problem: {door}", "hi": "समस्या का प्रकार: {door}"},
    "proto": {"en": "similar to urgent cases (level {lvl})", "hi": "तत्काल मामलों जैसा (स्तर {lvl})"},
    "signal": {"en": "mentions {sig}: \"{word}\"", "hi": "{sig} का ज़िक्र: \"{word}\""},
    "recent": {"en": "happened within the last {h} h", "hi": "पिछले {h} घंटे में हुआ"},
}
_SIG_NAMES = {
    "weapons": {"en": "a weapon", "hi": "हथियार"}, "minors": {"en": "a child", "hi": "बच्चा"},
    "ongoing": {"en": "it is still happening", "hi": "अभी भी जारी"},
    "happening_now": {"en": "it is happening right now", "hi": "अभी हो रहा है"},
}


def _m(table: dict, key: str, lang: str, **kw) -> str:
    t = table[key].get(lang) or table[key]["en"]
    return t.format(**kw) if kw else t


@dataclass
class _View:
    kind: str                # positive | counter | learned | mandate
    door: str
    lang: str
    text: str
    ex_id: str | None = None
    listed_under: str | None = None


@dataclass
class _State:
    """Immutable snapshot used by analyze(); swapped atomically by add_example()."""
    dims: int
    door_index: DoorIndex
    ex_views: list[_View]
    ex_lang: np.ndarray
    mand_views: list[_View]
    crisis_index: ProtoIndex
    crisis_views: list[tuple[int, str, str]]       # (category idx, lang, text)
    urg_index: ProtoIndex
    urg_levels: list[int]                          # group idx -> level
    urg_views: list[tuple[int, str, str]]


class Engine:
    # ---------------------------------------------------------------------------------- construction

    def __init__(self, pack: Pack, client: Any, config: EngineConfig | None = None, text_ops: TextOps | None = None,
                 *, _raw: dict | None = None):
        self.pack = pack
        self.client = client
        self.config = (config or EngineConfig()).validate()
        self.text = text_ops or TextOps.default()
        self.door_ids: list[str] = list(pack.doors)
        self.door_pos: dict[str, int] = {d: i for i, d in enumerate(self.door_ids)}
        self._lock = threading.RLock()
        self._learned_path: Path | None = pack.learned_path
        cfg = self.config
        missing_fb = [d for d in cfg.fallback_doors if d not in pack.doors]
        if missing_fb:
            log.warning("fallback doors missing from pack: %s", missing_fb)
        self._fallback = [d for d in cfg.fallback_doors if d in pack.doors]
        flagged = [d.id for d in pack.doors.values() if d.escalate_above_station]
        self._escalation = flagged or [d for d in ESCALATION_DOORS_FALLBACK if d in pack.doors]
        cmap = dict(cfg.crisis_category_doors)
        self._crisis_door: dict[str, str | None] = {}
        for c in pack.crisis:
            d = c.door or cmap.get(c.id)
            self._crisis_door[c.id] = d if d in pack.doors else None
        self._crisis_kw = KeywordMatcher({c.id: c.all_keywords() for c in pack.crisis})
        sig_groups: dict[str, list[tuple[str, str]]] = {}
        for name, by_lang in pack.urgency.signals.items():
            sig_groups[name] = [(lg, w) for lg, ws in by_lang.items() for w in ws]
        ml = sig_groups.setdefault("money_lost", [])
        ml.extend(sig_groups.pop("money_just_lost", []))  # pack alias
        ml.extend((lg, w) for lg, ws in DEFAULT_MONEY_LOST.items() for w in ws)
        self._signals = KeywordMatcher(sig_groups)
        self._raw = _raw if _raw is not None else self._embed_pack()
        self._state = self._build_state(self._raw)

    @classmethod
    def load(cls, pack_dir: str | os.PathLike = "data/packs/core", client: Any = None,
             config: EngineConfig | None = None, *, strict: bool = True, learned_path: Any = _DEFAULT,
             text_ops: TextOps | None = None) -> "Engine":
        """Load the pack and embed every view once (through the client's cache).

        learned_path: officer-added examples JSONL (default data/runtime/learned_examples.jsonl).
                      Pass None to disable (evaluation should, to avoid leakage).
        """
        if client is None:
            from ..embed import get_client
            client = get_client()
        cfg = (config or EngineConfig()).validate()
        if not cfg.use_learned:
            learned_path = None
        pack = load_pack(pack_dir, strict=strict, learned_path=learned_path)
        return cls(pack, client, cfg, text_ops)

    def with_config(self, config: EngineConfig) -> "Engine":
        """A new engine on the same pack with another config. Re-uses the embedded views unless
        ``doc_instruction`` or ``mandate_langs`` change (then only cache misses reach the model)."""
        config = config.validate()
        same = (config.doc_instruction == self.config.doc_instruction
                and tuple(config.mandate_langs) == tuple(self.config.mandate_langs))
        return Engine(self.pack, self.client, config, self.text, _raw=self._raw if same else None)

    # ---------------------------------------------------------------------------------- embedding

    def _embed_docs(self, texts: list[str], purpose: str = "index") -> np.ndarray:
        if not texts:
            return np.zeros((0, 2048), np.float32)
        uniq = list(dict.fromkeys(texts))
        vecs = np.asarray(self.client.embed(uniq, instruction=self.config.doc_instruction, purpose=purpose),
                          dtype=np.float32)
        pos = {t: i for i, t in enumerate(uniq)}
        return vecs[[pos[t] for t in texts]]

    def _embed_pack(self) -> dict:
        p, cfg = self.pack, self.config
        ex_views = [_View(kind=e.kind, door=e.door, lang=e.lang, text=e.text, ex_id=e.id, listed_under=e.listed_under)
                    for e in p.all_examples()]
        mand_views = []
        for d in p.doors.values():
            for lg in cfg.mandate_langs:
                t = d.mandate.get(lg)
                if t:
                    mand_views.append(_View(kind="mandate", door=d.id, lang=lg, text=t))
            if not any(v.door == d.id for v in mand_views):     # door has no mandate in the chosen langs
                lg, t = next(iter(d.mandate.items()))
                mand_views.append(_View(kind="mandate", door=d.id, lang=lg, text=t))
        crisis_views = [(ci, lg, t) for ci, c in enumerate(p.crisis) for lg, t in c.all_prototypes()]
        levels = sorted(p.urgency.levels)
        urg_views = [(levels.index(lvl), lg, t) for lvl, lg, t in p.urgency.all_prototypes()]
        texts = ([v.text for v in ex_views] + [v.text for v in mand_views] + [t for _c, _l, t in crisis_views]
                 + [t for _g, _l, t in urg_views])
        t0 = time.perf_counter()
        vecs = self._embed_docs(texts)
        log.info("embedded %d pack views (%d unique) in %.1fs", len(texts), len(set(texts)), time.perf_counter() - t0)
        a, b, c = len(ex_views), len(mand_views), len(crisis_views)
        return {
            "ex_views": ex_views, "ex": vecs[:a],
            "mand_views": mand_views, "mand": vecs[a:a + b],
            "crisis_views": crisis_views, "crisis": vecs[a + b:a + b + c],
            "urg_views": urg_views, "urg": vecs[a + b + c:], "urg_levels": levels,
        }

    def _build_state(self, raw: dict) -> _State:
        cfg = self.config
        keep = [i for i, v in enumerate(raw["ex_views"])
                if (cfg.use_counter or v.kind != "counter") and (cfg.use_learned or v.kind != "learned")]
        ex_views = [raw["ex_views"][i] for i in keep]
        ex = raw["ex"][keep] if keep else np.zeros((0, raw["ex"].shape[1] if raw["ex"].ndim == 2 else 2048), np.float32)
        dims = cfg.dims
        ex_d = cut(ex, dims) if len(ex) else np.zeros((0, dims), np.float32)
        mand_d = cut(raw["mand"], dims) if len(raw["mand"]) else np.zeros((0, dims), np.float32)
        di = DoorIndex(len(self.door_ids), ex_d, np.array([self.door_pos[v.door] for v in ex_views], np.int64),
                       mand_d, np.array([self.door_pos[v.door] for v in raw["mand_views"]], np.int64),
                       knn_k=cfg.knn_k, ex_topm=cfg.ex_topm, w_knn=cfg.w_knn, w_max=cfg.w_max, w_mandate=cfg.w_mandate,
                       near_dup=cfg.near_dup)
        cv = raw["crisis"]
        ci = ProtoIndex(cut(cv, dims) if len(cv) else np.zeros((0, dims), np.float32),
                        np.array([c for c, _l, _t in raw["crisis_views"]], np.int64), len(self.pack.crisis))
        uv = raw["urg"]
        ui = ProtoIndex(cut(uv, dims) if len(uv) else np.zeros((0, dims), np.float32),
                        np.array([g for g, _l, _t in raw["urg_views"]], np.int64), len(raw["urg_levels"]))
        return _State(dims=dims, door_index=di, ex_views=ex_views, ex_lang=np.array([v.lang for v in ex_views]),
                      mand_views=raw["mand_views"], crisis_index=ci, crisis_views=raw["crisis_views"], urg_index=ui,
                      urg_levels=raw["urg_levels"], urg_views=raw["urg_views"])

    def embed_queries(self, texts: list[str], *, purpose: str = "query") -> tuple[np.ndarray, int]:
        """Embed complaint texts as queries (full 2048-d). -> (vectors, network requests made)."""
        fn = getattr(self.client, "embed_with_info", None)
        if callable(fn):
            vecs, info = fn(texts, instruction=self.config.query_instruction, purpose=purpose)
            return np.asarray(vecs, np.float32), int(info.get("requests", 0))
        vecs = self.client.embed(texts, instruction=self.config.query_instruction, purpose=purpose)
        return np.asarray(vecs, np.float32), 1

    # ---------------------------------------------------------------------------------- thresholds

    def thresholds_for(self, lang: str | None) -> tuple[str, Thresholds]:
        th = self.pack.thresholds
        if lang and lang in th:
            return lang, th[lang]
        for key in ("default", "*"):
            if key in th:
                return key, th[key]
        return "builtin", self.config.default_thresholds

    def reload_thresholds(self) -> dict[str, Thresholds]:
        """Re-read thresholds.json (written by the eval agent) without restarting."""
        from ..kb.loader import _Ctx, _load_thresholds
        ctx = _Ctx()
        th, meta = _load_thresholds(self.pack.root, ctx)
        with self._lock:
            self.pack.thresholds, self.pack.thresholds_meta = th, meta
        return th

    # ---------------------------------------------------------------------------------- scoring API

    def score_vectors(self, Q: np.ndarray) -> np.ndarray:
        """Combined door scores for query vectors (n, 2048 or n, dims). Columns follow ``door_ids``.
        Pure arithmetic, no model call (for evaluation sweeps)."""
        st = self._state
        return st.door_index.score(cut(np.atleast_2d(Q), st.dims)).combined

    def score_breakdown(self, Q: np.ndarray) -> dict[str, np.ndarray]:
        st = self._state
        s = st.door_index.score(cut(np.atleast_2d(Q), st.dims))
        return {"combined": s.combined, "knn": s.knn, "topm": s.topm, "mandate": s.mandate}

    # ---------------------------------------------------------------------------------- analyze

    def analyze(self, req: AnalyzeRequest | dict) -> AnalyzeResult:
        return self.analyze_with_vector(req)[0]

    def analyze_with_vector(self, req: AnalyzeRequest | dict) -> tuple[AnalyzeResult, np.ndarray | None]:
        """Like analyze(), and also returns the full-text query vector (2048-d, L2-normalised) so the
        caller (desk store / linking) can reuse it without a second model call. None if the input was
        rejected before embedding (no letters / gibberish)."""
        if not isinstance(req, AnalyzeRequest):
            req = AnalyzeRequest.model_validate(req)
        cfg = self.config
        st = self._state
        ui = req.ui_lang
        T = self.text
        tm: dict[str, float] = {}
        t0 = time.perf_counter()

        text = T.safe_normalize(req.text)[:MAX_TEXT_CHARS]
        lang = T.safe_lang(text, req.lang_hint)
        lang_code = str(lang.get("lang") or "und")
        flags = quality_flags(text)
        ents_obj, ents = T.safe_entities(text)
        masked = T.safe_mask(text)
        crisis_kw = self._crisis_kw.find(text)
        sig_hits = self._signals.find(text)
        thr_key, thr = self.thresholds_for(lang_code)
        tm["text"] = (time.perf_counter() - t0) * 1000

        blocked = next((f for f in flags if f in BLOCKING_FLAGS), None)
        clauses: list[str] = []
        Q = None
        model_calls = 0
        sc = None
        if not blocked:
            base = masked if cfg.embed_masked and masked.strip() else text
            if cfg.multi_door:
                clauses = self._clauses(base)
            t1 = time.perf_counter()
            Qfull, model_calls = self.embed_queries([base] + clauses)
            tm["embed"] = (time.perf_counter() - t1) * 1000
            Q = Qfull
        t2 = time.perf_counter()

        nd = len(self.door_ids)
        if Q is not None:
            Qd = cut(Q, st.dims)
            sc = st.door_index.score(Qd)
            r = sc.combined[0]
        else:
            Qd = None
            r = np.zeros(nd, np.float32)
        order = np.argsort(-r, kind="stable")
        top1 = int(order[0]) if nd else -1
        s1 = float(r[top1]) if nd else 0.0
        s2 = float(r[order[1]]) if nd > 1 else 0.0
        margin = s1 - s2

        # ---- crisis (always first; never suppressed)
        rec_now, _ = recency_hours(field_of(ents_obj, "time_refs", []) or ents.get("time_refs") or [])
        sig_names = {h.group for h in sig_hits}
        immediate = (rec_now is not None and rec_now <= self.config.crisis_now_hours) \
            or "happening_now" in sig_names or "weapons" in sig_names
        crisis = self._crisis(Qd, crisis_kw, thr, ui, r, order, immediate=immediate, rec=rec_now)

        # ---- routing decisions
        chosen: list[dict] = []          # {j, role, score, conf, row, extra: [Reason]}
        abstain, abstain_reason = False, None
        clarify = None
        multi: list[MultiDoor] = []
        escalate = False

        def has(j: int) -> bool:
            return any(c["j"] == j for c in chosen)

        def add(j: int, role: str, score: float, conf: str, row: int = 0, extra: list[Reason] | None = None,
                front: bool = False, pos: int | None = None) -> None:
            at = 0 if front else pos
            for c in chosen:
                if c["j"] == j:
                    if at is not None:
                        chosen.remove(c)
                        c["role"] = role if role in ("crisis", "conflict", "clarified") else c["role"]
                        c["extra"] = (extra or []) + c["extra"]
                        c["conf"] = _max_conf(c["conf"], conf)
                        chosen.insert(min(at, len(chosen)), c)
                    return
            item = {"j": j, "role": role, "score": float(score), "conf": conf, "row": row, "extra": extra or []}
            chosen.append(item) if at is None else chosen.insert(min(at, len(chosen)), item)

        nac = self.door_pos.get(cfg.nac_door, -1)
        answered = self._clarify_answer(req.clarify_answer)
        primary: int | None = None
        primary_gap = margin
        if blocked:
            abstain, abstain_reason = True, f"quality:{blocked}"
        elif answered is not None and answered[1] is not None:
            primary = self.door_pos[answered[1]]
        else:
            primary = top1
            if top1 == nac:
                alt = int(order[1]) if nd > 1 else -1
                if alt >= 0 and margin < thr.margin and float(r[alt]) >= thr.accept:
                    primary = alt
                    primary_gap = float(r[alt]) - (float(r[order[2]]) if nd > 2 else 0.0)
                else:
                    # NAC ranked first (even weakly) => greeting/ad/chit-chat: gentle prompt, no doors.
                    abstain, abstain_reason, primary = True, "not_a_complaint", None
            elif s1 < thr.abstain:
                abstain, abstain_reason, primary = True, "low_score", None
            if primary is not None:
                conf = _confidence(float(r[primary]), primary_gap, thr)
                if "too_short" in flags and conf != "high":
                    abstain, abstain_reason, primary = True, "too_short", None

        if primary is not None:
            if answered is not None and answered[1] is not None:
                pair, door = answered
                label = self._clarify_label(pair, door, ui)
                add(primary, "clarified", float(r[primary]), "high",
                    extra=[Reason(kind="clarify", text=label or _m(_MSG, "clarified", ui), code="clarified")])
                other = [d for d in pair if d != door]
                skip = {self.door_pos[d] for d in other if d in self.door_pos}
            else:
                skip = set()
                conf = _confidence(float(r[primary]), primary_gap, thr)
                extra = [Reason(kind="rule", text=_m(_MSG, "nac_skip", ui), code="nac_skip")] if primary != top1 else []
                add(primary, "primary", float(r[primary]), conf, extra=extra)
                if answered is not None and answered[1] is None:      # "Not sure": show both, ask nothing
                    for d in answered[0]:
                        j = self.door_pos.get(d)
                        if j is not None and j != nac:
                            add(j, "also", float(r[j]), _sec_conf(float(r[j]), thr))
                elif (cfg.clarify and primary == top1 and nd > 1 and margin < thr.margin
                      and float(r[order[1]]) >= thr.abstain):
                    pair = self.pack.clarify.get(frozenset((self.door_ids[top1], self.door_ids[int(order[1])])))
                    if pair is not None:
                        d = pair.to_dict(ui)
                        clarify = Clarify(pair=d["pair"], question=d["question"],
                                          options=[ClarifyOptionOut(**o) for o in d["options"]])
                        j2 = int(order[1])
                        add(j2, "also", float(r[j2]), _sec_conf(float(r[j2]), thr))

            # multi-door: route each clause
            if sc is not None and len(clauses):
                for i, cl in enumerate(clauses, start=1):
                    rc = sc.combined[i]
                    jc = int(np.argmax(rc))
                    scc = float(rc[jc])
                    if jc == nac or scc < thr.accept:
                        continue
                    multi.append(MultiDoor(clause=cl, doors=[self.door_ids[jc]], score=round(scc, 4)))
                    if jc != primary and jc not in skip:
                        add(jc, "clause", max(scc, float(r[jc])), _sec_conf(scc, thr), row=i,
                            extra=[Reason(kind="clause", text=cl, score=round(scc, 4), lang=lang_code)])

            # conflict-of-interest guard
            if cfg.conflict_guard:
                clause_doors = {self.door_pos[m.doors[0]] for m in multi}
                for d in self._escalation:
                    j = self.door_pos[d]
                    if j in skip:
                        continue
                    rj = float(r[j])
                    in_top2 = j in (int(order[0]), int(order[1]) if nd > 1 else -1)
                    decent = rj >= thr.abstain and (rj >= thr.accept or s1 - rj <= cfg.conflict_window)
                    if j == primary or (in_top2 and decent):
                        add(j, "conflict", rj, _max_conf(_sec_conf(rj, thr), "medium"), front=True,
                            extra=[Reason(kind="rule", text=_m(_MSG, "conflict_guard", ui), code="conflict_guard")])
                        escalate = True
                        break

            # fill with the next best doors (close to the top score)
            for j in order.tolist():
                if len(chosen) >= cfg.max_doors:
                    break
                if j == nac or has(j) or j in skip:
                    continue
                rj = float(r[j])
                if rj < thr.abstain or rj < s1 - cfg.secondary_window:
                    break
                add(j, "also", rj, _sec_conf(rj, thr))

        # ---- crisis doors go first; crisis cancels abstain
        lead_ok = bool(chosen) and chosen[0]["role"] in ("primary", "clarified", "conflict") \
            and chosen[0]["conf"] in ("high", "medium")
        for ch in reversed(crisis):
            if ch.door_id and ch.door_id in self.door_pos:
                j = self.door_pos[ch.door_id]
                lead = lead_ok and chosen[0]["j"] != j
                add(j, "crisis", max(float(r[j]), ch.score or 0.0), "high", front=not lead,
                    pos=1 if lead else None,
                    extra=[Reason(kind="rule", text=f"{_m(_MSG, 'crisis', ui)} ({ch.category})", code="crisis",
                                  score=ch.score)])
        if crisis and abstain:
            abstain, abstain_reason = False, None

        # ---- abstain fallbacks
        if abstain and abstain_reason in ("low_score", "too_short"):
            for d in self._fallback:
                j = self.door_pos[d]
                add(j, "fallback", float(r[j]), "low",
                    extra=[Reason(kind="rule", text=_m(_MSG, "fallback", ui), code="fallback")])
            if (top1 >= 0 and top1 != nac and not has(top1) and Q is not None
                    and s1 >= thr.abstain - 0.1 and len(chosen) < cfg.max_doors):
                add(top1, "maybe", s1, "low", front=True,
                    extra=[Reason(kind="rule", text=_m(_MSG, "maybe", ui), code="maybe")])

        chosen = chosen[:cfg.max_doors]
        chosen_ids = [self.door_ids[c["j"]] for c in chosen]
        escalate = escalate or any(self.pack.doors[d].escalate_above_station for d in chosen_ids)

        # ---- golden hour
        rec, _present = recency_hours(field_of(ents_obj, "time_refs", []) or ents.get("time_refs") or [])
        amounts = field_of(ents_obj, "amounts_inr", None) or ents.get("amounts_inr") or []
        money_kw = next((h for h in sig_hits if h.group == "money_lost"), None)
        money_lost = (bool(amounts) or money_kw is not None) and not _NO_MONEY_LOST.search(text.casefold())
        gh_door = cfg.golden_hour_door
        gh_in = gh_door in chosen_ids or any(gh_door in m.doors for m in multi)
        recent = rec is None or rec <= cfg.golden_hour_hours
        # Golden hour only when fraud is a confident route: not while asking a clarify question
        # and not on a below-accept guess (avoids alarming banners on vague text like "paise kat gaye").
        gh_conf = any(self.door_ids[c["j"]] == gh_door and float(r[c["j"]]) >= thr.accept for c in chosen) \
            or any(gh_door in m.doors for m in multi)
        golden = bool(gh_in and gh_conf and money_lost and recent and not abstain and (clarify is None or gh_door in clarify.pair))

        # ---- urgency
        urgency = self._urgency(Qd, chosen, crisis, golden, sig_hits, rec, abstain, abstain_reason, ui)

        # ---- assemble
        doors_out = [self._door_hit(c, sc, ui) for c in chosen]
        sensitive = any(h.sensitive for h in doors_out)
        tm["score"] = (time.perf_counter() - t2) * 1000
        tm["total"] = (time.perf_counter() - t0) * 1000
        res = AnalyzeResult(
            id="an_" + uuid.uuid4().hex[:16],
            lang=lang,
            text_masked=masked,
            crisis=crisis,
            urgency=urgency,
            golden_hour=golden,
            doors=doors_out,
            multi_door=multi,
            clarify=clarify,
            abstain=abstain,
            abstain_reason=abstain_reason,
            entities=ents,
            sensitive=sensitive,
            escalate_above_station=escalate,
            model_calls=model_calls,
            timings_ms={k: round(v, 2) for k, v in tm.items()},
            ranking=[DoorScore(door_id=self.door_ids[j], score=round(float(r[j]), 4)) for j in order.tolist()]
            if Q is not None else [],
            margin=round(margin, 4) if Q is not None else None,
            thresholds={"key": thr_key, **thr.to_dict()},
            quality_flags=flags,
            clauses=clauses,
            ui_lang=ui,
        )
        return res, (Q[0].copy() if Q is not None else None)

    # ---------------------------------------------------------------------------------- pieces

    def _clauses(self, text: str) -> list[str]:
        cfg = self.config
        raw = self.text.safe_clauses(text)
        norm_full = " ".join(text.split())
        out: list[str] = []
        for c in raw:
            c2 = " ".join(c.split())
            if len(c2) < cfg.min_clause_chars or c2 == norm_full or c2 in out:
                continue
            out.append(c2)
        if len(out) < 2:          # a single clause adds nothing over the full text
            return []
        return out[:cfg.max_clauses]

    def _clarify_answer(self, ans: dict | None) -> tuple[tuple[str, str], str | None] | None:
        """Validate {"pair": [a, b], "door": a|None}. Unknown pairs/doors are ignored (None)."""
        if not isinstance(ans, dict):
            return None
        pair = ans.get("pair")
        if not (isinstance(pair, (list, tuple)) and len(pair) == 2):
            return None
        cp = self.pack.clarify.get(frozenset(str(x) for x in pair))
        if cp is None:
            return None
        door = ans.get("door")
        if door is not None and door not in cp.doors:
            return None
        return cp.doors, door

    def _clarify_label(self, pair: tuple[str, str], door: str, ui: str) -> str | None:
        cp = self.pack.clarify.get(frozenset(pair))
        if cp is None:
            return None
        for o in cp.options:
            if o.door == door:
                return pick(o.label, ui)
        return None

    def _crisis(self, Qd: np.ndarray | None, kw_hits, thr: Thresholds, ui: str, r: np.ndarray,
                order: np.ndarray, immediate: bool = False, rec: float | None = None) -> list[CrisisHit]:
        cats = self.pack.crisis
        if not cats:
            return []
        st = self._state
        tau = thr.crisis if thr.crisis is not None else self.config.crisis_threshold
        kw = {h.group: h for h in kw_hits}
        best = arg = None
        if Qd is not None and st.crisis_index.v.shape[0]:
            best, arg = st.crisis_index.best(Qd)
        hits: list[CrisisHit] = []
        for ci, c in enumerate(cats):
            k = kw.get(c.id)
            ps = float(best[ci]) if best is not None and np.isfinite(best[ci]) else None
            proto_hit = ps is not None and ps >= tau
            if not k and not proto_hit:
                continue
            # Only an old time is mentioned ("do saal pehle peeta tha, ab samjhauta chahiye") and nothing says
            # it is happening now: not an emergency. Self-harm is never suppressed (a helpline never hurts).
            if c.id in self.config.crisis_past_suppress and rec is not None and rec >= self.config.crisis_past_hours \
                    and not immediate:
                continue
            if not k and ps < self.config.crisis_strong and len(order):
                cdoor = self._crisis_door.get(c.id)
                top = [self.door_ids[int(j)] for j in order[: self.config.crisis_corroborate_rank + 1]]
                if cdoor and cdoor not in top:
                    continue          # weak prototype match the router does not agree with: no alarm
            trigger = "both" if (k and proto_hit) else ("keyword" if k else "prototype")
            matched = k.matched if k else (st.crisis_views[int(arg[ci])][2] if arg is not None and arg[ci] >= 0 else None)
            hits.append(CrisisHit(category=c.id, banner=pick(c.banner, ui), helplines=[h.to_dict(ui) for h in c.helplines],
                                  trigger=trigger, score=round(ps, 4) if ps is not None else None, matched=matched,
                                  door_id=self._crisis_door.get(c.id)))
        # A crisis door (crisis: true in doors.yaml) routed on top also raises its category.
        if Qd is not None and len(order):
            j = int(order[0])
            door = self.pack.doors[self.door_ids[j]]
            floor = max(self.config.crisis_door_floor, thr.abstain)
            # A crisis door on top raises its category; so does an emergency-capable door (police,
            # child protection, missing person, women's safety, domestic violence) when the text says it
            # is happening now (time <= crisis_now_hours, "right now" words, or a weapon).
            capable = door.id in self.config.crisis_capable_doors and immediate \
                and float(r[j]) >= thr.accept
            if (door.crisis and float(r[j]) >= floor) or capable:
                for c in cats:
                    if (self._crisis_door.get(c.id) == door.id or self.config.crisis_capable_doors.get(door.id) == c.id) \
                            and not any(h.category == c.id for h in hits):
                        hits.append(CrisisHit(category=c.id, banner=pick(c.banner, ui),
                                              helplines=[h.to_dict(ui) for h in c.helplines], trigger="door",
                                              score=round(float(r[j]), 4), matched=None, door_id=door.id))
                        break
        return hits

    def _urgency(self, Qd, chosen: list[dict], crisis: list[CrisisHit], golden: bool, sig_hits, rec: float | None,
                 abstain: bool, abstain_reason: str | None, ui: str) -> Urgency:
        cfg, st = self.config, self._state
        reasons: list[str] = []
        if crisis:
            return Urgency(level=3, reasons=[_m(_URG, "crisis", ui)] + (
                [_m(_URG, "golden_hour", ui)] if golden else []))
        if abstain and abstain_reason not in ("low_score",):
            return Urgency(level=0, reasons=[])
        level = 0
        if chosen and not abstain:
            d = self.pack.doors[self.door_ids[chosen[0]["j"]]]
            if d.base_severity:
                level = d.base_severity
                reasons.append(_m(_URG, "door", ui, door=d.label(ui)))
        if Qd is not None and st.urg_index.v.shape[0]:
            best, _arg = st.urg_index.best(Qd)
            g = int(np.argmax(best))
            if np.isfinite(best[g]) and best[g] >= cfg.urgency_threshold:
                lvl = st.urg_levels[g]
                if lvl > level:
                    level = lvl
                    reasons.append(_m(_URG, "proto", ui, lvl=lvl))
        bump = 0
        for h in sig_hits:
            if h.group in ("money_lost",):
                continue
            name = _SIG_NAMES.get(h.group, {}).get(ui) or _SIG_NAMES.get(h.group, {}).get("en") or h.group
            reasons.append(_m(_URG, "signal", ui, sig=name, word=h.matched))
            bump += 1
        if rec is not None and rec <= 2 and level >= 1:
            reasons.append(_m(_URG, "recent", ui, h=f"{rec:g}"))
            bump += 1
        level = min(3, level + bump) if level or bump else 0
        if golden:
            level = 3
            reasons.insert(0, _m(_URG, "golden_hour", ui))
        return Urgency(level=max(0, min(3, level)), reasons=reasons)

    def _door_hit(self, c: dict, sc, ui: str) -> DoorHit:
        st = self._state
        j = c["j"]
        d: Door = self.pack.doors[self.door_ids[j]]
        reasons: list[Reason] = list(c["extra"])
        if sc is not None:
            row = c.get("row", 0)
            for idx, s in st.door_index.top_examples_for_door(sc.ex_sims[row], j, 3):
                v = st.ex_views[idx]
                reasons.append(Reason(kind="example", text=v.text, lang=v.lang, score=round(s, 4), door_id=v.door,
                                      code=v.kind))
            bm = st.door_index.best_mandate_for_door(sc.mand_sims[row], j)
            if bm is not None:
                mv = st.mand_views[bm[0]]
                reasons.append(Reason(kind="mandate", text=d.mandate_text(ui) or mv.text, lang=ui if d.mandate.get(ui) else mv.lang,
                                      score=round(bm[1], 4), door_id=d.id))
        return DoorHit(door_id=d.id, name=d.label(ui), score=round(float(c["score"]), 4), confidence=c["conf"],
                       reasons=reasons, helplines=[h.to_dict(ui) for h in d.helplines],
                       portals=[p.to_dict(ui) for p in d.portals], sensitive=d.sensitive, role=c["role"],
                       group=d.group, icon=d.icon, police_side=d.police_side,
                       escalate_above_station=d.escalate_above_station)

    # ---------------------------------------------------------------------------------- learning loop

    def add_example(self, door_id: str, text: str, lang: str, source: str = "officer", *,
                    persist: bool = True) -> dict:
        """Officer override -> new example for ``door_id``. Updates the in-memory index at once and
        appends to data/runtime/learned_examples.jsonl. One model call (document embedding) unless cached.
        Returns the stored record (with ``"duplicate": True`` if the same text was already an example)."""
        if door_id not in self.pack.doors:
            raise KeyError(f"unknown door id {door_id!r}")
        t = self.text.safe_normalize(str(text or ""))
        if not t.strip():
            raise ValueError("example text is empty")
        if len(t) > MAX_TEXT_CHARS:
            raise ValueError(f"example text longer than {MAX_TEXT_CHARS} characters")
        lang = (lang or "und").strip()[:16] or "und"
        with self._lock:
            for v in self._raw["ex_views"]:
                if v.door == door_id and " ".join(v.text.split()) == " ".join(t.split()):
                    return {"id": v.ex_id, "door": door_id, "lang": v.lang, "text": v.text, "kind": v.kind,
                            "duplicate": True}
            vec = self._embed_docs([t], purpose="learn")
            rec = {"id": "lx_" + uuid.uuid4().hex[:12], "door": door_id, "kind": "learned", "lang": lang, "text": t,
                   "source": str(source)[:40], "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")}
            if persist and self._learned_path is not None:
                self._append_learned(rec)
            raw = dict(self._raw)
            raw["ex_views"] = list(raw["ex_views"]) + [_View(kind="learned", door=door_id, lang=lang, text=t,
                                                             ex_id=rec["id"])]
            raw["ex"] = np.concatenate([raw["ex"], vec], axis=0) if len(raw["ex"]) else vec
            self._raw = raw
            self._state = self._build_state(raw)
            self.pack.learned.append(Example(id=rec["id"], door=door_id, kind="learned", lang=lang, text=t,
                                             source=rec["source"]))
        return rec

    def remove_example(self, example_id: str, *, persist: bool = True) -> bool:
        """Undo a learned example (versioned and reversible: a tombstone line is appended)."""
        with self._lock:
            idx = [i for i, v in enumerate(self._raw["ex_views"]) if v.ex_id == example_id and v.kind == "learned"]
            if not idx:
                return False
            keep = [i for i in range(len(self._raw["ex_views"])) if i not in set(idx)]
            raw = dict(self._raw)
            raw["ex_views"] = [self._raw["ex_views"][i] for i in keep]
            raw["ex"] = self._raw["ex"][keep]
            self._raw = raw
            self._state = self._build_state(raw)
            self.pack.learned = [e for e in self.pack.learned if e.id != example_id]
            if persist and self._learned_path is not None:
                self._append_learned({"op": "remove", "id": example_id,
                                      "ts": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        return True

    def _append_learned(self, rec: dict) -> None:
        p = self._learned_path
        assert p is not None
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

    # ---------------------------------------------------------------------------------- meaning bridge

    def nearest_examples(self, vector: np.ndarray, lang: str | None = None, k: int = 3, *,
                         door_id: str | None = None, fallback_langs: Iterable[str] = ()) -> list[dict]:
        """Nearest pack/learned examples to ``vector`` (a query vector from analyze_with_vector or
        embed_queries), restricted to examples written in ``lang`` (the officer's language).
        If fewer than k exist in ``lang``, ``fallback_langs`` are tried in order. No model call."""
        st = self._state
        if st.door_index.n_ex == 0:
            return []
        v = cut(np.asarray(vector, np.float32).reshape(1, -1), st.dims)[0]
        S = st.door_index.ex @ v
        base = np.ones(len(S), bool)
        if door_id is not None:
            if door_id not in self.door_pos:
                raise KeyError(f"unknown door id {door_id!r}")
            base &= st.door_index.ex_door == self.door_pos[door_id]
        out: list[dict] = []
        langs = ([lang] if lang else [None]) + [x for x in fallback_langs if x != lang]
        for lg in langs:
            mask = base & (st.ex_lang == lg) if lg else base
            idx = np.flatnonzero(mask)
            idx = [i for i in idx[np.argsort(-S[idx])].tolist() if all(o["_i"] != i for o in out)]
            for i in idx[:k - len(out)]:
                ev = st.ex_views[i]
                out.append({"_i": i, "id": ev.ex_id, "text": ev.text, "lang": ev.lang, "door_id": ev.door,
                            "door_name": self.pack.doors[ev.door].label(lg or "en"), "kind": ev.kind,
                            "score": round(float(S[i]), 4)})
            if len(out) >= k:
                break
        for o in out:
            o.pop("_i")
        return out

    # ---------------------------------------------------------------------------------- info

    def door(self, door_id: str) -> Door:
        return self.pack.door(door_id)

    def doors_public(self, lang: str | None = None) -> list[dict]:
        return [d.to_dict(lang) for d in self.pack.doors.values()]

    def card(self, door_id: str, lang: str) -> tuple[str, str] | None:
        return self.pack.card(door_id, lang)

    def stats(self) -> dict:
        st = self._state
        kinds: dict[str, int] = {}
        for v in st.ex_views:
            kinds[v.kind] = kinds.get(v.kind, 0) + 1
        return {
            "doors": len(self.door_ids), "example_views": st.door_index.n_ex, "example_kinds": kinds,
            "mandate_views": st.door_index.n_m, "crisis_prototypes": int(st.crisis_index.v.shape[0]),
            "urgency_prototypes": int(st.urg_index.v.shape[0]), "dims": st.dims,
            "query_instruction": self.config.query_instruction, "doc_instruction": self.config.doc_instruction,
            "threshold_langs": sorted(self.pack.thresholds), "client_backend": getattr(self.client, "backend", None),
        }


# ---------------------------------------------------------------------------------- helpers

_CONF_RANK = {"low": 0, "medium": 1, "high": 2}


def _max_conf(a: str, b: str) -> str:
    return a if _CONF_RANK[a] >= _CONF_RANK[b] else b


def _confidence(score: float, gap: float, thr: Thresholds) -> str:
    if score >= thr.accept and gap >= thr.margin:
        return "high"
    if score >= thr.accept or (score >= thr.abstain and gap >= thr.margin):
        return "medium"
    return "low"


def _sec_conf(score: float, thr: Thresholds) -> str:
    """Confidence for a non-primary door (no margin of its own)."""
    if score >= thr.accept + thr.margin:
        return "high"
    if score >= thr.accept:
        return "medium"
    return "low"
