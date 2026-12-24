# 学术-修订审阅稿 · Bilingual Paper Diff

**Read revisions in the manuscript itself. Switch between inline edits and stacked passages in one offline HTML file. Export a bilingual PDF on request.**

在原稿版式里审读修改。英文在左，中文在右，保留标题、未改段落、公式和图表。默认打开**行内修订**，可随时切换到**分块对照**，也可以单独阅读英文或中文。

[下载离线 HTML](https://github.com/alanZee/bilingual-paper-diff/raw/refs/heads/main/examples/review.html) · [查看可选 PDF](examples/review.pdf) · [示例 LaTeX](examples/paper.tex) · [技能说明](SKILL.md)

![以虚构的雨后叶温论文为例，左右两页显示在原模板中标出的英汉修订。](examples/preview.png)

- **行内修订**　在原句中标出增删。删除用浅红底和红色删除线，新增用浅绿底和绿色下划线。
- **分块对照**　旧段在上（− 浅红底），新段在下（+ 浅绿底）。只加深变动词的底色。同一段内多处修改只配对一次。独立增删单列，未改段落保留一份。
- **原稿 / 修订后**　有对应版本时，可隐藏标记，直接通读。示例的文字与数据均为虚构。

## 在 Codex 中使用

将仓库克隆到个人技能目录。其他兼容 [Agent Skills](https://agentskills.io/specification) 的工具可将整个文件夹放入各自的技能目录。

```bash
git clone https://github.com/alanZee/bilingual-paper-diff.git ~/.codex/skills/bilingual-paper-diff
```

在新会话中提供两个明确的文稿版本。可以这样说

> 用 $bilingual-paper-diff 比较 draft-1.tex 和 draft-2.tex 的 Results 部分。沿用原模板和段后的中文注释，保留整节上下文。默认打开分块对照，另给我一份分块 PDF。

代理负责比对版本、核对译文、在工作副本上标记改动并检查输出。脚本负责页面封装或文字差分与排版。默认仅交付离线 HTML。

## 在本机试用

使用 Python 3.9 或更新版本。在仓库根目录任选一种方式运行。

### 原稿排版

在原模板中先排好两种修订。XeLaTeX 稿件可直接使用[配套修订标记](scripts/review-marks.tex)，按[页面清单规范](references/original-layout.md)生成 HTML。原版页面在网页中以高清图片显示，保留原模板的公式、图表和版面。需要选择或搜索原有文字时，可同时输出直接拼合源页的 PDF。标注会占用篇幅，两种模式的换行和分页可能不同。

下面的命令用 XeLaTeX 编译仓库内的虚构论文并生成示例。需要 TeX Gyre Termes、Fandol、xeCJK 和 tcolorbox 等字体与宏包。使用现成的已标注 PDF 时，直接运行 `scripts/render.py pages.json` 并指定 `--out`，无需 TeX。

```bash
python3 -m pip install "pypdfium2>=5" Pillow "pypdf>=5"
python3 examples/typeset.py --out output/paper --format both
```

### 纯文本重排

只有文字时，使用[按段落对齐的完整双语文本](references/alignment.md)。此模式按章节连续排版，网页文字可选中和搜索。生成 HTML 仅需 Python 标准库。导出 PDF 另需本机 Chrome、Chromium 或 Edge 以及中文字体。

```bash
python3 scripts/render.py examples/review.json --out output/text
```

两种方式都用 `--out` 指定不带扩展名的新路径前缀，已有输出不会被覆盖。

| 选项 | 作用 |
|---|---|
| `--format html`（默认） | 单个离线网页，可切换行内与分块 |
| `--format pdf` | 只生成选定视图的 PDF |
| `--format both` | 同名 HTML 和 PDF |
| `--view inline`（默认）或 `--view block` | 网页初始视图和导出 PDF 的固定视图 |

**隐私**　渲染器在本机运行。代理读取和翻译原稿时适用所在平台的数据政策。审阅稿包含已删除文字，切换到修订后视图仍保留旧稿。请勿把审阅文件当作匿名投稿清稿，也不要将真实材料提交到此仓库。

## English quick start

Install the repository as an Agent Skill and give `$bilingual-paper-diff` two named drafts. The agent aligns both languages and prepares marked copies in the original template. For a local demo, run `python3 examples/typeset.py --out output/paper` with XeLaTeX, pypdfium2 and Pillow. The HTML embeds rendered pages. Add `--format both` with pypdf for a PDF that retains source text and vector graphics. For plain text, run `python3 scripts/render.py examples/review.json --out output/text`. The default view is inline. Use `--view block` for stacked versions of changed paragraphs. Both formats retain deleted content.

[MIT License](LICENSE)
