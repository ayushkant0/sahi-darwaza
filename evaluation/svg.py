"""Tiny SVG chart writers (no plotting dependency). Every chart has a title, axis
labels and the value printed next to each mark, so it reads without colour."""
from __future__ import annotations

from html import escape
from pathlib import Path

INK = "#1f2937"
MUTED = "#6b7280"
GRID = "#e5e7eb"
SERIES = ["#1d4ed8", "#ea580c", "#15803d", "#7c3aed", "#b91c1c", "#0e7490"]


def _svg(w: int, h: int, body: list[str], title: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
            f'role="img" aria-label="{escape(title)}" font-family="system-ui, -apple-system, Segoe UI, sans-serif">'
            f'<title>{escape(title)}</title><rect width="100%" height="100%" fill="#ffffff"/>'
            + "".join(body) + "</svg>\n")


def hbar(path: str | Path, title: str, labels: list[str], series: dict[str, list[float | None]],
         xmax: float = 1.0, fmt: str = "{:.0%}", note: str = "") -> None:
    """Horizontal grouped bars: one row per label, one bar per series."""
    names = list(series)
    k = len(names)
    bar_h, gap = 14, 10
    row_h = k * bar_h + gap
    left, right, top = 230, 70, 48 + (18 if k > 1 else 0)
    width = 760
    plot_w = width - left - right
    height = top + row_h * len(labels) + 40
    b = [f'<text x="{left}" y="22" font-size="15" font-weight="600" fill="{INK}">{escape(title)}</text>']
    if k > 1:
        x = left
        for i, n in enumerate(names):
            b.append(f'<rect x="{x}" y="34" width="12" height="12" fill="{SERIES[i % len(SERIES)]}"/>'
                     f'<text x="{x + 16}" y="44" font-size="12" fill="{INK}">{escape(n)}</text>')
            x += 22 + 7 * len(n)
    for t in (0, 0.25, 0.5, 0.75, 1.0):
        gx = left + plot_w * t
        b.append(f'<line x1="{gx:.1f}" y1="{top - 4}" x2="{gx:.1f}" y2="{height - 34}" stroke="{GRID}"/>'
                 f'<text x="{gx:.1f}" y="{height - 20}" font-size="11" fill="{MUTED}" text-anchor="middle">{fmt.format(xmax * t)}</text>')
    for r, lab in enumerate(labels):
        y0 = top + r * row_h
        b.append(f'<text x="{left - 8}" y="{y0 + k * bar_h / 2 + 4:.1f}" font-size="12" fill="{INK}" text-anchor="end">{escape(lab)}</text>')
        for i, n in enumerate(names):
            v = series[n][r]
            y = y0 + i * bar_h
            if v is None:
                b.append(f'<text x="{left + 4}" y="{y + 11}" font-size="10" fill="{MUTED}">n/a</text>')
                continue
            w = max(0.0, min(1.0, v / xmax)) * plot_w
            b.append(f'<rect x="{left}" y="{y}" width="{w:.1f}" height="{bar_h - 2}" fill="{SERIES[i % len(SERIES)]}"/>'
                     f'<text x="{left + w + 4:.1f}" y="{y + 11}" font-size="10" fill="{INK}">{fmt.format(v)}</text>')
    if note:
        b.append(f'<text x="{left}" y="{height - 4}" font-size="10" fill="{MUTED}">{escape(note)}</text>')
    Path(path).write_text(_svg(width, height, b, title), encoding="utf-8")


