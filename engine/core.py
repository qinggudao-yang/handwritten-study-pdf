"""
Standalone handwritten PDF annotation & editorial study-sheet engine (v3 Craft & Hierarchy).
Features:
  - Unified handwritten font + automatic per-char fallback
  - Organic handwritten micro-jitter & subtle tilt for marginalia / callouts
  - Continuous variable-width filled vector ribbon strokes (seamless entry/body/lift-off)
  - Non-periodic hand-gesture wavy underlines & naturally gapped/tailed pen ovals
  - Ink-pooling Mildliner highlighters, true-split logic arcs & multi-line syntax brackets
  - Sentence-start [S1]..[S5] anchors synced with bottom translation capsules
  - Built-in CJK Kinsoku line-wrapping (zero orphan punctuation)
  - 3-layer CollisionTracker (source raster ink + placed notes + drawn mark_rects)
  - Whole-word boundary matching, 2-tier interval-packed glosses & tab-aligned vocab ledger
"""

import hashlib
import math
import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple, Union

import numpy as np
import pymupdf as pdf


# ── Font Discovery (env overrides -> repo ./fonts -> OS fonts -> PyMuPDF builtin) ──
_REPO_ROOT = Path(__file__).resolve().parent.parent
_FONTS_DIR = _REPO_ROOT / "fonts"


def _load_font(env_key: str, candidates: Sequence[Union[str, Path]], builtin_name: str) -> Tuple[Optional[str], pdf.Font]:
    env_val = os.environ.get(env_key)
    if env_val and os.path.isfile(env_val):
        return env_val, pdf.Font(fontfile=env_val)
    for raw in candidates:
        p = str(raw)
        if os.path.isfile(p):
            return p, pdf.Font(fontfile=p)
    return None, pdf.Font(builtin_name)


