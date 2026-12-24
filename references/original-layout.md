# 原版页面

这里说明已有预标记 PDF 的兼容流程。直接从 Git 手稿生成时，按 [SKILL.md](../SKILL.md) 运行 `build --compile`，自动生成可切换的原稿、差异稿和修订后稿，无需手工标记。静态 PDF 可选字批注和打印，缺少可供批准和筛选的源码差异。

## 在原稿中标记

在隔离的工作副本中使用原有排版环境。渲染器接收的是**已经标出改动的页面**。两份清稿本身不能直接充当行内稿与分块稿。代理先比对源文，再为同一组改动排出英文和中文两个语言版本。工作副本生成的中间 PDF 用于保持版式，即使用户只要网页也不必交付这些中间文件。

- **LaTeX**　保留文档类、宏、原图、公式与参考文献，按原始文件结构在副本标记变化。只编译可信内容，关闭 shell escape。按原构建流程解析交叉引用。中文用已验证的 CJK 字体和相同版心。标记方法见下文和[可编译示例](../examples/paper.tex)。示例文档类仅供演示。
- **Word**　保留副本的样式、分节、图表和页眉页脚。为行内删除和新增分别设置浅红底红色删除线、浅绿底绿色下划线。分块时用浅红和浅绿段落底纹、左侧 − / + 和较深的变词底纹。用可信的排版工具导出，检查修订已印入正文，避免侧栏气泡或仅存于批注层。
- **公式与表格**　不要把引用、环境边界、跨单元格内容塞入删除线命令。简单变更标记对应符号或单元格。复杂替换在原位置分别排两版，旧式加红色贯穿线，新式用绿色。旧版本勿重复执行标签、脚注、计数器或文献登记。绘图替换保留图号、图注和上下文，明确对应版本。
- **分页**　增加标记或并排改段会改变换行和浮动体位置。尽量使英汉对应章节、图表同页，并按内容核对。已有清稿的原始页可另供 `old` 和 `new`。不得把从 PDF 抽取的散段重排称为原版页。

## 在 XeLaTeX 副本上复用标记

将 [review-marks.tex](../scripts/review-marks.tex) 复制到临时副本中。使用 XeLaTeX、xeCJK、xeCJKfntef、xcolor 和 tcolorbox。先在导言区定义 `\ReviewMode` 再载入标记。0 为原稿，1 为行内，2 为分块，3 为修订后。两个语言版本各用同一套标记编译。网页和 PDF 沿用这些页面上的底色与文字，封装时不再给页面着色。

```tex
% Preamble
\def\ReviewMode{2}
\input{review-marks.tex}

% Body
\ReviewParagraph{We sampled every \ReviewEdit{30}{15} minutes.
The study covered \ReviewEdit{six}{five} sites.}
The sensors were calibrated before use.
```

示例的前两句属于同一自然段，两个变动合用一对新旧块。第三句另起一段，仅出现一次。未改处不套标记。单侧改词保留空参数，如 `\ReviewEdit{}{new}`。整段删除或新增用 `\ReviewRemoved{...}`、`\ReviewAdded{...}`。只在普通文本上使用这些宏，避免重复执行计数器、引用或浮动体命令。单个词组高亮不可跨行，长改动按短语断开，逐页核查有无文字溢出。

## 页面清单

清单和本地 PDF 放在同一私有目录，可使用清单目录内的相对路径。示例中分块英文有一页额外内容。

```json
{
  "version": 1,
  "title": "An example paper",
  "before": "Draft 1",
  "after": "Draft 2",
  "translation": "作者译文",
  "pages": {
    "inline": {"en": "inline-en.pdf", "zh": "inline-zh.pdf"},
    "block": {"en": "block-en.pdf", "zh": "block-zh.pdf", "pairs": [[1,1],[2,null],[3,2]]}
  }
}
```

两种标记必备。可选的 `old` 与 `new` 也使用同样的结构。每种视图独立配页，页数相同且内容对应时默认依序配对。页数不同时必须给出 `pairs`，按文件页序从 1 起，每页须恰好出现一次。多出的一页在另一侧留空，用 `null` 标明。不同视图按页序定位，若重新分页，切换后核对所在段落。

## 输出与限制

Python 3.9 或更新版本。原版 HTML 使用本机 `pypdfium2` 和 `Pillow`，原版 PDF 使用 `pypdf`。三者可在独立虚拟环境安装。

```bash
python3 -m pip install "pypdfium2>=5" Pillow "pypdf>=5"
python3 scripts/render.py pages.json --out output/review
python3 scripts/render.py pages.json --out output/print --view block --format pdf
```

HTML 内嵌高清页面图像，无外部资源，对可提取的文字叠加选区层，供复制和批注。扫描图、旋转页或缺失字形可能无法选取。长文和复杂图件会增加文件大小。需要可检索文本时优先另导出原版 PDF。它按原尺寸直接拼合选定视图的左右页面，保留源页可选文本和矢量内容，省略交互链接及批注。检查有意义的修订已实际印在页面上。页面本身是扫描图时，拼合不会增加文本层。
