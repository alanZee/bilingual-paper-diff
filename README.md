# 学术-修订审阅稿 · Bilingual Paper Diff

**Review a full manuscript with local autosave or a standalone HTML file.** Compare the current Git working tree with the start of a revision round. Select text to comment, approve individual edits and export the current view to PDF.

[下载交互式 HTML 示例](https://github.com/alanZee/bilingual-paper-diff/raw/refs/heads/main/examples/review.html) · [查看原排版差异稿 PDF](examples/review.pdf) · [技能说明](SKILL.md) · [English](#english-quick-start)

默认显示**全文和本批行内修订**。点击“仅看修订处”保留待审段落和所属标题。在示例的“原排版 → 差异稿”第 2 页，可核对同名插图、公式和表格的修改。下图的论文、译文和数据均为虚构。

![在完整双语论文中审阅红色删除线和绿色新增文字](examples/preview.png)

## 审阅一份稿件

- **目录与详情**　目录默认展开在正文左侧，独立滚动，点击章节跳转后仍保留。点“收起”让正文铺满可用宽度，点工具栏“目录”重新展开。手机窄屏将目录放在正文上方。原排版按各版本的章节页码跳转，缺目录信息时按页定位。点修订小窗外、按 Esc 或点“关闭”都可收起，点另一处修订直接切换。未保存的批注可在本页继续编辑，刷新或关闭前请保存。

- **切换视图**　行内保留整句，删除用浅红底和红色删除线，新增文字用浅绿底和绿色下划线，新增公式保留绿色且不加下划线。分块视图将改前、改后的自然段上下排列，变动词加深底色。也可单看原稿、修订后或一种语言。
- **逐处核对**　点击正文后，箭头之间显示“从此处”。向上或向下跳到离点击位置最近的待审修订。划选文字时显示“从选区”，向上从选区开头找，向下从末尾找，跳过选区内的改动。跳转后显示“第 n 处 / 共 m 处”，继续按箭头可逐处核对，到首尾时循环。一次替换的删除和新增合计一处。对应的中英文改动只计一处，跳转时同时高亮。示例中“增加遮阴条件”和“30 改为 15”的译文顺序相反，仍按两处核对。单语视图只统计当前语言中可见的待审处。
- **批注**　选中文字，点“添加批注”。保存后侧栏自动收起，右上角短暂提示新增条数和当前总数。在“批注”中定位、修改或删除。误删后 10 秒内可点“撤销”。提示消失后仍能从“批注 → 最近删除”逐条恢复，刷新或关页后清空。原文变化或多处匹配时请据引文复核。扫描图片没有可选文字。
- **批准与拒绝**　点击标色处，可选“批准此处”或“拒绝此处”。拒绝后本批仍显示该项，详情会标记待处理，可撤销拒绝。同段其他改动仍待审。在“待审 → 查看已批准”可撤销。配对的改动可在任一栏一并批准或撤销。配对先看同段内唯一的数值变化或共用术语，再参考句界。若同句有多处改动难以逐项配对，导航合并定位，详情中仍可分别批准。仅改译文时保留独立入口。批准只影响审阅标记，不回写论文，也不执行 Git 操作。
- **导出 PDF**　点击页顶按钮，在浏览器打印窗口选择“存储为 PDF”。打印沿用当前范围、语言和标记，省去工具栏和批注面板。需要分享批注时单独导出审阅记录。内置预览器若不支持打印，请在桌面浏览器中打开 HTML。
- **本机自动保存**　使用代理提供的本机链接。添加、修改、删除、恢复批注以及批准、撤销批准后，等待工具栏显示“已同步到本机”。随后只需告诉同机代理“审阅完了”，无需传文件。下载示例或直接双击 HTML 时，记录仅存于当前浏览器。
- **同步失败**　页面保留未同步的编辑并自动重试。请保留页面，直到确认同步成功。同一记录在两页分别修改时，后提交的页面提示冲突。可先手工导出保留该页内容，再点击冲突提示读取磁盘版本。跨设备、离线或备份时使用“审阅记录 → 导出记录”。

## 安装与使用

将整个仓库安装到 Codex 的技能目录，其他兼容 [Agent Skills](https://agentskills.io/specification) 的工具可使用各自的技能目录。

```bash
git clone https://github.com/alanZee/bilingual-paper-diff.git ~/.codex/skills/bilingual-paper-diff
```

在 macOS 登录会话中，按项目启用本机按需服务。在技能安装目录运行 `python3 scripts/gateway.py install /project/main.tex`，同一 Git 工作树只需一次。需要可用的 `/usr/bin/python3`。每篇手稿共用一个固定入口，更新后刷新原链接即可。运行 `python3 scripts/gateway.py uninstall /project/main.tex` 可移除该项目的服务注册并保留私有记录。其他平台和未启用按需服务的用户可以使用下方的兼容方式。

在改稿前告诉代理

> 用 $bilingual-paper-diff 记录本轮起点。改完后从当前手稿生成一份完整的双语 HTML 审阅稿，每次新批开始前先确认上批审阅情况。

### 手动运行

在技能目录运行。需要 Git 和 Python 3.9+，手稿位于 Git 工作树，编码为 UTF-8。

```bash
# 首次动笔前运行一次
python3 scripts/manuscript.py start /project/main.tex

# 本批改完后运行，打开输出中的本机链接
python3 scripts/manuscript.py build /project/main.tex --live

# 已启用按需服务时，用主稿路径找回入口和读取反馈
python3 scripts/review.py link /project/main.tex
python3 scripts/review.py read /project/main.tex
```

起点包括当时已暂存、未暂存和已被引用的新文件内容。生成时重新读取磁盘上的全文，使用 Git 比较前后两套源文件，并将差异按段落、字词标记。中途暂存或提交不会自行重置起点。**没有事前记录就无法还原当时未提交的内容。** 只有明确需要与提交或暂存区比较时，才用 `build … --base HEAD` 或 `build … --base index`。

### 项目内存储

同一 Git 工作树的审阅数据集中在根目录 `.bilingual-paper-diff/` 下。每篇手稿按入口文件的绝对路径分配独立子目录。用默认命令出稿即可，无需手动创建或整理目录。

| 内容 | 存放位置与保留方式 |
|---|---|
| 本批起点及所引用的插图 | `round.json` 随下批起点更新 |
| 本机审阅入口 | `active.json` 和 `current.page` 随出稿更新 |
| 分批查看的历史网页 | `<轮次标识>/review.page` 仅保留分批列表仍需访问的版本 |
| 批注、批准、拒绝及撤销记录 | `<轮次标识>/review-state.json` 长期保留，清理旧网页不会删除 |
| LaTeX 编译和差异计算的中间文件 | 在系统临时目录中生成，任务结束后自动清理 |

默认的本机服务发布新稿并核验链接后，按该稿的最新分批列表清理已退出列表的旧网页。旧网页清理后无法还原其原排版，仍需逐版查看时请保持分批列表开启。清理范围仅限能核实归属的历史网页。清单异常或链接核验失败时暂停清理。独立导出的 HTML、PDF、手动备份和其他项目文件不参与自动清理。

**服务与项目。** 出稿、读取反馈和查找链接都以传入的手稿路径定位项目。macOS 在 `~/Library/LaunchAgents/` 注册该项目的启动参数和本机端口，服务直接访问项目中的数据，无需用户级审阅目录、环境变量或目录链接。项目换路径后，手稿标识和服务注册也会变化。移动前请先核对所需的分批记录并注销原项目服务。

**保护反馈。** 专用目录自带 `.gitignore`。勿将它强制加入 Git 或包含在对外压缩包中。删除项目、清理被 Git 忽略的文件（如 `git clean -fdx`）也会删除审阅记录。重新克隆不会自动带回记录。移动项目前请保留该目录，入口路径变化时需重新关联原稿。

### 出稿验收

**使用者不得擅自修改本技能。**

| 检查层级 | 何时做 | 做到哪里结束 |
|---|---|---|
| 必要检查 | 每次 `build` 自动执行 | 核对成功摘要中的对照范围。失败时不得把旧页当新稿交付 |
| 针对性抽查 | 本批修改了公式、图表、题注、算法等 | 对照本批变更和命令提示，只核查相关内容与编号。提示依赖可识别的标记 |
| 完整功能测试 | 技能升级、功能异常或用户明确要求时 | 按[维护检查清单](references/maintenance.md)运行，日常出稿无需执行 |

自动检查会核对手稿、批次及源文件，检查出稿期间引用的插图是否变化，并在临时目录内反向应用网页记录的 Git 差异，核对能否还原本批起点。带入未审修改时另核对合并后的对照范围。请求原排版时，三版须编译成功且都有页面。本机审阅链接须返回本次发布的版本，离线出稿跳过网络检查。自动检查不判断论文结论、译文或图表含义是否正确。

常规生成和验收以 2–5 分钟以内为目标，完成后即可交付。该目标不限制文献查证、科学核验和论文修订，不作为超时跳过检查的依据。

### 连续修订

每次启动新一轮或新一批时，代理先查上一批是否全部审完。默认选项是“是，且不再询问”，明确选择后只为这篇手稿记住。仅选择“是”只对当次生效。只重新生成同批页面不换起点。审查完成和批准修改是两个独立决定。

```bash
python3 scripts/manuscript.py status /project/main.tex
python3 scripts/review.py read /project/main.tex
```

若状态是 `first`，按上面的首次流程操作。`open` 时已记录本批起点，继续工作。`ask` 时先回答是否审完。`always` 时可直接使用 `start … --next`，需要恢复询问时用 `status … --ask-again`。上批没审完时明确指定 `no` 仍然有效。

```bash
# 以下分支只选其一，均在动笔前执行
python3 scripts/manuscript.py start /project/main.tex --next --reviewed always
python3 scripts/manuscript.py start /project/main.tex --next --reviewed yes

# 未审完时先核对清单，再开始新批
python3 scripts/manuscript.py status /project/main.tex --list
python3 scripts/manuscript.py start /project/main.tex --next --reviewed no
```

- 已审完时只显示本批动笔前到出稿时的变化。上批未审完时还保留上批未被点名的修订，未审项可以连续递延。另有明确要求时以用户指定范围为准。
- 网页选区批注按实际覆盖的修订匹配。明确批准、拒绝或批注过的旧改动不再重复显示。撤销批准和拒绝含义不同，已撤销的决定与已删除的批注不单独计入。批注、拒绝都不会把原文自动改回，也不会写入批准。
- 代理按清单核对会话、截图、旧批注和原排版中的反馈。若另有点名项，在 `--reviewed no` 后为每项附加一次 `--named ID`，使用清单中的实际编号。可先用 `status … --list --named ID` 预核对。不要凭段号一次排除整段。无法唯一定位的旧批注会提示复核，未匹配的变化继续显示。
- 例如上批把 10 改为 12、20 改为 24。用户只批注了 12，且没有审完。本批再把 12 改为 13 时，显示 12 → 13 和 20 → 24。若把 12 改回 10，显示 12 → 10。含旧修订时“对照稿”是用于显示这些变化的合成版本。“审阅记录”分别提供本批原始 Git 差异和包含旧项的审阅差异。
- 离线开关 `--offline` 只用于 `build`。交接离线反馈时，在 `status … --list` 与 `start … --next --reviewed no` 两条命令中都传入 `--state review-state.json`。必要时用 `--previous /path/to/review.html` 指明上批页面。保留该页直到新批开始。迁入的本机页若只有源码和原始差异，可在临时目录还原文本起点。缺少旧图、批次或修订编号不匹配时，先核对原有材料，不会静默清除待审项。

| 选项 | 作用 |
|---|---|
| `--live` | 使用本机自动保存。macOS 已启用按需服务时为默认方式 |
| `--offline` | 仅生成独立文件，默认名为 `review-offline.html`。也可在本机入口点“导出 HTML” |
| `--out FILE.html` | 按需模式下生成跳转到同一私有链接的快捷方式。离线模式下指定副本路径 |
| `--view block` | 默认打开分块对照，仍可切换到行内修订 |
| `--state review-state.json` | 带入该手稿从浏览器导出的批注和批准 |
| `--compile pdflatex` | 加入按原模板编译的原稿、差异稿、修订后稿。也支持 `xelatex`、`lualatex` |

### 分批查看

默认不显示批次列表。你可以继续审阅这一批，同时让代理先改下一批。只需告诉代理“你先继续下一批修订，我同步审阅，开启分批查看”，就能在同一页用下拉列表查看各批的新增差异。在同一篇手稿的连续审阅中，代理只在首次汇报时提示一次这个选项。

在已启用本机按需服务的 macOS 上，第 5 批已单独发布时，按以下顺序操作。

```bash
# 在第 6 批动笔前，上批仍在审阅
python3 scripts/manuscript.py start /project/main.tex --next --reviewed no --batch-list 6

# 改完后仍用同一个链接发布
python3 scripts/manuscript.py build /project/main.tex --live

# 即使第 6 批已发布，仍可按编号读取第 5 批的最新反馈
python3 scripts/review.py read /project/main.tex --batch 5
```

第 6 批发布前可照常审第 5 批。发布后，已打开的第 5 批仍可保存反馈。等页面显示“已同步到本机”后刷新原链接，左上角可切换批次。每批保留各自的全文、当批修改前后的差异及审阅记录。例如第 5 批把 10 改为 12，第 6 批又改为 13，两个选项分别展示 10 → 12 和 12 → 13。导出的离线 HTML 仅含所选批次。

- `--batch-list N` 中的 N 是新批编号。首次启用时将上批标为 N−1，后续按序递增。在同一列表里继续第 7 批时，动笔前使用 `--batch-list 7`。同批重建只需重新执行 `build`。
- 分批查看时 `--reviewed no` 保留上批入口，各批差异互相独立。若上批已合并更早的待审修改，不能直接作为单批新增差异使用。请从独立出稿的批次开始。
- 结束分批查看后，下一批 `start` 省去 `--batch-list` 即可恢复常规规则。请先处理仍在审的各批反馈，普通新稿发布后不再提供旧批入口。

### 隐藏已审查版本与多轮审阅

开启分批查看后，左上角的“隐藏已审查版本”开关默认打开。关闭可找回已审轮次和被拆分取代的原始混合稿。开关只筛选列表，不切走当前正文，不修改批准或批注。在同一标签页内切换版本时保留开关选择。刷新可获取最新列表。全部审完后仍可关闭开关查看历史。

只有作者明确确认某轮已审完，才用 `mark-reviewed` 标记。聊天批注、无批注、逐项批准或换批均不自动标记整轮。省略 `--round` 时只指第 1 轮。标记按手稿和轮次隔离，反悔可用 `mark-pending`。命令不修改起点、不出稿。

```bash
python3 scripts/review.py mark-reviewed /project/main.tex --batch 2 3 --round 1
python3 scripts/review.py mark-pending /project/main.tex --batch 2 --round 1
python3 scripts/review.py read /project/main.tex --batch 2 --round 2
```

每轮**新增差异**只比对该轮开始和结束时的文件。**全部差异**需独立提供仅含本批修改的完整对照基线，不能将中间其他批的修改计入本批。只有明确要求才用 `rounds.py add … --total` 加入累计入口，另传 `--before` 和 `--after`。后者必须与已添加的该轮终稿一致。读取时用 `review.py read … --batch N --round R --total`。

**拆分示例**　已发布的第 4 批混入第 2 批第 2 轮修改。第 5 批已按 `--batch-list 5` 记录起点，且与原第 4 批终稿相同。请先核对独立材料中每处修改的归属，包括同名图片的内容。各输入目录的入口文件名须相同，带齐静态引用的源文件和图片。只对可信输入使用编译选项。

```bash
# 原始第 4 批起点 → 只处理第 2 批反馈后的中间稿 → 原始第 4 批终点
python3 scripts/rounds.py split /project/main.tex --batch 4 --first 2.2 --before /old/main.tex --middle /second-round/main.tex --compile pdflatex

# 在第 5 批原起点之后先完成第 3 批第 2 轮，单独发布
python3 scripts/rounds.py add /project/main.tex --version 3.2 --from-start --after /third-round/main.tex --compile pdflatex

# 在上述中间稿基础上完成第 5 批，首次出稿只展示该轮之后的改动
python3 scripts/manuscript.py build /project/main.tex --after-round 3.2 --live --compile pdflatex
```

`split` 对照原始网页保存的 Git 差异核验起止源码。若当前批起点与原版终点不同，显式提供 `--after /original-end/main.tex`。两份独立页面均生成后才更新列表。`review.py read … --batch 4` 读取拆分后的第 4 批，加 `--original` 读取混合版本。原页的批准和批注仍在原位置，不自动分派给新页面。

`--from-start` 仅用于已经开启但尚未出稿的分批修订。保留该中间目录直到随后的 `build --after-round` 成功，工具核对中间稿及图片并记录展示基准，保留原始起点。同批重建可直接 `build`。无需重新 `start`。若只需补充一轮历史增量，可用 `rounds.py add … --version N.R --before … --after …`。已有编号不可覆盖。每轮独立网页会占用存储空间，结束分批展示后按项目内存储规则清理。

### 正文、翻译与原排版

支持 `.tex`、基本 Markdown 和纯文本。LaTeX 按引用顺序展开主稿目录内的静态 `\input{...}` 和 `\include{...}`。段后的 `% 中文：译文` 显示在右侧。单独成行的 TODO、NOTE、FIXME 和常见排版注释（如 `% \emph{...}`）不截断段落与译文的对应关系。空行和被注释的普通正文仍分隔段落。正文缺译留空。标题缺译时，中文栏沿用原题，包括无编号的章节和段落小标题。两栏共享同一处修订及批准记录。全文无译文时单栏显示。生成器不调用翻译服务。起点也保存静态引用的本地插图。替换同名文件后，图件也会进入待审。文献库、样式文件等仍取编译时的本地版本。动态宏、条件编译和重复引入同一文件不属于自动展开范围。

行内和分块视图按原文顺序重排。正文和目录使用同一套章节号。删除的标题保留原稿编号，新增标题使用修订后编号。优先匹配两版 LaTeX 编译目录，无法匹配时按各自的源文顺序编号。带星号的标题不自动编号，编号变动不额外计入待审。

两栏共用插图、独立公式和表格，各自显示手稿中的图注和表注。插图以浅红、浅绿分块对照。普通文本单元格组成的简单 tabular 和简单公式可直接标出改动。常用公式通过内置 [KaTeX 0.19.1](scripts/vendor/KaTeX-LICENSE.txt) 和浏览器 MathML 离线排版。支持常见表格、算法和编译得到的交叉引用。多行公式按原稿和修订后稿各自的编译编号显示。`gather`、`align` 和 `alignat` 按行对应，`equation` 内的 `aligned` 共用一个编号。没有标签时，仅在原排版文字层的编号位置、总数及已知编号顺序均能核对时补齐，否则留空。复杂结构按完整对象对照。无法解析的公式以可展开的源码提示保留。自定义宏、条件编译和特殊排版以原排版为准。静态图片路径需位于手稿目录内。预览支持 PNG、JPEG 及 PDF 首页，需 Pillow 和 pypdfium2。裁切、多页 PDF 指定页和叠加标注请在原排版核对。

**放大插图**　点击任一栏的图片，或用 Tab 选中后按 Enter。用滚轮或加减按钮缩放，拖动查看细节，按 Esc 或点图外空白关闭。查看图片修订时可点“修订详情”进行批准。原排版中点击非文字区域可放大整页，文字仍可选中批注。插图预览长边最多 2800 像素，清晰度取决于源图。

**原排版** 默认进入差异稿。采用高分辨率无损页面和可选择的文字层，最长边上限为 4200 像素。顶部可选原稿、差异稿或修订后稿，每版均能选字批注和导出 PDF。原稿和修订后稿分别从本批起点和生成时的工作区编译。带入旧修订时，原稿位置显示同范围的对照稿。差异稿以红色删除线和绿色下划线标记正文，图、表、独立公式和算法按红色减号、绿色加号及底色对照。结构匹配时，简单表格中更改的单元格和简单公式中替换的数值、变量另有删除线和下划线。独立公式优先按内容配对，单改标签或注释时只显示一次。删除的公式用红色删除线，新增公式用绿色，不加下划线。多行对齐结构一致时只标改动的单元。单独删除的无标签 equation 不沿用新稿编号。公式环境和浮动体宜独立起行。复杂宏、跨页表格等请逐页核对两份清稿。差异稿的分页和编号可能随对照内容改变。

原排版固定在编译时。网页上的批准即时更新行内和分块视图。用 `build … --live --compile pdflatex` 重新生成时自动带入本轮已同步的批准。离线交接时可另加 `--state review-state.json`。已批准文字计入差异稿的对照文本，当前批次的起点保持不变。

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

项目记录位于 `.bilingual-paper-diff/<稿件标识>/<轮次标识>/review-state.json`，服务退出后仍可读取。相同稿件和轮次共享记录，缺少轮次标记的旧页按文件路径隔离。请勿用同一路径覆盖无轮次标记的其他稿件。独立 HTML 默认使用所在 Git 项目的审阅目录。项目外的独立 HTML 默认在同级 `.bilingual-paper-diff/` 保存反馈。要使用指定手稿的项目目录，在 `serve` 和 `read` 时均加 `--manuscript /project/main.tex`。每次保存按条目合并，保留删除与撤销标记。读取时跳过 `deleted: true`，批准仅认 `yes: true`。不会将批注自动写入手稿或上传到 Git。

**隐私**　HTML 内含手稿源文、注释和已删除的内容。切换视图不清除这些信息。审阅稿、起点和记录均应私存。仅编译可信模板，关闭 shell escape 无法隔离全部 TeX 行为。

## English quick start

Review data lives under `.bilingual-paper-diff/` at the Git worktree root. The private directory is ignored by Git. Keep it out of public archives and preserve it when cleaning ignored files. The local service retires unlisted batch pages after successful publication and keeps comments and decisions.

Run `python3 scripts/manuscript.py start /project/main.tex` **before editing**. After each batch, run `python3 scripts/manuscript.py build /project/main.tex --live` and open the private loopback URL. On macOS, run `python3 scripts/gateway.py install /project/main.tex` once per project for on-demand activation. Retrieve the same URL with `python3 scripts/review.py link /project/main.tex` and read feedback with `python3 scripts/review.py read /project/main.tex`. Use `python3 scripts/gateway.py uninstall /project/main.tex` to unregister that project. Without this service, use `read /path/to/review.html` and restart the temporary server with `serve /path/to/review.html` after 12 idle hours. Before each new round or batch, run `status /project/main.tex` and ask whether the previous review is complete. Use `start /project/main.tex --next --reviewed yes` for fresh changes only, `always` to remember this choice for the manuscript, or `no` to also carry forward edits the user has not addressed. Use `status … --list` and repeat `--named ID` for additional feedback outside the page. Python 3.9+ and Git suffice for the source view. For trusted projects, add `--compile pdflatex` to compile the original, redline and revised versions with latexmk, latexdiff, ulem, pypdfium2 and Pillow. Matching edits in both languages share a single navigation stop. Both columns show the same figures, tables and display equations. The typeset redline pairs changed objects and marks edited cells and symbols in simple cases. Rebuilding automatically applies synced approvals to the typeset redline.

Read the full paper or filter to pending passages. Switch between inline and stacked edits. Select text to comment, click a change to approve it, and use **导出 PDF** to print the current view to PDF. The local link saves notes and decisions to a private file. Opening the standalone HTML directly uses browser storage only. Export the record for offline handoff or a different machine. Both the HTML and the local round data contain private manuscript text.

[MIT License](LICENSE)
