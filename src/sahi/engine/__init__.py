"""sahi.engine: route a complaint to the right door using Param 2 Embedding vectors + rules.

    from sahi.embed import get_client
    from sahi.engine import Engine, AnalyzeRequest
    eng = Engine.load("data/packs/core", client=get_client())
    res = eng.analyze(AnalyzeRequest(text="..."))
    res, vec = eng.analyze_with_vector(AnalyzeRequest(text="..."))   # vec: reuse for linking (no 2nd call)

See docs/CONTRACTS.md section 5 and the module docstrings in core.py / index.py.
"""
from .config import ALLOWED_DIMS, DEFAULT_THRESHOLDS, INSTRUCTIONS, EngineConfig
from .core import Engine
from .schema import (AnalyzeRequest, AnalyzeResult, Clarify, ClarifyOptionOut, CrisisHit, DoorHit, DoorScore,
                     MultiDoor, Reason, Urgency)
from .textops import TextOps

__all__ = [
    "Engine", "EngineConfig", "INSTRUCTIONS", "DEFAULT_THRESHOLDS", "ALLOWED_DIMS", "TextOps",
    "AnalyzeRequest", "AnalyzeResult", "DoorHit", "Reason", "CrisisHit", "Urgency", "MultiDoor", "Clarify",
    "ClarifyOptionOut", "DoorScore",
]
