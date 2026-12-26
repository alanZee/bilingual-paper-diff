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
import batches
import review
import graphics
from objects import DISPLAY, math_key
from review import launch, save, state_file
import gateway
import storage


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
    return INPUT.findall(re.split(r"(?<!\\)%", line, maxsplit=1)[0])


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


def rows(base, now, entry, epoch, assets, pairs, preview=True):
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
            row["pictures"] = [[graphics.preview(img) for img in side] for side in images] if preview else True
            row["whole"] = True
        elif preview and any(images) and en[0]==en[1]:
            thumbnails=[graphics.preview(img) for img in images[1]]
            if any(thumbnails):
                row["pictures"]=[thumbnails,thumbnails]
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
    # An insertion before the first visible unit still belongs after the TeX preamble.
    positions = {old.file: old.line-1 for old,_ in reversed(pairs) if old}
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
        zh0,zh1 = row["zh"]
        translated = render.diff(zh0,zh1,whole=row.get("whole",False),
                                 anchor=[key,"zh"],approvals=approvals)
        if row.get("pictures") and row.get("whole"):
            value = a
            if render.graphic_id(key) in approvals:
                for ref in graphics.GRAPHIC.findall(b):
                    if ref in assets[1]:
                        images[ref] = assets[1][ref]
                value = b
        else:
            value = render.diff(a,b,anchor=[key,"en"],approvals=approvals)
        if (value, translated) == (a, zh0):
            continue
        if (value, translated) == (b, zh1):
            raw = new.raw if new else ""
        else:
            raw = (old or new).raw
            original = a if old else b
            if value != original:
                if original in raw:
                    raw = raw.replace(original, value, 1)
                elif (old or new).kind in ("text", "abstract"):
                    raw = value
                else:
                    raise ValueError("无法还原部分点名的源文，请核对 " + row["label"])
            raw = "\n".join(line for line in raw.splitlines() if not CHINESE.match(line))
            if translated:
                raw += ("\n" if raw else "") + "\n".join("% 中文："+line for line in translated.splitlines())
        changes.setdefault(name,[]).append((start,stop,raw))
    for name,items in changes.items():
        lines=sources.setdefault(name,[])
        for start,stop,raw in reversed(items):
            if start == stop and raw:
                # Preserve paragraph boundaries at both ends of a new passage.
                prefix = "\n" if start and lines[start-1].strip() else ""
                suffix = "\n" if start < len(lines) and lines[start].strip() else ""
                raw = prefix + raw + suffix
            lines[start:stop] = [raw + "\n"] if raw else []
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
    if getattr(args, "batch_start", None) is not None:
        info["reviewPatch"] = info["patch"]
        info["patch"] = patch(args.batch_start, after)
        # 带入上批未审项时，仅按本批前后版本提示抽查，不再生成图片预览。
        fresh, _, fresh_meta = rows(args.batch_start, after, main.name, epoch,
                                    (args.batch_graphics, assets[1]), [], preview=False)
        info["changedObjects"] = changed_objects(fresh, fresh_meta)
    else:
        info["changedObjects"] = changed_objects(entries, meta)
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


def changed_objects(rows, meta):
    """只列出发生变化的对象，供本批抽查。"""
    objects = set()
    for row, unit in zip(rows, meta):
        old, new = row["en"]
        if row.get("whole") or (old != new and graphics.GRAPHIC.search(old + new)):
            objects.add("插图")
        zh = row.get("zh", ("", ""))
        if old == new and zh[0] == zh[1]:
            continue
        role = unit["role"].rstrip("*")
        if role in DISPLAY:
            objects.add("公式")
        elif role in ("tabular", "tabularx"):
            objects.add("表格")
        elif role == "algorithmic":
            objects.add("算法")
        elif role == "caption":
            objects.add("图表题注")
        for pair in (row["en"], zh):
            if pair[0] != pair[1] and any("$" in s or r"\(" in s for s in pair):
                a,b = [[t for t in render.TOKEN.findall(s) if t.startswith(("$",r"\("))] for s in pair]
                if a != b:
                    objects.add("公式")
    return sorted(objects)


