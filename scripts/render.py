#!/usr/bin/env python3
"""从对齐的英汉稿件生成修订审阅稿。HTML 仅用标准库，PDF 调用本机浏览器。"""
import argparse
import difflib
import html
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

# 数值连同符号、指数整体比较。英文按词、汉字按字比较，保留空白和标点。
TOKEN = re.compile(
    r"[+−-]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][+−-]?\d+)?"
    r"|[a-zA-ZÀ-ÖØ-öø-ÿ]+(?:[’'][a-zA-Z]+)*|\s+|.", re.DOTALL
)
esc = html.escape


def diff(old, new, whole=False):
    """保留原文与修订文的所有字符。隐藏 ins 或 del 分别恢复两种版本。"""
    if old == new:
        return esc(old)
    a, b = ([old], [new]) if whole else (TOKEN.findall(old), TOKEN.findall(new))
    matcher = difflib.SequenceMatcher(str.isspace, a, b, autojunk=False)
    result = []
    for tag, i, j, k, m in matcher.get_opcodes():
        left, right = esc("".join(a[i:j])), esc("".join(b[k:m]))
        if tag == "equal":
            result.append(left)
        else:
            if left:
                result.append(f"<del>{left}</del>")
            if right:
                result.append(f"<ins>{right}</ins>")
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


def row_markup(row, seen):
    fields(row, "label en zh kind whole note")
    label = required(row, "label")
    if label in seen:
        raise ValueError("段落定位重复")
    seen.add(label)
    kind = row.get("kind", "text")
    if kind not in ("text", "caption", "heading", "equation"):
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
    if not any(en) or list(map(bool, en)) != list(map(bool, zh)):
        raise ValueError("英汉缺文或增删方向不一致")
    note = required(row, "note") if "note" in row else ""
    state = "added" if not en[0] else "removed" if not en[1] else (
        "same" if en[0] == en[1] and zh[0] == zh[1] and not note else "changed"
    )
    layout = " block" if whole or kind == "equation" else ""
    columns = []
    for lang, pair in (("en", en), ("zh-Hans", zh)):
        text = diff(*pair, whole=whole or kind == "equation")
        hint = f"<small>{note}</small>" if note and lang == "zh-Hans" else ""
        columns.append(f'<td lang="{lang}"><div>{text}</div>{hint}</td>')
    return f'<tr class="{kind} {state}{layout}"><th scope="row">{label}</th>{"".join(columns)}</tr>'


def document(data):
    fields(data, "version title before after translation rows")
    if type(data.get("version")) is not int or data["version"] != 1:
        raise ValueError("需要 version 1")
    title, before, after, translation = (
        required(data, key) for key in ("title", "before", "after", "translation")
    )
    if before == after:
        raise ValueError("请区分两个版本的名称")
    rows = data.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("缺少 rows 或列表为空")
    markup, seen = [], set()
    for i, row in enumerate(rows, 1):
        try:
            markup.append(row_markup(row, seen))
        except ValueError as e:
            raise ValueError(f"第 {i} 行 · {e}") from e
    style = Path(__file__).with_name("review.css").read_text(encoding="utf-8")
    return f"""<!doctype html>
<html lang="zh-Hans">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} · 修订审阅稿</title>
<style>{style}</style>
</head>
<body>
<main>
<header>
  <div class="mast"><strong>修订审阅稿 <span lang="en">REVISION PROOF</span></strong>
    <div class="key"><del>删除</del><ins>新增</ins>保留</div>
  </div>
  <h1>{title}</h1>
  <div class="meta"><b>{before}</b> → <b>{after}</b><span>中文来源　{translation}</span></div>
</header>
<nav aria-label="阅读选项">
  <input id="diff" type="radio" name="view" checked><label for="diff">修订标记</label>
  <input id="old" type="radio" name="view"><label for="old">原稿</label>
  <input id="new" type="radio" name="view"><label for="new">修订后</label>
  <input id="only" type="checkbox"><label for="only">仅看改动</label>
</nav>
<table aria-label="英汉逐段对照">
<colgroup><col class="index"><col><col></colgroup>
<thead><tr><th scope="col">位置</th><th scope="col" lang="en">English</th><th scope="col">中文</th></tr></thead>
<tbody>{"".join(markup)}</tbody>
</table>
</main>
</body>
</html>
"""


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
    parser.add_argument("input", type=Path, help="对齐的 UTF-8 JSON")
    parser.add_argument("--out", required=True, help="输出路径前缀，不带扩展名")
    parser.add_argument("--format", choices=("pdf", "html", "both"), default="pdf")
    parser.add_argument("--browser", help="Chrome、Chromium 或 Edge 的可执行文件路径")
    args = parser.parse_args()
    try:
        page = document(json.loads(args.input.read_text(encoding="utf-8-sig"),
                                   object_pairs_hook=unique_keys))
        formats = ("html", "pdf") if args.format == "both" else (args.format,)
        targets = {ext: Path(f"{args.out}.{ext}") for ext in formats}
        for target in targets.values():
            if target.exists() or target.is_symlink():
                raise ValueError(f"{target} 已存在，请更换输出前缀")
        content = {"html": page.encode("utf-8")}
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
