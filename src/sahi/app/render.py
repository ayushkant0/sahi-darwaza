"""Minimal, escaping-by-default HTML template renderer (no Jinja dependency).

Syntax inside templates/*.html:
  {{t:key}}      UI string for the page language, HTML-escaped
  {{name}}       context variable, HTML-escaped
  {{raw:name}}   context variable inserted as-is (ONLY for values the server built safely, e.g. JSON
                 for a non-executable <script type="application/json"> data block)
  {{> partial}}  include templates/_partial.html
"""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

_TOKEN = re.compile(r"\{\{\s*(>|t:|raw:)?\s*([A-Za-z0-9_.\-]+)\s*\}\}")


def json_for_html(obj) -> str:
    """JSON safe to embed inside a <script type="application/json"> block."""
    s = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return s.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


class Templates:
    def __init__(self, directory: Path):
        self.dir = Path(directory)
        self._cache: dict[str, str] = {}

    def _load(self, name: str) -> str:
        if name not in self._cache:
            self._cache[name] = (self.dir / name).read_text(encoding="utf-8")
        return self._cache[name]

    def render(self, name: str, strings: dict[str, str], ctx: dict, _depth: int = 0) -> str:
        tpl = self._load(name)

        def sub(m: re.Match) -> str:
            kind, key = m.group(1), m.group(2)
            if kind == ">":
                if _depth > 3:
                    return ""
                return self.render(f"_{key}.html", strings, ctx, _depth + 1)
            if kind == "t:":
                return html.escape(strings.get(key, key), quote=True)
            if kind == "raw:":
                return str(ctx.get(key, ""))
            return html.escape(str(ctx.get(key, "")), quote=True)

        return _TOKEN.sub(sub, tpl)