YSHI_PATH, FONT_HAND = _load_font(
    "HW_FONT_PRIMARY",
    [
        _FONTS_DIR / "YShiWritten-Regular.ttf",
        _FONTS_DIR / "Yozai-Light.ttf",
        r"C:\Windows\Fonts\STKAITI.TTF",
        "/System/Library/Fonts/Supplemental/Kaiti.ttc",
        "/usr/share/fonts/opentype/noto/NotoSerifCJK-Regular.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
    ],
    "china-ss",
)
YOZAI_PATH, FONT_FALLBACK = _load_font(
    "HW_FONT_FALLBACK",
    [
        _FONTS_DIR / "Yozai-Light.ttf",
        r"C:\Windows\Fonts\simkai.ttf",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ],
    "china-ss",
)
SERIF_PATH, FONT_SERIF = _load_font(
    "HW_FONT_SERIF",
    [
        _FONTS_DIR / "EBGaramond-Regular.ttf",
        _FONTS_DIR / "LiberationSerif-Regular.ttf",
        r"C:\Windows\Fonts\georgia.ttf",
        r"C:\Windows\Fonts\constan.ttf",
        r"C:\Windows\Fonts\times.ttf",
        "/System/Library/Fonts/Supplemental/Georgia.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
    ],
    "tiro",
)
SERIF_B_PATH, FONT_SERIF_B = _load_font(
    "HW_FONT_SERIF_BOLD",
    [
        _FONTS_DIR / "EBGaramond-Bold.ttf",
        _FONTS_DIR / "LiberationSerif-Bold.ttf",
        r"C:\Windows\Fonts\georgiab.ttf",
        r"C:\Windows\Fonts\constanb.ttf",
        r"C:\Windows\Fonts\timesbd.ttf",
        "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    ],
    "tibo",
)

# ── Editorial 4-Ink Stationery Palette ───────────────────────────────────────
PEN_BLUE = (0.106, 0.231, 0.435)   # #1B3B6F blue-black fountain ink
PEN_RED = (0.651, 0.149, 0.224)    # #A62639 editorial burgundy carmine
PEN_GREEN = (0.114, 0.388, 0.290)  # #1D634A botanical pine green
PEN_GRAY = (0.353, 0.392, 0.447)   # #5A6472 warm slate
PEN_DARK = (0.141, 0.161, 0.200)   # #242933 crisp charcoal

HL_BLUE = (0.55, 0.80, 0.92)
HL_PEACH = (0.96, 0.68, 0.57)
HL_YELLOW = (0.97, 0.87, 0.46)
HL_GREEN = (0.64, 0.86, 0.72)

PAPER_IVORY = (0.988, 0.984, 0.969)   # #FCFBF7
HEADER_TINT = (0.965, 0.953, 0.925)   # #F6F3EC faint Midori header band
CARD_CREAM = (0.965, 0.955, 0.930)    # #F6F4ED
BADGE_ROSE = (0.957, 0.918, 0.922)    # #F4EAEB soft sentence badge capsule
BADGE_BORDER = (0.875, 0.773, 0.784)  # #DFC5C8
HAIRLINE = (0.847, 0.871, 0.902)      # #D8DEE6
HEADER_NAVY = (0.12, 0.22, 0.38)
MUTED_SLATE = (0.45, 0.49, 0.56)

COLOR_MAP: Dict[str, Tuple[float, float, float]] = {
    "blue": PEN_BLUE,
    "red": PEN_RED,
    "green": PEN_GREEN,
    "gray": PEN_GRAY,
    "dark": PEN_DARK,
    "hl_blue": HL_BLUE,
    "hl_peach": HL_PEACH,
    "hl_yellow": HL_YELLOW,
    "hl_green": HL_GREEN,
}

# CJK Kinsoku sets (avoid orphan punctuation at line start / stranded opener at line end)
KINSOKU_NO_START = set("。，、；：！？）】」』》”’·.,;:!?)%…—")
KINSOKU_NO_END = set("（【「『《“‘(")


def resolve_color(c: Union[str, Sequence[float]]) -> Tuple[float, float, float]:
    if isinstance(c, str):
        return COLOR_MAP[c.lower()]
    return (float(c[0]), float(c[1]), float(c[2]))


def _seed(tag: str) -> int:
    return int(hashlib.sha256(tag.encode("utf-8")).hexdigest()[:8], 16)


def _jitter(tag: str, i: int, amp: float = 0.35) -> float:
    s = _seed(f"{tag}:{i}")
    return ((s % 1000) / 500.0 - 1.0) * amp


# ── 3-Layer Collision Tracker (Source Ink + Placed Notes + Drawn Marks) ──────
@dataclass
class PlacedBox:
    label: str
    rect: pdf.Rect
    kind: str = "note"


@dataclass
class CollisionTracker:
    page_num: int
    page_rect: pdf.Rect
    ink_mask: Optional[np.ndarray] = None
    mask_scale: float = 2.0
    rot_mat: pdf.Matrix = field(default_factory=lambda: pdf.Matrix(1, 0, 0, 1, 0, 0))
    placed: List[PlacedBox] = field(default_factory=list)
    mark_rects: List[pdf.Rect] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    @classmethod
    def from_source_page(cls, page: pdf.Page, page_num: int) -> "CollisionTracker":
        scale = 2.0
        pix = page.get_pixmap(dpi=144, alpha=False)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        ink = arr.mean(axis=2) < 225
        return cls(
            page_num=page_num,
            page_rect=page.rect,
            ink_mask=ink,
            mask_scale=scale,
            rot_mat=page.rotation_matrix,
        )

    def add_mark_rect(self, rect: pdf.Rect) -> None:
        self.mark_rects.append(pdf.Rect(rect))

    def check_ink_clear(self, rect: pdf.Rect, pad_x: float = 0.5, pad_y: float = 0.5) -> bool:
        if self.ink_mask is None:
            return True
        r = pdf.Rect(rect.x0 - pad_x, rect.y0 - pad_y, rect.x1 + pad_x, rect.y1 + pad_y) * self.rot_mat
        x0 = max(0, int(r.x0 * self.mask_scale))
        y0 = max(0, int(r.y0 * self.mask_scale))
        x1 = min(self.ink_mask.shape[1], int(r.x1 * self.mask_scale))
        y1 = min(self.ink_mask.shape[0], int(r.y1 * self.mask_scale))
        if x1 <= x0 or y1 <= y0:
            return True
        return not bool(self.ink_mask[y0:y1, x0:x1].any())

    def check_marks_clear(self, rect: pdf.Rect, pad: float = 0.7) -> bool:
        padded = rect + (-pad, -pad, pad, pad)
        for mr in self.mark_rects:
            inter = padded & mr
            if not inter.is_empty and inter.width > 0.2 and inter.height > 0.2:
                return False
        return True

    def check_and_add(self, label: str, rect: pdf.Rect, kind: str = "note", allow_ink: bool = False) -> None:
        rb = rect * self.rot_mat
        if rb.x0 < 2.0 or rb.x1 > self.page_rect.width - 2.0 or rb.y0 < 2.0 or rb.y1 > self.page_rect.height - 2.0:
            self.warnings.append(f"P{self.page_num} OUT_OF_BOUNDS [{label}] {rect}")
        if not allow_ink and self.ink_mask is not None:
            if not self.check_ink_clear(rect, pad_x=0.3, pad_y=0.3):
                self.warnings.append(f"P{self.page_num} SOURCE_INK_OVERLAP [{label}] {rect}")
        for prev in self.placed:
            inter = rect & prev.rect
            if not inter.is_empty and inter.width > 1.2 and inter.height > 1.2:
                self.warnings.append(f"P{self.page_num} NOTE_OVERLAP [{label}] vs [{prev.label}] inter={inter}")
        self.placed.append(PlacedBox(label=label, rect=rect, kind=kind))


# ── Unified Handwriting Text & Kinsoku Wrapper ───────────────────────────────
def _split_font_runs(text: str) -> List[Tuple[pdf.Font, str]]:
    runs: List[Tuple[pdf.Font, str]] = []
    cur_font: Optional[pdf.Font] = None
    buf: List[str] = []
    for ch in text:
        if ch in (" ", "\t", "\n"):
            f = cur_font if cur_font is not None else FONT_HAND
        else:
            f = FONT_HAND if FONT_HAND.has_glyph(ord(ch)) else FONT_FALLBACK
        if cur_font is None or f is cur_font:
            cur_font = f
            buf.append(ch)
        else:
            runs.append((cur_font, "".join(buf)))
            cur_font = f
            buf = [ch]
    if buf and cur_font is not None:
        runs.append((cur_font, "".join(buf)))
    return runs


def measure_hand(text: str, size: float) -> float:
    return sum(f.text_length(s, fontsize=size) for f, s in _split_font_runs(text))


def _fit_note_text(text: str, width: float, size: float, min_size: float) -> Tuple[str, float]:
    if measure_hand(text, size) <= width:
        return text, size
    if measure_hand(text, min_size) <= width:
        return text, min_size

    ellipsis = "…"
    lower, upper = 0, len(text) - 1
    while lower < upper:
        middle = (lower + upper + 1) // 2
        if measure_hand(text[:middle].rstrip() + ellipsis, min_size) <= width:
            lower = middle
        else:
            upper = middle - 1
    return text[:lower].rstrip() + ellipsis, min_size


def write_note(
    page: pdf.Page,
    x: float,
    y: float,
    text: str,
    size: float = 9.5,
    color: Tuple[float, float, float] = PEN_BLUE,
    align: str = "left",
    max_x: float = 590.0,
    tracker: Optional[CollisionTracker] = None,
    label: Optional[str] = None,
    allow_ink: bool = False,
    organic: bool = False,
    tilt_deg: float = 0.0,
    opacity: float = 0.94,
) -> pdf.Rect:
    """
    Render handwritten text.
    - organic=True adds subtle per-character/unit baseline rhythm (±0.32pt) & micro-kerning
      for marginalia, callouts, Q-tags, and interlinear glosses without losing legibility.
    - tilt_deg applies a gentle rotation around the text midpoint (keep within ±1.5 deg).
    """
    w = measure_hand(text, size)
    if align == "center":
        start_x = x - w / 2.0
    elif align == "right":
        start_x = x - w
    else:
        start_x = x

    assert start_x >= 1.5, f"Note left clip: {text!r} x={start_x:.1f}"
    assert start_x + w <= max_x, f"Note right clip ({start_x + w:.1f} > {max_x}): {text!r}"

    writer = pdf.TextWriter(page.rect, color=color, opacity=opacity)
    if organic:
        # Keep ASCII words together for natural kerning; jitter CJK chars individually
        units = re.findall(r"[A-Za-z0-9'’]+|\s+|.", text, flags=re.DOTALL)
        tag = f"org:{label or text[:12]}:{x:.1f},{y:.1f}"
        phase = _jitter(tag, 0, math.pi)
        cx = start_x
        amp_y = min(0.32, size * 0.036)
        for idx, u in enumerate(units):
            dy = amp_y * 0.55 * math.sin(idx * 0.85 + phase) + _jitter(tag, idx + 1, amp_y * 0.55)
            dx = _jitter(tag + "x", idx + 1, 0.12) if not u.isspace() else 0.0
            for f, run in _split_font_runs(u):
                writer.append((cx + dx, y + dy), run, font=f, fontsize=size)
                cx += f.text_length(run, fontsize=size)
        actual_w = max(w, cx - start_x)
    else:
        cx = start_x
        for f, run in _split_font_runs(text):
            writer.append((cx, y), run, font=f, fontsize=size)
            cx += f.text_length(run, fontsize=size)
        actual_w = w

    if abs(tilt_deg) > 0.05:
        pivot = pdf.Point(start_x + actual_w / 2.0, y - size * 0.3)
        writer.write_text(page, opacity=opacity, morph=(pivot, pdf.Matrix(tilt_deg)))
    else:
        writer.write_text(page, opacity=opacity)

    pad_tilt = abs(math.sin(math.radians(tilt_deg))) * (actual_w * 0.45) if abs(tilt_deg) > 0.05 else 0.0
    bbox = pdf.Rect(start_x, y - size * 0.88 - pad_tilt, start_x + actual_w, y + size * 0.22 + pad_tilt)
    if tracker is not None:
        tracker.check_and_add(label or text[:24], bbox, kind="note", allow_ink=allow_ink)
    return bbox


def wrap_hand_lines(text: str, max_width: float, size: float) -> List[str]:
    """
    Wrap mixed CJK/English preserving every character AND enforcing CJK Kinsoku Shori:
      - Never strand closing/end punctuation (。，；：！？）】」等) alone at line start.
      - Never strand opening brackets (（【「等) alone at line end.
    """
    tokens = re.findall(r"[A-Za-z0-9'’\-\./]+|\s+|.", text, flags=re.DOTALL)
    lines: List[str] = []
    cur = ""
    optical_overhang = size * 0.55  # ~4.5pt optical right margin allowance for punctuation

    for tok in tokens:
        cand = cur + tok
        w_cand = measure_hand(cand, size)
        if not cur or w_cand <= max_width:
            cur = cand
            continue

        # Kinsoku rule 1: forbid line-start punctuation
        if len(tok) == 1 and tok in KINSOKU_NO_START:
            if w_cand <= max_width + optical_overhang:
                cur = cand
                continue
            # Pull 1 preceding character to next line together with punctuation
            stripped = cur.rstrip()
            if len(stripped) > 1:
                lines.append(stripped[:-1].rstrip())
                cur = stripped[-1] + tok
                continue

        # Kinsoku rule 2: avoid leaving an opening bracket stranded at line end
        stripped = cur.rstrip()
        if stripped and stripped[-1] in KINSOKU_NO_END and len(stripped) > 1:
            lines.append(stripped[:-1].rstrip())
            cur = stripped[-1] + tok.lstrip()
        else:
            lines.append(stripped)
            cur = tok.lstrip()

    if cur:
        lines.append(cur.rstrip())
    return lines


def write_wrapped_hand(
    page: pdf.Page,
    x: float,
    y: float,
    text: str,
    max_width: float,
    line_height: float,
    size: float = 9.0,
    color: Tuple[float, float, float] = PEN_BLUE,
    tracker: Optional[CollisionTracker] = None,
    label: Optional[str] = None,
    allow_ink: bool = False,
    organic: bool = False,
) -> float:
    cy = y
    for idx, ln in enumerate(wrap_hand_lines(text, max_width, size)):
        write_note(
            page, x, cy, ln, size=size, color=color, max_x=page.rect.width - 4.0,
            tracker=tracker, label=f"{label or text[:14]}#L{idx+1}", allow_ink=allow_ink,
            organic=organic,
        )
        cy += line_height
    return cy


# ── Tapered Organic Vector Pen & Mildliner Primitives ────────────────────────
def merge_line_rects(rects: Sequence[pdf.Rect], y_tol: float = 2.5, x_gap: float = 8.0) -> List[pdf.Rect]:
    if not rects:
        return []
    ordered = sorted(rects, key=lambda r: (round(r.y0, 1), r.x0))
    merged: List[pdf.Rect] = [pdf.Rect(ordered[0])]
    for r in ordered[1:]:
        last = merged[-1]
        if abs(r.y0 - last.y0) <= y_tol and abs(r.y1 - last.y1) <= y_tol and r.x0 <= last.x1 + x_gap:
            merged[-1] = last | r
        else:
            merged.append(pdf.Rect(r))
    return merged


def find_rects(
    page: pdf.Page,
    text: str,
    y0: float,
    y1: float,
    x0: float = 44.0,
    x1: float = 552.0,
    merge: bool = True,
    *,
    allow_missing: bool = False,
) -> List[pdf.Rect]:
    rects = page.search_for(text, clip=pdf.Rect(x0, y0, x1, y1))
    if not rects and not allow_missing:
        raise AssertionError(f"Phrase not found on P{page.number+1} [{y0}..{y1}, {x0}..{x1}]: {text!r}")
    return merge_line_rects(rects) if merge else rects


def draw_pen(
    page: pdf.Page,
    points: Sequence[Tuple[float, float]],
    color=PEN_BLUE,
    width: float = 1.15,
    close: bool = False,
    opacity: float = 0.93,
    dashes: Optional[str] = None,
) -> None:
    sh = page.new_shape()
    sh.draw_polyline(list(points))
    sh.finish(color=color, width=width, stroke_opacity=opacity, lineCap=1, lineJoin=1, closePath=close, dashes=dashes)
    sh.commit()


def _dedupe_points(points: Sequence[Tuple[float, float]], eps: float = 1e-3) -> List[Tuple[float, float]]:
    out: List[Tuple[float, float]] = []
    for pt in points:
        if not out or math.hypot(pt[0] - out[-1][0], pt[1] - out[-1][1]) > eps:
            out.append((float(pt[0]), float(pt[1])))
    return out


def draw_pen_tapered(
    page: pdf.Page,
    points: Sequence[Tuple[float, float]],
    color=PEN_BLUE,
    width: float = 1.15,
    opacity: float = 0.93,
    entry_scale: float = 0.48,
    exit_scale: float = 0.28,
    seed: str = "",
) -> None:
    """Draw a seamless continuous variable-width fountain/gel-pen vector ribbon polygon."""
    pts = _dedupe_points(points)
    if len(pts) < 4:
        draw_pen(page, pts, color=color, width=width, opacity=opacity)
        return

    # Cumulative normalized arc length u in [0, 1]
    cum = [0.0]
    for i in range(1, len(pts)):
        cum.append(cum[-1] + math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]))
    total = cum[-1]
    if total < 1e-3:
        draw_pen(page, pts, color=color, width=width, opacity=opacity)
        return

    tag = seed or f"rib:{pts[0][0]:.1f},{pts[0][1]:.1f},{total:.1f}"
    ph = _jitter(tag, 0, math.pi)
    left_edge: List[Tuple[float, float]] = []
    right_edge: List[Tuple[float, float]] = []
    n = len(pts)
    for i, (px, py) in enumerate(pts):
        u = cum[i] / total
        # Smooth continuous nib pressure profile (entry bite -> gentle body undulation -> crisp lift-off)
        if u < 0.13:
            t = u / 0.13
            s = t * t * (3.0 - 2.0 * t)
            prof = entry_scale + (1.04 - entry_scale) * s
        elif u > 0.80:
            t = (u - 0.80) / 0.20
            s = t * t * (3.0 - 2.0 * t)
            prof = 1.00 - (1.00 - exit_scale) * s
        else:
            prof = 1.00 + 0.055 * math.sin(u * 2.0 * math.pi + ph)

        # Averaged smooth tangent & unit normal
        if i == 0:
            tx, ty = pts[1][0] - px, pts[1][1] - py
        elif i == n - 1:
            tx, ty = px - pts[n - 2][0], py - pts[n - 2][1]
        else:
            tx, ty = pts[i + 1][0] - pts[i - 1][0], pts[i + 1][1] - pts[i - 1][1]
        tlen = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / tlen, tx / tlen
        hw = 0.5 * width * prof
        left_edge.append((px + nx * hw, py + ny * hw))
        right_edge.append((px - nx * hw, py - ny * hw))

    poly = left_edge + list(reversed(right_edge))
    sh = page.new_shape()
    sh.draw_polyline(poly)
    sh.finish(color=None, fill=color, fill_opacity=opacity, closePath=True)
    sh.commit()