def check_page(page, project, epoch, before, now, batch_start, compiled):
    """按出稿前选定的起点核查网页里的记录，避免错批和旧项混入。"""
    info = review.settings(page)
    if (info["project"], info["epoch"], info["sources"]) != (project, epoch, now):
        raise ValueError("审阅页与本次手稿或批次不符")
    if ("reviewPatch" in info) != (batch_start is not None):
        raise ValueError("审阅页包含的上批修订范围不符")
    if recover_sources(now, info["patch"]) != (before if batch_start is None else batch_start):
        raise ValueError("网页中的 Git 差异与本次起点不符")
    if batch_start is not None and recover_sources(now, info["reviewPatch"]) != before:
        raise ValueError("带入上批修订的差异与对照稿不符")
    if compiled:
        pos = 0
        for version in ("old", "diff", "new"):
            start = page.find(f'<section data-proof="{version}">', pos)
            pos = page.find("</section>", start)
            if (start < 0 or pos < 0 or version not in info.get("indexes", {}) or
                    page.find('<div class="page-wrap ', start, pos) < 0):
                raise ValueError("原排版缺少有效页面，请检查三版编译结果")
    return info.get("changedObjects", [])


def recover_sources(sources, delta):
    """只在临时目录中反向应用差异，不写入手稿或 Git 索引。"""
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        for name, text in sources.items():
            if filename(name) != name:
                raise ValueError("上批文件名无效")
            path = root/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text.encode("utf-8"))
        if delta:
            # Only regular text files from the archived review, never the worktree.
            if re.search(r"(?m)^(?:new |deleted |old )?(?:file )?mode (?!10064[04])", delta):
                raise ValueError("上批记录包含非普通文件")
            subprocess.run(["git","apply","--no-index","--whitespace=nowarn","-R","-p2","-"],
                           cwd=root, input=delta.encode(), check=True, capture_output=True)
        base = {path.relative_to(root).as_posix():path.read_bytes().decode("utf-8")
                for path in root.rglob("*") if not path.is_symlink() and path.is_file()}
    return base


def recover_base(source, info):
    """A migrated private page may be the only surviving record of a legacy batch."""
    base = recover_sources(info["sources"], info.get("reviewPatch", info["patch"]))
    pictures = graphics.files_for(source,base,None,"")
    return base, pictures


