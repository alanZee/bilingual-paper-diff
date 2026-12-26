#!/usr/bin/env python3
"""保留正文上下文的双语审阅稿。默认离线 HTML，PDF 可选。"""
import argparse
import base64
import hashlib
import difflib
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import graphics
import objects
import pairing

# 数值连同符号、指数整体比较。英文按词、汉字按字比较，保留空白和标点。
TOKEN = re.compile(
    r"(?<!\\)\$(?!\$)(?:\\.|[^$\\])+\$|\\\(.*?\\\)|\\(?:cite[a-z]*|eqref|ref|url|label|hyperref|href|autoref|emph|textbf|textit|textsc|texttt)(?:\[[^\]]*\])*\{[^{}]*\}(?:\{[^{}]*\})?|"
    r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+−-]?\d+)?"
    r"|[a-zA-ZÀ-ÖØ-öø-ÿ]+(?:[’'][a-zA-Z]+)*|\s+|.", re.DOTALL
)
esc = html.escape


def graphic_id(anchor):
    return hashlib.sha256((anchor + "graphic").encode()).hexdigest()[:32]


def diff(old, new, whole=False, anchor=None, approvals=None, changes=None):
    """保留原文与修订文的所有字符。隐藏 ins 或 del 分别恢复两种版本。"""
    if old == new:
        return old if approvals is not None else esc(old)
    a, b = objects.table_parts(old), objects.table_parts(new)
    if a and b and a[::2] == b[::2] and not whole:
        # 一格一处，数字重复时仍在原位置成对显示。
        ops = (("equal" if x==y else "replace",i,i+1,i,i+1)
               for i,(x,y) in enumerate(zip(a,b)))
    else:
        # Keep a complex environment valid on both sides of the comparison.
        whole = whole or bool(a or b) or any(
            objects.TABLE.fullmatch(t.strip()) or
            re.match(r"^(?:\\begin\{|\$\$|\\\[)",t.strip()) and objects.readable(esc(t))==esc(t)
            for t in (old,new))
        a, b = ([old], [new]) if whole else (TOKEN.findall(old), TOKEN.findall(new))
        ops = difflib.SequenceMatcher(str.isspace, a, b, autojunk=False).get_opcodes()
    result = []
    for tag, i, j, k, m in ops:
        left, right = esc("".join(a[i:j])), esc("".join(b[k:m]))
        if tag == "equal":
            result.append(html.unescape(left) if approvals is not None else left)
        else:
            attrs = ""
            if anchor:
                # 同一原文位置的一对增删共用一个批准键，其他位置的相同措辞独立。
                key = json.dumps([anchor, i, j, left, right], ensure_ascii=False)
                edit_id = hashlib.sha256(key.encode()).hexdigest()[:32]
                if changes is not None:
                    sentence = len(pairing.SENTENCE.findall("".join(a[:i])))
                    changes.append((edit_id,html.unescape(left),html.unescape(right),sentence))
                if approvals is not None:
                    result.append(html.unescape(right if edit_id in approvals else left))
                    continue
                attrs = ' data-edit="' + edit_id + '"'
            if left:
                result.append(f"<del{attrs}>{left}</del>")
            if right:
                result.append(f"<ins{attrs}>{right}</ins>")
    return "".join(result)


def required(obj, key):
    value = obj.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} 须为非空文本")
    return esc(value)


def fields(obj, allowed):
    if not isinstance(obj, dict):
        raise ValueError("应为 JSON 对象")
    extra = set(obj) - set(allowed.split())
    if extra:
        raise ValueError("未知字段 " + ", ".join(sorted(extra)))


def passage(old, new, whole=False, anchor=None, edits=None, math=False):
    """一份差分供两种标记共用。原稿和清稿沿用行内版本的原始文本。"""
    fmt = objects.readable if math and not any(
        objects.TABLE.fullmatch(x.strip()) and not objects.cells(x) for x in (old,new)) else str
    if old == new:
        return fmt(esc(old))
    changes = diff(old, new, whole, anchor, changes=edits)
    if not old or not new:
        return fmt(changes)
    # 文字在 diff 中已经转义，只有函数产生的 ins/del 是实际标签。
    before = re.sub(r"<ins\b[^>]*>.*?</ins>", "", changes, flags=re.S)
    after = re.sub(r"<del\b[^>]*>.*?</del>", "", changes, flags=re.S)
    return (f'<span class="inline">{fmt(changes)}</span>'
            f'<span class="split"><span class="before">{fmt(before)}</span>'
            f'<span class="after">{fmt(after)}</span></span>')