def draw_highlighter(page: pdf.Page, rect: pdf.Rect, color=HL_BLUE, opacity: float = 0.22) -> None:
    """Realistic Zebra Mildliner swipe with angled chisel ends and subtle right ink-pooling edge."""
    tag = f"hl:{rect.x0:.1f},{rect.y0:.1f}"
    dx0, dx1 = _jitter(tag, 1, 0.45), _jitter(tag, 2, 0.45)
    dy0, dy1 = _jitter(tag, 3, 0.20), _jitter(tag, 4, 0.20)
    y_top, y_bot = rect.y0 + 0.55 + dy0, rect.y1 - 0.35 + dy1
    lx0, lx1 = rect.x0 - 0.9 + dx0, rect.x1 + 1.0 + dx1
    # Main translucent chisel ribbon
    pts = [
        (lx0 + 0.5, y_top + 0.22),
        (lx1, y_top - 0.18),
        (lx1 - 0.6, y_bot + 0.18),
        (lx0, y_bot - 0.18),
    ]
    sh = page.new_shape()
    sh.draw_polyline(pts)
    sh.finish(color=None, fill=color, fill_opacity=opacity, closePath=True)
    sh.commit()

    # Subtle lift-off ink-pool cap at right end (~2.4pt wide)
    cap_w = min(2.4, rect.width * 0.14)
    if cap_w > 0.8:
        cap_pts = [
            (lx1 - cap_w, y_top - 0.10),
            (lx1, y_top - 0.18),
            (lx1 - 0.6, y_bot + 0.18),
            (lx1 - cap_w - 0.5, y_bot + 0.12),
        ]
        sh2 = page.new_shape()
        sh2.draw_polyline(cap_pts)
        sh2.finish(color=None, fill=color, fill_opacity=opacity * 0.55, closePath=True)
        sh2.commit()


def draw_underline(
    page: pdf.Page,
    rect: pdf.Rect,
    color=PEN_BLUE,
    style: str = "single",
    width: float = 1.1,
    offset: float = 1.0,
    tracker: Optional[CollisionTracker] = None,
) -> None:
    tag = f"ul:{rect.x0:.1f},{rect.y1:.1f},{style}"
    base_y = rect.y1 + offset
    if style == "wavy":
        # Non-periodic organic hand-drawn wave (drifting wavelength + envelope + ribbon pressure)
        steps = max(22, int(rect.width / 1.8))
        phi = _jitter(tag, 0, 2.0)
        freq_base = 0.42
        pts = []
        for i in range(steps + 1):
            t = i / steps
            if i > 0:
                dt_x = rect.width / steps
                # Subtle hand-speed drift in frequency (±14%)
                speed = 1.0 + 0.14 * math.sin(t * 4.3 + _jitter(tag, 1, 3.0)) + _jitter(tag, i + 7, 0.08)
                phi += dt_x * freq_base * speed
            env = 0.72 * (0.78 + 0.30 * math.sin(t * math.pi)) * (1.0 + 0.12 * math.cos(t * 5.2 + _jitter(tag, 2, 2.0)))
            py = base_y + env * math.sin(phi) + 0.10 * _jitter(tag, i, 0.25)
            pts.append((rect.x0 + rect.width * t, py))
        draw_pen_tapered(page, pts, color=color, width=width * 0.95, opacity=0.92, seed=tag)
        if tracker is not None:
            tracker.add_mark_rect(pdf.Rect(rect.x0 - 0.5, base_y - 1.2, rect.x1 + 0.5, base_y + 1.5))
    else:
        n = max(12, int(rect.width / 5.0))
        arc_dir = 0.38 if _jitter(tag, 9, 1.0) >= -0.35 else -0.26
        pts = [
            (rect.x0 + rect.width * (i / n), base_y + arc_dir * math.sin((i / n) * math.pi) + _jitter(tag, i, 0.16))
            for i in range(n + 1)
        ]
        draw_pen_tapered(page, pts, color=color, width=width, seed=tag)
        extra = 0.0
        if style == "double":
            extra = 1.85
            # Second pass starts slightly inset & finishes slightly lighter like a quick double-swipe
            pts2 = [
                (px + 0.7 - 0.4 * (i / n), py + extra + 0.16 * math.sin((i / n) * math.pi) + _jitter(tag + "2", i, 0.12))
                for i, (px, py) in enumerate(pts)
            ]
            draw_pen_tapered(page, pts2, color=color, width=width * 0.84, opacity=0.86, entry_scale=0.55, exit_scale=0.22, seed=tag + "2")
        if tracker is not None:
            tracker.add_mark_rect(pdf.Rect(rect.x0 - 0.5, base_y - 0.8, rect.x1 + 0.5, base_y + extra + 1.2))


def draw_oval(
    page: pdf.Page,
    rect: pdf.Rect,
    color=PEN_RED,
    width: float = 1.15,
    pad_x: float = 2.0,
    pad_y: float = 1.0,
    tracker: Optional[CollisionTracker] = None,
) -> None:
    """Organic hand-drawn pen loop as a single variable-width ribbon with natural micro-gap or flick tail."""
    tag = f"ov:{rect.x0:.1f},{rect.y0:.1f}"
    cx, cy = (rect.x0 + rect.x1) / 2.0, (rect.y0 + rect.y1) / 2.0
    rx, ry = rect.width / 2.0 + pad_x, rect.height / 2.0 + pad_y
    p1, p2 = _jitter(tag, 1, 1.0), _jitter(tag, 2, 1.0)
    tilt = _jitter(tag, 3, 0.036)
    # Deterministic mix: ~40% subtle natural breathing gap, ~60% crisp tapering overshoot tail
    has_gap = _jitter(tag, 4, 1.0) < -0.20
    t_start = -0.58 + _jitter(tag, 5, 0.16)
    span = 6.08 if has_gap else 6.62
    pts = []
    steps = 52
    for i in range(steps):
        u = i / (steps - 1)
        t = t_start + u * span
        tail = max(0.0, (u - 0.84) / 0.16)
        ex = (rx + 0.22 * math.sin(2.0 * t + p1) + tail * (0.45 if has_gap else 0.72)) * math.cos(t)
        ey = (ry + 0.24 * math.cos(3.0 * t + p2) + tail * (0.28 if has_gap else 0.42)) * math.sin(t)
        pts.append((cx + ex - ey * tilt, cy + ey + ex * tilt))
    draw_pen_tapered(page, pts, color=color, width=width * 1.04, opacity=0.90, entry_scale=0.52, exit_scale=0.24, seed=tag)
    if tracker is not None:
        tracker.add_mark_rect(pdf.Rect(cx - rx - 1.0, cy - ry - 1.0, cx + rx + 1.0, cy + ry + 1.0))


