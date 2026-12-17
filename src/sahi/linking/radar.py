"""Oversight radar: what is rising, what keeps coming back, which scams span states.

Pure counting over the store plus the linking results. Weeks are rolling 7-day windows
ending at `now`, so the latest week is never a partial calendar week.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from .campaigns import link_campaigns
from .config import LinkConfig
from .discover import discover_unmatched
from .repeats import link_incidents, repeat_chains
from .store import ComplaintStore, to_utc


def _week_index(ts: datetime, now: datetime, weeks: int) -> int | None:
    age_days = (now - ts).total_seconds() / 86400.0
    if age_days < 0:
        return weeks - 1                       # clock skew: count as this week
    k = int(age_days // 7)
    if k >= weeks:
        return None
    return weeks - 1 - k                       # 0 = oldest week, weeks-1 = latest


def rising_doors(counts: dict[str, list[int]], cfg: LinkConfig) -> list[dict]:
    """Latest week vs the mean of the previous `rising_baseline_weeks` weeks."""
    out = []
    b = cfg.rising_baseline_weeks
    for door, series in counts.items():
        if len(series) < 2:
            continue
        cur = series[-1]
        prev = series[-1 - b:-1] if len(series) > b else series[:-1]
        base = sum(prev) / len(prev) if prev else 0.0
        ratio = cur / base if base > 0 else float(cur)
        if cur >= cfg.rising_min_count and ratio >= cfg.rising_ratio:
            out.append({"door": door, "this_week": cur, "baseline": round(base, 2),
                        "ratio": round(ratio, 2), "delta": round(cur - base, 2)})
    out.sort(key=lambda d: (-d["ratio"], -d["this_week"]))
    return out


def radar(store: ComplaintStore, weeks: int = 8, *, now: Any = None, config: LinkConfig | None = None,
          top_n: int = 10) -> dict:
    cfg = config or store.config
    weeks = max(2, min(int(weeks), 52))
    now_dt = to_utc(now) if now is not None else datetime.now(timezone.utc)
    start = now_dt - timedelta(days=7 * weeks)
    comps = store.all()
    week_starts = [(now_dt - timedelta(days=7 * (weeks - i))).isoformat() for i in range(weeks)]
    doors: dict[str, list[int]] = {}
    weekly_total = [0] * weeks
    langs_all: dict[str, int] = {}
    langs_last: dict[str, int] = {}
    states: dict[str, int] = {}
    status_counts: dict[str, int] = {}
    in_window = 0
    for c in comps:
        status_counts[c.status] = status_counts.get(c.status, 0) + 1
        w = _week_index(c.ts, now_dt, weeks)
        if w is None:
            continue
        in_window += 1
        d = c.door or "unrouted"
        doors.setdefault(d, [0] * weeks)[w] += 1
        weekly_total[w] += 1
        lang = c.lang or "und"
        langs_all[lang] = langs_all.get(lang, 0) + 1
        if w == weeks - 1:
            langs_last[lang] = langs_last.get(lang, 0) + 1
        if c.state:
            states[c.state] = states.get(c.state, 0) + 1

    chains = [r for r in repeat_chains(store, now=now_dt, config=cfg) if not r["resolved"]]
    camps = link_campaigns(store, config=cfg, now=now_dt)
    incidents = link_incidents(store, config=cfg)
    clusters = discover_unmatched(store, config=cfg, now=now_dt)

    def camp_summary(c):
        return {"id": c.id, "label": c.label, "size": c.size, "victims": c.victims,
                "keys": [k["display"] for k in c.shared_keys[:5]], "brands": [b["brand"] for b in c.brands[:3]],
                "languages": c.languages, "states": c.states, "doors": c.doors,
                "total_amount": c.total_amount, "first_seen": c.first_seen, "last_seen": c.last_seen,
                "new_last_7d": c.new_last_7d, "link_counts": c.link_counts}

    return {
        "generated_at": now_dt.isoformat(),
        "window": {"weeks": weeks, "start": start.isoformat(), "end": now_dt.isoformat()},
        "week_starts": week_starts,
        "totals": {
            "in_window": in_window, "all_time": len(comps),
            "unresolved": sum(v for k, v in status_counts.items() if k != "resolved"),
            "status": status_counts, "synthetic": sum(1 for c in comps if c.synthetic),
            "escalation_recommended": sum(1 for r in chains if r["recommendation"] == "escalate"),
        },
        "weekly_total": weekly_total,
        "doors": dict(sorted(doors.items(), key=lambda x: -sum(x[1]))),
        "rising": rising_doors(doors, cfg),
        "repeats": chains[:top_n],
        "campaigns": {
            "count": len(camps), "victims": sum(c.victims for c in camps),
            "total_amount": round(sum(c.total_amount for c in camps), 2),
            "top": [camp_summary(c) for c in camps[:top_n]],
            "hub_keys_ignored": len(camps.hub_keys),
        },
        "incidents": [{"id": i.id, "reports": i.reports, "witnesses": i.witnesses, "doors": i.doors,
                       "languages": i.languages, "location": i.location, "state": i.state,
                       "first_seen": i.first_seen, "last_seen": i.last_seen} for i in incidents[:top_n]],
        "unmatched": [{"id": u.id, "size": u.size, "new_last_14d": u.new_last_14d,
                       "representatives": u.representatives, "languages": u.languages,
                       "suggested_doors": u.suggested_doors, "cohesion": u.cohesion} for u in clusters[:top_n]],
        "languages": {"all": dict(sorted(langs_all.items(), key=lambda x: -x[1])),
                      "last_week": dict(sorted(langs_last.items(), key=lambda x: -x[1]))},
        "states": dict(sorted(states.items(), key=lambda x: -x[1])),
    }