TAGS = {"title": "h1", "heading": "h2", "subheading": "h3", "text": "p",
        "abstract": "p", "caption": "p", "equation": "div", "byline": "p"}


def row_markup(row, seen, source=None, info=None):
    fields(row, "label en zh kind whole note pictures")
    label = required(row, "label")
    if label in seen:
        raise ValueError("段落定位重复")
    seen.add(label)
    kind = row.get("kind", "text")
    if not isinstance(kind, str) or kind not in TAGS:
        raise ValueError("未知 kind")
    whole = row.get("whole", False)
    if not isinstance(whole, bool):
        raise ValueError("whole 须为布尔值")
    for key in ("en", "zh"):
        pair = row.get(key)
        if not isinstance(pair, list) or len(pair) != 2 or not all(
            isinstance(t, str) and (t == "" or t.strip()) for t in pair
        ):
            raise ValueError(f"{key} 需要 [旧文, 新文]，仅整段增删时一端可为 \"\"")
    en, zh = row["en"], row["zh"]
    if source is None and (not any(en) or list(map(bool, en)) != list(map(bool, zh))):
        raise ValueError("英汉缺文或增删方向不一致")
    note = required(row, "note") if "note" in row else ""
    result = {}
    edits = {"en":[], "zh":[]}
    for lang, (old, new) in (("en", en), ("zh", zh)):
        if lang == "zh" and not any(zh) and (kind=="equation" or row.get("pictures")):
            if not row.get("pictures"):
                result["zh"] = result["en"]
                continue
            # 大图只嵌入一次。浏览器复制原栏的图，共用同一批准键。
            result["zh"] = (f'<{TAGS[kind]} class="unit mirror" data-key="{len(seen)}" '
                            f'title="{label}"></{TAGS[kind]}>')
            continue
        state = "added" if not old else "removed" if not new else (
            "same" if old == new and not note else "changed")
        anchor = source if source is not None else [label, old]
        text = passage(old, new, whole=whole, anchor=[anchor, lang],
                       edits=edits[lang], math=kind=="equation")
        picture_row = source is not None and lang == "en" and row.get("pictures")
        if picture_row and not whole and (widths := graphics.width_change(old,new)):
            text = graphics.resized(widths, edits[lang][0][0], row["pictures"][1][0])
        elif picture_row:
            def picture(side, label, code):
                if not code:
                    return ""
                imgs = "".join(f'<img class="graphic-preview" src="{esc(url)}" alt="{label}">' for url in side if url)
                if not imgs:
                    imgs = "图片预览不可用"
                return f'<span class="graphic-label">{label}</span>'+imgs
            edits[lang].clear()
            a,b = row["pictures"]
            key = graphic_id(source)
            left = f'<del data-edit="{key}">'+picture(a,"原图",old)+'</del>' if old else ""
            right = f'<ins data-edit="{key}">'+picture(b,"修订图",new)+'</ins>' if new else ""
            text = '<span class="graphic-pair">'+left+right+'</span>'
            if old and new:
                state = "changed"
            if not whole and old == new:
                text = "".join(f'<img class="graphic-preview" src="{esc(url)}" alt="插图">' for url in b if url) or "图片预览不可用"
                state = "same"
        if not old and not new:
            state = 'same empty'
        elif not text.strip():
            state = "same"
        hint = f"<small>{note}</small>" if note and lang == "zh" else ""
        tag = TAGS[kind]
        result[lang] = (f'<{tag} class="unit {kind} {state}" data-key="{len(seen)}" '
                        f'title="{label}">{text}{hint}</{tag}>')
    if info is not None:
        pairing.link(edits,info)
    return result


def metadata(data, source):
    fields(data, "version title before after translation " + source)
    if type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("需要 version 1")
    title, before, after, translation = (
        required(data, key) for key in ("title", "before", "after", "translation")
    )
    if before == after:
        raise ValueError("请区分两个版本的名称")
    return title, before, after, translation


def buttons(group, options, selected):
    return "".join(
        f'<input type="radio" name="{group}" id="{key}"'
        + (" checked" if key == selected else "")
        + f'><label for="{key}">{name}</label>' for key, name in options
    )