def _catmull_rom(pts: Sequence[Tuple[float, float]], samples_per_seg: int = 8) -> List[Tuple[float, float]]:
    if len(pts) <= 2:
        return list(pts)
    ext = [pts[0]] + list(pts) + [pts[-1]]
    out: List[Tuple[float, float]] = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for s in range(samples_per_seg):
            t = s / samples_per_seg
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    out.append(pts[-1])
    return out


def draw_arrow(
    page: pdf.Page,
    points: Sequence[Tuple[float, float]],
    color=PEN_RED,
    width: float = 0.95,
    head: float = 4.4,
    dashed: bool = False,
    opacity: float = 0.90,
) -> None:
    smooth = _catmull_rom(points, 8)
    draw_pen(page, smooth, color=color, width=width, opacity=opacity, dashes="[2.4 2.0] 0" if dashed else None)
    x, y = smooth[-1]
    x0, y0 = smooth[-3] if len(smooth) >= 3 else smooth[-2]
    ang = math.atan2(y - y0, x - x0)
    draw_pen(
        page,
        [(x - head * math.cos(ang - 0.45), y - head * math.sin(ang - 0.45)), (x, y), (x - head * math.cos(ang + 0.45), y - head * math.sin(ang + 0.45))],
        color=color,
        width=width,
        opacity=opacity,
    )


def draw_link_arc(
    page: pdf.Page,
    rect_a: pdf.Rect,
    rect_b: pdf.Rect,
    color=PEN_RED,
    direction: str = "below",
    dashed: bool = True,
    label: Optional[str] = None,
    bow: float = 9.0,
    tracker: Optional[CollisionTracker] = None,
) -> None:
    """Graceful hand-drawn logic arc linking two phrases, with true path break around label."""
    ax = (rect_a.x0 + rect_a.x1) / 2.0
    bx = (rect_b.x0 + rect_b.x1) / 2.0
    if direction == "above":
        ay, by = rect_a.y0 - 1.5, rect_b.y0 - 1.5
        mid_y = min(ay, by) - bow
    else:
        ay, by = rect_a.y1 + 2.2, rect_b.y1 + 2.2
        mid_y = max(ay, by) + bow
    mid_x = (ax + bx) / 2.0
    smooth = _catmull_rom([(ax, ay), (mid_x, mid_y), (bx, by)], 14)
    dash_str = "[2.4 2.0] 0" if dashed else None

    if label:
        sz = 6.2
        w = measure_hand(label, sz)
        half_gap = w / 2.0 + 3.2
        # True path split: drop points falling inside the horizontal label window near apex
        left_seg = [p for p in smooth if p[0] <= mid_x - half_gap]
        right_seg = [p for p in smooth if p[0] >= mid_x + half_gap]
        if ax > bx:
            left_seg, right_seg = [p for p in smooth if p[0] >= mid_x + half_gap], [p for p in smooth if p[0] <= mid_x - half_gap]
        if len(left_seg) >= 2:
            draw_pen(page, left_seg, color=color, width=0.82, opacity=0.82, dashes=dash_str)
        if len(right_seg) >= 2:
            draw_pen(page, right_seg, color=color, width=0.82, opacity=0.82, dashes=dash_str)
        # Arrowhead at smooth[-1]
        x, y = smooth[-1]
        x0, y0 = smooth[-3] if len(smooth) >= 3 else smooth[-2]
        ang = math.atan2(y - y0, x - x0)
        head = 3.8
        draw_pen(
            page,
            [(x - head * math.cos(ang - 0.45), y - head * math.sin(ang - 0.45)), (x, y), (x - head * math.cos(ang + 0.45), y - head * math.sin(ang + 0.45))],
            color=color,
            width=0.82,
            opacity=0.84,
        )
        pill_y = mid_y + (1.4 if direction == "below" else -1.4)
        write_note(page, mid_x, pill_y, label, size=sz, color=color, align="center", tracker=tracker, label=f"arc:{label}", organic=True, allow_ink=True)
    else:
        draw_arrow(page, [(ax, ay), (mid_x, mid_y), (bx, by)], color=color, width=0.82, head=3.8, dashed=dashed, opacity=0.82)


def draw_syntax_bracket(
    page: pdf.Page,
    rect: pdf.Rect,
    label: str,
    color=PEN_BLUE,
    offset_y: float = 3.6,
    open_left: bool = False,
    open_right: bool = False,
    tracker: Optional[CollisionTracker] = None,
) -> None:
    """Draw a clean under-clause syntax bracket with true path break around label & multi-line hooks."""
    x0, x1 = rect.x0 + 0.5, rect.x1 - 0.5
    y_top = rect.y1 + offset_y
    y_bot = y_top + 2.6
    cx = (x0 + x1) / 2.0
    sz = 5.8
    w = measure_hand(label, sz) if label else 0.0
    half_gap = (w / 2.0 + 3.0) if label else 0.0

    if label and (x1 - x0) > (w + 10.0):
        # True path break left & right of label
        left_pts = [(x0, y_bot), (cx - half_gap, y_bot)] if open_left else [(x0, y_top), (x0 + 0.3, y_bot), (cx - half_gap, y_bot)]
        right_pts = [(cx + half_gap, y_bot), (x1, y_bot)] if open_right else [(cx + half_gap, y_bot), (x1 - 0.3, y_bot), (x1, y_top)]
        draw_pen(page, left_pts, color=color, width=0.72, opacity=0.82)
        draw_pen(page, right_pts, color=color, width=0.72, opacity=0.82)
    else:
        pts = []
        if not open_left:
            pts.append((x0, y_top))
        pts.extend([(x0 + (0.0 if open_left else 0.3), y_bot), (x1 - (0.0 if open_right else 0.3), y_bot)])
        if not open_right:
            pts.append((x1, y_top))
        draw_pen(page, pts, color=color, width=0.72, opacity=0.82)

    # Dashed continuation ticks when a syntax phrase wraps across lines
    if open_right:
        draw_pen(page, [(x1 + 1.2, y_bot), (x1 + 7.5, y_bot)], color=color, width=0.68, opacity=0.65, dashes="[1.8 1.6] 0")
    if open_left:
        draw_pen(page, [(x0 - 7.5, y_bot), (x0 - 1.2, y_bot)], color=color, width=0.68, opacity=0.65, dashes="[1.8 1.6] 0")

    if label:
        write_note(page, cx, y_bot + 1.6, label, size=sz, color=color, align="center", tracker=tracker, label=f"synb:{label}", organic=True, allow_ink=True)
    if tracker is not None:
        tracker.add_mark_rect(pdf.Rect(x0, y_top - 0.5, x1, y_bot + 2.5))


def draw_syntax_bracket_spans(
    page: pdf.Page,
    spans: Sequence[Tuple[int, pdf.Rect]],
    label: str,
    color=PEN_BLUE,
    offset_y: float = 3.6,
    tracker: Optional[CollisionTracker] = None,
) -> None:
    """Attach syntax bracket across 1 or multiple wrapped lines with clean continuation."""
    if not spans:
        return
    if len(spans) == 1:
        draw_syntax_bracket(page, spans[0][1], label, color=color, offset_y=offset_y, tracker=tracker)
        return
    widest_idx = max(range(len(spans)), key=lambda idx: spans[idx][1].width)
    for i, (_, r) in enumerate(spans):
        is_first = i == 0
        is_last = i == len(spans) - 1
        seg_label = label if i == widest_idx else ""
        draw_syntax_bracket(
            page,
            r,
            seg_label,
            color=color,
            offset_y=offset_y,
            open_left=not is_first,
            open_right=not is_last,
            tracker=tracker,
        )


def draw_brace(page: pdf.Page, x: float, y0: float, y1: float, side: str = "left", color=PEN_BLUE, width: float = 0.95) -> None:
    sgn = 1.0 if side == "right" else -1.0
    ym = (y0 + y1) / 2.0
    dx = 4.2 * sgn
    pts = [(x, y0), (x + dx * 0.55, y0 + 1.8), (x + dx * 0.55, ym - 4.5), (x + dx * 1.15, ym), (x + dx * 0.55, ym + 4.5), (x + dx * 0.55, y1 - 1.8), (x, y1)]
    draw_pen_tapered(page, _catmull_rom(pts, 5), color=color, width=width)


def draw_bracket(page: pdf.Page, x: float, y0: float, y1: float, open_side: str = "left", color=PEN_GRAY, width: float = 0.95) -> None:
    d = 2.6 if open_side == "left" else -2.6
    draw_pen(page, [(x + d, y0), (x, y0 + 0.5), (x, y1 - 0.5), (x + d, y1)], color=color, width=width)


def draw_slash(page: pdf.Page, x: float, y0: float, y1: float, color=PEN_GRAY, width: float = 0.9, tracker: Optional[CollisionTracker] = None) -> None:
    draw_pen(page, [(x + 1.6, y0), (x - 1.4, y1)], color=color, width=width, opacity=0.82)
    if tracker is not None:
        tracker.add_mark_rect(pdf.Rect(x - 2.2, y0 - 0.8, x + 2.2, y1 + 0.8))


