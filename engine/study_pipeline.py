r"""
Unified Dual-Output English Study Pipeline (v1.1):
Single source of truth `study-bundle.json` ->
  1. Pure-text Standalone v3 Handwritten Editorial Study PDF (via engine.py)
  2. Single-Article Float-Words Gallery HTML (Mode A, zero Node rebuild)
  3. Full-Library Multi-Deck & Faceted Word-Cloud HTML (Mode B, scans decks/*.bundle.json)

Usage:
    python study_pipeline.py "<bundle.json>" --out-dir "<dir>" [--decks-dir "<decks_dir>"] [--verify-dir "<png_dir>"] [--overwrite]
"""

import argparse
import html
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

_ENV_SHELL = os.environ.get("FLOAT_WORDS_SHELL")
DEFAULT_SHELL_PATH: Optional[Path] = Path(_ENV_SHELL) if _ENV_SHELL else None
SHELL_PLACEHOLDER = "__FW_DECKS_JSON__"
SHELL_SCRIPT_PATTERN = re.compile(
    r'(<script\b[^>]*\bid=["\']fw-decks["\'][^>]*>)\s*__FW_DECKS_JSON__\s*(</script>)',
    flags=re.IGNORECASE,
)
SAFE_SLUG_RE = re.compile(r"^[A-Za-z0-9._-]+$")
VALID_KINDS = {"syllabus", "abstract", "polysemy", "beyond"}


def _normalize_ws(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip()).lower()


def _match_in_text_boundary(needle: str, haystack: str) -> bool:
    """Case-insensitive word-boundary match when needle edges are alphanumeric."""
    n = (needle or "").strip()
    if not n:
        return False
    esc = re.escape(n)
    prefix = r"(?<![A-Za-z0-9])" if n[0].isalnum() else ""
    suffix = r"(?![A-Za-z0-9])" if n[-1].isalnum() else ""
    return bool(re.search(f"{prefix}{esc}{suffix}", haystack or "", flags=re.IGNORECASE))


def _sanitize_slug(raw_slug: str) -> str:
    slug = (raw_slug or "").strip()
    if not slug or ".." in slug or not SAFE_SLUG_RE.match(slug):
        raise ValueError(
            f"Unsafe slug/id {raw_slug!r}: must match ^[A-Za-z0-9._-]+$ without '..' or path separators."
        )
    return slug


def _safe_out_path(out_dir: Path, filename: str) -> Path:
    root = out_dir.resolve()
    target = (root / filename).resolve()
    if target.parent != root:
        raise ValueError(f"Output path escapes --out-dir: {target}")
    return target


def infer_pos_group(pos: str, term: str) -> str:
    p = (pos or "").lower().strip()
    if any(k in p for k in ("phr", "idiom", "搭配", "短语")) or " " in term.strip():
        return "phrase"
    if re.search(r"\badv\b", p) or p.startswith("adv."):
        return "adv."
    if re.search(r"\badj\b", p) or p.startswith("adj."):
        return "adj."
    if re.search(r"\bv\.|\bvt\.|\bvi\.|\bverb\b", p) or p == "v":
        return "v."
    if re.search(r"\bn\.|\bnoun\b", p) or p == "n":
        return "n."
    return "other"