def shell(data, body, view, modes, native=False, info=None, extra=""):
    title, before, after, translation = metadata(data, "pages" if native else "rows")
    original = "对照稿" if info and "reviewPatch" in info else "原稿"
    names = {"old": original, "inline": "行内修订", "block": "分块对照", "new": "修订后"}
    views = buttons("view", [(k, name) for k, name in names.items() if k in modes], view)
    languages = buttons("lang", [("both", "双语"), ("english", "EN"), ("chinese", "中文")], "both")
    style = Path(__file__).with_name("review.css").read_text(encoding="utf-8")
    script = Path(__file__).with_name("review.js").read_text(encoding="utf-8")
    info = dict(info or {})
    info.setdefault("project", hashlib.sha256(title.encode()).hexdigest()[:24])
    settings = json.dumps(info, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e")
    style += "\n" + Path(__file__).with_name("desk.css").read_text(encoding="utf-8")
    script = Path(__file__).with_name("desk.js").read_text(encoding="utf-8") + "\n" + script
    if info.get("git") and any(name.endswith(".tex") for name in info.get("sources",{})):
        style += "\n" + Path(__file__).with_name("math.css").read_text(encoding="utf-8")
        style += graphics.SIZE_STYLE
        vendor = Path(__file__).with_name("vendor")
        library = (vendor/"katex.min.js").read_text(encoding="utf-8")
        license = (vendor/"KaTeX-LICENSE.txt").read_text(encoding="utf-8")
        tex = Path(__file__).with_name("reading.js").read_text(encoding="utf-8")
        script = "/* KaTeX 0.19.1\n"+license+"*/\n"+library+"\n;\n"+tex+"\n"+script
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    layout = "原版页面" if native else "正文重排"
    if info.get("git"):
        layout = "手稿源文"
    proofs = ''
    if info.get("facsimile"):
        views += buttons("view", [("pages", "原排版")], view)
        options = buttons("proof", [("proofOld",original),("proofDiff","差异稿"),("proofNew","修订后稿")], "proofDiff")
        proofs = '<div class="group proofs" role="group" aria-label="原排版版本">'+options+'</div>'
    if info.get('single'):
        languages = '<input type="radio" name="lang" id="english" checked>'

    nav = "页" if native else "处改动"
    return f"""<!doctype html>
<html lang="zh-Hans">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'sha256-{digest}'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · 修订审阅稿</title>
<style>{style}</style>
</head>
<body class="{'native' if native else 'reflow'}">
<header>
<nav aria-label="审阅选项">
  <strong>{before} <span>→</span> {after}</strong>
  <div class="group" role="group" aria-label="稿件视图">{views}</div>
  {proofs}<div class="group" role="group" aria-label="语言">{languages}</div>
  <div class="jump"><button id="prev" aria-label="上一{nav}" title="上一{nav}">↑</button>
  <output id="position" title="当前视图中的位置及总数" aria-live="polite" aria-atomic="true"></output>
  <button id="next" aria-label="下一{nav}" title="下一{nav}">↓</button></div>
  <button id="printProof">导出 PDF</button>
</nav>
<div id="desk">
  <button id="contents" aria-expanded="true" aria-controls="toc">目录</button>
  <div class="group filter" role="group" aria-label="展示范围">
    <button id="all" aria-pressed="true">全文</button><button id="only" aria-pressed="false">仅看修订处</button>
  </div>
  <button id="edits">待审</button><button id="notes">批注</button>
  <button id="createNote">添加批注</button>
  <span id="status" role="status"></span>
  <button id="history">审阅记录</button>
</div>
</header>
<div id="noteNotice" role="status" aria-atomic="true"></div>
<div id="undoNotice" role="status" hidden>批注已删除<button id="undoDelete">撤销</button></div>
<aside id="panel" aria-label="审阅详情" hidden></aside>
<div class="reader">
<aside id="toc" aria-label="稿件目录"></aside>
<main>{body}{extra}<p id="none" hidden>没有待审修改。</p></main>
</div>
<footer>{layout}　·　中文来源　{translation}</footer>
<script type="application/json" id="settings">{settings}</script>\n<script>{script}</script>
</body>
</html>
"""


def document(data, view="inline", anchors=None, info=None, extra=""):
    title = metadata(data, "rows")[0]
    rows = data.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("缺少 rows 或列表为空")
    markup, seen = [], set()
    info = dict(info or {})
    for i, row in enumerate(rows, 1):
        try:
            markup.append(row_markup(row, seen, None if anchors is None else anchors[i-1], info))
        except ValueError as e:
            raise ValueError(f"第 {i} 项 · {e}") from e
    if anchors is None and not any(row.get("kind") == "title" for row in rows):
        # 兼容旧输入，标题可写成“英文 · 中文”。
        parts = title.split(" · ", 1)
        markup.insert(0, {lang: f'<h1 class="unit title same">{text}</h1>'
                          for lang, text in (("en", parts[0]), ("zh", parts[-1]))})
    papers = []
    for lang in ("en", "zh"):
        content = "".join(item[lang] for item in markup)
        papers.append(f'<article lang="{lang}" class="paper {lang}">{content}</article>')
    return shell(data, f'<div class="spread" style="--units:{len(markup)}">' + "".join(papers) + '</div>',
                 view, ("old", "inline", "block", "new"), info=info, extra=extra)


def browser(explicit):
    if explicit:
        found = shutil.which(explicit)
        if not found:
            raise ValueError("--browser 需要可执行文件的路径")
        return found
    paths = ["google-chrome", "chromium", "chromium-browser", "google-chrome-stable",
             "microsoft-edge", "msedge", "chrome"]
    for name in ("Google Chrome", "Chromium", "Microsoft Edge"):
        paths.append(f"/Applications/{name}.app/Contents/MacOS/{name}")
    for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if os.environ.get(key):
            for exe in ("Google/Chrome/Application/chrome.exe", "Microsoft/Edge/Application/msedge.exe"):
                paths.append(str(Path(os.environ[key]) / exe))
    for path in paths:
        found = shutil.which(path)
        if found:
            return found
    raise ValueError("未找到 Chromium 系浏览器。用 --browser 指定路径，或用 --format html 后在本地打印。")


def pdf_bytes(page, executable):
    with tempfile.TemporaryDirectory() as folder:
        directory = Path(folder).resolve()
        source = directory / "proof.html"
        pdf = directory / "proof.pdf"
        source.write_text(page, encoding="utf-8")
        cmd = [
            browser(executable), "--headless", "--disable-background-networking",
            "--disable-extensions", "--no-first-run", "--no-default-browser-check",
            f"--user-data-dir={directory / 'profile'}", "--no-pdf-header-footer",
            f"--print-to-pdf={pdf}", source.as_uri(),
        ]
        proc = subprocess.run(cmd, capture_output=True, timeout=90)
        content = pdf.read_bytes() if pdf.exists() else b""
        if proc.returncode or not content.startswith(b"%PDF-") or not content.rstrip().endswith(b"%%EOF"):
            raise ValueError("浏览器打印失败。检查本地浏览器权限，或改用 --format html 手工打印。")
        return content


def unique_keys(items):
    result = {}
    for k, value in items:
        if k in result:
            raise ValueError(f"JSON 键重复 · {k}")
        result[k] = value
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="双语文稿或原版页面清单，UTF-8 JSON")
    parser.add_argument("--out", required=True, help="输出路径前缀，不带扩展名")
    parser.add_argument("--format", choices=("pdf", "html", "both"), default="html")
    parser.add_argument("--view", choices=("inline", "block"), default="inline",
                        help="HTML 初始视图与导出 PDF 使用的修订方式")
    parser.add_argument("--browser", help="Chrome、Chromium 或 Edge 的可执行文件路径")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8-sig"), object_pairs_hook=unique_keys)
        formats = ("html", "pdf") if args.format == "both" else (args.format,)
        targets = {ext: Path(f"{args.out}.{ext}") for ext in formats}
        for target in targets.values():
            if target.exists() or target.is_symlink():
                raise ValueError(f"{target} 已存在，请更换输出前缀")
        content = {}
        if isinstance(data, dict) and "pages" in data:
            from pages import native
            metadata(data, "pages")
            content = native(data, args.input.parent, args.view, formats, shell)
        else:
            page = document(data, args.view)
            if "html" in formats:
                content["html"] = page.encode("utf-8")
            if "pdf" in formats:
                content["pdf"] = pdf_bytes(page, args.browser)
        for ext, target in targets.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(content[ext])
            print(target)
    except (ValueError, OSError, subprocess.TimeoutExpired) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