def draw_check(page: pdf.Page, x: float, y: float, size: float = 7.2, color=PEN_RED, width: float = 1.3) -> None:
    pts = [(x, y - size * 0.28), (x + size * 0.32, y + size * 0.14), (x + size * 0.58, y - size * 0.24), (x + size * 0.96, y - size * 0.74)]
    draw_pen_tapered(page, _catmull_rom(pts, 3), color=color, width=width)


def draw_cross(page: pdf.Page, x: float, y: float, size: float = 6.0, color=PEN_RED, width: float = 1.1) -> None:
    r = size * 0.5
    draw_pen(page, [(x - r, y - r), (x + r * 0.1, y + r * 0.05), (x + r, y + r)], color=color, width=width, opacity=0.88)
    draw_pen(page, [(x + r, y - r), (x - r * 0.05, y + r * 0.08), (x - r, y + r)], color=color, width=width, opacity=0.88)


def draw_star(page: pdf.Page, cx: float, cy: float, r: float = 3.8, color=PEN_RED, width: float = 0.9) -> None:
    pts = [(cx + r * math.cos(-math.pi / 2 + k * 4 * math.pi / 5), cy + r * math.sin(-math.pi / 2 + k * 4 * math.pi / 5)) for k in range(6)]
    draw_pen(page, pts, color=color, width=width, opacity=0.90)


def draw_balance_scale(page: pdf.Page, cx: float, cy: float, color=PEN_RED) -> None:
    draw_pen(page, [(cx - 8, cy), (cx + 8, cy)], color=color, width=1.0)
    draw_pen(page, [(cx, cy - 3.5), (cx, cy + 3.5)], color=color, width=1.0)
    draw_pen(page, [(cx - 4, cy + 3.5), (cx + 4, cy + 3.5)], color=color, width=1.0)
    draw_pen(page, [(cx - 8, cy), (cx - 10, cy + 3.5), (cx - 6, cy + 3.5), (cx - 8, cy)], color=color, width=0.8)
    draw_pen(page, [(cx + 8, cy), (cx + 6, cy + 3.5), (cx + 10, cy + 3.5), (cx + 8, cy)], color=color, width=0.8)


def draw_hand_box(
    page: pdf.Page,
    rect: pdf.Rect,
    color=PEN_BLUE,
    fill: Optional[Tuple[float, float, float]] = None,
    fill_opacity: float = 0.10,
    width: float = 0.95,
    radius: float = 4.0,
) -> None:
    x0, y0, x1, y1 = rect.x0, rect.y0, rect.x1, rect.y1
    r = min(radius, rect.width / 4.0, rect.height / 4.0)
    tag = f"box:{x0:.1f},{y0:.1f}"
    pts = [
        (x0 + r, y0 + _jitter(tag, 1, 0.22)), ((x0 + x1) / 2, y0 + _jitter(tag, 2, 0.22)), (x1 - r, y0 + _jitter(tag, 3, 0.22)),
        (x1, y0 + r), (x1 + _jitter(tag, 4, 0.22), (y0 + y1) / 2), (x1, y1 - r),
        (x1 - r, y1 + _jitter(tag, 5, 0.22)), ((x0 + x1) / 2, y1 + _jitter(tag, 6, 0.22)), (x0 + r, y1 + _jitter(tag, 7, 0.22)),
        (x0, y1 - r), (x0 + _jitter(tag, 8, 0.22), (y0 + y1) / 2), (x0, y0 + r), (x0 + r, y0 + _jitter(tag, 1, 0.22)),
    ]
    sh = page.new_shape()
    sh.draw_polyline(pts)
    sh.finish(color=color, width=width, stroke_opacity=0.88, fill=fill, fill_opacity=fill_opacity if fill is not None else 1.0, lineCap=1, lineJoin=1, closePath=True)
    sh.commit()


def draw_card(page: pdf.Page, rect: pdf.Rect, border_color=HAIRLINE, accent_color=PEN_BLUE, fill=CARD_CREAM, fill_opacity: float = 0.95) -> None:
    sh = page.new_shape()
    sh.draw_rect(rect)
    sh.finish(color=border_color, width=0.60, fill=fill, fill_opacity=fill_opacity)
    sh.commit()
    draw_pen(page, [(rect.x0 + 1.1, rect.y0), (rect.x0 + 1.1, rect.y1)], color=accent_color, width=2.2, opacity=0.90)


def mark_phrase(
    page: pdf.Page,
    text: str,
    y0: float,
    y1: float,
    style: str = "single",
    color=PEN_BLUE,
    x0: float = 44.0,
    x1: float = 552.0,
    width: float = 1.1,
    opacity: float = 0.22,
    tracker: Optional[CollisionTracker] = None,
) -> List[pdf.Rect]:
    rects = find_rects(page, text, y0, y1, x0, x1, merge=True)
    for r in rects:
        if style == "oval":
            draw_oval(page, r, color=color, width=width, tracker=tracker)
        elif style == "hl":
            draw_highlighter(page, r, color=color, opacity=opacity)
        elif style in ("single", "double", "wavy", "under"):
            draw_underline(page, r, color=color, style="single" if style == "under" else style, width=width, tracker=tracker)
        else:
            raise ValueError(f"Unknown mark style: {style}")
    return rects


def try_micro_gloss(
    page: pdf.Page,
    tracker: CollisionTracker,
    word: str,
    gloss: str,
    y0: float,
    y1: float,
    x0: float = 44.0,
    x1: float = 552.0,
    color=PEN_GREEN,
    size: float = 5.9,
    prefer: str = "above",
) -> bool:
    rects = find_rects(page, word, y0, y1, x0, x1, allow_missing=True)
    if not rects:
        return False
    r = rects[0]
    w = measure_hand(gloss, size)
    cx = (r.x0 + r.x1) / 2.0
    gx0 = max(48.0, min(544.0 - w, cx - w / 2.0))
    order = ["above", "below"] if prefer == "above" else ["below", "above"]
    for pos in order:
        offsets = [1.8, 1.4, 2.2] if pos == "above" else [size * 0.88 + 2.4, size * 0.88 + 1.8]
        for dy in offsets:
            by = r.y0 - dy if pos == "above" else r.y1 + dy
            bbox = pdf.Rect(gx0, by - size * 0.88, gx0 + w, by + size * 0.20)
            if (
                tracker.check_ink_clear(bbox, pad_x=0.4, pad_y=0.5)
                and tracker.check_marks_clear(bbox, pad=0.7)
                and all((bbox & p.rect).is_empty for p in tracker.placed)
            ):
                write_note(page, gx0, by, gloss, size=size, color=color, tracker=tracker, label=f"gloss:{word}", organic=True)
                return True
    return False


# ── Whole-Word Span Locator + 2-Tier Glossed Paragraph + Syntax & Arcs ───────
def _find_span_index(text: str, needle: str, occ: int = 0, whole_word: bool = True) -> int:
    if whole_word:
        prefix = r"(?<![A-Za-z])" if needle[0].isalpha() else ""
        suffix = r"(?![A-Za-z])" if needle[-1].isalpha() else ""
        matches = list(re.finditer(prefix + re.escape(needle) + suffix, text))
        if occ < len(matches):
            return matches[occ].start()
    start = 0
    for _ in range(occ + 1):
        idx = text.find(needle, start)
        if idx < 0:
            raise ValueError(f"Needle {needle!r} (occ={occ}) not found in {text[:80]!r}")
        start = idx + 1
    return idx


