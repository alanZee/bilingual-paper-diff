# 学术-修订审阅稿 · Bilingual Paper Diff

**Review a full manuscript with local autosave or a standalone HTML file.** Compare the current Git working tree with the start of a revision round. Select text to comment, approve individual edits and export the current view to PDF.

[下载交互式 HTML 示例](https://github.com/alanZee/bilingual-paper-diff/raw/refs/heads/main/examples/review.html) · [查看原排版差异稿 PDF](examples/review.pdf) · [技能说明](SKILL.md) · [English](#english-quick-start)

默认显示**全文和本轮行内修订**。点击“仅看修订处”保留待审段落和所属标题。在示例的“原排版 → 差异稿”第 2 页，可核对同名插图、公式和表格的修改。下图的论文、译文和数据均为虚构。

![在完整双语论文中审阅红色删除线和绿色新增文字](examples/preview.png)

## 审阅一份稿件

- **目录与详情**　目录默认展开在正文左侧，独立滚动，点击章节跳转后仍保留。点“收起”让正文铺满可用宽度，点工具栏“目录”重新展开。手机窄屏将目录放在正文上方。原排版按各版本的章节页码跳转，缺目录信息时按页定位。点修订小窗外、按 Esc 或点“关闭”都可收起，点另一处修订直接切换。未保存的批注可在本页继续编辑，刷新或关闭前请保存。

- **切换视图**　行内保留整句，删除用浅红底和红色删除线，新增文字用浅绿底和绿色下划线，新增公式保留绿色且不加下划线。分块视图将改前、改后的自然段上下排列，变动词加深底色。也可单看原稿、修订后或一种语言。
- **逐处核对**　上下箭头之间显示“第 n 处 / 共 m 处”。一次替换的删除和新增合计一处。对应的中英文改动只计一处，跳转时同时高亮。示例中“增加遮阴条件”和“30 改为 15”的译文顺序相反，仍按两处核对。单语视图只统计当前语言中可见的待审处。
- **批注**　选中文字，点“添加批注”。保存后侧栏自动收起，右上角短暂提示新增条数和当前总数。在“批注”中定位、修改或删除。误删后 10 秒内可点“撤销”。提示消失后仍能从“批注 → 最近删除”逐条恢复，刷新或关页后清空。原文变化或多处匹配时请据引文复核。扫描图片没有可选文字。
- **批准**　点击标色处，选“批准此处”。同段其他改动仍待审。在“待审 → 查看已批准”可撤销。配对的改动可在任一栏一并批准或撤销。配对先看同段内唯一的数值变化或共用术语，再参考句界。若同句有多处改动难以逐项配对，导航合并定位，详情中仍可分别批准。仅改译文时保留独立入口。批准只影响审阅标记，不回写论文，也不执行 Git 操作。
- **导出 PDF**　点击页顶按钮，在浏览器打印窗口选择“存储为 PDF”。打印沿用当前范围、语言和标记，省去工具栏和批注面板。需要分享批注时单独导出审阅记录。内置预览器若不支持打印，请在桌面浏览器中打开 HTML。
- **本机自动保存**　使用代理提供的本机链接。添加、修改、删除、恢复批注以及批准、撤销批准后，等待工具栏显示“已同步到本机”。随后只需告诉同机代理“审阅完了”，无需传文件。下载示例或直接双击 HTML 时，记录仅存于当前浏览器。
- **同步失败**　页面保留未同步的编辑并自动重试。请保留页面，直到确认同步成功。同一记录在两页分别修改时，后提交的页面提示冲突。可先手工导出保留该页内容，再点击冲突提示读取磁盘版本。跨设备、离线或备份时使用“审阅记录 → 导出记录”。

## 安装与使用

将整个仓库安装到 Codex 的技能目录，其他兼容 [Agent Skills](https://agentskills.io/specification) 的工具可使用各自的技能目录。

```bash
git clone https://github.com/alanZee/bilingual-paper-diff.git ~/.codex/skills/bilingual-paper-diff
```

在 macOS 登录会话中，可在安装目录执行一次 `python3 scripts/gateway.py install`，启用当前用户的按需服务。需要可用的 `/usr/bin/python3`。每篇手稿共用一个固定入口，更新后刷新原链接即可。运行 `python3 scripts/gateway.py uninstall` 可移除登录项并保留私有记录。其他平台和未启用按需服务的用户可以使用下方的兼容方式。

在改稿前告诉代理

> 用 $bilingual-paper-diff 记录本轮起点。改完后从当前手稿生成一份完整的双语 HTML 审阅稿，每批沿用这个起点。

### 手动运行

在技能目录运行。需要 Git 和 Python 3.9+，手稿位于 Git 工作树，编码为 UTF-8。

```bash
# 动笔前运行一次
python3 scripts/manuscript.py start /project/main.tex

# 每批改完后运行，打开输出中的本机链接
python3 scripts/manuscript.py build /project/main.tex --live

# 已启用按需服务时，用主稿路径找回入口和读取反馈
python3 scripts/review.py link /project/main.tex
python3 scripts/review.py read /project/main.tex

# 只有明确开启新一轮时，才在动笔前替换上轮起点
python3 scripts/manuscript.py start /project/main.tex --next
```

起点包括当时已暂存、未暂存和已被引用的新文件内容。生成时重新读取磁盘上的全文，使用 Git 比较前后两套源文件，并将差异按段落、字词标记。中途暂存或提交不会自行重置起点。**没有事前记录就无法还原当时未提交的内容。** 只有明确需要与提交或暂存区比较时，才用 `build … --base HEAD` 或 `build … --base index`。

同轮批准按原位置和改动内容识别。批准后保留新文，后续批次同一改动不再标色。改词再次变化、段落拆并或无法可靠匹配时可能重新待审。新一轮只比较新起点以后的修改，包括尚未审完的旧段落在内，之前已有的文字都作为底稿。

| 选项 | 作用 |
|---|---|
| `--live` | 使用本机自动保存。macOS 已启用按需服务时为默认方式 |
| `--offline` | 仅生成独立文件，默认名为 `review-offline.html`。也可在本机入口点“导出 HTML” |
| `--session DIR` | 每次指向同一私有目录。默认按手稿入口路径区分，位于 `~/.local/state/bilingual-paper-diff/` |
| `--out FILE.html` | 按需模式下生成跳转到同一私有链接的快捷方式。离线模式下指定副本路径 |
| `--view block` | 默认打开分块对照，仍可切换到行内修订 |
| `--state review-state.json` | 带入该手稿从浏览器导出的批注和批准 |
| `--compile pdflatex` | 加入按原模板编译的原稿、差异稿、修订后稿。也支持 `xelatex`、`lualatex` |

### 正文、翻译与原排版

支持 `.tex`、基本 Markdown 和纯文本。LaTeX 按引用顺序展开主稿目录内的静态 `\input{...}` 和 `\include{...}`。段后的 `% 中文：译文` 显示在右侧。单独成行的 TODO、NOTE、FIXME 和常见排版注释（如 `% \emph{...}`）不截断段落与译文的对应关系。空行和被注释的普通正文仍分隔段落。正文缺译留空。带编号的章节标题缺译时，中文栏沿用原题。全文无译文时单栏显示。生成器不调用翻译服务。起点也保存静态引用的本地插图。替换同名文件后，图件也会进入待审。文献库、样式文件等仍取编译时的本地版本。动态宏、条件编译和重复引入同一文件不属于自动展开范围。

行内和分块视图按原文顺序重排。正文和目录使用同一套章节号。删除的标题保留原稿编号，新增标题使用修订后编号。优先匹配两版 LaTeX 编译目录，无法匹配时按各自的源文顺序编号。带星号的标题不自动编号，编号变动不额外计入待审。

两栏共用插图、独立公式和表格，各自显示手稿中的图注和表注。插图以浅红、浅绿分块对照。普通文本单元格组成的简单 tabular 和简单公式可直接标出改动。常用公式通过内置 [KaTeX 0.19.1](scripts/vendor/KaTeX-LICENSE.txt) 和浏览器 MathML 离线排版。支持常见表格、算法和编译得到的交叉引用。复杂结构按完整对象对照。无法解析的公式以可展开的源码提示保留。自定义宏、条件编译和特殊排版以原排版为准。静态图片路径需位于手稿目录内。预览支持 PNG、JPEG 及 PDF 首页，需 Pillow 和 pypdfium2。裁切、多页 PDF 指定页和叠加标注请在原排版核对。

**放大插图**　点击任一栏的图片，或用 Tab 选中后按 Enter。用滚轮或加减按钮缩放，拖动查看细节，按 Esc 或点图外空白关闭。查看图片修订时可点“修订详情”进行批准。原排版中点击非文字区域可放大整页，文字仍可选中批注。插图预览长边最多 2800 像素，清晰度取决于源图。

**原排版** 默认进入差异稿。采用高分辨率无损页面和可选择的文字层，最长边上限为 4200 像素。顶部可选原稿、差异稿或修订后稿，每版均能选字批注和导出 PDF。原稿和修订后稿分别从本轮起点和生成时的工作区编译。差异稿以红色删除线和绿色下划线标记正文，图、表、独立公式和算法按红色减号、绿色加号及底色对照。结构匹配时，简单表格中更改的单元格和简单公式中替换的数值、变量另有删除线和下划线。独立公式优先按内容配对，单改标签或注释时只显示一次。删除的公式用红色删除线，新增公式用绿色，不加下划线。多行对齐结构一致时只标改动的单元。单独删除的无标签 equation 不沿用新稿编号。公式环境和浮动体宜独立起行。复杂宏、跨页表格等请逐页核对两份清稿。差异稿的分页和编号可能随对照内容改变。

原排版固定在编译时。网页上的批准即时更新行内和分块视图。用 `build … --live --compile pdflatex` 重新生成时自动带入本轮已同步的批准。离线交接时可另加 `--state review-state.json`。已批准文字计入差异稿的对照文本，原稿依然保留本轮起点。

编译需要可信模板、匹配的 TeX 引擎、latexmk、latexdiff、ulem 及手稿自身依赖。下方虚构示例另用 standalone 生成同名的采样图。

```bash
python3 -m pip install "pypdfium2>=5" Pillow
python3 scripts/manuscript.py build /project/main.tex --compile pdflatex
# 也可在临时 Git 仓库生成上方的虚构示例
python3 examples/demo.py --out output/demo.html
```

已有材料可沿用[已标记双语 PDF 页面](references/original-layout.md)或[已对齐段落清单](references/alignment.md)。静态页面缺少源码级批准和筛选信息。

### 本机链接与旧页迁移

**按需模式**　只监听本机回环地址。macOS 在收到请求时启动进程，约一分钟无活动后释放进程，链接仍然有效。旧标签页提交到新版本时会收到提示，先导出尚未同步的记录再刷新。卸载后重新安装可能更换端口。主稿改名或移动路径会建立新的稿件标识。

**兼容方式**　未安装按需服务时，用 `build … --live` 启动临时本机服务，用 `python3 scripts/review.py read /path/to/review.html` 读取记录。省略 `--live` 时只生成 HTML。

**已有页面**　使用下方命令可启动临时服务或将已有页面设为固定链接的当前稿。首次迁入原浏览器导出的记录时加上第二个选项，平时只需第一条命令。

```bash
python3 scripts/review.py serve /path/to/review.html
python3 scripts/review.py serve /path/to/review.html --import-state /path/to/review-state.json
```

仅为自己信任的审阅页启动服务。每个链接只提供指定的 HTML 和本轮审阅记录的同步功能，监听 `127.0.0.1`，不共享所在目录。链接仅供本机私用。仅兼容方式的临时服务会在无活动 12 小时后退出。需要时重新运行 `serve`，也可用 `serve … --foreground` 在前台启动后按 Ctrl+C 停止。旧离线页中尚未导出的批注需要从原浏览器迁入一次。

记录文件默认位于 `~/.local/state/bilingual-paper-diff/<project>/<epoch>/review-state.json`，服务退出后仍可读取。相同稿件和轮次共享记录，缺少轮次标记的旧页按文件路径隔离。请勿用同一路径覆盖无轮次标记的其他稿件。可用环境变量 `BILINGUAL_REVIEW_HOME` 指定私有记录根目录，启动、出稿和读取时须一致。每次保存按条目合并，保留删除与撤销标记。读取时跳过 `deleted: true`，批准仅认 `yes: true`。不会将批注自动写入手稿或上传到 Git。

**隐私**　HTML 内含手稿源文、注释和已删除的内容。切换视图不清除这些信息。审阅稿、起点和记录均应私存。仅编译可信模板，关闭 shell escape 无法隔离全部 TeX 行为。

## English quick start

Run `python3 scripts/manuscript.py start /project/main.tex` **before editing**. After each batch, run `python3 scripts/manuscript.py build /project/main.tex --live` and open the private loopback URL. On macOS, run `python3 scripts/gateway.py install` once for on-demand activation. Retrieve the same URL with `python3 scripts/review.py link /project/main.tex` and read feedback with `python3 scripts/review.py read /project/main.tex`. Use `python3 scripts/gateway.py uninstall` to remove the user agent. Without this service, use `read /path/to/review.html` and restart the temporary server with `serve /path/to/review.html` after 12 idle hours. Use `start /project/main.tex --next` only when a new round begins. Python 3.9+ and Git suffice for the source view. For trusted projects, add `--compile pdflatex` to compile the original, redline and revised versions with latexmk, latexdiff, ulem, pypdfium2 and Pillow. Matching edits in both languages share a single navigation stop. Both columns show the same figures, tables and display equations. The typeset redline pairs changed objects and marks edited cells and symbols in simple cases. Rebuilding automatically applies synced approvals to the typeset redline.

Read the full paper or filter to pending passages. Switch between inline and stacked edits. Select text to comment, click a change to approve it, and use **导出 PDF** to print the current view to PDF. The local link saves notes and decisions to a private file. Opening the standalone HTML directly uses browser storage only. Export the record for offline handoff or a different machine. Both the HTML and the local round data contain private manuscript text.

[MIT License](LICENSE)
