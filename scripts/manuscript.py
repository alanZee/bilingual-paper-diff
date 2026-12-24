#!/usr/bin/env python3
"""从本轮动笔前的工作区生成审阅稿。只读手稿，不修改 Git 索引。"""
import argparse
from dataclasses import dataclass
from datetime import datetime
from difflib import SequenceMatcher
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
import subprocess
import tempfile

import render
import graphics
from objects import DISPLAY, math_key
from review import launch, save, state_file
import gateway


def digest(value):
    return sha256(value.encode()).hexdigest()[:24]


def git(root, *args, codes=(0,)):
    proc = subprocess.run(["git", "--no-optional-locks", "-C", str(root), *args],
                          capture_output=True)
    if proc.returncode not in codes:
        raise ValueError(proc.stderr.decode(errors="replace")[:400])
    return proc.stdout.decode("utf-8")


INPUT = re.compile(r"\\(?:input|include)\s*\{([^{}]+)\}")
CHINESE = re.compile(r"^\s*%\s*中文\s*[:：]\s?(.*)$")
# 跳过明确的编辑提示和独立格式标记，不跨过被注释掉的正文。
EDITOR_NOTE = re.compile(
    r"^\s*%+\s*(?:(?:TODO|FIXME|NOTE)\b.*|\\(?:emph|textbf|textit|textsc|texttt)\{.*\}\s*)?$")
TITLE = re.compile(r"^\\(title|author|date|section|subsection|subsubsection|chapter|caption)\*?\{(.+)\}$")
ENV = re.compile(r"^\\begin\{(align(?:at)?\*?|displaymath|gather\*?|equation\*?|multline\*?|tabular\*?|tabularx|array|verbatim|algorithmic)\}")


def include(line):
    return INPUT.findall(re.split(r"(?<!\\)%", line, 1)[0])


def filename(name):
    if not name or any(x in name for x in ("\\", "#", "\0")) or Path(name).is_absolute() or ".." in Path(name).parts:
        raise ValueError("只读取手稿目录内的静态相对引用 · " + name)
    return Path(name if Path(name).suffix else name + ".tex").as_posix()


def collect(main, base=None):
    root, files = main.parent, {}
    prefix = git(root, "rev-parse", "--show-prefix").strip()

    def read(name, parents):
        if name in parents:
            raise ValueError("循环引用 · " + name)
        if name in files:
            return
        path = root / name
        if not path.resolve().is_relative_to(root):
            raise ValueError("引用超出手稿目录 · " + name)
        if base:
            revision = ("" if base == "index" else base) + ":" + prefix + name
            try:
                text = git(root, "show", revision)
            except ValueError as e:
                raise ValueError(f"{base} 中无法读取 {name}") from e
        else:
            text = path.read_bytes().decode("utf-8")
        files[name] = text
        if name.lower().endswith(".tex"):
            for line in text.splitlines():
                for target in include(line):
                    read(filename(target), parents + [name])
    read(main.name, [])
    return files


def patch(before, after):
    with tempfile.TemporaryDirectory() as d:
        for directory, contents in (("before", before), ("current", after)):
            for name, value in contents.items():
                if filename(name) != name:
                    raise ValueError("底稿中的文件名无效")
                p = Path(d, directory, name)
                p.parent.mkdir(exist_ok=True, parents=True)
                p.write_bytes(value.encode("utf-8"))
        return git(d, "-c", "core.quotePath=false", "diff", "--no-index", "--no-color",
                   "--no-ext-diff", "--no-textconv", "--", "before", "current", codes=(0, 1))


@dataclass
class Unit:
    file: str
    line: int
    raw: str
    en: str
    zh: str = ""
    kind: str = "text"
    role: str = "text"
    number: str = ""


LEVEL = {"chapter": 0, "section": 1, "subsection": 2, "subsubsection": 3}


def tex_content(line):
    """Strip comments while retaining escaped percent signs."""
    return re.sub(r"(?<!\\)((?:\\\\)*)%.*$", r"\1", line)