def draw_glossed_paragraph(
    page: pdf.Page,
    tracker: CollisionTracker,
    x: float,
    top_y: float,
    max_width: float,
    line_h: float,
    paragraph: str,
    marks: Sequence[Tuple],
    glosses: Sequence[Tuple],
    tag: str,
    font_size: float = 9.9,
    baseline_rule: bool = False,
    syntax_brackets: Sequence[Tuple] = (),
    link_arcs: Sequence[Tuple] = (),
    sentence_starts: Sequence[Tuple] = (),
) -> float:
    words = paragraph.split(" ")
    lines: List[List[Tuple[str, int, int]]] = []
    cur_line: List[Tuple[str, int, int]] = []
    cur_w = 0.0
    pos = 0
    space_w = FONT_SERIF.text_length(" ", fontsize=font_size)

    for w in words:
        ww = FONT_SERIF.text_length(w, fontsize=font_size)
        add_w = ww if not cur_line else space_w + ww
        if cur_line and cur_w + add_w > max_width:
            lines.append(cur_line)
            cur_line = [(w, pos, pos + len(w))]
            cur_w = ww
        else:
            cur_line.append((w, pos, pos + len(w)))
            cur_w += add_w
        pos += len(w) + 1
    if cur_line:
        lines.append(cur_line)

    first_line_y = top_y + 23.0
    word_rects: List[Tuple[int, str, int, int, pdf.Rect]] = []
    writer = pdf.TextWriter(page.rect, color=PEN_DARK)

    for li, ln in enumerate(lines):
        ly = first_line_y + li * line_h
        if baseline_rule:
            draw_pen(page, [(x - 1.0, ly + 3.4), (x + max_width + 1.0, ly + 3.4)], color=HAIRLINE, width=0.45, opacity=0.85)
        cx = x
        for wi, (w, s0, s1) in enumerate(ln):
            if wi > 0:
                cx += space_w
            ww = FONT_SERIF.text_length(w, fontsize=font_size)
            writer.append((cx, ly), w, font=FONT_SERIF, fontsize=font_size)
            word_rects.append((li, w, s0, s1, pdf.Rect(cx, ly - font_size * 0.78, cx + ww, ly + font_size * 0.20)))
            cx += ww

    def locate_span(needle: str, occ: int = 0) -> List[Tuple[int, pdf.Rect]]:
        idx = _find_span_index(paragraph, needle, occ, whole_word=True)
        e0, e1 = idx, idx + len(needle)
        by_line: Dict[int, List[pdf.Rect]] = {}
        for li, w, ws0, ws1, wr in word_rects:
            ov0, ov1 = max(e0, ws0), min(e1, ws1)
            if ov0 < ov1:
                sl = FONT_SERIF.text_length(w[: ov0 - ws0], fontsize=font_size)
                sr = FONT_SERIF.text_length(w[: ov1 - ws0], fontsize=font_size)
                by_line.setdefault(li, []).append(pdf.Rect(wr.x0 + sl, wr.y0, wr.x0 + sr, wr.y1))
        return [(li, mr) for li in sorted(by_line) for mr in merge_line_rects(by_line[li], y_tol=2.0, x_gap=10.0)]

    # 1. Mildliner highlighter layer under text
    for item in marks:
        needle, style, col = item[0], item[1], resolve_color(item[2])
        occ = item[3] if len(item) > 3 else 0
        if style == "hl":
            for _, r in locate_span(needle, occ):
                draw_highlighter(page, r, color=col, opacity=0.22)

    # 2. English text + tight per-line boxes
    writer.write_text(page)
    for li in range(len(lines)):
        ly = first_line_y + li * line_h
        tracker.check_and_add(f"para:{tag}:L{li}", pdf.Rect(x, ly - font_size * 0.80, x + max_width, ly + font_size * 0.22), kind="quote", allow_ink=True)
    last_line_y = first_line_y + (len(lines) - 1) * line_h

    # 3. Tapered pen marks over text
    for item in marks:
        needle, style, col = item[0], item[1], resolve_color(item[2])
        occ = item[3] if len(item) > 3 else 0
        if style == "hl":
            continue
        for _, r in locate_span(needle, occ):
            if style == "oval":
                draw_oval(page, r, color=col, width=1.05, pad_x=1.8, pad_y=0.9, tracker=tracker)
            elif style in ("single", "double", "wavy"):
                draw_underline(page, r, color=col, style=style, width=1.0, offset=0.9, tracker=tracker)
            elif style == "slash_before":
                draw_slash(page, r.x0 - 2.0, r.y0 - 0.5, r.y1 + 0.5, color=col, width=0.9, tracker=tracker)
            elif style == "slash_after":
                draw_slash(page, r.x1 + 2.0, r.y0 - 0.5, r.y1 + 0.5, color=col, width=0.9, tracker=tracker)

    # 4. Optional under-clause syntax brackets (multi-line continuation supported)
    for sb in syntax_brackets:
        phrase, sb_label = sb[0], sb[1]
        sb_col = resolve_color(sb[2]) if len(sb) > 2 else PEN_BLUE
        sb_occ = sb[3] if len(sb) > 3 else 0
        spans = locate_span(phrase, sb_occ)
        if spans:
            draw_syntax_bracket_spans(page, spans, sb_label, color=sb_col, offset_y=3.6, tracker=tracker)

    # 5. Optional cross-phrase logic arcs
    for arc in link_arcs:
        p_a, p_b = arc[0], arc[1]
        a_label = arc[2] if len(arc) > 2 else None
        a_col = resolve_color(arc[3]) if len(arc) > 3 else PEN_RED
        a_dir = arc[4] if len(arc) > 4 else "below"
        sa, sb_s = locate_span(p_a, 0), locate_span(p_b, 0)
        if sa and sb_s:
            draw_link_arc(page, sa[0][1], sb_s[0][1], color=a_col, direction=a_dir, dashed=True, label=a_label, bow=8.5, tracker=tracker)

    # 5b. Optional sentence-start anchors ([S1]..[S5] synced with bottom translation capsules)
    mid_anchors_by_line: Dict[int, List[Tuple[float, str]]] = {}
    for sa_idx, sa_item in enumerate(sentence_starts):
        s_phrase, s_badge = sa_item[0], sa_item[1]
        s_occ = sa_item[2] if len(sa_item) > 2 else 0
        spans = locate_span(s_phrase, s_occ)
        if not spans:
            continue
        li, r = spans[0]
        ly = first_line_y + li * line_h
        if r.x0 <= x + 3.0:
            # Line-start sentence -> refined mini capsule in left margin
            bw = max(13.5, measure_hand(s_badge, 6.0) + 4.5)
            cap = pdf.Rect(x - bw - 4.5, ly - 6.8, x - 4.5, ly + 1.0)
            sh_a = page.new_shape()
            sh_a.draw_rect(cap, radius=0.35)
            sh_a.finish(color=BADGE_BORDER, width=0.45, fill=BADGE_ROSE)
            sh_a.commit()
            write_note(page, (cap.x0 + cap.x1) / 2.0, ly - 0.8, s_badge, size=6.0, color=PEN_RED, align="center", tracker=tracker, label=f"sa:{tag}:{sa_idx}", organic=False, allow_ink=True)
        else:
            # Mid-line sentence -> delicate rose tick + tiny superscript reserved in t1_iv
            tx = r.x0 - 2.4
            draw_pen(page, [(tx, ly - 8.2), (tx, ly + 1.4)], color=BADGE_BORDER, width=0.75, opacity=0.90)
            mid_anchors_by_line.setdefault(li, []).append((tx, s_badge))

    # 6. 2-tier interval-packed organic interlinear glosses
    per_line: Dict[int, List[Tuple[pdf.Rect, str]]] = {}
    for g_item in glosses:
        phrase, zh = g_item[0], g_item[1]
        occ = g_item[2] if len(g_item) > 2 else 0
        spans = locate_span(phrase, occ)
        if spans:
            li, r = spans[0]
            per_line.setdefault(li, []).append((r, zh))

    min_x, max_x = x - 3.0, x + max_width + 6.0
    all_lines_with_top = sorted(set(per_line.keys()) | set(mid_anchors_by_line.keys()))
    for li in all_lines_with_top:
        ly = first_line_y + li * line_h
        t1_iv: List[Tuple[float, float]] = []
        t2_iv: List[Tuple[float, float]] = []

        # Reserve mid-line sentence anchor pills first so glosses never touch them
        for ai, (tx, s_badge) in enumerate(mid_anchors_by_line.get(li, [])):
            bw = max(12.0, measure_hand(s_badge, 5.7) + 4.0)
            ax0 = max(min_x, min(max_x - bw, tx - bw / 2.0))
            cap = pdf.Rect(ax0, ly - 16.4, ax0 + bw, ly - 9.4)
            sh_a = page.new_shape()
            sh_a.draw_rect(cap, radius=0.35)
            sh_a.finish(color=BADGE_BORDER, width=0.45, fill=BADGE_ROSE)
            sh_a.commit()
            write_note(page, (cap.x0 + cap.x1) / 2.0, ly - 10.9, s_badge, size=5.7, color=PEN_RED, align="center", tracker=tracker, label=f"sam:{tag}:L{li}:{ai}", organic=False, allow_ink=True)
            t1_iv.append((cap.x0 - 1.5, cap.x1 + 1.5))

        items = per_line.get(li, [])
        items.sort(key=lambda pair: (pair[0].x0 + pair[0].x1) / 2.0)

        def _pack(cx: float, w: float, ivs: List[Tuple[float, float]], nudge: float, gap: float = 3.2) -> Optional[float]:
            ideal = max(min_x, min(max_x - w, cx - w / 2.0))
            cands = [ideal]
            for d in range(2, int(nudge) + 1, 2):
                cands.extend([max(min_x, min(max_x - w, ideal + d)), max(min_x, min(max_x - w, ideal - d))])
            for gx0 in cands:
                if all(gx0 + w + gap <= a or gx0 >= b + gap for a, b in ivs):
                    ivs.append((gx0, gx0 + w))
                    return gx0
            return None

        for idx, (r, zh) in enumerate(items):
            cx = (r.x0 + r.x1) / 2.0
            w1 = measure_hand(zh, 7.1)
            gx0 = _pack(cx, w1, t1_iv, 10.0)
            if gx0 is not None:
                write_note(page, gx0, ly - 10.6, zh, size=7.1, color=PEN_GREEN, max_x=page.rect.width - 4.0, tracker=tracker, label=f"ig:{tag}:L{li}:{idx}", organic=True)
                continue
            w2 = measure_hand(zh, 6.7)
            gx2 = _pack(cx, w2, t2_iv, 18.0) or _pack(cx, w2, t2_iv, 38.0, gap=2.4)
            assert gx2 is not None, f"Could not pack gloss {zh!r} on {tag} line {li}"
            by2 = ly - 19.6
            write_note(page, gx2, by2, zh, size=6.7, color=PEN_GREEN, max_x=page.rect.width - 4.0, tracker=tracker, label=f"ig2:{tag}:L{li}:{idx}", organic=True)
            g_cx = gx2 + w2 / 2.0
            tx = max(r.x0 + 2.0, min(r.x1 - 2.0, g_cx))
            draw_pen(page, [(g_cx, by2 + 1.8), (tx, ly - 15.8)], color=(0.45, 0.65, 0.56), width=0.45, opacity=0.80)

    extra_tail = 9.0 if (syntax_brackets or link_arcs) else 0.0
    return last_line_y + 16.0 + extra_tail