def previous_edits(source, saved, page, now, current, args):
    if not page or not page.is_file():
        raise ValueError("找不到上一批审阅页，请用 --previous 指定对应文件")
    store = review.Store(page)
    if (store.project, store.epoch) != (saved["project"], saved["epoch"]):
        raise ValueError("上一批审阅页与手稿或批次不匹配")
    html = store.source()
    info = review.settings(html)
    tip = info["sources"]
    if "sources" in saved:
        base, pictures = batches.comparison(saved, source.parent, tip, current)
    else:
        base, pictures = recover_base(source, info)
    if patch(base,tip) != info.get("reviewPatch", info["patch"]):
        raise ValueError("上批起点和审阅页不一致，未重置起点")
    pairs = []
    assets = (pictures,current)
    entries, keys, _ = rows(base, tip, source.name, saved["epoch"], assets, pairs, preview=False)
    edits = batches.catalog(entries, keys)
    prior = set(re.findall(r'data-edit="([a-f0-9]{32})"', html.split('<script type="application/json"')[0]))
    if prior != edits.keys():
        raise ValueError("上批修订编号已变化，请核对图件和上批审阅页。未重置起点")
    marked = batches.mentioned(info, edits, batches.feedback(store, args.state), args.named)
    if args.list:
        for uid, (label, lang, a, b) in edits.items():
            print(uid, "已点名" if uid in marked else "未点名", label, lang,
                  json.dumps([a[:160], b[:160]], ensure_ascii=False))
        return
    if marked == edits.keys():
        return {}
    comparison, images = approved_base(base, assets, entries, keys, pairs, marked)
    return batches.carry(tip, comparison, now, images, current)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "start", "build", "migrate"))
    parser.add_argument("manuscript", type=Path)
    parser.add_argument("--session", type=Path, help="兼容旧会话，缺省保存在项目 .bilingual-paper-diff/ 中")
    parser.add_argument("--next", action="store_true", help="明确开启新轮次，使用新的起点")
    parser.add_argument("--reviewed", choices=("yes","always","no"), help="上批已审完、已审完且本稿不再询问、未审完")
    parser.add_argument("--batch-list", type=int, metavar="N", help="本机分批展示，N 是即将开始的批次编号，仅用于 start --next")
    parser.add_argument("--ask-again", action="store_true", help="status 时恢复询问")
    parser.add_argument("--named", action="append", default=[], help="用户以其他形式点名的上批修订 ID，可重复")
    parser.add_argument("--list", action="store_true", help="status 时列出上批修订及点名情况")
    parser.add_argument("--previous", type=Path, help="旧版本生成的上批 HTML")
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
        if args.action != "status" and (args.list or args.ask_again):
            raise ValueError("--list 和 --ask-again 只用于 status")
        if args.batch_list is not None and (not args.next or args.previous or args.state or args.named):
            raise ValueError("--batch-list 仅配合 start --next，分批展示不合并旧修订")
        if args.action != "start" and (args.next or args.reviewed):
            raise ValueError("--next 和 --reviewed 只用于 start")
        if args.action != "build" and (args.base or args.out or args.compile or args.live or args.offline):
            raise ValueError("生成选项只用于 build")
        if not (args.list or args.reviewed == "no") and (args.named or args.previous or
                                                          (args.state and args.action != "build")):
            raise ValueError("上批记录和点名项只用于 status --list 或 start --next --reviewed no")
        if args.action == "migrate" and args.session:
            raise ValueError("迁移仅用于默认存储位置")
        session = args.session or storage.session(Path(root), gateway.home(), project, args.action)
        if args.action == "migrate":
            freed = 0
            if (session / "active.json").exists() and gateway.installed():
                route = gateway.resolve(source)
                url = f"http://{review.HOST}:{gateway.port_number()}{route}"
                active = json.loads((session / "active.json").read_text(encoding="utf-8"))
                review.check_link(url, active["version"])
                for number, item in gateway.versions(active).items():
                    review.check_link(f"{url}{number}/", item["version"])
                freed = storage.prune(session, project, active["version"])
            print(session, f"已释放 {freed / 2**20:.1f} MiB")
            return
        file = session / "round.json"
        saved = json.loads(file.read_text(encoding="utf-8")) if file.exists() else None
        session_page = args.previous or session/"current.page"
        if not saved and args.action != "build" and session_page.is_file():
            store = review.Store(session_page)
            saved = dict(project=store.project, epoch=store.epoch, page=str(session_page))
        if saved and saved["project"] != project:
            raise ValueError("目录属于另一稿件")
        page = args.previous or (batches.last_page(session,saved) if saved and args.action != "build" else None)
        if args.action == "status":
            if saved and args.ask_again and saved.get("always"):
                saved.pop("always",None)
                save(file,json.dumps(saved,ensure_ascii=False))
            print("first" if not saved else "open" if not page else "always" if saved.get("always") else "ask")
            if not args.list:
                return
            if not saved:
                raise ValueError("没有上批起点")
        prefix = git(source.parent, "rev-parse", "--show-prefix").strip()
        now = collect(source)
        current = graphics.files_for(source, now, None, prefix)
        if args.list:
            previous_edits(source, saved, page, now, current, args)
            return
        if args.action == "start":
            if saved and not args.next:
                raise ValueError("已有起点。同批重建用 build，新轮或新批先用 status 核对")
            if saved and not page and not args.reviewed:
                raise ValueError("本批已开始，未出稿前请沿用现有起点")
            if not saved and (args.next or args.reviewed):
                raise ValueError("首次动笔只需 start")
            always = bool(saved and saved.get("always")) or args.reviewed == "always"
            if saved and not (always or args.reviewed):
                raise ValueError("先询问用户上一轮或上一批是否全部审完，再用 --reviewed always、yes 或 no")
            selection = None
            carry = {}
            if args.batch_list is not None:
                selection = gateway.prepare_batch(project, saved["epoch"], args.batch_list)
            elif args.reviewed == "no":
                carry = previous_edits(source, saved, page, now, current, args)
            status = git(Path(root), "rev-parse", "--verify", "--quiet", "HEAD", codes=(0, 1)).strip()
            save(file, json.dumps(dict(project=project, epoch=secrets.token_hex(12), always=always,
                                       head=status, start=datetime.now().isoformat(timespec="seconds"),
                                       sources=now, graphics=graphics.encode(current), carry=carry, selection=selection, page=None),
                                  ensure_ascii=False))
            print("已记录本批修改前的工作区", len(now), "个源文件", "含上批未点名修订" if carry else "")
            return
        if args.base:
            before = collect(source, args.base)
            previous = graphics.files_for(source, before, args.base, prefix)
            epoch = digest(args.base + json.dumps(before, sort_keys=True))
            description = "暂存区" if args.base == "index" else "HEAD"
        else:
            if not file.exists():
                raise ValueError("缺少本轮起点，请在动笔前运行 start。不可把现稿倒推为旧稿。")
            epoch, description = saved["epoch"], "本轮修改前"
            before, previous = batches.comparison(saved, source.parent, now, current)
            if saved.get("carry"):
                args.batch_graphics = graphics.decode(saved["graphics"], source.parent)
                if before != saved["sources"] or previous != args.batch_graphics:
                    args.batch_start = saved["sources"]
                    description = "含上批未点名修订"
            if "graphics" not in saved and any(graphics.GRAPHIC.search(s) for s in before.values()):
                raise ValueError("旧起点未保存插图，无法核定图件。请指定含旧图的 Git 版本。")
        if args.compile and source.suffix.lower() != ".tex":
            raise ValueError("原排版仅支持 LaTeX 手稿")
        managed = gateway.installed() and not args.offline
        selection = saved.get("selection") if saved else None
        if selection and (not managed or args.base):
            raise ValueError("分批展示使用本机按需服务和本批起点，请从审阅页导出离线副本")
        target = args.out or session / ("review-offline.html" if args.offline else "review.html")
        marker = 'name="paper-review" content="' + project + '"'
        if target.suffix.lower() != ".html" or target.is_symlink() or (
            (not managed or args.out) and target.exists() and marker not in target.read_text(encoding="utf-8")[:1024]
        ):
            raise ValueError("只能更新本稿生成的 HTML，请指定其他输出位置")
        page = generate(source, before, now, project, epoch, description, args, (previous,current))
        special = check_page(page, project, epoch, before, now, getattr(args, "batch_start", None), args.compile)
        if current != graphics.files_for(source, now, None, prefix):
            raise ValueError("出稿期间插图发生变化，请重新生成")
        if now != collect(source) or (args.base and (
            before != collect(source, args.base) or previous != graphics.files_for(source, before, args.base, prefix)
        )):
            raise ValueError("出稿期间手稿或基线发生变化，请重新生成")
        page = page.replace("<head>", "<head>\n<meta " + marker + ">", 1)
        def delivered(path):
            if not args.base:
                saved["page"] = str(path.resolve())
                save(file, json.dumps(saved,ensure_ascii=False))

        if managed:
            with tempfile.TemporaryDirectory() as tmp:
                internal = Path(tmp)/"review.html"
                save(internal, page)
                url = launch(internal, selection=selection)
            delivered(gateway.home()/project/"current.page")
            if not args.session:
                storage.prune(session, project, sha256(page.encode()).hexdigest())
            if args.out:
                save(target, '<!doctype html><meta charset="utf-8"><meta ' + marker +
                     '><meta name="referrer" content="no-referrer"><meta http-equiv="refresh" content="0;url=' +
                     url + '"><a href="' + url + '">打开审阅稿</a>')
        else:
            save(target, page)
            if args.live:
                launch(target)
            delivered(target)
            print(target.resolve(), flush=True)
        print("自动核验通过 ·", len(now), "个源文件 ·", description, "→ 当前工作区 ·",
              "三版编译通过" if args.compile else "未请求原排版编译", "·",
              "本机链接版本一致" if managed or args.live else "离线文件")
        if special:
            print("按改动抽查 ·", "、".join(special))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