def parse(files, entry):
    """按实际引用顺序读取。排版命令和注释留在 Git 差异中。"""
    units = []
    visited = set()
    # Count each source independently, across included files and before alignment.
    counts = [0] * 4
    root, appendix = 1, False

    def visit(name):
        nonlocal root, appendix
        if name in visited:
            raise ValueError("不支持同一子文件在多个位置展开 · " + name)
        visited.add(name)
        tex = name.lower().endswith(".tex")
        lines = files[name].splitlines()
        begin = next((i for i,line in enumerate(lines) if line.strip().startswith("\\begin{document}")), -1)

        def after_notes(pos):
            while tex and pos < len(lines) and EDITOR_NOTE.match(lines[pos]):
                pos += 1
            return pos

        abstract = False
        i = 0
        while i < len(lines):
            start, line = i, lines[i].strip()
            i += 1
            if tex:
                line = tex_content(line).strip()
                if not line.startswith(r"\label"):
                    line = re.sub(r"\\label\{[^{}]*\}\s*$", "", line).rstrip()
            if not line:
                continue
            if tex and line == r"\appendix":
                counts[:] = [0] * 4
                appendix = True
                continue
            number = ""
            kind = role = "text"
            value = line
            if tex:
                line = re.sub(r"^(\\(?:chapter|(?:sub){0,2}section)\*?)\[[^\]]*\](?=\{)", r"\1", line)
            heading = TITLE.match(line) if tex else re.match(r"^(#{1,6})\s+(.+)$", line)
            env = ENV.match(line) if tex else None
            targets = include(line) if tex else []
            if heading:
                role, value = heading.groups()
                if role in LEVEL and not line.startswith("\\" + role + "*"):
                    level = LEVEL[role]
                    root = min(root, level)
                    counts[level] += 1
                    counts[level+1:] = [0] * (3-level)
                    parts = list(map(str, counts[root:level+1]))
                    if appendix and 1 <= counts[root] <= 26:
                        parts[0] = ("Appendix " if level == root else "") + chr(64 + counts[root])
                    number = ".".join(parts)
                kind = {"title": "title", "author": "byline", "date": "byline", "#": "title", "section": "heading", "chapter": "heading",
                        "##": "heading", "caption": "caption"}.get(role, "subheading")
            elif tex and re.match(r"^\\(?:author|address|affiliation|ead|cortext)(?:\[.*?\])?\{.*\}$", line):
                role, kind = "author", "byline"
                value = re.sub(r"^\\[A-Za-z]+(?:\[.*?\])?\{(.*)\}$", r"\1", line)
                value = re.sub(r"\\(?:corref|fnref)\{[^{}]*\}", "", value)
            elif tex and (para := re.fullmatch(r"\\(paragraph|subparagraph|section|subsection|subsubsection)\*?\{(.+)\}",line)):
                role,value = para.groups()
                kind = "heading" if role=="section" else "subheading"
            elif tex and line == r"\begin{abstract}":
                abstract = True
                role = "code"
            elif tex and line == r"\end{abstract}":
                abstract = False
                role = "code"
            elif tex and i-1 < begin:
                role = "preamble"
            elif tex and line.startswith((r"\[","$$")):
                end = r"\]" if line.startswith(r"\[") else "$$"
                role = "displaymath"
                while i < len(lines) and end not in (line[2:] if i==start+1 else tex_content(lines[i-1])):
                    i += 1
                value = "\n".join(tex_content(t).rstrip() for t in lines[start:i])
                kind = "equation"
            elif env:
                role = env[1]
                clean = (lambda t: t) if role == "verbatim" else tex_content
                while i < len(lines) and "\\end{" + role + "}" not in clean(lines[i-1]):
                    i += 1
                value = "\n".join(clean(t).rstrip() for t in lines[start:i])
                kind = "equation"
            elif tex and (targets or line.startswith(("%", "\\", "{\\", "}"))):
                role = "code"
            else:
                while i < len(lines):
                    nxt_pos = after_notes(i)
                    if nxt_pos == len(lines):
                        break
                    nxt = lines[nxt_pos].strip()
                    if not nxt or nxt.startswith(("%", "\\", "}", "#")) or (tex and include(nxt)):
                        break
                    i = nxt_pos + 1
                value = " ".join(tex_content(t).strip() if tex else t.strip()
                                 for t in lines[start:i] if not tex or not EDITOR_NOTE.match(t))
            if abstract and role == "text":
                kind = "abstract"
            zh = ""
            pos = after_notes(i)
            if pos < len(lines) and CHINESE.match(lines[pos]):
                i = pos
            while i < len(lines) and CHINESE.match(lines[i]):
                zh += ("\n" if zh else "") + CHINESE.match(lines[i])[1]
                i += 1
            raw = "\n".join(lines[start:i])
            if tex and role == "code" and not graphics.GRAPHIC.search(value):
                if value.startswith(r"\label{") and zh and units and units[-1].kind in {"heading","subheading","caption"} and not units[-1].zh:
                    units[-1].zh = zh
                    units[-1].raw += "\n"+raw
                    continue
                if re.match(r"^\\(?:noindent|textbf|textit|emph|cite\w*|eqref|ref|url|href|item|footnote|textsc|texttt|textsuperscript|textsubscript)\b|^\\\(",value):
                    role="text"
                elif not zh and (re.match(r"^(?:\\(?:label|begin|end|centering|put|vspace|hspace|setcounter|setlength|input|include|bibliography|bibliographystyle|renewcommand|newcommand|usepackage|documentclass|node|draw|hfill|par|medskip|small|begingroup|endgroup|appendix|clearpage|newpage|nolinenumbers|linenumbers|maketitle|hypersetup|captionsetup|modulolinenumbers|endinput|toprule|midrule|bottomrule|hline|footnotesize|scriptsize|resizebox)\b|^\}\s*;?\s*$)",value)):
                    value=""
            if role != "preamble" and (value or zh):
                units.append(Unit(name, start+1, raw, value, zh, kind, role, number))
            for target in targets:
                visit(filename(target))
    visit(entry)
    return units