# ── Midori-Grade Editorial Study-Sheet Components (Pages 4-11) ───────────────
def create_editorial_page(
    doc: pdf.Document,
    page_num: int,
    total_pages: int,
    title: str,
    sheet_label: str,
    header_eyebrow: str = "CET-6 READING COMPREHENSION PRACTICE · STUDY NOTES",
    footer_left: str = "CET-6 Careful Reading Practice",
) -> Tuple[pdf.Page, CollisionTracker]:
    page = doc.new_page(width=594.96, height=841.92)
    tracker = CollisionTracker(page_num=page_num, page_rect=page.rect, ink_mask=None)

    # Warm ivory stationery stock + faint cream top header band
    sh = page.new_shape()
    sh.draw_rect(page.rect)
    sh.finish(color=None, fill=PAPER_IVORY)
    sh.commit()

    sh_top = page.new_shape()
    sh_top.draw_rect(pdf.Rect(0.0, 0.0, page.rect.width, 56.5))
    sh_top.finish(color=None, fill=HEADER_TINT, fill_opacity=0.65)
    sh_top.commit()

    hw = pdf.TextWriter(page.rect, color=HEADER_NAVY)
    hw.append((51.0, 32.5), header_eyebrow, font=FONT_SERIF_B, fontsize=8.0)
    hw.append((544.0 - FONT_SERIF.text_length(sheet_label, fontsize=8.2), 32.5), sheet_label, font=FONT_SERIF, fontsize=8.2)
    hw.write_text(page)

    write_note(page, 51.0, 49.5, title, size=12.4, color=PEN_BLUE, tracker=tracker, label=f"ed_title:{page_num}", organic=True)
    draw_pen(page, [(51.0, 56.5), (539.5, 56.5)], color=HEADER_NAVY, width=1.0, opacity=0.90)
    # Tiny refined diamond finial on header rule
    sh_d = page.new_shape()
    sh_d.draw_polyline([(541.5, 54.5), (543.8, 56.5), (541.5, 58.5), (539.2, 56.5)])
    sh_d.finish(color=None, fill=PEN_RED, fill_opacity=0.80, closePath=True)
    sh_d.commit()
    draw_pen(page, [(51.0, 59.2), (544.0, 59.2)], color=HAIRLINE, width=0.45)

    draw_pen(page, [(51.0, 794.0), (544.0, 794.0)], color=HAIRLINE, width=0.55)
    fw = pdf.TextWriter(page.rect, color=MUTED_SLATE)
    fw.append((51.0, 808.0), footer_left, font=FONT_SERIF, fontsize=8.2)
    pstr = f"Page {page_num} of {total_pages}"
    fw.append((544.0 - FONT_SERIF.text_length(pstr, fontsize=8.2), 808.0), pstr, font=FONT_SERIF, fontsize=8.2)
    fw.write_text(page)
    return page, tracker


def draw_section_bar(page: pdf.Page, tracker: CollisionTracker, cy: float, title: str, right_tag: str = "", color=PEN_BLUE, tag: str = "sec") -> float:
    draw_pen(page, [(51.0, cy - 11.0), (51.0, cy + 4.0)], color=color, width=2.2, opacity=0.90)
    sh = page.new_shape()
    sh.draw_rect(pdf.Rect(51.0, cy - 11.0, 544.0, cy + 4.0))
    sh.finish(color=None, fill=HL_BLUE if color == PEN_BLUE else HL_PEACH, fill_opacity=0.10)
    sh.commit()
    write_note(page, 58.0, cy + 0.5, title, size=9.6, color=color, tracker=tracker, label=f"{tag}_L", organic=True)
    if right_tag:
        write_note(page, 540.0, cy + 0.5, right_tag, size=7.9, color=PEN_GRAY, align="right", tracker=tracker, label=f"{tag}_R")
    return cy + 12.0


def draw_sentence_list(
    page: pdf.Page,
    tracker: CollisionTracker,
    cy: float,
    items: Sequence[Tuple[str, str, str, bool]],
    tag: str,
    font_size: float = 8.15,
    line_h: float = 11.1,
    gap: float = 5.5,
) -> float:
    for idx, (badge, zh_trans, syntax_note, is_star) in enumerate(items):
        if idx > 0:
            div_y = cy - 9.0 - gap * 0.35
            draw_pen(page, [(51.0, div_y), (544.0, div_y)], color=HAIRLINE, width=0.40, dashes="[2.0 2.0] 0")
        # Refined rounded capsule badge behind S1, S2...
        bw = max(18.0, measure_hand(badge, 7.6) + 7.0)
        cap = pdf.Rect(51.0, cy - 7.8, 51.0 + bw, cy + 2.2)
        sh_b = page.new_shape()
        sh_b.draw_rect(cap, radius=0.35)
        sh_b.finish(color=BADGE_BORDER, width=0.55, fill=BADGE_ROSE)
        sh_b.commit()
        write_note(page, 51.0 + bw / 2.0, cy - 0.2, badge, size=7.6, color=PEN_RED, align="center", tracker=tracker, label=f"{tag}:b:{idx}", organic=True, allow_ink=True)
        if is_star:
            draw_star(page, 51.0 + bw / 2.0, cy + 9.2, r=3.2, color=PEN_RED)
        cy = write_wrapped_hand(page, 78.0, cy, f"译：{zh_trans}", 466.0, line_h, font_size, PEN_BLUE, tracker, f"{tag}:zh:{idx}")
        cy = write_wrapped_hand(page, 78.0, cy, f"拆：{syntax_note}", 466.0, line_h, font_size - 0.15, PEN_GRAY, tracker, f"{tag}:syn:{idx}")
        cy += gap
    return cy


