"""把原模板排好的各个版本装入离线阅读器，按需拼接双语 PDF。"""
import base64
import html
from io import BytesIO
from pathlib import Path


def source(root, filename):
    if not isinstance(filename, str) or Path(filename).is_absolute():
        raise ValueError("原版页面需要相对路径")
    path = (root / filename).resolve()
    if (not path.is_relative_to(root.resolve()) or path.suffix.lower() != ".pdf"
            or not path.is_file()):
        raise ValueError("只接受清单目录内的本地 PDF")
    return path


def page_pairs(pairs, left, right):
    if min(left, right) < 1:
        raise ValueError("PDF 不能为空")
    if pairs is None and left == right:
        return [[i, i] for i in range(1, left + 1)]
    if not isinstance(pairs, list):
        raise ValueError("英汉页数不同时须给出 pairs 指定对应页")
    seen = [0, 0]
    for pair in pairs:
        if not isinstance(pair, list) or len(pair) != 2 or pair == [None, None]:
            raise ValueError("每组应包含两个页码，允许一侧为 null")
        for col, number in enumerate(pair):
            if number is not None:
                seen[col] += 1
                if type(number) is not int or number != seen[col]:
                    raise ValueError("页码须从 1 开始且连续，不能漏页、重排或重复")
    if seen != [left, right]:
        raise ValueError("配对的页数与 PDF 不符")
    return pairs


def text_layer(page, lang, n):
    """以源 PDF 文本和字框生成可选择的文字层。旋转、扫描页不猜测。"""
    if page.get_rotation():
        return ""
    text = page.get_textpage()
    w, h = page.get_size()
    lines, run = [], []

    def flush():
        if not run:
            return
        x, y = min(r[0] for r in run), min(r[1] for r in run)
        right, top = max(r[2] for r in run), max(r[3] for r in run)
        value = "".join(r[4] for r in run)
        if value.strip() and right > x and top > y:
            lines.append(f'<span style="left:{100*x/w:.4f}%;top:{100*(h-top)/h:.4f}%;'
                         f'width:{100*(right-x)/w:.4f}%;height:{100*(top-y)/h:.4f}%">'
                         f'{html.escape(value)}</span>')
        run.clear()

    chars = text.get_text_range()
    count = text.count_chars()
    for i in range(count):
        c = chars[i] if len(chars) == count else text.get_text_range(i, 1)
        if c in ("\n", "\r"):
            flush()
            continue
        if c.isspace() and run:
            run.append((*run[-1][:4], c))
            continue
        a, b, x, y = text.get_charbox(i)
        if run and (a < run[-1][0]-2 or a-run[-1][2]>10 or len(run)>48):
            flush()
        if c.strip():
            run.append((a,b,x,y,c))
    flush()
    text.close()
    return (f'<div class="page-text {lang}" title="第 {n} 页">' + "".join(lines) + '</div>') if lines else ""


def image_page(page, lang, name, n, scale=2.5):
    bitmap = page.render(scale=min(scale, 4200 / max(page.get_size())))
    buf = BytesIO()
    from PIL import features
    fmt = "WEBP" if scale >= 4 and features.check("webp") else "PNG"
    bitmap.to_pil().save(buf, format=fmt, lossless=True, method=1, compress_level=2)
    encoded = base64.b64encode(buf.getvalue()).decode("ascii")
    layer = text_layer(page, lang, n)
    img = (f'<div class="page-wrap {lang}"><img class="facsimile {lang}" alt="{name}第 {n} 页" '
           f'width="{bitmap.width}" height="{bitmap.height}" loading="lazy" draggable="false" '
           f'src="data:image/{fmt.lower()};base64,{encoded}">{layer}</div>')
    bitmap.close()
    return img


def html_pages(mode, files, pairs):
    try:
        import pypdfium2 as pdfium
        import PIL.Image
    except ImportError as e:
        raise ValueError("原版 HTML 需要 pypdfium2 和 Pillow") from e
    from contextlib import ExitStack
    parts = [f'<section class="source {mode}">']
    with ExitStack() as stack:
        docs = [stack.enter_context(pdfium.PdfDocument(str(f))) for f in files]
        for i, pair in enumerate(page_pairs(pairs, len(docs[0]), len(docs[1])), 1):
            parts.append(f'<div class="spread unit" data-key="{i}">')
            for doc, lang, name, n in zip(docs, ("en", "zh"), ("英文", "中文"), pair):
                if n is None:
                    parts.append(f'<div class="{lang} blank"></div>')
                    continue
                page = doc[n - 1]
                parts.append(image_page(page, lang, name, n))
                page.close()
            parts.append('</div>')
    return "".join(parts) + "</section>"


def paired_pdf(files, pairs):
    try:
        from pypdf import PdfReader, PdfWriter
    except ImportError as e:
        raise ValueError("拼接原版 PDF 需要 pypdf") from e
    docs = [PdfReader(str(f)) for f in files]
    layout = page_pairs(pairs, len(docs[0].pages), len(docs[1].pages))
    for doc in docs:
        for page in doc.pages:
            if page.rotation:
                page.transfer_rotation_to_content()
            # 只合并印刷内容，不携带可交互的批注或链接。
            page.pop("/Annots", None)
    widths = [max(float(p.cropbox.width) for p in d.pages) for d in docs]
    height = max(float(p.cropbox.height) for d in docs for p in d.pages)
    writer = PdfWriter()
    for pair in layout:
        sheet = writer.add_blank_page(width=sum(widths) + 12, height=height)
        for doc, n, x in zip(docs, pair, (0, widths[0] + 12)):
            if n is not None:
                p = doc.pages[n - 1]
                sheet.merge_translated_page(p, x - float(p.cropbox.left),
                                             height - float(p.cropbox.top))
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def native(data, root, view, formats, shell):
    pages = data["pages"]
    if not isinstance(pages, dict) or not {"inline", "block"} <= set(pages) <= {
            "inline", "block", "old", "new"}:
        raise ValueError("pages 需要 inline、block 两种审阅稿，另可提供 old、new")
    content, parts = {}, []
    for mode, item in pages.items():
        if not isinstance(item, dict) or not {"en", "zh"} <= set(item) <= {"en", "zh", "pairs"}:
            raise ValueError(f"{mode} 需要 en、zh 两个文件，可选 pairs")
        files = [source(root, item[k]) for k in ("en", "zh")]
        try:
            if "html" in formats:
                parts.append(html_pages(mode, files, item.get("pairs")))
            if "pdf" in formats and mode == view:
                content["pdf"] = paired_pdf(files, item.get("pairs"))
        except Exception as exc:
            raise ValueError(f"{mode} 读取或合并失败 · {exc}") from exc
    if "html" in formats:
        content["html"] = shell(data, "".join(parts), view, pages, native=True).encode("utf-8")
    return content
