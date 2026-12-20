# 学术-修订审阅稿 · Bilingual Paper Diff

**Side-by-side English–Chinese manuscript revisions, with tracked changes in a landscape PDF or a standalone HTML file.**

把两版论文排成逐段对齐的英汉审阅稿。左边看英文改动，右边核对中文含义。删除文字保留在原处，标红并加删除线。新增用蓝色，未改用黑色。

[查看 PDF](examples/review.pdf) · [下载离线 HTML](https://github.com/alanZee/bilingual-paper-diff/raw/refs/heads/main/examples/review.html) · [示例数据](examples/review.json) · [技能说明](SKILL.md)

![雨后叶温虚构样稿。左栏为英文，右栏为中文，展示标题、数值、公式、整段增删与图注修改。](examples/preview.png)

示例文本和数据均为虚构。网页可在「修订标记」「原稿」「修订后」之间切换，也可以只看改动。窄屏逐段先英后中。打印时保留完整修订标记。

## 在 Codex 中使用

将仓库克隆到个人技能目录。其他兼容 [Agent Skills](https://agentskills.io/specification) 的工具可将整个文件夹放入各自的技能目录。

```bash
git clone https://github.com/alanZee/bilingual-paper-diff.git ~/.codex/skills/bilingual-paper-diff
```

在新会话中提供两个明确的稿件版本，按需限定范围。例如

> 用 $bilingual-paper-diff 比较 draft-1.tex 和 draft-2.tex 的 Results 部分，优先用段后的中文注释。给我一份 PDF，同时导出离线 HTML。保留原文件。

代理负责从 LaTeX、Word、Markdown 等来源按段落对齐内容，核对数值、单位及限定语，并标明中文译文来源。脚本负责差异计算和排版。默认生成 A4 横向 PDF，HTML 可选。

## 在本机试用

在仓库根目录运行。Python 3.9+ 即可生成 HTML，无须安装 Python 第三方包。PDF 还需要本机 Chrome、Chromium 或 Edge，并安装中文字体，例如思源宋体或 Noto Serif CJK SC。

```bash
python3 scripts/render.py examples/review.json --out output/proof --format both
```

| 选项 | 输出 |
|---|---|
| 不指定格式 | `output/proof.pdf` |
| `--format html` | `output/proof.html`，单文件可离线阅读 |
| `--format both` | 同名的 PDF 和 HTML |

`--out` 后填写不带扩展名的新路径前缀。已有输出会受到保护。找不到浏览器时可加 `--browser` 指定可执行文件。可用 `python3 -m unittest discover -s tests` 运行测试。

**输入范围**　单独调用脚本时需要准备[对齐的双语 JSON](references/alignment.md)。脚本支持正文、标题、图注及 Unicode 公式。需要还原复杂公式、原图或跨页大表时，应另行排版并核对。它不直接读取 Word 或编译 LaTeX，也不提供机器翻译。

**隐私**　渲染器本地运行，HTML 不依赖远程资源。代理读取原文与翻译的处理方式取决于所用平台。两种输出都包含已删除的文字，切换网页视图不会清除旧稿。请勿把审阅稿当作匿名投稿清稿或将真实材料提交到公开仓库。

## English quick start

Install the repository as an Agent Skill and ask `$bilingual-paper-diff` to compare two named drafts. The agent aligns passages and checks the translation. The Python renderer takes [paired JSON](examples/review.json). Run the example above to produce a PDF and an interactive, offline HTML file. Use `--format html` without a browser installed. The PDF uses a local Chromium-based browser and needs Chinese fonts. Both outputs retain deleted text.

[MIT License](LICENSE)
