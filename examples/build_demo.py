r"""
Public-domain showcase builder for handwritten-study-pdf.
Uses 100% public-domain classic English texts:
  - Henry David Thoreau, Walden (1854)
  - Francis Bacon, Of Studies (1625)

All annotation coordinates are derived dynamically from the rendered PDF geometry
so the demo passes with 0 collision/bounds warnings across Windows, macOS, and
headless Linux CI (including PyMuPDF built-in fonts `china-ss` / `tiro`).

Usage:
    python examples/build_demo.py --out-dir tmp/demo_out [--assets-dir docs/assets]
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pymupdf as pdf
from engine import core as eng


WALDEN_P1 = (
    "I went to the woods because I wished to live deliberately, to front only the essential "
    "facts of life, and see if I could not learn what it had to teach, and not, when I came "
    "to die, discover that I had not lived. I did not wish to live what was not life, living "
    "is so dear; nor did I wish to practise resignation, unless it was quite necessary."
)
WALDEN_P2 = (
    "I wanted to live deep and suck out all the marrow of life, to live so sturdily and "
    "Spartan-like as to put to rout all that was not life, to cut a broad swath and shave "
    "close, to drive life into a corner, and reduce it to its lowest terms. Yet most men, "
    "even in this comparatively free country, through mere ignorance and mistake, are so "
    "occupied with the factitious cares and superfluously coarse labors of life that its "
    "finer fruits cannot be plucked by them."
)
BACON_P1 = (
    "Studies serve for delight, for ornament, and for ability. Their chief use for delight, "
    "is in privateness and retiring; for ornament, is in discourse; and for ability, is in "
    "the judgment and disposition of business. Crafty men contemn studies, simple men admire "
    "them, and wise men use them; for they teach not their own use; but that is a wisdom "
    "without them, and above them, won by observation."
)
BACON_P2 = (
    "Some books are to be tasted, others to be swallowed, and some few to be chewed and "
    "digested; that is, some books are to be read only in parts; others to be read, but not "
    "curiously; and some few to be read wholly, and with diligence and attention. Reading "
    "maketh a full man; conference a ready man; and writing an exact man."
)


def _wrap_serif_lines(text: str, font: pdf.Font, size: float, max_w: float) -> list[str]:
    words = text.split()
    lines: list[str] = []
    cur = ""
    for w in words:
        cand = f"{cur} {w}".strip()
        if font.text_length(cand, fontsize=size) <= max_w:
            cur = cand
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def build_source_pdf(out_path: Path) -> None:
    """Create a crisp 1-page public-domain English reading exam/study sheet."""
    doc = pdf.open()
    page = doc.new_page(width=595.32, height=841.92)
    f_reg = eng.FONT_SERIF
    f_bld = eng.FONT_SERIF_B

    def put_serif(x: float, y: float, text: str, size: float, bold: bool = False) -> None:
        tw = pdf.TextWriter(page.rect)
        tw.append((x, y), text, font=f_bld if bold else f_reg, fontsize=size)
        tw.write_text(page, color=(0.08, 0.08, 0.09))

    put_serif(152, 46, "Classic English Reading Comprehension", 14.5, bold=True)
    put_serif(178, 63, "Public Domain Showcase  |  Thoreau (1854) & Bacon (1625)", 9.2)
    page.draw_line((42, 72), (553, 72), color=(0.75, 0.75, 0.78), width=0.6)

    y = 95.0
    put_serif(42, y, "Passage One  —  Where I Lived, and What I Lived For (Henry David Thoreau, Walden, 1854)", 10.0, bold=True)
    y += 19.0
    for para in (WALDEN_P1, WALDEN_P2):
        for ln in _wrap_serif_lines(para, f_reg, 10.0, 510.0):
            put_serif(42, y, ln, 10.0)
            y += 17.5
        y += 8.0

    y += 12.0
    put_serif(42, y, "Passage Two  —  Of Studies (Francis Bacon, 1625)", 10.0, bold=True)
    y += 19.0
    for para in (BACON_P1, BACON_P2):
        for ln in _wrap_serif_lines(para, f_reg, 10.0, 510.0):
            put_serif(42, y, ln, 10.0)
            y += 17.5
        y += 8.0

    y += 12.0
    put_serif(42, y, "Questions 1 to 2 are based on the passages above.", 9.8, bold=True)
    y += 19.0
    q_lines = [
        ("1. Why did Thoreau retreat to the woods according to Passage One?", True),
        ("   A. To escape all physical labor and pursue passive resignation.", False),
        ("   B. To confront life's essential truths deliberately rather than drift through artificial cares.", False),
        ("   C. To prove that modern discourse relies primarily on ornament.", False),
        ("   D. To avoid reading books with diligence and attention.", False),
        ("2. What does Francis Bacon imply about how wise readers treat books?", True),
        ("   A. Every book deserves the same slow, exhaustive study.", False),
        ("   B. Books alone supply all the practical wisdom needed for observation.", False),
        ("   C. Readers should match their reading depth to the value of each book.", False),
        ("   D. Conference and writing matter less than solitary ornament.", False),
    ]
    for txt, is_q in q_lines:
        put_serif(42, y, txt, 9.6, bold=is_q)
        y += 17.2 if not is_q else 18.2

    page.draw_line((42, 796), (553, 796), color=(0.82, 0.82, 0.85), width=0.5)
    put_serif(42, 811, "Public Domain Demo Sheet (1854 / 1625)", 8.2)
    put_serif(512, 811, "Page 1", 8.2)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    doc.subset_fonts()
    doc.save(out_path, deflate=True, garbage=4)
    doc.close()


def _find_span(page: pdf.Page, start_tok: str, end_tok: str) -> tuple[float, float]:
    r0 = page.search_for(start_tok)[0]
    r1 = page.search_for(end_tok)[-1]
    return r0.y0, r1.y1


def _mark_auto(page: pdf.Page, tr, phrase: str, y0: float, y1: float, style: str = "single", color=eng.PEN_BLUE):
    hits = [r for r in page.search_for(phrase) if r.y0 >= y0 - 2.0 and r.y1 <= y1 + 2.0]
    assert hits, f"Phrase not found in [{y0:.1f}..{y1:.1f}]: {phrase!r}"
    top = min(r.y0 for r in hits) - 2.0
    bot = max(r.y1 for r in hits) + 2.0
    return eng.mark_phrase(
        page, phrase, top, bot, style=style, color=color, x0=38.0, x1=558.0, tracker=tr if style != "hl" else None
    )


def _lmargin(page, tr, y0, lines, color, prefix, size=6.4, step=8.6):
    for i, ln in enumerate(lines):
        eng.write_note(page, 4.5, y0 + i * step, ln, size=size, color=color, max_x=35.0, tracker=tr, label=f"{prefix}:{i}", organic=True, tilt_deg=-0.8)


def _rmargin(page, tr, y0, lines, color, prefix, size=6.4, step=8.6):
    for i, ln in enumerate(lines):
        eng.write_note(page, 560.0, y0 + i * step, ln, size=size, color=color, max_x=593.0, tracker=tr, label=f"{prefix}:{i}", organic=True, tilt_deg=-0.6)


def build_annotated_demo(source_pdf: Path, out_pdf: Path, verify_dir: Path | None = None) -> list[str]:
    doc = pdf.open(source_pdf)
    p1 = doc[0]
    p1.wrap_contents()
    tr1 = eng.CollisionTracker.from_source_page(p1, 1)

    # Dynamically measure every paragraph & question section from rendered PDF (font-metric-agnostic!)
    wp1_y0, wp1_y1 = _find_span(p1, "I went to the woods", "quite necessary.")
    wp2_y0, wp2_y1 = _find_span(p1, "I wanted to live deep", "plucked by them.")
    bp1_y0, bp1_y1 = _find_span(p1, "Studies serve for delight", "won by observation.")
    bp2_y0, bp2_y1 = _find_span(p1, "Some books are to be tasted", "an exact man.")
    q_y0, q_y1 = _find_span(p1, "Questions 1 to 2", "solitary ornament.")

    # Top-margin editorial note
    eng.write_note(p1, 42, 26.5, "公版名篇原卷精批示范：三层零碰撞手写笔迹 + 双边栏锚点 + 行间绿色微注", 7.4, eng.PEN_RED, tracker=tr1, label="top_l", organic=True)
    eng.write_note(p1, 442, 26.5, "答案速查：1 B · 2 C", 7.5, eng.PEN_BLUE, tracker=tr1, label="top_r", organic=True)

    # Layer 1: Left braces + dual margin tags
    spans = [
        (wp1_y0, wp1_y1, ["P1", "初衷"], ["清醒", "栖居"], eng.PEN_BLUE),
        (wp2_y0, wp2_y1, ["Q1", "核心"], ["直抵", "本质"], eng.PEN_RED),
        (bp1_y0, bp1_y1, ["P1", "三用"], ["怡情", "傅彩"], eng.PEN_BLUE),
        (bp2_y0, bp2_y1, ["Q2", "读法"], ["浅尝", "精嚼"], eng.PEN_RED),
    ]
    for i, (sy0, sy1, ltxt, rtxt, col) in enumerate(spans):
        eng.draw_brace(p1, 34.0, sy0, sy1, side="left", color=col, width=0.85)
        ym = (sy0 + sy1) / 2.0 - 4.0
        _lmargin(p1, tr1, ym, ltxt, col, f"l{i}")
        _rmargin(p1, tr1, ym, rtxt, col, f"r{i}")

    # Layer 2: In-text semantic highlights, tapered underlines, transition ovals (bounded to each paragraph span)
    _mark_auto(p1, tr1, "live deliberately", wp1_y0, wp1_y1, "hl", eng.HL_YELLOW)
    _mark_auto(p1, tr1, "essential facts of life", wp1_y0, wp1_y1, "single", eng.PEN_RED)
    _mark_auto(p1, tr1, "practise resignation", wp1_y0, wp1_y1, "hl", eng.HL_PEACH)
    _mark_auto(p1, tr1, "suck out all the marrow of life", wp2_y0, wp2_y1, "hl", eng.HL_BLUE)
    _mark_auto(p1, tr1, "reduce it to its lowest terms", wp2_y0, wp2_y1, "single", eng.PEN_BLUE)
    _mark_auto(p1, tr1, "Yet", wp2_y0, wp2_y1, "oval", eng.PEN_RED)
    _mark_auto(p1, tr1, "factitious cares", wp2_y0, wp2_y1, "hl", eng.HL_PEACH)
    _mark_auto(p1, tr1, "finer fruits cannot be plucked", wp2_y0, wp2_y1, "wavy", eng.PEN_RED)
    eng.write_note(p1, 42, wp2_y1 + 11.5, "★ 【Q1 题眼】live deliberately + essential facts ↔ 远离人为虚妄烦忧 (factitious cares)", 7.1, eng.PEN_RED, tracker=tr1, label="q1_clue", organic=True)

    _mark_auto(p1, tr1, "for delight, for ornament, and for ability", bp1_y0, bp1_y1, "hl", eng.HL_BLUE)
    _mark_auto(p1, tr1, "Crafty men contemn", bp1_y0, bp1_y1, "single", eng.PEN_BLUE)
    _mark_auto(p1, tr1, "wise men use them", bp1_y0, bp1_y1, "hl", eng.HL_YELLOW)
    _mark_auto(p1, tr1, "won by observation", bp1_y0, bp1_y1, "single", eng.PEN_BLUE)
    obs_r = [r for r in p1.search_for("won by observation.") if bp1_y0 - 2 <= r.y0 <= bp1_y1 + 2][0]
    b1_txt = "← 读书之用不在书本自身，而在实践观察"
    if obs_r.x1 + 8.0 + eng.measure_hand(b1_txt, 7.1) <= 556.0:
        eng.write_note(p1, obs_r.x1 + 8.0, obs_r.y1 - 1.5, b1_txt, 7.1, eng.PEN_BLUE, tracker=tr1, label="b1_clue", organic=True)
    else:
        eng.write_note(p1, 42.0, bp1_y1 + 9.5, "★ 读书之用不在书本自身，而在实践观察 (won by observation)", 7.1, eng.PEN_BLUE, tracker=tr1, label="b1_clue", organic=True)

    _mark_auto(p1, tr1, "tasted", bp2_y0, bp2_y1, "single", eng.PEN_BLUE)
    _mark_auto(p1, tr1, "swallowed", bp2_y0, bp2_y1, "single", eng.PEN_BLUE)
    _mark_auto(p1, tr1, "chewed and digested", bp2_y0, bp2_y1, "hl", eng.HL_YELLOW)
    _mark_auto(p1, tr1, "diligence", bp2_y0, bp2_y1, "single", eng.PEN_RED)
    _mark_auto(p1, tr1, "Reading maketh a full man", bp2_y0, bp2_y1, "wavy", eng.PEN_RED)
    eng.write_note(p1, 42, bp2_y1 + 11.5, "★ 【Q2 题眼】按书的价值分层阅读（tasted 浅尝 / swallowed 通读 / chewed & digested 精嚼）", 7.1, eng.PEN_RED, tracker=tr1, label="q2_clue", organic=True)

    # Questions 1 & 2 full ✓/× breakdown (located dynamically inside q_y0..q_y1)
    q_marks = [
        ("A. To escape", False, "× 相反（明确拒绝 resignation）"),
        ("B. To confront", True, "✓ 精准改写 P1/P2"),
        ("C. To prove", False, "× 串篇（ornament 属 Bacon）"),
        ("D. To avoid", False, "× 无中生有"),
        ("A. Every book", False, "× 绝对化（原文分三类）"),
        ("B. Books alone", False, "× 相反（智慧来自 observation）"),
        ("C. Readers should", True, "✓ 改写 tasted / chewed"),
        ("D. Conference", False, "× 偷换（三者并列）"),
    ]
    all_words = p1.get_text("words")
    for idx, (tok, is_right, note) in enumerate(q_marks):
        r = [h for h in p1.search_for(tok) if q_y0 - 2 <= h.y0 <= q_y1 + 2][0]
        if is_right:
            eng.draw_check(p1, r.x0 - 11.5, r.y1 - 2.5, size=6.2, color=eng.PEN_RED)
        else:
            eng.draw_cross(p1, r.x0 - 11.5, r.y1 - 3.0, size=4.8, color=eng.PEN_GRAY)
        line_words = [w for w in all_words if abs(w[1] - r.y0) <= 4.0]
        end_x = max(w[2] for w in line_words) + 8.0
        if end_x + 75.0 <= 562.0:
            eng.write_note(p1, end_x, r.y1 - 1.5, note, 6.7, eng.PEN_RED if is_right else eng.PEN_GRAY, tracker=tr1, label=f"qm{idx}", organic=True)

    _mark_auto(p1, tr1, "confront life's essential truths deliberately", q_y0, q_y1, "single", eng.PEN_RED)
    _mark_auto(p1, tr1, "match their reading depth to the value", q_y0, q_y1, "single", eng.PEN_RED)

    # Bottom study note card placed dynamically below Q2
    card_top = max(q_y1 + 20.0, 624.0)
    card_bot = min(card_top + 148.0, 784.0)
    if card_bot - card_top >= 120.0:
        eng.draw_card(p1, pdf.Rect(42.0, card_top, 553.0, card_bot), eng.HAIRLINE, eng.PEN_BLUE, eng.CARD_CREAM)
        eng.write_note(p1, 54.0, card_top + 19.0, "【全页精读笔记 · 脉络与同义改写速查】", 8.6, eng.PEN_RED, tracker=tr1, label="bn_h", organic=True)
        eng.draw_pen(p1, [(54.0, card_top + 24.0), (540.0, card_top + 24.0)], color=eng.HAIRLINE, width=0.45)
        bottom_lines = [
            ("1. 梭罗《瓦尔登湖》逻辑轴：", "live deliberately（清醒生活）→ suck out marrow（直抵本质）→ Yet 批判 factitious cares（人为虚妄烦忧）", eng.PEN_BLUE),
            ("2. 培根《论读书》递进轴：", "读书三用（delight / ornament / ability）→ 从观察中学会用书 → 浅尝、通读、精读", eng.PEN_BLUE),
            ("3. 高频熟词僻义提醒：", "front v. 直面；curiously adv. 细究推敲地；conference n. 讨论切磋；disposition n. 筹划处置", eng.PEN_GREEN),
            ("4. 黄金同义改写对照：", "Q1-B: front essential facts ↔ confront essential truths · factitious cares ↔ artificial cares", eng.PEN_RED),
            ("   （对应原卷题眼）", "Q2-C: tasted / swallowed / chewed & digested ↔ match reading depth to the value of each book", eng.PEN_RED),
        ]
        step_y = min(21.0, (card_bot - card_top - 42.0) / max(1, len(bottom_lines)))
        for bi, (hd, bd, col) in enumerate(bottom_lines):
            by = card_top + 42.0 + bi * step_y
            eng.write_note(p1, 54.0, by, hd, 7.5, col, tracker=tr1, label=f"bnh{bi}", organic=True)
            eng.write_note(p1, 162.0, by, bd, 7.3, eng.PEN_DARK, tracker=tr1, label=f"bnb{bi}")

    # Layer 3: High-density collision-safe green interlinear micro-glosses (LAST!)
    gloss_items = [
        ("deliberately", "审慎清醒地", wp1_y0, wp1_y1),
        ("front", "直面(动)", wp1_y0, wp1_y1),
        ("essential", "本质的", wp1_y0, wp1_y1),
        ("resignation", "听天由命", wp1_y0, wp1_y1),
        ("marrow", "精髓/骨髓", wp2_y0, wp2_y1),
        ("sturdily", "刚毅地", wp2_y0, wp2_y1),
        ("swath", "宽阔割道", wp2_y0, wp2_y1),
        ("comparatively", "相对地", wp2_y0, wp2_y1),
        ("ignorance", "无知", wp2_y0, wp2_y1),
        ("factitious", "人为虚妄的", wp2_y0, wp2_y1),
        ("superfluously", "多余冗杂地", wp2_y0, wp2_y1),
        ("plucked", "采摘", wp2_y0, wp2_y1),
        ("ornament", "文采/装饰", bp1_y0, bp1_y1),
        ("privateness", "独处", bp1_y0, bp1_y1),
        ("discourse", "言谈论辩", bp1_y0, bp1_y1),
        ("disposition", "筹划处置", bp1_y0, bp1_y1),
        ("Crafty", "狡黠的", bp1_y0, bp1_y1),
        ("contemn", "轻视鄙夷", bp1_y0, bp1_y1),
        ("observation", "观察体悟", bp1_y0, bp1_y1),
        ("digested", "消化吸收", bp2_y0, bp2_y1),
        ("curiously", "细究地", bp2_y0, bp2_y1),
        ("diligence", "勤勉专注", bp2_y0, bp2_y1),
        ("conference", "讨论切磋", bp2_y0, bp2_y1),
    ]
    for tok, zh, gy0, gy1 in gloss_items:
        eng.try_micro_gloss(p1, tr1, tok, zh, gy0 - 2.0, gy1 + 2.0, color=eng.PEN_GREEN, size=5.2, x0=38.0, x1=558.0)

    # Companion Sheet 1: Midori v3 wide-spaced zero-unknown-word deep reading
    eyebrow = "PUBLIC DOMAIN SHOWCASE · HANDWRITTEN STUDY EDITION"
    foot = "Walden (1854) & Of Studies (1625) · Handwritten Study PDF"
    p2, tr2 = eng.create_editorial_page(doc, 2, 3, "附页 ① · 核心段宽行距零生词精读（Walden 1854）", "Sheet 1 / 2", eyebrow, foot)
    cy = eng.draw_section_bar(p2, tr2, 73.0, "原文宽行距逐词标义 + 句法括号拆解", "共 8 处核心标义", eng.PEN_RED, "s1b1")
    cy = eng.draw_glossed_paragraph(
        p2,
        tr2,
        52.0,
        cy,
        492.0,
        35.5,
        WALDEN_P2,
        marks=[
            ("suck out all the marrow of life", "hl", "hl_blue"),
            ("Yet", "oval", "red"),
            ("factitious cares", "hl", "hl_peach"),
            ("finer fruits cannot be plucked", "wavy", "red"),
        ],
        glosses=[
            ("marrow", "精髓"),
            ("sturdily", "刚毅地"),
            ("Spartan-like", "简朴地"),
            ("swath", "宽阔割道"),
            ("comparatively", "相对地"),
            ("factitious", "虚妄人为的"),
            ("superfluously", "多余地"),
            ("plucked", "采摘"),
        ],
        syntax_brackets=[
            ("so sturdily and Spartan-like as to put to rout all that was not life", "so...as to 结果状语", "blue"),
            ("so occupied with the factitious cares", "so...that 核心批评", "red"),
        ],
        sentence_starts=[("I wanted to", "S1", 0), ("Yet most men,", "S2", 0)],
        tag="demo_p2",
        font_size=9.7,
        baseline_rule=False,
    )
    cy = eng.draw_section_bar(p2, tr2, cy + 4.0, "逐句中文全译 + 语法结构拆解", "共 2 句", eng.PEN_BLUE, "s1b2")
    cy = eng.draw_sentence_list(
        p2,
        tr2,
        cy + 5.0,
        [
            ("S1", "我想要深入生活，汲尽生命的精髓，活得刚毅简朴，把一切非生命之物悉数击退，把生活逼入墙角，归约到它最本真的底色。", "wanted 带出多组并列的不定式。as to put to rout 接在 so sturdily and Spartan-like 后，写这样生活会产生的结果。", True),
            ("S2", "然而，即便在这片相对自由的土地上，大多数人因无知与误判，终日疲于虚妄的烦忧与多余的粗重劳作，以致无暇采摘生命更精微的果实。", "Yet 强转折；so occupied with... that... 因果句；factitious（人为虚构的）与 essential 形成全篇对照。", True),
        ],
        tag="demo_s2",
        font_size=8.2,
        line_h=11.5,
        gap=6.0,
    )
    eng.draw_root_card(
        p2,
        tr2,
        cy + 8.0,
        "两篇名篇的词根与熟词僻义",
        [
            ("deliberately", "adv. 深思熟虑地（de+liber 权衡）"),
            ("front", "v. 直面、面对（熟词动用）"),
            ("factitious", "adj. 人为造作的（fact 做 → 虚构）"),
            ("superfluously", "adv. 多余地（super 超 + flu 流）"),
            ("contemn", "v. 轻视鄙夷（同源 contempt）"),
            ("curiously", "adv. 细究地（古义，非仅「好奇」）"),
        ],
        tag="demo_rc",
    )

    # Companion Sheet 2: Tab-aligned Vocab Ledger
    p3, tr3 = eng.create_editorial_page(doc, 3, 3, "附页 ② · 名篇核心词汇分级速记总账", "Sheet 2 / 2", eyebrow, foot)
    eng.draw_vocab_ledger_block(
        p3, tr3, 51.0, 78.0, 237.0, "① 梭罗《瓦尔登湖》高频精词", eng.PEN_BLUE,
        [
            ("deliberately", "adv. 清醒审慎地"),
            ("front", "v. 直面（熟词僻义）"),
            ("essential", "adj. 本质的、核心的"),
            ("resignation", "n. 顺从、听天由命"),
            ("marrow", "n. 精髓、骨髓"),
            ("sturdily", "adv. 刚毅坚定地"),
            ("factitious", "adj. 虚妄人为的"),
            ("superfluously", "adv. 多余冗杂地"),
        ],
        tag="dl1", row_h=22.0,
    )
    eng.draw_vocab_ledger_block(
        p3, tr3, 307.0, 78.0, 237.0, "② 培根《论读书》核心表达", eng.PEN_RED,
        [
            ("ornament", "n. 修饰、文采"),
            ("privateness", "n. 独处幽居"),
            ("discourse", "n. 谈吐、论辩"),
            ("disposition", "n. 筹划、处置"),
            ("crafty", "adj. 狡黠世故的"),
            ("contemn", "v. 轻视、鄙夷"),
            ("curiously", "adv. 细究推敲地"),
            ("diligence", "n. 勤勉专注"),
        ],
        tag="dl2", row_h=22.0,
    )
    eng.draw_pen(p3, [(297.5, 70.0), (297.5, 310.0)], color=eng.HAIRLINE, width=0.55, dashes="[2.0 2.2] 0")

    return eng.save_and_render(doc, [tr1, tr2, tr3], out_pdf, verify_dir=verify_dir, dpi=180)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build public-domain handwritten PDF showcase")
    parser.add_argument("--out-dir", type=Path, default=ROOT / "tmp" / "demo_out")
    parser.add_argument("--assets-dir", type=Path, default=None, help="Optional dir to save before/after README PNGs")
    args = parser.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    src_pdf = args.out_dir / "demo_source.pdf"
    ann_pdf = args.out_dir / "demo_annotated.pdf"
    verify_dir = args.out_dir / "verify_pngs"

    build_source_pdf(src_pdf)
    warnings = build_annotated_demo(src_pdf, ann_pdf, verify_dir=verify_dir)
    if warnings:
        print("DEMO FAILED WITH WARNINGS:", warnings, file=sys.stderr)
        return 1

    if args.assets_dir is not None:
        args.assets_dir.mkdir(parents=True, exist_ok=True)
        sdoc = pdf.open(src_pdf)
        sdoc[0].get_pixmap(dpi=180, alpha=False).save(args.assets_dir / "demo_before.png")
        sdoc.close()
        (args.assets_dir / "demo_after.png").write_bytes((verify_dir / "p1.png").read_bytes())
        (args.assets_dir / "demo_companion.png").write_bytes((verify_dir / "p2.png").read_bytes())
        print(f"Exported README showcase PNGs to: {args.assets_dir}")

    print(f"Demo complete: {ann_pdf} (0 warnings)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