def align(old, new):
    def similarity(a, b):
        if (a.file, a.role) != (b.file, b.role):
            return 0
        if a.en == b.en or (a.zh and a.zh == b.zh):
            return 1
        # 不以同一段号或相同标点作为改写证据。
        def words(unit):
            return [t for t in render.TOKEN.findall(unit.en.lower()) if t.isalnum()]
        left, right = words(a), words(b)
        if not left or not right:
            return SequenceMatcher(None, a.en, b.en).ratio()
        return SequenceMatcher(None, left, right).ratio()

    def pair(a, b):
        # 固定相同段落之间的边界。在局部范围找最接近的后继，跳过插入段。
        i = j = 0
        while i < len(a) and j < len(b):
            score = similarity(a[i], b[j])
            if score < 1:
                candidates = [(score, 0, 0)]
                for k in range(1, 5):
                    if i+k < len(a):
                        candidates.append((similarity(a[i+k], b[j]), k, 0))
                    if j+k < len(b):
                        candidates.append((similarity(a[i], b[j+k]), 0, k))
                score, skip_a, skip_b = max(candidates, key=lambda c: c[0])
                if score >= 0.25:
                    yield from ((u, None) for u in a[i:i+skip_a])
                    yield from ((None, u) for u in b[j:j+skip_b])
                    i += skip_a
                    j += skip_b
            if score < 0.25:
                yield a[i], None
                yield None, b[j]
            else:
                yield a[i], b[j]
            i += 1
            j += 1
        yield from ((u, None) for u in a[i:])
        yield from ((None, u) for u in b[j:])

    seq = SequenceMatcher(None, [(u.file, u.raw) for u in old],
                          [(u.file, u.raw) for u in new], autojunk=False)
    for op, i, j, k, m in seq.get_opcodes():
        if op == "equal":
            yield from zip(old[i:j], new[k:m])
        else:
            yield from pair(old[i:j], new[k:m])