def lines(path: str | Path, title: str, series: dict[str, list[tuple[float, float]]], xlabel: str, ylabel: str,
          ymin: float = 0.0, ymax: float = 1.0) -> None:
    width, height = 640, 380
    left, right, top, bottom = 60, 20, 60, 50
    pw, ph = width - left - right, height - top - bottom
    b = [f'<text x="{left}" y="22" font-size="15" font-weight="600" fill="{INK}">{escape(title)}</text>']
    x = left
    for i, n in enumerate(series):
        b.append(f'<rect x="{x}" y="34" width="12" height="12" fill="{SERIES[i % len(SERIES)]}"/>'
                 f'<text x="{x + 16}" y="44" font-size="12" fill="{INK}">{escape(n)}</text>')
        x += 26 + 7 * len(n)
    for t in (0, 0.25, 0.5, 0.75, 1.0):
        gy = top + ph * (1 - t)
        gx = left + pw * t
        b.append(f'<line x1="{left}" y1="{gy:.1f}" x2="{left + pw}" y2="{gy:.1f}" stroke="{GRID}"/>'
                 f'<text x="{left - 6}" y="{gy + 4:.1f}" font-size="11" fill="{MUTED}" text-anchor="end">{ymin + (ymax - ymin) * t:.0%}</text>'
                 f'<text x="{gx:.1f}" y="{top + ph + 16}" font-size="11" fill="{MUTED}" text-anchor="middle">{t:.0%}</text>')
    b.append(f'<text x="{left + pw / 2}" y="{height - 10}" font-size="12" fill="{INK}" text-anchor="middle">{escape(xlabel)}</text>'
             f'<text x="16" y="{top + ph / 2}" font-size="12" fill="{INK}" text-anchor="middle" transform="rotate(-90 16 {top + ph / 2})">{escape(ylabel)}</text>')
    for i, (n, pts) in enumerate(series.items()):
        c = SERIES[i % len(SERIES)]
        xy = [(left + pw * px, top + ph * (1 - (py - ymin) / (ymax - ymin))) for px, py in pts]
        b.append(f'<polyline fill="none" stroke="{c}" stroke-width="2.5" points="' +
                 " ".join(f"{a:.1f},{c2:.1f}" for a, c2 in xy) + '"/>')
        for (a, c2) in xy:
            b.append(f'<circle cx="{a:.1f}" cy="{c2:.1f}" r="3" fill="{c}"/>')
    Path(path).write_text(_svg(width, height, b, title), encoding="utf-8")


def heatmap(path: str | Path, title: str, rows: list[str], cols: list[str], mat: list[list[float]],
            note: str = "") -> None:
    cell = 30
    left, top = 70, 90
    width = left + cell * len(cols) + 20
    height = top + cell * len(rows) + 40
    b = [f'<text x="10" y="22" font-size="15" font-weight="600" fill="{INK}">{escape(title)}</text>']
    if note:
        b.append(f'<text x="10" y="40" font-size="11" fill="{MUTED}">{escape(note)}</text>')
    for j, c in enumerate(cols):
        x = left + j * cell + cell / 2
        b.append(f'<text x="{x:.1f}" y="{top - 8}" font-size="11" fill="{INK}" text-anchor="start" '
                 f'transform="rotate(-50 {x:.1f} {top - 8})">{escape(c)}</text>')
    for i, r in enumerate(rows):
        y = top + i * cell
        b.append(f'<text x="{left - 6}" y="{y + cell / 2 + 4:.1f}" font-size="11" fill="{INK}" text-anchor="end">{escape(r)}</text>')
        for j, _ in enumerate(cols):
            v = mat[i][j]
            # white (0) -> deep blue (1); text flips to white on dark cells for contrast
            t = max(0.0, min(1.0, v))
            rr = int(255 - (255 - 29) * t)
            gg = int(255 - (255 - 78) * t)
            bb = int(255 - (255 - 216) * t)
            fg = "#ffffff" if t > 0.55 else INK
            x = left + j * cell
            b.append(f'<rect x="{x}" y="{y}" width="{cell - 1}" height="{cell - 1}" fill="rgb({rr},{gg},{bb})"/>'
                     f'<text x="{x + cell / 2 - 0.5:.1f}" y="{y + cell / 2 + 4:.1f}" font-size="9.5" fill="{fg}" '
                     f'text-anchor="middle">{round(v * 100):d}</text>')
    Path(path).write_text(_svg(width, height, b, title), encoding="utf-8")
