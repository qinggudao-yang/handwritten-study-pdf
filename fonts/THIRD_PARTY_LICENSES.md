# Third-Party Licenses & Font Notices

This repository's own source code is licensed under the [MIT License](../LICENSE).
No font binaries are committed to Git.

## Runtime Dependency Licenses

| Dependency | License | Notes |
|---|---|---|
| **PyMuPDF** (`pymupdf`) | GNU AGPLv3 or commercial license | [Artifex licensing terms](https://pymupdf.io/licensing) |
| **NumPy** (`numpy`) | BSD-3-Clause | [NumPy license and bundled components](https://numpy.org/doc/stable/license.html) |

## Recommended Open-Source Fonts (Optional)

The engine automatically discovers fonts in the following order:
1. Environment variables: `HW_FONT_PRIMARY`, `HW_FONT_FALLBACK`, `HW_FONT_SERIF`, `HW_FONT_SERIF_BOLD`
2. `./fonts/` directory inside this repository
3. Standard OS system fonts (Windows / macOS / Linux)
4. PyMuPDF built-in fonts (`china-ss`, `tiro`, `tibo`)

| Font | Role | License | Upstream |
|---|---|---|---|
| **Yozai-Light** (`v0.868`) | CJK / Latin handwriting | SIL Open Font License 1.1 | [Yozai v0.868](https://github.com/lxgw/yozai-font/releases/tag/v0.868) |
| **Liberation Serif** | English passage serif | SIL Open Font License 1.1 | [Liberation Fonts license](https://github.com/liberationfonts/liberation-fonts/blob/main/LICENSE) |
| **EB Garamond** | English passage serif | SIL Open Font License 1.1 | [EB Garamond license](https://github.com/google/fonts/blob/main/ofl/ebgaramond/OFL.txt) |

In an editable installation, run `python fonts/download_fonts.py` to fetch `Yozai-Light.ttf` into the repository's `fonts/` directory. The script checks the SHA-256 digest of the upstream release asset. For a non-editable installation, set `HW_FONT_PRIMARY` to the full path of the downloaded font.