def validate_and_enrich_bundle(bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Validate sentence/paragraph grounding & normalize orthogonal faceted tags."""
    if not isinstance(bundle, dict):
        raise ValueError("Study bundle JSON must be an object.")
    paras = bundle.get("paragraphs", [])
    words = bundle.get("words", [])
    if not bundle.get("id") or not bundle.get("title"):
        raise ValueError("Bundle requires non-empty 'id' and 'title'")
    if not paras:
        raise ValueError("Bundle requires non-empty 'paragraphs'")
    if not words:
        raise ValueError("Bundle requires non-empty 'words'")

    para_text_map: Dict[int, str] = {}
    for p in paras:
        p_idx = int(p["index"])
        para_text_map[p_idx] = " ".join(s["en"] for s in p["sentences"])

    seen_ids = set()
    enriched_words = []
    for w in words:
        wid = w["id"]
        if wid in seen_ids:
            raise ValueError(f"Duplicate word id: {wid}")
        seen_ids.add(wid)
        match = (w.get("matchInText") or w["term"]).strip()
        sent = w.get("sentence", "")
        if not _match_in_text_boundary(match, sent):
            raise ValueError(f"Word {wid!r}: matchInText {match!r} not found (word-boundary) in sentence {sent!r}")

        p_idx = int(w.get("paragraph", 0))
        if p_idx > 0:
            if p_idx not in para_text_map:
                raise ValueError(
                    f"Word {wid!r}: paragraph {p_idx} does not exist (valid: {sorted(para_text_map.keys())})"
                )
            if not _match_in_text_boundary(match, para_text_map[p_idx]):
                raise ValueError(
                    f"Word {wid!r}: matchInText {match!r} not found (word-boundary) in paragraph {p_idx}"
                )
            if not w.get("extraExample"):
                norm_para = _normalize_ws(para_text_map[p_idx])
                norm_sent = _normalize_ws(sent)
                if norm_sent and norm_sent not in norm_para:
                    raise ValueError(
                        f"Word {wid!r}: sentence not grounded in paragraph {p_idx}. "
                        f"Set 'extraExample': true if intentionally outside the passage."
                    )

        ew = dict(w)
        ew["matchInText"] = match
        raw_kind = str(ew.get("kind") or "syllabus")
        ew["kind"] = raw_kind if raw_kind in VALID_KINDS else "syllabus"
        try:
            t_val = int(ew.get("tier", 2))
        except (TypeError, ValueError):
            t_val = 2
        ew["tier"] = t_val if t_val in (1, 2, 3) else 2
        ew["phonetic"] = str(ew.get("phonetic") or "")
        ew["pos"] = str(ew.get("pos") or "")
        ew["gloss"] = str(ew.get("gloss") or "")
        ew["meaning"] = str(ew.get("meaning") or ew["gloss"])
        ew["sentence"] = str(ew.get("sentence") or "")
        ew["translation"] = str(ew.get("translation") or "")
        ew.setdefault("posGroup", infer_pos_group(ew["pos"], ew["term"]))
        ew.setdefault("level", "beyond" if ew["kind"] == "beyond" else "cet6")
        ew.setdefault("rarity", "rare" if ew["kind"] == "beyond" else ("common" if ew["tier"] == 3 else "academic"))
        ew.setdefault("tags", [])
        enriched_words.append(ew)

    out = dict(bundle)
    out["words"] = enriched_words
    return out


def bundle_to_float_deck(bundle: Dict[str, Any]) -> Dict[str, Any]:
    """Convert study-bundle.json into the exact PassageDeck JSON shape consumed by float-words."""
    deck_out = {
        "id": bundle["id"],
        "title": bundle["title"],
        "subtitle": bundle.get("subtitle", ""),
        "source": bundle.get("source", bundle.get("subtitle", "")),
        **({k: bundle[k] for k in ("sourceGroup", "sourceSub") if bundle.get(k)}),
        "paragraphs": [
            {
                "index": p["index"],
                "label": p["label"],
                "theme": p.get("theme", ""),
                "sentences": [{"en": s["en"], "zh": s["zh"]} for s in p["sentences"]],
            }
            for p in bundle["paragraphs"]
        ],
        "words": [
            {
                "id": w["id"],
                "term": w["term"],
                "matchInText": w["matchInText"],
                "phonetic": w.get("phonetic", ""),
                "pos": w.get("pos", ""),
                "gloss": w["gloss"],
                "meaning": w.get("meaning", w["gloss"]),
                "paragraph": w.get("paragraph", 0),
                "kind": w.get("kind", "syllabus"),
                "ledger": bool(w.get("ledger", True)),
                "tier": int(w.get("tier", 2)),
                "sentence": w["sentence"],
                "translation": w["translation"],
                **({k: w[k] for k in ("twist", "root", "confusable", "paraphrase", "note") if w.get(k)}),
                "level": w.get("level", "cet6"),
                "posGroup": w.get("posGroup", infer_pos_group(w.get("pos", ""), w["term"])),
                "rarity": w.get("rarity", "academic"),
                "tags": w.get("tags", []),
            }
            for w in bundle["words"]
        ],
    }
    return deck_out


def _safe_inline_json(obj: Any) -> str:
    """Serialize JSON safely for embedding inside <script type='application/json'>."""
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return (
        raw.replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("\u2028", "\\u2028")
        .replace("\u2029", "\\u2029")
    )


def _validate_shell_template(shell_path: Path) -> str:
    if not shell_path.is_file():
        raise FileNotFoundError(
            f"Missing shell template: {shell_path}. Pass --shell <path/to/float-words-shell.html> "
            f"(available from the companion float-words repo)."
        )
    shell = shell_path.read_text(encoding="utf-8")
    matches = list(SHELL_SCRIPT_PATTERN.finditer(shell))
    if len(matches) != 1:
        raise ValueError(
            f"Invalid shell template {shell_path}: expected exactly one "
            f'<script id="fw-decks" ...>{SHELL_PLACEHOLDER}</script> node (found {len(matches)}). '
            f"Do not pass an already-stamped HTML file as --shell."
        )
    return shell


def stamp_float_html(
    decks: Sequence[Dict[str, Any]], out_html: Path, shell_path: Optional[Path] = DEFAULT_SHELL_PATH
) -> float:
    """Stamp 1 or N PassageDecks into a prebuilt float-words-shell.html (zero Node rebuild)."""
    t0 = time.perf_counter()
    if shell_path is None:
        raise FileNotFoundError(
            "Missing shell template. Pass --shell <path/to/float-words-shell.html>."
        )
    shell = _validate_shell_template(shell_path)
    payload_str = _safe_inline_json(list(decks))
    title_raw = decks[0]["title"] if len(decks) == 1 else f"全馆词云 ({len(decks)}篇)"
    safe_title = html.escape(title_raw, quote=True)
    rendered = SHELL_SCRIPT_PATTERN.sub(
        lambda m: f"{m.group(1)}{payload_str}{m.group(2)}",
        shell,
        count=1,
    )
    rendered = re.sub(
        r"<title>.*?</title>",
        lambda _m: f"<title>浮词 · {safe_title}</title>",
        rendered,
        count=1,
        flags=re.DOTALL,
    )
    out_html.parent.mkdir(parents=True, exist_ok=True)
    out_html.write_text(rendered, encoding="utf-8")
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    print(
        f"Stamped Float-Words HTML ({len(decks)} deck{'s' if len(decks) > 1 else ''}): "
        f"{out_html} ({out_html.stat().st_size / 1024.0:.1f} KB, {elapsed_ms:.1f} ms)"
    )
    return elapsed_ms


def _sentence_prefix_token(sent_en: str) -> str:
    """Extract a distinctive 2-3 word prefix for sentence_starts anchor matching."""
    words = sent_en.strip().split()
    return " ".join(words[: min(3, len(words))])


def _collect_paragraph_marks(p: Dict[str, Any]) -> List[Tuple[str, str, str]]:
    """Normalize both explicit `marks` and shorthand `highlights`/`underlines`/`ovals`."""
    marks: List[Tuple[str, str, str]] = []
    for m in p.get("marks", []):
        if isinstance(m, (list, tuple)) and len(m) >= 3:
            marks.append((m[0], m[1], m[2]))
    for h in p.get("highlights", []):
        if isinstance(h, (list, tuple)) and len(h) >= 2:
            marks.append((h[0], "hl", h[1]))
        elif isinstance(h, str):
            marks.append((h, "hl", "hl_yellow"))
    for u in p.get("underlines", []):
        if isinstance(u, (list, tuple)) and len(u) >= 3:
            marks.append((u[0], u[1], u[2]))
        elif isinstance(u, (list, tuple)) and len(u) == 2:
            marks.append((u[0], "single", u[1]))
        elif isinstance(u, str):
            marks.append((u, "single", "blue"))
    for ov in p.get("ovals", []):
        if isinstance(ov, (list, tuple)) and len(ov) >= 2:
            marks.append((ov[0], "oval", ov[1]))
        elif isinstance(ov, str):
            marks.append((ov, "oval", "red"))
    return marks


def _normalize_syntax_brackets(raw_brackets: Sequence[Any]) -> List[Any]:
    out = []
    for b in raw_brackets:
        if isinstance(b, dict):
            out.append((b["phrase"], b.get("label", ""), b.get("color", "blue")))
        else:
            out.append(b)
    return out


def _estimate_sentence_height(eng: Any, zh: str, syn: str, font_size: float, line_h: float, gap: float) -> float:
    max_w = 468.0
    zh_lines = max(1, len(eng.wrap_hand_lines(f"译：{zh}", max_w, font_size)))
    syn_lines = max(1, len(eng.wrap_hand_lines(f"拆：{syn}", max_w, font_size))) if syn else 0
    return (zh_lines + syn_lines) * line_h + gap + 3.0


def render_bundle_pdf(
    bundle: Dict[str, Any],
    out_pdf: Path,
    verify_dir: Optional[Path] = None,
    dpi: int = 180,
) -> Tuple[List[str], float]:
    """Render a pure-text standalone v3 handwritten editorial study PDF from study-bundle.json."""
    import pymupdf as pdf
    from engine import core as eng

    t0 = time.perf_counter()
    doc = pdf.open()
    trackers: List[Any] = []

    meta = bundle.get("meta") or {}
    eyebrow = bundle.get("eyebrow") or meta.get("header") or "ENGLISH CAREFUL READING · HANDWRITTEN STUDY EDITION"
    foot = meta.get("footer") or f"{bundle['title']} · {bundle.get('source', 'Study Notes')}"
    paras = bundle["paragraphs"]
    words = bundle["words"]
    ledger_words = [w for w in words if w.get("ledger", True)]

    kind_meta = [
        ("syllabus", "① 核心高频词", eng.PEN_BLUE),
        ("polysemy", "② 熟词新义与搭配", eng.PEN_RED),
        ("abstract", "③ 学术抽象与逻辑词", eng.PEN_GREEN),
        ("beyond", "④ 进阶与低频精词", eng.PEN_BLUE),
    ]
    kind_buckets = {k: [w for w in ledger_words if w.get("kind", "syllabus") == k] for k, _, _ in kind_meta}
    ledger_pages_needed = max(1, max((len(b) + 13) // 14 for b in kind_buckets.values())) if ledger_words else 0

    circled = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫"
    # We build pages dynamically (supporting continuation sheets for long paragraphs) and stamp page counts cleanly.
    page_entries: List[Tuple[Any, Any, str]] = []

    for idx, p in enumerate(paras):
        badge_num = circled[idx] if idx < len(circled) else str(idx + 1)
        base_title = f"精读 {badge_num} · {p.get('sheet_title') or ('Part ' + p['label'] + ' · ' + p.get('theme', ''))}"
        p_words = [w for w in words if int(w.get("paragraph", 0)) == int(p["index"])]

        # Chunk ultra-long paragraphs (~650 chars max per English block) so English text + translations never overflow
        raw_sents = list(p["sentences"])
        en_groups: List[Tuple[int, List[Dict[str, Any]]]] = []
        g_start = 0
        while g_start < len(raw_sents):
            g_sents: List[Dict[str, Any]] = []
            g_chars = 0
            while g_start + len(g_sents) < len(raw_sents):
                cand = raw_sents[g_start + len(g_sents)]
                c_len = len(cand["en"].strip()) + 1
                if g_sents and g_chars + c_len > 660:
                    break
                g_sents.append(cand)
                g_chars += c_len
            en_groups.append((g_start, g_sents))
            g_start += len(g_sents)

        for g_idx, (s_offset, g_sents) in enumerate(en_groups):
            g_title = base_title if g_idx == 0 else f"{base_title}（原文续 {g_idx}）"
            page, tr = eng.create_editorial_page(doc, len(page_entries) + 1, 99, g_title, "", eyebrow, foot)
            page_entries.append((page, tr, g_title))

            full_en = " ".join(s["en"].strip() for s in g_sents)
            if p.get("glosses") and len(en_groups) == 1:
                gloss_pairs = [(g[0], g[1]) if len(g) == 2 else (g[0], g[1], g[2]) for g in p["glosses"]]
            else:
                seen_m = set()
                gloss_pairs = []
                for w in p_words:
                    m = w["matchInText"]
                    if m.lower() in seen_m or not _match_in_text_boundary(m, full_en):
                        continue
                    seen_m.add(m.lower())
                    short_g = w["gloss"].split("；")[0].split("、")[0][:8]
                    gloss_pairs.append((m, short_g))

            sent_starts = []
            used_prefixes: Dict[str, int] = {}
            for si, s in enumerate(g_sents):
                pref = _sentence_prefix_token(s["en"])
                occ = used_prefixes.get(pref, 0)
                used_prefixes[pref] = occ + 1
                sent_starts.append((pref, f"S{s_offset + si + 1}", occ))

            est_lines = max(3, int(len(full_en) / 72) + 1)
            line_h = p.get("line_h", 36.5 if est_lines <= 6 else (34.5 if est_lines <= 8 else (31.0 if est_lines <= 10 else 28.0)))
            font_sz = p.get("font_size", 9.8 if est_lines <= 7 else (9.5 if est_lines <= 10 else 9.0))

            cy = eng.draw_section_bar(
                page,
                tr,
                73.0,
                p.get("bar_title", f"原文宽行距逐词标义（{p.get('theme', '结构精读')}）"),
                f"共 {len(gloss_pairs)} 处生词标义",
                eng.resolve_color(p.get("bar_color", "blue")),
                f"p{idx + 1}g{g_idx}b1",
            )
            g_marks = [m for m in _collect_paragraph_marks(p) if m[0].lower() in full_en.lower()]
            g_brackets = [
                b for b in _normalize_syntax_brackets(p.get("syntax_brackets", []))
                if b[0].lower() in full_en.lower()
            ]
            cy = eng.draw_glossed_paragraph(
                page,
                tr,
                52.0,
                cy,
                492.0,
                line_h,
                full_en,
                marks=g_marks,
                glosses=gloss_pairs,
                syntax_brackets=g_brackets,
                link_arcs=p.get("link_arcs", []) if len(en_groups) == 1 else [],
                sentence_starts=sent_starts,
                tag=f"bp{idx + 1}g{g_idx}",
                font_size=font_sz,
                baseline_rule=False,
            )

            sent_items = [
                (f"S{s_offset + si + 1}", s["zh"], s.get("syntax") or s.get("note") or "顺译理解。", bool(s.get("star", False)))
                for si, s in enumerate(g_sents)
            ]
            s_fs = p.get("sent_size", 8.05 if len(sent_items) <= 5 else 7.8)
            s_lh = p.get("sent_lh", 11.0 if len(sent_items) <= 5 else 10.4)
            s_gap = p.get("sent_gap", 5.2 if len(sent_items) <= 5 else 4.0)

            remaining = list(sent_items)
            cont_idx = 0
            cur_page, cur_tr, cur_y = page, tr, cy
            while remaining:
                avail_y = 772.0 - (cur_y + 26.0)
                chunk = []
                used_h = 0.0
                for item in remaining:
                    ih = _estimate_sentence_height(eng, item[1], item[2], s_fs, s_lh, s_gap)
                    if chunk and used_h + ih > avail_y:
                        break
                    if not chunk and ih > avail_y and cur_y > 120.0:
                        break
                    chunk.append(item)
                    used_h += ih

                if not chunk:
                    cont_idx += 1
                    ctitle = f"{g_title}（译文续 {cont_idx}）"
                    cur_page, cur_tr = eng.create_editorial_page(doc, len(page_entries) + 1, 99, ctitle, "", eyebrow, foot)
                    page_entries.append((cur_page, cur_tr, ctitle))
                    cur_y = 70.0
                    continue

                bar_lbl = "逐句中文全译 + 语法结构拆解" if cont_idx == 0 else "逐句中文全译 + 语法结构拆解（续）"
                cur_y = eng.draw_section_bar(
                    cur_page, cur_tr, cur_y + 3.0, bar_lbl, f"共 {len(chunk)} 句", eng.PEN_BLUE, f"p{idx + 1}g{g_idx}c{cont_idx}b2"
                )
                cur_y = eng.draw_sentence_list(
                    cur_page, cur_tr, cur_y + 4.5, chunk, tag=f"bp{idx + 1}g{g_idx}c{cont_idx}s", font_size=s_fs, line_h=s_lh, gap=s_gap
                )
                remaining = remaining[len(chunk) :]
                if remaining:
                    cont_idx += 1
                    ctitle = f"{g_title}（译文续 {cont_idx}）"
                    cur_page, cur_tr = eng.create_editorial_page(doc, len(page_entries) + 1, 99, ctitle, "", eyebrow, foot)
                    page_entries.append((cur_page, cur_tr, ctitle))
                    cur_y = 70.0

            is_last_group = g_idx == len(en_groups) - 1
            if is_last_group and p.get("callout") and cur_y + 44.0 < 776.0:
                lines = p["callout"]
                ch = 14.0 + len(lines) * 14.5 + 4.0
                c_top = cur_y + 3.0
                if c_top + ch <= 780.0:
                    eng.draw_card(cur_page, pdf.Rect(51.0, c_top, 544.0, c_top + ch), eng.HAIRLINE, eng.PEN_RED, eng.CARD_CREAM)
                    for li, ln in enumerate(lines):
                        col = eng.PEN_RED if li == len(lines) - 1 and len(lines) > 1 else eng.PEN_BLUE
                        eng.write_note(
                            cur_page, 60.0, c_top + 14.5 + li * 14.5, ln, 8.1, col, tracker=cur_tr, label=f"bp{idx + 1}co{li}", organic=True
                        )
                    cur_y = c_top + ch + 4.0

            if is_last_group:
                rc = p.get("root_card")
                if rc and rc.get("entries"):
                    entries = [(e[0], e[1]) for e in rc["entries"][:6]]
                else:
                    entries = []
                    for w in p_words:
                        detail = w.get("root") or w.get("twist") or w.get("note") or w.get("meaning", "")
                        if detail:
                            entries.append((w["term"], f"{w.get('pos', '')} {detail}".strip()))
                        if len(entries) >= 6:
                            break
                if entries:
                    rows = (len(entries) + 1) // 2
                    avail = 780.0 - (cur_y + 6.0)
                    row_step = min(17.2, max(13.5, (avail - 30.0) / max(1, rows)))
                    if cur_y + 6.0 + 30.0 + rows * row_step <= 782.0:
                        eng.draw_root_card(
                            cur_page,
                            cur_tr,
                            cur_y + 5.0,
                            (rc.get("title") if rc else None) or "本段核心难词 · 词根与语境便利贴",
                            entries,
                            tag=f"bp{idx + 1}rc",
                            row_step=row_step,
                        )

    # Ledger page(s): respects `ledger: true` and paginates when any category > 14 words
    coords = [(51.0, 237.0, 76.0), (307.0, 237.0, 76.0), (51.0, 237.0, 372.0), (307.0, 237.0, 372.0)]
    for lp in range(ledger_pages_needed):
        suffix = f"（续 {lp}）" if lp > 0 else ""
        ltitle = f"总账 · 全篇分级生词速记手册{suffix}（共 {len(ledger_words)} 词）"
        page, tr = eng.create_editorial_page(doc, len(page_entries) + 1, 99, ltitle, "", eyebrow, foot)
        page_entries.append((page, tr, ltitle))

        for bi, (k_key, k_title, k_col) in enumerate(kind_meta):
            bucket = kind_buckets[k_key][lp * 14 : (lp + 1) * 14]
            x0, col_w, top_y = coords[bi]
            items = []
            for w in bucket:
                pos_str = f"{w['pos']} " if w.get("pos") else ""
                lv_tag = f" [{w['level'].upper()}]" if w.get("level") in ("beyond", "gre", "ielts") else ""
                items.append((w["term"], f"{pos_str}{w['gloss']}{lv_tag}"))
            if items:
                eng.draw_vocab_ledger_block(
                    page,
                    tr,
                    x0,
                    top_y,
                    col_w,
                    f"{k_title}（{len(items)} 词）",
                    k_col,
                    items,
                    tag=f"vl{lp}_{bi}",
                    row_h=19.0,
                )
        eng.draw_pen(page, [(297.5, 68.0), (297.5, 654.0)], color=eng.HAIRLINE, width=0.55, dashes="[2.0 2.2] 0")

        confs = bundle.get("confusables", []) if lp == 0 else []
        if confs:
            c_top = 668.0
            eng.draw_card(page, pdf.Rect(51.0, c_top, 544.0, 780.0), eng.HAIRLINE, eng.PEN_RED, eng.CARD_CREAM)
            eng.write_note(page, 60.0, c_top + 16.0, "本篇高频易混词与核心辨析：", 9.0, eng.PEN_RED, tracker=tr, label="ch", organic=True)
            eng.draw_pen(page, [(60.0, c_top + 20.0), (536.0, c_top + 20.0)], color=eng.HAIRLINE, width=0.45)
            for ci, item in enumerate(confs[:4]):
                cy_c = c_top + 34.0 + ci * 19.5
                col = eng.resolve_color(item.get("color", "blue"))
                eng.write_note(page, 60.0, cy_c, item["head"], 8.0, col, tracker=tr, label=f"ch_{ci}", organic=True)
                eng.write_note(page, 186.0, cy_c, item["body"], 7.6, eng.PEN_DARK, tracker=tr, label=f"cb_{ci}")

    # Stamp accurate final total page count in top-right badge & footer (clean cream mask over placeholder)
    total_pages = len(page_entries)
    for idx_p, (_, tr_p, _) in enumerate(page_entries):
        pg = doc[idx_p]
        pno = idx_p + 1
        pg.draw_rect(pdf.Rect(480.0, 788.0, 550.0, 816.0), color=None, fill=eng.PAPER_IVORY)
        eng.write_note(pg, 544.0, 804.0, f"Page {pno} of {total_pages}", 8.0, eng.PEN_GRAY, align="right")
        eng.write_note(pg, 544.0, 32.0, f"Sheet {pno} / {total_pages}", 8.2, eng.PEN_DARK, align="right")
        trackers.append(tr_p)

    warnings = eng.save_and_render(doc, trackers, out_pdf, verify_dir=verify_dir, dpi=dpi)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    print(f"PDF render total time: {elapsed_ms:.1f} ms")
    return warnings, elapsed_ms


def run_pipeline(
    bundle_path: Path,
    out_dir: Path,
    decks_dir: Optional[Path] = None,
    verify_dir: Optional[Path] = None,
    shell_path: Optional[Path] = DEFAULT_SHELL_PATH,
    skip_pdf: bool = False,
    overwrite: bool = False,
) -> Dict[str, Any]:
    if skip_pdf and shell_path is None:
        raise ValueError("Nothing to build: --skip-pdf was set without --shell (or FLOAT_WORDS_SHELL).")
    if shell_path is not None:
        _validate_shell_template(shell_path)

    raw = json.loads(bundle_path.read_text(encoding="utf-8-sig"))
    bundle = validate_and_enrich_bundle(raw)
    slug = _sanitize_slug(bundle.get("slug") or bundle["id"])

    out_dir.mkdir(parents=True, exist_ok=True)
    pdf_path = _safe_out_path(out_dir, f"{slug}.study.pdf")
    single_html_path: Optional[Path] = _safe_out_path(out_dir, f"{slug}.float-words.html") if shell_path else None
    lib_html_path: Optional[Path] = None

    lib_decks: List[Dict[str, Any]] = []
    if decks_dir is not None:
        if shell_path is None:
            raise ValueError("--decks-dir requires --shell <path/to/float-words-shell.html> (or FLOAT_WORDS_SHELL env).")
        if not decks_dir.is_dir():
            raise FileNotFoundError(f"--decks-dir does not exist: {decks_dir}")
        bundle_files = sorted(decks_dir.glob("*.bundle.json"))
        if not bundle_files:
            raise ValueError(f"--decks-dir contains no *.bundle.json files: {decks_dir}")
        seen_deck_ids = set()
        for bp in bundle_files:
            b = validate_and_enrich_bundle(json.loads(bp.read_text(encoding="utf-8-sig")))
            if b["id"] in seen_deck_ids:
                raise ValueError(f"Duplicate deck id {b['id']!r} in --decks-dir ({bp})")
            seen_deck_ids.add(b["id"])
            lib_decks.append(bundle_to_float_deck(b))
        lib_html_path = _safe_out_path(out_dir, "float-words-library.html")

    # Pre-flight overwrite guard across ALL planned outputs (including verify PNGs) before writing anything
    if not overwrite:
        planned = []
        if not skip_pdf:
            planned.append(pdf_path)
            if verify_dir is not None and verify_dir.is_dir():
                planned.extend(sorted(verify_dir.glob("p*.png")))
        if single_html_path is not None:
            planned.append(single_html_path)
        if lib_html_path is not None:
            planned.append(lib_html_path)
        existing = [str(p) for p in planned if p.exists()]
        if existing:
            raise FileExistsError(
                f"Refusing to overwrite existing output(s) without --overwrite: {', '.join(existing)}"
            )

    warnings: List[str] = []
    pdf_ms = 0.0
    if not skip_pdf:
        warnings, pdf_ms = render_bundle_pdf(bundle, pdf_path, verify_dir=verify_dir)

    single_ms = 0.0
    if single_html_path is not None and shell_path is not None:
        deck = bundle_to_float_deck(bundle)
        single_ms = stamp_float_html([deck], single_html_path, shell_path=shell_path)

    lib_ms = 0.0
    lib_decks_count = len(lib_decks)
    if lib_html_path is not None and lib_decks and shell_path is not None:
        lib_ms = stamp_float_html(lib_decks, lib_html_path, shell_path=shell_path)

    return {
        "slug": slug,
        "pdf": str(pdf_path) if not skip_pdf else None,
        "pdf_warnings": warnings,
        "pdf_ms": round(pdf_ms, 1),
        "single_html": str(single_html_path) if single_html_path else None,
        "single_ms": round(single_ms, 1),
        "library_html": str(lib_html_path) if lib_html_path else None,
        "library_decks": lib_decks_count,
        "library_ms": round(lib_ms, 1),
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build v3 handwritten PDF + optional Float-Words single & library HTML from study-bundle.json"
    )
    parser.add_argument("bundle_json", type=Path)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--decks-dir", type=Path, default=None, help="Directory of *.bundle.json to stamp full-library HTML")
    parser.add_argument("--verify-dir", type=Path, default=None, help="Directory to render 180 DPI PDF QA PNGs")
    parser.add_argument("--shell", type=Path, default=DEFAULT_SHELL_PATH)
    parser.add_argument("--skip-pdf", action="store_true")
    parser.add_argument("--overwrite", action="store_true", help="Allow overwriting existing output files")
    args = parser.parse_args(argv)
    try:
        res = run_pipeline(
            args.bundle_json,
            args.out_dir,
            args.decks_dir,
            args.verify_dir,
            args.shell,
            args.skip_pdf,
            args.overwrite,
        )
    except (OSError, ValueError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=2))
    if res["pdf_warnings"]:
        print(f"ERROR: PDF emitted {len(res['pdf_warnings'])} layout/collision warning(s).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
