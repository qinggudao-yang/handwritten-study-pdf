# Handwritten Study PDF

English | [简体中文](README.zh-CN.md)

Create handwritten-style study PDFs for English reading. Build a standalone study edition from bilingual text, or annotate the pages of an existing, text-searchable PDF. The engine draws variable-width pen strokes and uses a raster ink mask to place handwritten notes around the printed text.

| Original reading sheet | Same page with handwritten annotations |
| --- | --- |
| ![Original reading sheet with two English excerpts.](docs/assets/demo_before.png) | ![The same page with highlights, margin notes, and interlinear glosses.](docs/assets/demo_after.png) |

<details>
<summary>View the companion study sheet</summary>

![A companion page with wide-spaced text, interlinear glosses, and Chinese translations.](docs/assets/demo_companion.png)

</details>

## Install

In a Python 3.10+ environment, run from the repository root:

```bash
python -m pip install -e .
```

Run `python fonts/download_fonts.py` to install the optional Yozai handwriting font. The engine can also use a system font or a font built into PyMuPDF. The appearance of the notes depends on the font it finds.

## Render a reading edition from text

A study bundle provides paragraph text, translations, and vocabulary tied to source sentences. The pipeline uses it to lay out the reading pages and vocabulary ledger.

```bash
hw-pipeline examples/sample.bundle.json --out-dir outputs/walden --verify-dir outputs/walden/pngs
```

The PDF is saved to `outputs/walden/walden-1854-excerpt.study.pdf`. Pass `--overwrite` to regenerate existing outputs. See the [bundle reference](skill/references/bundle-schema.md) to make your own. To generate a vocabulary gallery at the same time, append `--shell path/to/float-words-shell.html` using the template built by the companion `float-words` project.

## Annotate an existing PDF

The demo generates a one-page source and a three-page annotated edition. The optional spec command applies a small set of annotations to that generated source and illustrates the coordinates and phrase anchors used by `hw-render`.

```bash
python examples/build_demo.py --out-dir outputs/demo
hw-inspect outputs/demo/demo_source.pdf
hw-render outputs/demo/demo_source.pdf examples/original-page.spec.json outputs/demo/marked.pdf --verify-dir outputs/demo/marked
```

Use the [original-page annotation reference](skill/references/original-pdf-annotation.md) to adapt the spec to your own PDF. Scanned pages need a searchable text layer for geometry inspection and phrase matching. Review the PNGs in the verification directory to check placement.

## Agent skill and tests

Install the CLI in the Python environment your agent uses, then add the [`skill/` directory](skill/) to your agent's skills under the name `handwritten-study-pdf`. Keep the repository checkout available for the examples. Run the tests with `python -m unittest discover -s tests -v`.

## License and demo material

The repository source is licensed under [MIT](LICENSE). PyMuPDF is a separately installed dependency available under GNU AGPLv3 or a commercial license. Review its terms if you redistribute software that includes it. [PyMuPDF licensing](https://pymupdf.io/licensing) · [Dependency and font licenses](fonts/THIRD_PARTY_LICENSES.md)

The demo uses abridged public-domain English excerpts from Henry David Thoreau’s *Walden* (1854) and Francis Bacon’s *Of Studies* (1625). [Walden](https://www.gutenberg.org/ebooks/205) · [The Essays of Francis Bacon](https://www.gutenberg.org/ebooks/575)
