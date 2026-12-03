# 手写精读 PDF · Handwritten Study PDF

[English](README.md) | 简体中文

把英文阅读材料做成手写风格的精读 PDF。可以用双语文本另排精读页，也可以在已有且可搜索的 PDF 上叠加批注。引擎用变宽矢量笔画绘制圈画，并通过页面墨迹掩膜为边注和行间释义寻找空位。

| 英语阅读原页 | 同一页叠加手写批注 |
| --- | --- |
| ![收录两段英语名篇节选的原页。](docs/assets/demo_before.png) | ![同一页加上了高亮、边注与行间释义。](docs/assets/demo_after.png) |

<details>
<summary>查看精读附页</summary>

![带有宽行距原文、行间词义和中文翻译的附页。](docs/assets/demo_companion.png)

</details>

## 安装

在 Python 3.10 或更新版本的环境里，从仓库根目录执行：

```bash
python -m pip install -e .
```

运行 `python fonts/download_fonts.py` 可选装悠哉手写字体。引擎也可以使用系统字体或 PyMuPDF 内置字体，批注的字形取决于实际选用的字体。

## 从文本生成精读 PDF

词包包含段落、逐句译文，以及定位到原句的词汇。程序用它生成阅读页和词汇表。

```bash
hw-pipeline examples/sample.bundle.json --out-dir outputs/walden --verify-dir outputs/walden/pngs
```

生成的 PDF 位于 `outputs/walden/walden-1854-excerpt.study.pdf`。重新生成已有文件时加 `--overwrite`。可按 [词包规范](skill/references/bundle-schema.md) 制作自己的输入。加上 `--shell path/to/float-words-shell.html` 并指向浮词小世界构建的模板，就能同时生成离线词汇画廊。

## 在已有 PDF 上叠加批注

演示命令会生成一页原始阅读材料和三页完整批注版。最后一条命令使用随附的规格样例，对演示原页应用一组批注，可以借此查看 `hw-render` 如何使用坐标与原文词句定位。

```bash
python examples/build_demo.py --out-dir outputs/demo
hw-inspect outputs/demo/demo_source.pdf
hw-render outputs/demo/demo_source.pdf examples/original-page.spec.json outputs/demo/marked.pdf --verify-dir outputs/demo/marked
```

把规格用在自己的材料上时，参照 [原页批注参考](skill/references/original-pdf-annotation.md) 调整位置。纯扫描件需要先有可搜索的文字层，才能读取坐标和匹配词句。渲染后可打开验收目录内的 PNG 检查排版。

## Agent 技能与测试

先在 Agent 使用的 Python 环境中安装命令行工具，再将 [`skill/` 目录](skill/) 以 `handwritten-study-pdf` 为名加入客户端技能目录。保留本仓库以便访问样例。运行 `python -m unittest discover -s tests -v` 可执行测试。

## 许可证与演示材料

本仓库源码采用 [MIT](LICENSE) 许可证。PyMuPDF 是单独安装的依赖，采用 GNU AGPLv3 或商业授权。再分发包含 PyMuPDF 的软件时，需按对应条款处理。 [PyMuPDF 授权说明](https://pymupdf.io/licensing) · [依赖与字体许可证](fonts/THIRD_PARTY_LICENSES.md)

演示采用梭罗《瓦尔登湖》（1854）与培根《论读书》（1625）的公版英文节选。 [《瓦尔登湖》](https://www.gutenberg.org/ebooks/205) · [《培根随笔》](https://www.gutenberg.org/ebooks/575)