def rows(base, now, entry, epoch, assets, pairs):
    data, anchors, meta = [], [], []
    last = ""
    for old, new in align(parse(base, entry), parse(now, entry)):
        unit = new or old
        images = [[files[name] for name in graphics.GRAPHIC.findall(u.en) if name in files]
                  if u else [] for u, files in zip((old,new),assets)]
        changed_image = images[0] != images[1] and any(images)
        en = [u.en if u else "" for u in (old, new)]
        if old and new and unit.role.rstrip("*") in DISPLAY and math_key(en[0]) == math_key(en[1]):
            en[0] = en[1]
        zh = [u.zh if u else "" for u in (old, new)]
        if old:
            last = f"{old.file}:{old.line}"
        locator = f"{unit.file} · L{unit.line}" + ("" if new else "（原稿）")
        anchor = [epoch, old.file, old.line, old.raw] if old else [epoch, unit.file, last, unit.raw]
        # 纯新增重复文本不能相互代批。
        key = digest(json.dumps(anchor, ensure_ascii=False))
        row = dict(label=locator, kind=unit.kind, en=en, zh=zh)
        if changed_image:
            hashes = [[sha256(blob).hexdigest() for _,blob in side] for side in images]
            key = digest(key+json.dumps(hashes))
            row["pictures"] = [[graphics.preview(img) for img in side] for side in images]
            row["whole"] = True
        elif any(images) and en[0]==en[1]:
            preview=[graphics.preview(img) for img in images[1]]
            if any(preview):
                row["pictures"]=[preview,preview]
        pairs.append((old,new))
        data.append(row)
        anchors.append(key)
        meta.append(dict(file=unit.file, line=unit.line, role=unit.role))
        if any(u and u.number for u in (old, new)):
            meta[-1]["numbers"] = [u.number if u else "" for u in (old, new)]
    from collections import Counter
    counts = Counter(anchors)
    for i, key in enumerate(anchors):
        if counts[key] > 1:
            anchors[i] = digest(f"{key}:{meta[i]['line']}:{now[meta[i]['file']]}")
    return data, anchors, meta


def compiled_numbers(pairs, meta, indexes):
    """Prefer each clean TeX build's numbering. The redline can contain both titles."""
    for side, version in enumerate(("old", "new")):
        headings = [(pair[side], row) for pair, row in zip(pairs, meta)
                    if pair[side] and pair[side].number and pair[side].role != "chapter"]
        toc = indexes.get(version, {}).get("toc", [])
        if len(toc) != len(headings):
            continue
        for (unit, row), (depth, text, _) in zip(headings, toc):
            if depth != LEVEL[unit.role]:
                continue
            # A short title, custom command or extra TOC entry may break the match.
            title = re.sub(r"\s+", " ", unit.en).strip()
            line = re.sub(r"\s+", " ", text).strip()
            if line == title:
                row["numbers"][side] = ""
            elif line.endswith(" " + title):
                prefix = line[:-len(title)].replace("~", " ").strip()
                if re.fullmatch(r"(?:Appendix )?(?:[A-Z]|\d+|[ivxlcdmIVXLCDM]+)(?:\.\d+)*\.?", prefix):
                    row["numbers"][side] = prefix


