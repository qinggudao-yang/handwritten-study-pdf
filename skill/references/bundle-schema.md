# `study-bundle.json` Schema (v1 Contract)

Shared data contract consumed by `handwritten-study-pdf` (`engine.study_pipeline`) and companion `float-words` (`scripts/stamp-decks.py`). Save as UTF-8 (`utf-8-sig` BOM-safe).

## Minimal Example

See `examples/sample.bundle.json` for a complete public-domain working bundle.

## Core Rules

1. **Safe `slug` / `id`**: ASCII `^[A-Za-z0-9._-]+$` without `..` or path separators.
2. **2-Tier Source Hierarchy**:
   - `sourceGroup`: `cet6-real` | `cet6-practice` | `web` | `social` | `book` | custom string
   - `sourceSub`: specific issue, set, author, or section (e.g. `Classic Essays · Walden (1854)`)
3. **Strict Grounding (enforced by `validate_and_enrich_bundle`)**:
   - Every word's `paragraph` (when `> 0`) must exist in `paragraphs`.
   - `matchInText` must match on alphanumeric word boundaries in both `word.sentence` and its target paragraph.
   - `word.sentence` must appear in the target paragraph unless `"extraExample": true` is explicitly set.
4. **PDF Rendering Controls**:
   - Sentence analysis reads `syntax` (or alias `note`).
   - Paragraph marks accept shorthand `highlights`, `underlines`, `ovals`, or raw `marks` tuples.
   - `ledger: true` (default) includes the word in the printed vocabulary ledger (auto-paginated beyond 14 words per quadrant); `ledger: false` keeps it only in inline glosses and word clouds.
   - Long paragraphs auto-paginate onto continuation sheets cleanly.
