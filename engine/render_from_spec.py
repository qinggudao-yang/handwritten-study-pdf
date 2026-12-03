"""
Data-driven handwritten PDF builder.
Takes any source PDF + a structured JSON content spec and outputs:
  - Annotated original pages (declarative marks, notes, braces, arrows, micro-glosses)
  - Attached editorial zero-vocab study sheets (1 paragraph/page, Q&A translation pages,
    56-word baseline-snapped vocabulary handbook)
  - Automated 3-layer collision report + 180 DPI visual QA PNGs

Usage:
    python render_from_spec.py "<source.pdf>" "<spec.json>" "<output.pdf>" [--verify-dir "<dir>"]
"""

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import pymupdf as pdf

try:
    from .core import (
        CARD_CREAM,
        HAIRLINE,
        HL_BLUE,
        HL_PEACH,
        PEN_BLUE,
        PEN_GRAY,
        PEN_GREEN,
        PEN_RED,
        CollisionTracker,
        create_editorial_page,
        draw_arrow,
        draw_balance_scale,
        draw_brace,
        draw_card,
        draw_check,
        draw_cross,
        draw_glossed_paragraph,
        draw_hand_box,
        draw_oval,
        draw_pen,
        draw_question_block,
        draw_root_card,
        draw_section_bar,
        draw_sentence_list,
        draw_star,
        draw_vocab_ledger_block,
        draw_underline,
        find_rects,
        mark_phrase,
        measure_hand,
        resolve_color,
        save_and_render,
        try_micro_gloss,
        write_note,
    )
except ImportError:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from engine.core import (
        CARD_CREAM,
        HAIRLINE,
        HL_BLUE,
        HL_PEACH,
        PEN_BLUE,
        PEN_GRAY,
        PEN_GREEN,
        PEN_RED,
        CollisionTracker,
        create_editorial_page,
        draw_arrow,
        draw_balance_scale,
        draw_brace,
        draw_card,
        draw_check,
        draw_cross,
        draw_glossed_paragraph,
        draw_hand_box,
        draw_oval,
        draw_pen,
        draw_question_block,
        draw_root_card,
        draw_section_bar,
        draw_sentence_list,
        draw_star,
        draw_vocab_ledger_block,
        draw_underline,
        find_rects,
        mark_phrase,
        measure_hand,
        resolve_color,
        save_and_render,
        try_micro_gloss,
        write_note,
    )


def _apply_orig_page(page: pdf.Page, page_num: int, cfg: Dict[str, Any]) -> CollisionTracker:
    page.wrap_contents()
    tr = CollisionTracker.from_source_page(page, page_num)

    # 1. Highlights & pen marks FIRST so mark_rects are recorded before micro-glosses
    for m in cfg.get("marks", []):
        mark_phrase(
            page,
            m["text"],
            m["y0"],
            m["y1"],
            style=m.get("style", "single"),
            color=resolve_color(m.get("color", "blue")),
            x0=m.get("x0", 44.0),
            x1=m.get("x1", 552.0),
            tracker=tr,
        )

    # 2. Braces, arrows, checks, crosses, boxes, stars
    for br in cfg.get("braces", []):
        draw_brace(page, br["x"], br["y0"], br["y1"], side=br.get("side", "left"), color=resolve_color(br.get("color", "blue")))

    for ar in cfg.get("arrows", []):
        draw_arrow(page, [tuple(pt) for pt in ar["points"]], color=resolve_color(ar.get("color", "red")))

    for bx in cfg.get("boxes", []):
        draw_hand_box(
            page,
            pdf.Rect(*bx["rect"]),
            color=resolve_color(bx.get("color", "blue")),
            fill=resolve_color(bx["fill"]) if "fill" in bx else None,
            fill_opacity=bx.get("opacity", 0.08),
        )

    for ck in cfg.get("checks", []):
        draw_check(page, ck["x"], ck["y"], size=ck.get("size", 7.0), color=resolve_color(ck.get("color", "red")))

    for cx in cfg.get("crosses", []):
        draw_cross(page, cx["x"], cx["y"], size=cx.get("size", 5.8), color=resolve_color(cx.get("color", "red")))

    for st in cfg.get("stars", []):
        draw_star(page, st["x"], st["y"], r=st.get("r", 3.8), color=resolve_color(st.get("color", "red")))

    # 3. Notes (placed before micro-glosses so micro-glosses never collide with margin/pocket notes)
    for n in cfg.get("notes", []):
        r = write_note(
            page,
            n["x"],
            n["y"],
            n["text"],
            size=n.get("size", 8.5),
            color=resolve_color(n.get("color", "blue")),
            align=n.get("align", "left"),
            tracker=tr,
            label=n.get("label"),
            allow_ink=n.get("allow_ink", False),
            organic=n.get("organic", True),
            tilt_deg=n.get("tilt_deg", 0.0),
        )
        if n.get("underline"):
            draw_underline(
                page,
                pdf.Rect(r.x0 - 0.5, r.y0, r.x1 + 1.0, n["y"] + 0.5),
                color=resolve_color(n.get("color", "blue")),
                style=n["underline"],
                width=0.9,
                offset=1.2,
                tracker=tr,
            )

    # 4. Option circles (by token text + y range)
    for ov in cfg.get("option_ovals", []):
        rect = find_rects(page, ov["text"], ov["y0"], ov["y1"], ov.get("x0", 62.0), ov.get("x1", 82.0))[0]
        draw_oval(page, rect, color=resolve_color(ov.get("color", "red")), pad_x=2.2, pad_y=1.2, tracker=tr)

    # 5. Place micro-glosses after the other annotations so they can avoid ink and marks.
    micro_cfg = cfg.get("micro_glosses", [])
    skipped: List[str] = []
    for g in micro_cfg:
        placed = try_micro_gloss(
            page,
            tr,
            g["word"],
            g["gloss"],
            g["y0"],
            g["y1"],
            x0=g.get("x0", 44.0),
            x1=g.get("x1", 552.0),
            color=resolve_color(g.get("color", "green")),
            size=g.get("size", 5.9),
        )
        if not placed:
            skipped.append(g["word"])
    if skipped:
        print(
            f"[info] P{page_num} micro_glosses: placed {len(micro_cfg) - len(skipped)}/{len(micro_cfg)} "
            f"(missing anchor or insufficient space: {', '.join(skipped)})"
        )

    return tr


