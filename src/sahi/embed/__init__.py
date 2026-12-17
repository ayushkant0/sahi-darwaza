"""sahi.embed: the single gateway to Param 2 Embedding (see docs/CONTRACTS.md section 2, docs/RUNTIME.md).

    from sahi.embed import get_client, truncate, Q_RETRIEVE
    client = get_client()                       # SAHI_EMBED_BACKEND = local | api | fake
    vecs = client.embed(["..."], instruction=Q_RETRIEVE, purpose="query")   # (n, 2048) float32, L2-normalised
"""
from .budget import ApiNotAllowed, BudgetExceeded, BudgetGuard, CallLog, summarize_call_log
from .cache import SqliteCache, cache_key, normalize_for_key
from .client import (BACKENDS, DIM, MODEL_ID, Q_RETRIEVE, EmbedClient, EmbedError, get_client, l2_normalize,
                     truncate)
from .config import HF_REPO_ID

__all__ = [
    "get_client", "truncate", "Q_RETRIEVE", "EmbedClient", "EmbedError", "BudgetExceeded", "ApiNotAllowed",
    "BudgetGuard", "CallLog", "summarize_call_log", "SqliteCache", "cache_key", "normalize_for_key",
    "l2_normalize", "DIM", "MODEL_ID", "HF_REPO_ID", "BACKENDS",
]
