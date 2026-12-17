"""Hard budget guard for the BharatGen event API, plus the JSONL model-call log.

Budget rules (the key's budget is 100 units and we do not know yet whether a unit is a request,
an input or tokens, so we assume the worst case: one unit per HTTP request):

* every HTTP *attempt* to the API is counted, BEFORE it is sent (so a crash or timeout still counts);
* the cap comes from SAHI_API_BUDGET (default 80, i.e. 20 % head-room on a 100-unit key);
* the API is refused unless SAHI_ALLOW_API=1 is set in the real process environment;
* there are no automatic retries anywhere on the api path.

The counter file is updated under an exclusive ``fcntl`` lock, so several processes share it safely.
"""
from __future__ import annotations

import fcntl
import json
import os
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import DEFAULT_API_BUDGET, api_allowed, env


class BudgetExceeded(RuntimeError):
    """Raised instead of calling the API when the budget cap is reached."""


class ApiNotAllowed(BudgetExceeded):
    """Raised when the api backend is used without SAHI_ALLOW_API=1 in the environment."""


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@contextmanager
def _flock(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+") as fh:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def budget_cap() -> int:
    raw = env("SAHI_API_BUDGET", str(DEFAULT_API_BUDGET))
    try:
        cap = int(raw)
    except (TypeError, ValueError):
        cap = DEFAULT_API_BUDGET
    return max(0, cap)


class BudgetGuard:
    def __init__(self, path: str | os.PathLike, cap: int | None = None):
        self.path = Path(path)
        self.lock_path = self.path.with_suffix(self.path.suffix + ".lock")
        self._cap = cap

    @property
    def cap(self) -> int:
        return self._cap if self._cap is not None else budget_cap()

    def _read(self) -> dict:
        if not self.path.is_file():
            return {"used": 0, "inputs_sent": 0, "usage_totals": {}, "attempts": []}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            # A corrupt counter must never reset to zero: refuse to spend.
            raise BudgetExceeded(f"budget file {self.path} is unreadable; refusing to call the API")

    def _write(self, state: dict) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)

    def state(self) -> dict:
        with _flock(self.lock_path):
            st = self._read()
        st["cap"] = self.cap
        st["remaining"] = max(0, self.cap - int(st.get("used", 0)))
        return st

    def reserve(self, n_inputs: int, purpose: str) -> int:
        """Count one HTTP attempt. Returns the attempt number. Raises before any network I/O."""
        if not api_allowed():
            raise ApiNotAllowed("API backend refused: set SAHI_ALLOW_API=1 in the shell environment "
                                "(not in .env) to allow spending the BharatGen budget")
        cap = self.cap
        with _flock(self.lock_path):
            st = self._read()
            used = int(st.get("used", 0))
            if used >= cap:
                raise BudgetExceeded(f"API budget cap reached ({used}/{cap}); raise SAHI_API_BUDGET deliberately "
                                     "if the coordinator approves")
            st["used"] = used + 1
            st["inputs_sent"] = int(st.get("inputs_sent", 0)) + n_inputs
            st.setdefault("attempts", []).append(
                {"n": used + 1, "ts": _now_iso(), "n_inputs": n_inputs, "purpose": purpose, "status": "sent"})
            st["cap_at_last_attempt"] = cap
            self._write(st)
            return used + 1

    def settle(self, attempt: int, status: int | str, usage: dict | None) -> None:
        """Record the outcome of an attempt (status code or error name, usage block)."""
        with _flock(self.lock_path):
            st = self._read()
            for a in reversed(st.get("attempts", [])):
                if a.get("n") == attempt:
                    a["status"] = status
                    if usage:
                        a["usage"] = usage
                    break
            if usage:
                tot = st.setdefault("usage_totals", {})
                for k, v in usage.items():
                    if isinstance(v, (int, float)):
                        tot[k] = tot.get(k, 0) + v
            self._write(st)


class CallLog:
    """Append-only JSONL log of every network call to an embedding endpoint."""

    def __init__(self, path: str | os.PathLike | None):
        self.path = Path(path) if path else None
        self._lock = threading.Lock()

    def write(self, **entry) -> None:
        if self.path is None:
            return
        entry = {"ts": _now_iso(), **entry}
        line = json.dumps(entry, ensure_ascii=False, default=str) + "\n"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._lock, open(self.path, "a", encoding="utf-8") as fh:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            try:
                fh.write(line)
                fh.flush()
            finally:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def read_call_log(path: str | os.PathLike) -> list[dict]:
    p = Path(path)
    if not p.is_file():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def summarize_call_log(path: str | os.PathLike) -> dict:
    """Aggregate counts for /api/model-calls and the README table (no text, no secrets)."""
    rows = read_call_log(path)
    agg: dict[tuple, dict] = {}
    for r in rows:
        k = (r.get("backend"), r.get("endpoint"), r.get("purpose"), r.get("instruction") or "")
        a = agg.setdefault(k, {"backend": k[0], "endpoint": k[1], "purpose": k[2], "instruction": k[3] or None,
                               "requests": 0, "inputs": 0, "errors": 0, "latency_ms_total": 0.0})
        a["requests"] += 1
        a["inputs"] += int(r.get("n_inputs") or 0)
        a["latency_ms_total"] += float(r.get("latency_ms") or 0.0)
        if r.get("status") != 200:
            a["errors"] += 1
    out = []
    for a in agg.values():
        a["latency_ms_avg"] = round(a.pop("latency_ms_total") / max(1, a["requests"]), 1)
        out.append(a)
    out.sort(key=lambda a: (-a["requests"], str(a["purpose"])))
    return {"total_requests": sum(a["requests"] for a in out), "by_kind": out, "generated": _now_iso(),
            "ts_first": rows[0].get("ts") if rows else None, "ts_last": rows[-1].get("ts") if rows else None}