def _build_paragraph_page(doc: pdf.Document, pno: int, total: int, sheet_idx: int, sheet_total: int, meta: Dict[str, Any], pcfg: Dict[str, Any]) -> CollisionTracker:
    page, tr = create_editorial_page(
        doc,
        pno,
        total,
        pcfg["title"],
        f"Sheet {sheet_idx} / {sheet_total}",
        header_eyebrow=meta.get("eyebrow", "ENGLISH READING COMPREHENSION · STUDY NOTES"),
        footer_left=meta.get("footer_left", "Careful Reading Practice"),
    )
    cy = 73.0
    cy = draw_section_bar(page, tr, cy, pcfg.get("bar_title", "原文宽行距逐词标义"), f"共 {len(pcfg['glosses'])} 处生词标义", resolve_color(pcfg.get("bar_color", "blue")), tag=f"p{pno}s1")
    cy = draw_glossed_paragraph(
        page,
        tr,
        52.0,
        cy,
        492.0,
        pcfg.get("line_h", 34.0),
        pcfg["text"],
        pcfg.get("marks", []),
        pcfg.get("glosses", []),
        tag=f"pg{pno}",
        font_size=pcfg.get("font_size", 9.9),
        baseline_rule=pcfg.get("baseline_rule", False),
        syntax_brackets=pcfg.get("syntax_brackets", []),
        link_arcs=pcfg.get("link_arcs", []),
        sentence_starts=pcfg.get("sentence_starts", []),
    )
    cy += 3.5

    cy = draw_section_bar(page, tr, cy, "逐句中文全译 + 语法结构拆解", f"共 {len(pcfg['sentences'])} 句", PEN_BLUE, tag=f"p{pno}s2")
    sents = [(s["badge"], s["zh"], s["syntax"], s.get("star", False)) for s in pcfg["sentences"]]
    cy = draw_sentence_list(
        page,
        tr,
        cy + 4.0,
        sents,
        tag=f"p{pno}sl",
        font_size=pcfg.get("sent_size", 8.15),
        line_h=pcfg.get("sent_lh", 11.2),
        gap=pcfg.get("sent_gap", 5.5),
    )

    if "callout_card" in pcfg:
        cc = pcfg["callout_card"]
        lines = cc["lines"]
        card_h = 12.0 + len(lines) * 15.0 + 4.0
        c_top = cy + 4.0
        draw_card(page, pdf.Rect(51.0, c_top, 544.0, c_top + card_h), border_color=HAIRLINE, accent_color=resolve_color(cc.get("accent", "red")), fill=CARD_CREAM)
        for li, ln in enumerate(lines):
            write_note(page, 60.0, c_top + 15.0 + li * 15.0, ln["text"], size=ln.get("size", 8.1), color=resolve_color(ln.get("color", "blue")), tracker=tr, label=f"p{pno}_cc{li}")
        if cc.get("balance_scale"):
            draw_balance_scale(page, cc["balance_scale"]["x"], c_top + cc["balance_scale"]["dy"])
        cy = c_top + card_h + 4.0

    if "root_card" in pcfg:
        rc = pcfg["root_card"]
        entries = [(e[0], e[1]) for e in rc["entries"]]
        draw_root_card(page, tr, cy + 6.0, rc.get("title", "本段核心难词 · 词根与熟词僻义便利贴"), entries, tag=f"p{pno}rc", row_step=rc.get("row_step", 17.2))

    return tr


