# Original-Page Dense Handwritten Annotation Playbook

From the repository root, generate the sample source with `python examples/build_demo.py --out-dir outputs/demo`. Use `examples/original-page.spec.json` as a starting point for your own spec.

## 1. Measure Geometry First

```bash
hw-inspect "<source.pdf>"
hw-render "<source.pdf>" "<spec.json>" "<annotated.pdf>" --verify-dir "<png_dir>"
```
Derive page size (`W x H`), print column (`col_x0 .. col_x1`), left/right margin pockets, pixel interlinear gap, and footer rule dynamically from the report. Never hardcode A4 coordinates onto arbitrary PDFs.

## 2. Three-Layer Collision-Safe Order

1. **Setup**: Call `page.wrap_contents()` and `tr = eng.CollisionTracker.from_source_page(page, page_num)` on every original page.
2. **Layer 1 (Macro Anchors)**: Top-margin banner (above titles, never colliding with centered headings) + left braces with stacked paragraph/question tags + right-margin 2–4 char theme stacks.
3. **Layer 2 (Semantic Marks)**: Mildliner highlights (`HL_YELLOW` evidence, `HL_BLUE` structure, `HL_PEACH` risk/trap), tapered pen underlines/wavy lines, red transition ovals (`But`, `Yet`, `Despite`, `While`), and optional exam `✓`/`×` breakdown. Never stack 3+ marks on identical words.
4. **Layer 3 (Micro-Glosses — MUST RUN LAST)**: Call `eng.try_micro_gloss(...)` after all notes and marks are registered in `tr`, so green interlinear glosses automatically dodge source ink, notes, and drawn lines/ovals.

The `hw-render` report lists glosses whose anchor is missing or whose available space is too small.

## 3. Quality Gate

Run with `python -W error`, verify `Zero collision or bounds warnings`, and visually inspect all 180 DPI PNGs.
