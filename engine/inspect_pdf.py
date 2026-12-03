"""
Inspect any PDF reading sheet / exam paper before writing handwritten annotations.
Reports:
  - Page dimensions, rotation, and horizontal rule lines
  - Line-by-line text coordinates (x0..x1, y0..y1), right-margin free space, and interlinear white gaps
  - Dynamically derived pixel-measured interlinear gap statistics

Usage:
    hw-inspect "<source.pdf>"
    python -m engine.inspect_pdf "<source.pdf>"
"""

import argparse
import sys
from pathlib import Path
from typing import Optional, Sequence

import numpy as np
import pymupdf as pdf


def inspect(pdf_path: Path) -> None:
    if not pdf_path.is_file():
        raise FileNotFoundError(f"PDF not found: {pdf_path}")
    doc = pdf.open(pdf_path)
    print(f"FILE: {pdf_path}")
    print(f"PAGES: {len(doc)}")
    print("=" * 72)

    for pno in range(len(doc)):
        page = doc[pno]
        W, H = page.rect.width, page.rect.height
        print(f"\n=== PAGE {pno + 1} (width={W:.2f}, height={H:.2f}, rotation={page.rotation}) ===")
        d = page.get_text("dict")
        lines = []
        for b in d["blocks"]:
            if b["type"] != 0:
                continue
            for ln in b["lines"]:
                txt = "".join(sp["text"] for sp in ln["spans"]).strip()
                if not txt:
                    continue
                x0, y0, x1, y1 = ln["bbox"]
                lines.append((y0, y1, x0, x1, txt))
        lines.sort(key=lambda t: (round(t[0], 1), t[2]))
        if not lines:
            print(f"  [warning] Page {pno + 1} has no searchable text. Apply OCR before annotating.")

        prev_y1 = None
        for y0, y1, x0, x1, txt in lines:
            gap = (y0 - prev_y1) if prev_y1 is not None else 0.0
            prev_y1 = max(prev_y1, y1) if prev_y1 is not None else y1
            r_free = W - x1
            print(f"  y={y0:5.1f}..{y1:5.1f} (gap={gap:4.1f}) x={x0:5.1f}..{x1:5.1f} [R+{r_free:5.1f}] | {txt}")

        # Report long horizontal rules (headers, footers, margin lines)
        h_rules = []
        for dr in page.get_drawings():
            r = dr["rect"]
            if r.width > 200 and r.height < 3.0:
                h_rules.append((round(r.y0, 1), round(r.x0, 1), round(r.x1, 1)))
        if h_rules:
            uniq_rules = sorted(set(h_rules))
            print(f"  -- Horizontal rules (y, x0, x1): {uniq_rules}")

        # Pixel-measured interlinear gap sample derived dynamically from actual text column
        if pno == 0 and lines:
            pix = page.get_pixmap(dpi=144, alpha=False)
            arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
            scale = 2.0
            rot = page.rotation_matrix
            boxes = [pdf.Rect(x0, y0, x1, y1) * rot for (y0, y1, x0, x1, _) in lines]
            col_x0 = max(0, int(min(b.x0 for b in boxes) * scale))
            col_x1 = min(pix.width, int(max(b.x1 for b in boxes) * scale))
            col_y0 = max(0, int(min(b.y0 for b in boxes) * scale))
            col_y1 = min(pix.height, int(max(b.y1 for b in boxes) * scale))
            if col_x1 > col_x0 and col_y1 > col_y0:
                dark = (arr[:, col_x0:col_x1].mean(axis=2) < 220).sum(axis=1)
                spans, in_ink, st = [], False, 0
                for yp in range(col_y0, col_y1):
                    if dark[yp] > 0 and not in_ink:
                        in_ink, st = True, yp
                    elif dark[yp] == 0 and in_ink:
                        in_ink = False
                        spans.append((st / scale, (yp - 1) / scale))
                gaps = [
                    round(spans[i][0] - spans[i - 1][1], 1)
                    for i in range(1, len(spans))
                    if 2.0 <= spans[i][0] - spans[i - 1][1] <= 12.0
                ]
                if gaps:
                    print(
                        f"  -- Measured pixel interlinear white gaps (pt): "
                        f"min={min(gaps)}, median={sorted(gaps)[len(gaps)//2]}, max={max(gaps)}"
                    )

    doc.close()


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Inspect PDF text geometry, rules, and interlinear white gaps.")
    parser.add_argument("source_pdf", type=Path, help="Path to source PDF file")
    args = parser.parse_args(argv)
    if not sys.stdout.isatty() and hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        inspect(args.source_pdf)
    except (OSError, ValueError, pdf.FileDataError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