def _build_question_page(doc: pdf.Document, pno: int, total: int, sheet_idx: int, sheet_total: int, meta: Dict[str, Any], qcfg: Dict[str, Any]) -> CollisionTracker:
    page, tr = create_editorial_page(
        doc,
        pno,
        total,
        qcfg["title"],
        f"Sheet {sheet_idx} / {sheet_total}",
        header_eyebrow=meta.get("eyebrow", "ENGLISH READING COMPREHENSION · STUDY NOTES"),
        footer_left=meta.get("footer_left", "Careful Reading Practice"),
    )
    cy = 72.0
    opt_gap = qcfg.get("opt_gap", 5.0)
    after_gap = qcfg.get("after_gap", 12.0 if len(qcfg["questions"]) == 3 and "summary_table" not in qcfg else 8.0)
    for qi, q in enumerate(qcfg["questions"]):
        opts = [(o["letter"], o["en"], o["zh"], o.get("vocab", ""), o.get("correct", False)) for o in q["options"]]
        cy = draw_question_block(
            page, tr, cy, q["title"], q["stem_en"], q["stem_zh"], q.get("stem_vocab", ""), opts,
            tag=f"p{pno}q{qi}", opt_gap=opt_gap, after_gap=after_gap,
        )

    if "summary_table" in qcfg:
        st = qcfg["summary_table"]
        cy += 2.0
        cy = draw_section_bar(page, tr, cy, st["title"], st.get("right_tag", ""), PEN_RED, tag=f"p{pno}sum")
        tx0, tx1 = 51.0, 544.0
        cols = [51.0, 93.0, 266.0, 544.0]
        rows = st["rows"]
        ys = [cy, cy + 18.0] + [cy + 18.0 + (i + 1) * 19.5 for i in range(len(rows))]
        sh = page.new_shape()
        sh.draw_rect(pdf.Rect(tx0, ys[0], tx1, ys[1]))
        sh.finish(color=None, fill=HL_PEACH, fill_opacity=0.14)
        sh.commit()
        for ry in ys:
            draw_pen(page, [(tx0, ry), (tx1, ry)], color=HAIRLINE, width=0.65)
        for cx in cols:
            draw_pen(page, [(cx, ys[0]), (cx, ys[-1])], color=HAIRLINE, width=0.65)
        for hx, ht in [(57, "题/答"), (100, "原文 → 正确改写"), (274, "三错项精准排雷")]:
            write_note(page, hx, ys[0] + 13.0, ht, size=8.0, color=PEN_RED, tracker=tr, label=f"p{pno}th:{ht}")
        for ri, r in enumerate(rows):
            by = ys[ri + 1] + 13.5
            write_note(page, 57, by, r[0], size=8.1, color=PEN_RED, tracker=tr, label=f"p{pno}trq{ri}")
            write_note(page, 100, by, r[1], size=7.8, color=PEN_GREEN, tracker=tr, label=f"p{pno}trc{ri}")
            write_note(page, 274, by, r[2], size=7.7, color=PEN_GRAY, tracker=tr, label=f"p{pno}trd{ri}")
        cy = ys[-1] + 8.0

    if "rules_card" in qcfg:
        rc = qcfg["rules_card"]
        lines = rc["lines"]
        draw_card(page, pdf.Rect(51.0, cy, 544.0, min(784.0, cy + 18.0 + len(lines) * 13.5)), border_color=HAIRLINE, accent_color=PEN_RED, fill=CARD_CREAM)
        write_note(page, 60.0, cy + 14.0, rc["title"], size=8.6, color=PEN_RED, tracker=tr, label=f"p{pno}r_t")
        for li, ln in enumerate(lines):
            write_note(page, 60.0, cy + 28.0 + li * 13.0, ln, size=7.9, color=PEN_BLUE, tracker=tr, label=f"p{pno}r_{li}")

    return tr