def draw_root_card(
    page: pdf.Page,
    tracker: CollisionTracker,
    top_y: float,
    title: str,
    entries: Sequence[Tuple[str, str]],
    tag: str,
    accent=PEN_GREEN,
    row_step: float = 17.5,
) -> float:
    rows = (len(entries) + 1) // 2
    card_h = 24.0 + rows * row_step + 6.0
    draw_card(page, pdf.Rect(51.0, top_y, 544.0, top_y + card_h), border_color=HAIRLINE, accent_color=accent, fill=CARD_CREAM)
    write_note(page, 60.0, top_y + 15.0, title, size=8.8, color=accent, tracker=tracker, label=f"{tag}:title", organic=True)
    draw_pen(page, [(60.0, top_y + 18.5), (536.0, top_y + 18.5)], color=HAIRLINE, width=0.45)
    # Subtle dashed center divider inside 2-col card
    draw_pen(page, [(295.5, top_y + 22.0), (295.5, top_y + card_h - 6.0)], color=HAIRLINE, width=0.45, dashes="[2.0 2.2] 0")
    columns = ((60.0, 288.0), (303.0, 536.0))
    for i, (head, detail) in enumerate(entries):
        cx, right = columns[i % 2]
        ry = top_y + 32.0 + (i // 2) * row_step
        head, head_size = _fit_note_text(head, (right - cx) * 0.60, 8.0, 7.1)
        detail_x = cx + measure_hand(head, head_size) + 4.0
        detail, detail_size = _fit_note_text(detail, right - detail_x, 7.7, 6.9)
        write_note(
            page, cx, ry, head, size=head_size, color=PEN_BLUE, max_x=right,
            tracker=tracker, label=f"{tag}:h:{i}", organic=True,
        )
        write_note(
            page, detail_x, ry, detail, size=detail_size, color=PEN_GRAY, max_x=right,
            tracker=tracker, label=f"{tag}:d:{i}",
        )
    return top_y + card_h


def _write_option_zh(
    page: pdf.Page,
    x: float,
    y: float,
    full_text: str,
    max_width: float,
    line_h: float,
    size: float,
    is_ok: bool,
    tracker: CollisionTracker,
    tag: str,
) -> float:
    """Render option translation with restrained semantic coloring:
    - translation body in calm ink (PEN_BLUE for winner, PEN_GRAY for distractor)
    - verdict/evidence span starting at ✓ in PEN_RED (winner only)
    - bracketed 【vocab】 gloss in muted slate
    """
    lines = wrap_hand_lines(full_text, max_width, size)
    base_col = PEN_BLUE if is_ok else PEN_GRAY
    state = "trans"
    for i, ln in enumerate(lines):
        ly = y + i * line_h
        # Split wrapped line into semantic color runs
        runs: List[Tuple[str, Tuple[float, float, float]]] = []
        buf = ""
        cur_col = base_col if state == "trans" else (PEN_RED if (state == "verdict" and is_ok) else MUTED_SLATE if state == "vocab" else PEN_GRAY)
        for ch in ln:
            next_state = state
            if ch == "✓" or ch == "×":
                next_state = "verdict"
            elif ch == "【":
                next_state = "vocab"
            if next_state != state:
                if buf:
                    runs.append((buf, cur_col))
                    buf = ""
                state = next_state
                cur_col = PEN_RED if (state == "verdict" and is_ok) else (MUTED_SLATE if state == "vocab" else PEN_GRAY)
            buf += ch
        if buf:
            runs.append((buf, cur_col))
        cx = x
        for seg, col in runs:
            write_note(page, cx, ly, seg, size=size, color=col, tracker=None, organic=False)
            cx += measure_hand(seg, size)
        tracker.check_and_add(f"{tag}:{i}", pdf.Rect(x, ly - size * 0.90, max(x + 1.0, cx), ly + size * 0.25), allow_ink=False)
    return y + len(lines) * line_h


def draw_question_block(
    page: pdf.Page,
    tr: CollisionTracker,
    cy: float,
    q_title: str,
    stem_en: str,
    stem_zh: str,
    stem_vocab: str,
    options: Sequence[Tuple[str, str, str, str, bool]],
    tag: str,
    opt_gap: float = 5.0,
    after_gap: float = 8.0,
) -> float:
    cy = draw_section_bar(page, tr, cy, q_title, stem_vocab, PEN_BLUE, tag=f"{tag}_bar")
    tw = pdf.TextWriter(page.rect, color=PEN_DARK)
    s_lines, cur = [], ""
    for w in stem_en.split(" "):
        cand = (cur + " " + w).strip()
        if cur and FONT_SERIF_B.text_length(cand, fontsize=9.0) > 490.0:
            s_lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        s_lines.append(cur)
    for li, ln in enumerate(s_lines):
        tw.append((52.0, cy + li * 11.8), ln, font=FONT_SERIF_B, fontsize=9.0)
    tw.write_text(page)
    tr.check_and_add(f"{tag}:stem", pdf.Rect(52.0, cy - 8.5, 542.0, cy + (len(s_lines) - 1) * 11.8 + 2.5), kind="quote", allow_ink=True)
    cy += len(s_lines) * 11.8 + 2.0
    cy = write_wrapped_hand(page, 52.0, cy, f"题干译文：{stem_zh}", 490.0, 11.2, 8.1, PEN_BLUE, tr, f"{tag}:szh")
    cy += 4.0

    for oi, (letter, opt_en, opt_zh, opt_vocab, is_ok) in enumerate(options):
        if oi > 0:
            draw_pen(page, [(60.0, cy - 3.0), (544.0, cy - 3.0)], color=HAIRLINE, width=0.35, dashes="[1.8 1.8] 0")
        o_lines, ocur = [], ""
        for w in f"{letter}) {opt_en}".split(" "):
            cand = (ocur + " " + w).strip()
            if ocur and FONT_SERIF.text_length(cand, fontsize=8.55) > 472.0:
                o_lines.append(ocur)
                ocur = w
            else:
                ocur = cand
        if ocur:
            o_lines.append(ocur)

        zh_line = f"译：{opt_zh}" + (f"  【{opt_vocab}】" if opt_vocab else "")
        zh_rows = len(wrap_hand_lines(zh_line, 474.0, 7.95))
        if is_ok:
            # Restrained editorial highlight: crisp red rail + subtle warm cream wash (no harsh yellow flood)
            draw_check(page, 52.2, cy - 0.5, size=6.5, color=PEN_RED)
            sh = page.new_shape()
            box_bot = cy + len(o_lines) * 10.9 + zh_rows * 10.9 - 7.5
            sh.draw_rect(pdf.Rect(63.0, cy - 8.5, 544.0, box_bot))
            sh.finish(color=None, fill=HEADER_TINT, fill_opacity=0.82)
            sh.commit()
            draw_pen(page, [(63.0, cy - 8.5), (63.0, box_bot)], color=PEN_RED, width=1.65, opacity=0.82)
        else:
            draw_cross(page, 55.5, cy - 2.5, size=5.0, color=MUTED_SLATE)

        ow = pdf.TextWriter(page.rect, color=PEN_DARK)
        for li, ln in enumerate(o_lines):
            ow.append((67.0, cy + li * 10.9), ln, font=FONT_SERIF_B if is_ok else FONT_SERIF, fontsize=8.55)
        ow.write_text(page)
        tr.check_and_add(f"{tag}:o{oi}", pdf.Rect(67.0, cy - 7.8, 540.0, cy + (len(o_lines) - 1) * 10.9 + 2.2), kind="quote", allow_ink=True)
        cy += len(o_lines) * 10.9 + 1.2
        cy = _write_option_zh(page, 67.0, cy, zh_line, 474.0, 10.9, 7.95, is_ok, tr, f"{tag}:ozh{oi}")
        cy += opt_gap
    return cy + after_gap


def draw_vocab_ledger_block(
    page: pdf.Page,
    tr: CollisionTracker,
    x0: float,
    y0: float,
    col_w: float,
    title: str,
    accent: Tuple[float, float, float],
    words: Sequence[Tuple[str, str]],
    tag: str,
    row_h: float = 19.6,
    tab_offset: Optional[float] = None,
) -> float:
    """Tab-aligned, cage-free vocabulary ledger column (P11) with calm alternating bands."""
    # Section header
    draw_pen(page, [(x0, y0 - 9.0), (x0, y0 + 3.0)], color=accent, width=2.2, opacity=0.90)
    write_note(page, x0 + 6.0, y0 + 0.5, title, size=9.2, color=accent, tracker=tr, label=f"{tag}:hdr", organic=True)
    draw_pen(page, [(x0, y0 + 6.5), (x0 + col_w, y0 + 6.5)], color=accent, width=0.65, opacity=0.72)

    # Compute crisp consistent definition tab-stop (78th percentile headword width, capped cleanly)
    widths = sorted(measure_hand(w, 8.1) for w, _ in words)
    p78 = widths[min(len(widths) - 1, int(len(widths) * 0.78))] if widths else 64.0
    def_col_dx = tab_offset if tab_offset is not None else min(col_w * 0.48, max(58.0, p78 + 8.0))
    head_x = x0 + 3.0
    max_def_x = x0 + col_w - 1.0
    latest_def_x = max_def_x - col_w * 0.36
    column_gap = 6.0

    cy = y0 + 21.0
    for wi, (en, zh) in enumerate(words):
        # Ultra-soft alternating warm cream strip (no 14-line zebra cage!)
        if wi % 2 == 1:
            sh = page.new_shape()
            sh.draw_rect(pdf.Rect(x0, cy - 11.4, x0 + col_w, cy + 5.2))
            sh.finish(color=None, fill=HEADER_TINT, fill_opacity=0.48)
            sh.commit()
        elif wi > 0 and wi % 5 == 0:
            # Subtle rhythm hairline every 5 words
            draw_pen(page, [(x0, cy - 11.6), (x0 + col_w, cy - 11.6)], color=HAIRLINE, width=0.40, dashes="[2.0 2.0] 0")

        en_text, en_size = _fit_note_text(en, latest_def_x - head_x - column_gap, 8.1, 7.1)
        en_right = head_x + measure_hand(en_text, en_size)
        write_note(page, head_x, cy, en_text, size=en_size, color=accent, tracker=tr, label=f"{tag}:e{wi}", organic=True)
        def_x = min(latest_def_x, max(x0 + def_col_dx, en_right + column_gap))
        zh_text, zh_size = _fit_note_text(zh, max_def_x - def_x, 7.75, 6.9)
        write_note(page, def_x, cy, zh_text, size=zh_size, color=PEN_GRAY, max_x=max_def_x, tracker=tr, label=f"{tag}:z{wi}")
        cy += row_h
    return cy


def save_and_render(
    doc: pdf.Document,
    trackers: Sequence[CollisionTracker],
    out_pdf: Path,
    verify_dir: Optional[Path] = None,
    dpi: int = 180,
) -> List[str]:
    all_warnings = [w for tr in trackers for w in tr.warnings]
    if all_warnings:
        print(f"=== COLLISION / BOUNDS WARNINGS ({len(all_warnings)}) ===")
        for w in all_warnings:
            print(" ", w)
    else:
        print(f"Zero collision or bounds warnings across all {len(trackers)} pages.")

    out_pdf.parent.mkdir(parents=True, exist_ok=True)
    doc.subset_fonts()
    doc.save(str(out_pdf), deflate=True, garbage=3)
    doc.close()
    print(f"Saved: {out_pdf} ({out_pdf.stat().st_size / 1024.0:.1f} KB)")

    if verify_dir is not None:
        verify_dir.mkdir(parents=True, exist_ok=True)
        check_doc = pdf.open(str(out_pdf))
        for i, page in enumerate(check_doc):
            pix = page.get_pixmap(dpi=dpi, alpha=False)
            out_png = verify_dir / f"p{i+1}.png"
            pix.save(str(out_png))
            print(f"Rendered P{i+1}: {out_png} ({pix.width}x{pix.height})")
        check_doc.close()

    return all_warnings