def approved_base(before, assets, rows, keys, pairs, approvals):
    """只调整差异稿的对照文本。原稿和修订后稿始终使用各自的源文件。"""
    sources = {name: text.splitlines(keepends=True) for name,text in before.items()}
    images = dict(assets[0])
    positions = {}
    changes = {}
    for row,key,(old,new) in zip(rows,keys,pairs):
        name = (old or new).file
        if old:
            start = old.line-1
            stop = start+len(old.raw.splitlines())
            positions[name] = stop
        else:
            start = stop = positions.get(name,0)
        a,b = row["en"]
        if row.get("pictures") and row.get("whole"):
            if render.graphic_id(key) not in approvals:
                continue
            for ref in graphics.GRAPHIC.findall(b):
                if ref in assets[1]:
                    images[ref] = assets[1][ref]
            value = b
        else:
            value = render.diff(a,b,anchor=[key,"en"],approvals=approvals)
        if value == a:
            continue
        if value == b:
            raw = new.raw if new else ""
        elif a in old.raw:
            raw = old.raw.replace(a,value,1)
        else:
            raw = value
        changes.setdefault(name,[]).append((start,stop,raw))
    for name,items in changes.items():
        lines=sources.setdefault(name,[])
        for start,stop,raw in reversed(items):
            lines[start:stop] = [raw + ("\n\n" if start==stop else "\n")] if raw else []
    return {name:"".join(lines) for name,lines in sources.items()}, images


