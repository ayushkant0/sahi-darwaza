"""Tiny, safe markdown-to-blocks parser for rights/next-steps cards.

Cards are plain markdown written by the knowledge team (no HTML). We do NOT render HTML on the
server. We return a JSON list of blocks; the browser builds DOM nodes with textContent, so nothing in
a card can inject markup. Supported: #/##/### headings, -/*/1. list items, paragraphs, **bold**,
[text](url) links and bare https:// URLs. Only http(s) and tel: links are kept.
"""
from __future__ import annotations

import re

_LINK = re.compile(r"\[([^\]]{1,300})\]\(([^)\s]{1,500})\)|(https?://[^\s)<>\]]{3,500})|\*\*([^*]{1,500})\*\*")
_SAFE_HREF = re.compile(r"^(https?://[^\s\"'<>]+|tel:\+?[0-9\-]{2,20})$", re.I)
_HEAD = re.compile(r"^(#{1,6})\s+(.*)$")
_UL = re.compile(r"^\s*[-*+]\s+(.*)$")
_OL = re.compile(r"^\s*\d{1,3}[.)]\s+(.*)$")


def safe_href(url: str | None) -> str | None:
    if not url:
        return None
    url = url.strip()
    return url if _SAFE_HREF.match(url) else None


def inline(text: str) -> list[dict]:
    """Split a line into segments: {"t": text} | {"t": text, "href": url} | {"t": text, "b": True}."""
    segs: list[dict] = []
    pos = 0
    for m in _LINK.finditer(text):
        if m.start() > pos:
            segs.append({"t": text[pos:m.start()]})
        if m.group(1) is not None:
            href = safe_href(m.group(2))
            segs.append({"t": m.group(1), "href": href} if href else {"t": m.group(1)})
        elif m.group(3) is not None:
            url = m.group(3).rstrip(".,;:")
            tail = m.group(3)[len(url):]
            href = safe_href(url)
            segs.append({"t": url, "href": href} if href else {"t": url})
            if tail:
                segs.append({"t": tail})
        else:
            segs.append({"t": m.group(4), "b": True})
        pos = m.end()
    if pos < len(text):
        segs.append({"t": text[pos:]})
    # strip stray emphasis markers like _x_ / `x` (render as plain text)
    for s in segs:
        s["t"] = s["t"].replace("`", "")
    return [s for s in segs if s["t"]]


def parse_markdown(md: str, max_blocks: int = 400) -> list[dict]:
    blocks: list[dict] = []
    para: list[str] = []
    cur_list: dict | None = None

    def flush_para():
        nonlocal para
        if para:
            blocks.append({"type": "p", "segs": inline(" ".join(p.strip() for p in para))})
            para = []

    def flush_list():
        nonlocal cur_list
        if cur_list is not None:
            blocks.append(cur_list)
            cur_list = None

    for raw in md.replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        if len(blocks) >= max_blocks:
            break
        if not line.strip():
            flush_para()
            flush_list()
            continue
        if line.strip().startswith("<!--") or line.strip() in ("---", "***"):
            continue
        m = _HEAD.match(line)
        if m:
            flush_para()
            flush_list()
            blocks.append({"type": "h", "level": min(len(m.group(1)), 4), "segs": inline(m.group(2).strip().strip("#").strip())})
            continue
        m = _UL.match(line) or _OL.match(line)
        if m:
            flush_para()
            kind = "ol" if _OL.match(line) and not _UL.match(line) else "ul"
            if cur_list is None or cur_list["type"] != kind:
                flush_list()
                cur_list = {"type": kind, "items": []}
            cur_list["items"].append(inline(m.group(1).strip()))
            continue
        if cur_list is not None and raw.startswith(("  ", "\t")) and cur_list["items"]:
            # continuation of a list item
            cur_list["items"][-1].extend(inline(" " + line.strip()))
            continue
        flush_list()
        para.append(line)
    flush_para()
    flush_list()
    return blocks
