"""Regression tests for handwritten-study-pdf engine & study_pipeline (unittest & pytest compatible)."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path

import pymupdf as pdf

from engine import core as eng
from engine import inspect_pdf, render_from_spec
from engine import study_pipeline as sp


class StudyPipelineTest(unittest.TestCase):
    def test_console_entrypoints_support_help(self) -> None:
        for mod in (inspect_pdf, render_from_spec, sp):
            self.assertTrue(callable(getattr(mod, "main", None)))
            with self.assertRaises(SystemExit) as cm:
                mod.main(["--help"])
            self.assertEqual(cm.exception.code, 0)

    def test_pdf_inspection_keeps_unicode_in_redirected_output(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            source = Path(td) / "reading.pdf"
            with pdf.open() as doc:
                doc.new_page().insert_text((60, 72), "Reading at the café.")
                doc.save(source)

            result = subprocess.run(
                [sys.executable, "-m", "engine.inspect_pdf", str(source)],
                env={**os.environ, "PYTHONIOENCODING": "ascii"},
                capture_output=True,
                check=True,
            )

            self.assertIn("Reading at the café.", result.stdout.decode("utf-8"))

    def test_sample_bundle_renders_zero_warnings(self) -> None:
        sample = Path(__file__).resolve().parent.parent / "examples" / "sample.bundle.json"
        with tempfile.TemporaryDirectory() as td:
            res = sp.run_pipeline(sample, Path(td))
            self.assertIsNotNone(res["pdf"])
            self.assertTrue(Path(res["pdf"]).is_file())
            self.assertEqual(res["pdf_warnings"], [])
            self.assertIsNone(res["single_html"])

    def test_html_title_escaping_backslash_and_double_stamp_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            shell = td_p / "mock-shell.html"
            shell.write_text(
                '<!doctype html><html><head><title>OLD</title></head>'
                '<body><script id="fw-decks" type="application/json">__FW_DECKS_JSON__</script>'
                '<script>const sentinel = "__FW_DECKS_JSON__";</script></body></html>',
                encoding="utf-8",
            )
            out_html = td_p / "escaped.html"
            sp.stamp_float_html(
                [{"id": "t1", "title": r"A </title><script>alert(1)</script> \g<0> \1", "subtitle": "", "paragraphs": [], "words": []}],
                out_html,
                shell_path=shell,
            )
            rendered = out_html.read_text(encoding="utf-8")
            self.assertIn("&lt;/title&gt;&lt;script&gt;alert(1)&lt;/script&gt;", rendered)
            self.assertNotIn("<script>alert(1)", rendered)
            # Re-using an already-stamped HTML as --shell must fail loudly instead of patching runtime JS!
            with self.assertRaises(ValueError):
                sp.stamp_float_html(
                    [{"id": "t2", "title": "Second", "subtitle": "", "paragraphs": [], "words": []}],
                    td_p / "second.html",
                    shell_path=out_html,
                )

    def test_path_traversal_noop_and_overwrite_guard(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            bad = {
                "id": "../escape",
                "title": "Bad",
                "paragraphs": [{"index": 1, "label": "P1", "sentences": [{"en": "Alpha beta.", "zh": "甲乙。"}]}],
                "words": [{"id": "w1", "term": "Alpha", "matchInText": "Alpha", "gloss": "甲", "paragraph": 1, "sentence": "Alpha beta.", "translation": "甲乙。"}],
            }
            bp = td_p / "bad.bundle.json"
            bp.write_text(json.dumps(bad), encoding="utf-8-sig")
            with self.assertRaises(ValueError):
                sp.run_pipeline(bp, td_p / "out")

            ok = dict(bad, id="safe-id", slug="safe-id")
            okp = td_p / "ok.bundle.json"
            okp.write_text(json.dumps(ok), encoding="utf-8-sig")
            # --skip-pdf without --shell must fail (no-op guard)
            with self.assertRaises(ValueError):
                sp.run_pipeline(okp, td_p / "noop", skip_pdf=True, shell_path=None)

            out_dir = td_p / "ok_out"
            v_dir = td_p / "vpngs"
            res = sp.run_pipeline(okp, out_dir, verify_dir=v_dir)
            self.assertEqual(res["pdf_warnings"], [])
            with self.assertRaises(FileExistsError):
                sp.run_pipeline(okp, out_dir, verify_dir=v_dir, overwrite=False)

    def test_word_boundary_ellipsis_and_missing_paragraph_validation(self) -> None:
        base = {
            "id": "v1",
            "title": "Validation",
            "paragraphs": [{"index": 1, "label": "P1", "sentences": [{"en": "This article is great.", "zh": "好文章。"}]}],
        }
        with self.assertRaises(ValueError):
            sp.validate_and_enrich_bundle(
                dict(
                    base,
                    words=[{"id": "w1", "term": "art", "matchInText": "art", "gloss": "艺术", "paragraph": 1, "sentence": "This article is great.", "translation": "好文章。"}],
                )
            )
        with self.assertRaises(ValueError):
            sp.validate_and_enrich_bundle(
                dict(
                    base,
                    words=[{"id": "w2", "term": "article", "matchInText": "article", "gloss": "文章", "paragraph": 5, "sentence": "This article is great.", "translation": "好文章。"}],
                )
            )
        # Non-grounded ellipsis sentence must fail unless extraExample=True
        with self.assertRaises(ValueError):
            sp.validate_and_enrich_bundle(
                dict(
                    base,
                    words=[{"id": "w3", "term": "article", "matchInText": "article", "gloss": "文章", "paragraph": 1, "sentence": "Unrelated article ... elsewhere.", "translation": "其他例句。"}],
                )
            )

    def test_mega_31_sentence_paragraph_and_ledger_pagination(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            sents = [
                {
                    "en": f"Sentence number {i} discusses resilient empirical methodology with notable precision.",
                    "zh": f"第{i}句讨论了富有韧性的实证方法论及其显著精度。",
                    "note": f"第{i}句语法拆解：主谓宾清晰，resilient 作定语。",
                }
                for i in range(1, 32)
            ]
            words = [
                {
                    "id": f"lw-{i}",
                    "term": f"term{i}",
                    "matchInText": "resilient",
                    "pos": "adj.",
                    "gloss": f"释义{i}",
                    "paragraph": 1,
                    "kind": "syllabus",
                    "ledger": i != 16,
                    "sentence": sents[0]["en"],
                    "translation": sents[0]["zh"],
                }
                for i in range(1, 17)
            ]
            bundle = {
                "id": "mega-demo",
                "slug": "mega-demo",
                "title": "Mega Paragraph Pagination",
                "paragraphs": [{"index": 1, "label": "P1", "theme": "Pagination", "sentences": sents}],
                "words": words,
            }
            bp = td_p / "mega.bundle.json"
            bp.write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8-sig")
            res = sp.run_pipeline(bp, td_p / "out")
            self.assertEqual(res["pdf_warnings"], [])

    def test_rotated_page_collision_tracker_detects_ink(self) -> None:
        for rot in (90, 270):
            doc = pdf.open()
            p = doc.new_page(width=595, height=842)
            p.insert_text((100, 120), "RotatedInkTest", fontsize=14)
            p.set_rotation(rot)
            tr = eng.CollisionTracker.from_source_page(p, 1)
            r = p.search_for("RotatedInkTest")[0]
            self.assertFalse(tr.check_ink_clear(r), f"Failed to detect ink on {rot}-degree rotated page")
            doc.close()

    def test_long_terms_and_glosses_fit_in_ledger_and_root_card(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            long_gloss_b = {
                "id": "long-gloss",
                "title": "Long Gloss Safety",
                "paragraphs": [{"index": 1, "label": "P1", "sentences": [{"en": "Resilience endures under pressure.", "zh": "韧性在压力下延续。"}]}],
                "words": [
                    {
                        "id": "lg-1",
                        "term": "resilience under prolonged pressure in circumstances that test one's ability to adapt",
                        "matchInText": "Resilience",
                        "pos": "n.",
                        "gloss": "这是一条故意写得特别特别特别长用来测试总账列宽自动缩放与省略号截断的中文超长释义",
                        "root": "面对连续的压力仍然有能力恢复，并能根据变化调整自己的行动方式",
                        "paragraph": 1,
                        "kind": "syllabus",
                        "ledger": True,
                        "sentence": "Resilience endures under pressure.",
                        "translation": "韧性在压力下延续。",
                    },
                    {
                        "id": "lg-2",
                        "term": "pressure",
                        "gloss": "压力",
                        "root": "使人感到负担的处境",
                        "paragraph": 1,
                        "sentence": "Resilience endures under pressure.",
                        "translation": "韧性在压力下延续。",
                    },
                ],
            }
            bp = td_p / "lg.bundle.json"
            bp.write_text(json.dumps(long_gloss_b, ensure_ascii=False), encoding="utf-8-sig")
            res = sp.run_pipeline(bp, td_p / "out")
            self.assertEqual(res["pdf_warnings"], [])
            with pdf.open(res["pdf"]) as rendered:
                ledger = rendered[-1].get_text()
            self.assertIn("resilience", ledger)
            self.assertIn("这是一条", ledger)
            self.assertGreaterEqual(ledger.count("…"), 2)

    def test_missing_micro_gloss_anchor_is_skipped(self) -> None:
        with pdf.open() as doc:
            page = doc.new_page(width=595, height=842)
            page.insert_text((60, 120), "Hello world", fontsize=11)
            tracker = eng.CollisionTracker.from_source_page(page, 1)
            self.assertFalse(eng.try_micro_gloss(page, tracker, "nonexistent", "不存在", 100, 140))

    def test_cli_reports_invalid_json_shape_and_protects_source(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            invalid = root / "list.json"
            invalid.write_text("[]", encoding="utf-8")
            source = root / "source.pdf"
            with pdf.open() as doc:
                doc.new_page().insert_text((60, 72), "Example text.")
                doc.save(source)
            source_bytes = source.read_bytes()

            output = root / "out.pdf"
            cases = [
                (sp.main, [str(root / "missing.json"), "--out-dir", str(root)], "missing.json"),
                (sp.main, [str(invalid), "--out-dir", str(root)], "Study bundle JSON must be an object"),
                (render_from_spec.main, [str(source), str(invalid), str(output)], "Annotation spec JSON must be an object"),
                (render_from_spec.main, [str(source), str(invalid), str(source)], "other than the source PDF"),
            ]
            for command, args, expected in cases:
                with self.subTest(expected=expected), redirect_stderr(StringIO()) as stderr:
                    self.assertEqual(command(args), 2)
                    self.assertIn(expected, stderr.getvalue())
            self.assertFalse(output.exists())
            self.assertEqual(source.read_bytes(), source_bytes)


if __name__ == "__main__":
    unittest.main()