def generate(main, before, after, project, epoch, description, args, assets):
    pairs = []
    entries, anchors, meta = rows(before, after, main.name, epoch, assets, pairs)
    title = next((r["en"][1] for r in entries if r["kind"] == "title" and r["en"][1]), main.name)
    translated = any(any(row["zh"]) for row in entries)
    data = dict(version=1, title=title, before=description, after="当前工作区",
                translation="手稿中的中文注释，缺译留空" if translated else "手稿无中文注释",
                rows=entries)
    info = dict(project=project, git=True, single=not translated, meta=meta,
                patch=patch(before, after), sources=after, epoch=epoch,
                stamp=datetime.now().astimezone().isoformat(timespec="seconds"))
    records = args.state or state_file(project, epoch)
    if args.state or records.exists():
        state = json.loads(records.read_text(encoding="utf-8"))
        if not isinstance(state,dict) or state.get("version") != 1 or not isinstance(state.get("approvals",{}),dict):
            raise ValueError("审阅记录格式错误")
        if state.get("project") != project:
            raise ValueError("审阅记录属于另一份手稿")
        if state.get("epoch", epoch) != epoch:
            raise ValueError("审阅记录属于另一轮")
        # Don't copy private notes into an offline HTML unless explicitly requested.
        if not args.state:
            state = dict(version=1, project=project, epoch=epoch, approvals=state["approvals"], notes={})
        info["state"] = state
    extra = ""
    if args.compile:
        from facsimile import compile_pages
        approvals = {k for k,v in info.get("state",{}).get("approvals",{}).items()
                     if isinstance(v,dict) and v.get("yes") is True}
        baseline = approved_base(before, assets, entries, anchors, pairs, approvals) if approvals else None
        info["indexes"] = {}
        extra = compile_pages(main, before, after, assets, args.compile, baseline, info["indexes"])
        compiled_numbers(pairs, meta, info["indexes"])
        info["facsimile"] = True
    return render.document(data, args.view, anchors, info, extra)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("start", "build"))
    parser.add_argument("manuscript", type=Path)
    parser.add_argument("--session", type=Path, help="私有目录，缺省按手稿路径在本机用户目录中保存")
    parser.add_argument("--next", action="store_true", help="明确开启新轮次，使用新的起点")
    parser.add_argument("--base", choices=("HEAD", "index"), help="仅在明确指定其他基准时使用")
    parser.add_argument("--out", type=Path, help="固定 HTML 路径，默认在私有目录中")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true", help="仅导出独立 HTML 副本")
    mode.add_argument("--live", action="store_true", help="启动本机审阅链接，自动同步批注与批准")
    parser.add_argument("--state", type=Path, help="浏览器导出的审阅记录")
    parser.add_argument("--view", choices=("inline", "block"), default="inline")
    parser.add_argument("--compile", choices=("pdflatex", "xelatex", "lualatex"),
                        help="仅可信源稿。用原模板编译原稿、差异稿与修订后稿")
    args = parser.parse_args()
    try:
        source = args.manuscript.resolve(strict=True)
        if source.suffix.lower() not in (".tex", ".md", ".txt"):
            raise ValueError("需要 .tex、.md 或 .txt 手稿")
        root = git(source.parent, "rev-parse", "--show-toplevel").strip()
        project = digest(str(source))
        session = args.session or gateway.home()/project
        file = session / "round.json"
        prefix = git(source.parent, "rev-parse", "--show-prefix").strip()
        now = collect(source)
        current = graphics.files_for(source, now, None, prefix)
        if args.action == "start":
            if args.base or args.out or args.compile or args.state or args.live or args.offline:
                raise ValueError("生成选项只用于 build")
            if file.exists():
                if not args.next:
                    raise ValueError("当前轮次已有起点。分批出稿使用 build，明确开始下一轮才使用 start --next")
                if json.loads(file.read_text())["project"] != project:
                    raise ValueError("目录属于另一稿件")
            status = git(Path(root), "rev-parse", "--verify", "--quiet", "HEAD", codes=(0, 1)).strip()
            save(file, json.dumps(dict(project=project, epoch=secrets.token_hex(12),
                                       head=status, start=datetime.now().isoformat(timespec="seconds"),
                                       sources=now, graphics=graphics.encode(current)), ensure_ascii=False))
            print("已记录本轮修改前的工作区", len(now), "个源文件")
            return
        if args.next:
            raise ValueError("--next 只能和 start 一起使用")
        if args.base:
            before = collect(source, args.base)
            previous = graphics.files_for(source, before, args.base, prefix)
            epoch = digest(args.base + json.dumps(before, sort_keys=True))
            description = "暂存区" if args.base == "index" else "HEAD"
        else:
            if not file.exists():
                raise ValueError("缺少本轮起点，请在动笔前运行 start。不可把现稿倒推为旧稿。")
            saved = json.loads(file.read_text(encoding="utf-8"))
            if saved["project"] != project:
                raise ValueError("当前轮次属于另一稿件")
            before, epoch, description = saved["sources"], saved["epoch"], "本轮修改前"
            previous = graphics.decode(saved.get("graphics",{}),source.parent)
            if "graphics" not in saved and any(graphics.GRAPHIC.search(s) for s in before.values()):
                raise ValueError("旧起点未保存插图，无法核定图件。请指定含旧图的 Git 版本。")
        if args.compile and source.suffix.lower() != ".tex":
            raise ValueError("原排版仅支持 LaTeX 手稿")
        managed = gateway.installed() and not args.offline
        target = args.out or session / ("review-offline.html" if args.offline else "review.html")
        marker = 'name="paper-review" content="' + project + '"'
        if target.suffix.lower() != ".html" or target.is_symlink() or (
            (not managed or args.out) and target.exists() and marker not in target.read_text(encoding="utf-8")[:1024]
        ):
            raise ValueError("只能更新本稿生成的 HTML，请指定其他输出位置")
        page = generate(source, before, now, project, epoch, description, args, (previous,current))
        if current != graphics.files_for(source, now, None, prefix):
            raise ValueError("出稿期间插图发生变化，请重新生成")
        if now != collect(source) or (args.base and (
            before != collect(source, args.base) or previous != graphics.files_for(source, before, args.base, prefix)
        )):
            raise ValueError("出稿期间手稿或基线发生变化，请重新生成")
        page = page.replace("<head>", "<head>\n<meta " + marker + ">", 1)
        if managed:
            with tempfile.TemporaryDirectory() as tmp:
                internal = Path(tmp)/"review.html"
                save(internal, page)
                url = launch(internal)
            if args.out:
                save(target, '<!doctype html><meta charset="utf-8"><meta ' + marker +
                     '><meta name="referrer" content="no-referrer"><meta http-equiv="refresh" content="0;url=' +
                     url + '"><a href="' + url + '">打开审阅稿</a>')
            return
        save(target, page)
        print(target.resolve(), flush=True)
        if args.live:
            launch(target)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