def _build_vocab_page(doc: pdf.Document, pno: int, total: int, sheet_idx: int, sheet_total: int, meta: Dict[str, Any], vcfg: Dict[str, Any]) -> CollisionTracker:
    page, tr = create_editorial_page(
        doc,
        pno,
        total,
        vcfg["title"],
        f"Sheet {sheet_idx} / {sheet_total}",
        header_eyebrow=meta.get("eyebrow", "ENGLISH READING COMPREHENSION · STUDY NOTES"),
        footer_left=meta.get("footer_left", "Careful Reading Practice"),
    )
    coords = [(51.0, 237.0, 76.0), (307.0, 237.0, 76.0), (51.0, 237.0, 372.0), (307.0, 237.0, 372.0)]
    for bi, blk in enumerate(vcfg["blocks"][:4]):
        x0, col_w, top_y = coords[bi]
        col = resolve_color(blk.get("color", "blue"))
        draw_vocab_ledger_block(
            page, tr, x0, top_y, col_w, blk["title"], col, blk["items"][:14], tag=f"vb{bi}", row_h=19.2,
        )

    draw_pen(page, [(297.5, 68.0), (297.5, 654.0)], color=HAIRLINE, width=0.55, dashes="[2.0 2.2] 0")

    if "confusables" in vcfg:
        c_top = 668.0
        draw_card(page, pdf.Rect(51.0, c_top, 544.0, 780.0), border_color=HAIRLINE, accent_color=PEN_RED, fill=CARD_CREAM)
        write_note(page, 60.0, c_top + 16.0, vcfg.get("confusables_title", "高频易混词辨析便利贴："), size=9.0, color=PEN_RED, tracker=tr, label="vc_h")
        draw_pen(page, [(60.0, c_top + 20.0), (536.0, c_top + 20.0)], color=HAIRLINE, width=0.45)
        for idx, item in enumerate(vcfg["confusables"][:4]):
            cy = c_top + 34.0 + idx * 19.5
            col = resolve_color(item.get("color", "blue"))
            hw = measure_hand(item["head"], 7.9)
            write_note(page, 60.0, cy, item["head"], size=7.9, color=col, tracker=tr, label=f"vch_{idx}")
            write_note(page, 62.0 + hw, cy, item["body"], size=7.6, color=PEN_GRAY, tracker=tr, label=f"vcb_{idx}")
    return tr


def run(source_pdf: Path, spec_json: Path, out_pdf: Path, verify_dir: Path | None) -> List[str]:
    if source_pdf.resolve() == out_pdf.resolve():
        raise ValueError("Choose an output PDF other than the source PDF.")
    spec = json.loads(spec_json.read_text(encoding="utf-8-sig"))
    if not isinstance(spec, dict):
        raise ValueError("Annotation spec JSON must be an object.")
    meta = spec.get("meta", {})
    doc = pdf.open(str(source_pdf))
    orig_count = len(doc)

    extra_pages = len(spec.get("paragraphs", [])) + len(spec.get("question_pages", [])) + (1 if "vocab_handbook" in spec else 0)
    total_pages = orig_count + extra_pages
    trackers: List[CollisionTracker] = []

    orig_cfgs = {c["page"]: c for c in spec.get("orig_pages", [])}
    for i in range(orig_count):
        if (i + 1) in orig_cfgs:
            trackers.append(_apply_orig_page(doc[i], i + 1, orig_cfgs[i + 1]))

    sheet_idx = 1
    pno = orig_count + 1
    for pcfg in spec.get("paragraphs", []):
        trackers.append(_build_paragraph_page(doc, pno, total_pages, sheet_idx, extra_pages, meta, pcfg))
        pno += 1
        sheet_idx += 1

    for qcfg in spec.get("question_pages", []):
        trackers.append(_build_question_page(doc, pno, total_pages, sheet_idx, extra_pages, meta, qcfg))
        pno += 1
        sheet_idx += 1

    if "vocab_handbook" in spec:
        trackers.append(_build_vocab_page(doc, pno, total_pages, sheet_idx, extra_pages, meta, spec["vocab_handbook"]))

    return save_and_render(doc, trackers, out_pdf, verify_dir=verify_dir, dpi=180)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Render handwritten study PDF from JSON spec.")
    parser.add_argument("source_pdf", type=Path)
    parser.add_argument("spec_json", type=Path)
    parser.add_argument("out_pdf", type=Path)
    parser.add_argument("--verify-dir", type=Path, default=None)
    args = parser.parse_args(argv)
    try:
        warnings = run(args.source_pdf, args.spec_json, args.out_pdf, args.verify_dir)
    except (OSError, ValueError, pdf.FileDataError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    if warnings:
        print(f"ERROR: Render emitted {len(warnings)} collision/bounds warning(s).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
