"""Per-manuscript review choices and unmentioned edits carried to the next batch."""
from difflib import SequenceMatcher
from pathlib import Path
import json
import re

import graphics
import render
import review


def last_page(session, saved):
    if "page" in saved:
        return Path(saved["page"]) if saved["page"] else None
    # Pre-upgrade sessions did not record the output location.
    for name in ("current.page", "review.html", "review-offline.html"):
        path = session/name
        if path.is_file():
            try:
                if review.settings(path.read_text(encoding="utf-8")).get("epoch") == saved["epoch"]:
                    return path
            except ValueError:
                continue


def feedback(store, exported):
    state = store.read()
    sources = [store.embedded]
    if exported:
        sources.append(json.loads(exported.read_text(encoding="utf-8")))
    for source in filter(None, sources):
        store.validate(source, legacy=True)
        for field in review.FIELDS:
            for key, value in source[field].items():
                if value["at"] > state[field].get(key, {}).get("at", 0):
                    state[field][key] = value
    return state


def catalog(rows, anchors):
    edits = {}
    for row, key in zip(rows, anchors):
        for lang in ("en", "zh"):
            parts = []
            if lang == "en" and row.get("pictures"):
                if row.get("whole"):
                    parts = [(render.graphic_id(key), *row[lang], 0)]
            else:
                render.diff(*row[lang], whole=row.get("whole", False),
                            anchor=[key, lang], changes=parts)
            for uid, a, b, _ in parts:
                edits[uid] = (row["label"], lang, a, b)
    return edits


def mentioned(info, edits, state, named):
    selected = set(named)
    if selected - edits.keys():
        raise ValueError("点名编号不属于上一批，请按 status --list 核对")
    for uid, item in state["approvals"].items():
        if uid in edits and (item["yes"] or item.get("rejected") is True):
            selected.add(uid)
    for nid, note in state["notes"].items():
        if note.get("deleted"):
            continue
        anchor = note["anchor"]
        keys = anchor.get("edits", [])
        if keys and all(k in edits for k in keys):
            selected.update(keys)
            continue
        # Legacy notes can lack edit IDs. Never infer a whole paragraph from one quote.
        q = anchor["quote"].strip()
        matches = [uid for uid, (label, lang, a, b) in edits.items()
                   if anchor.get("label") == label and anchor.get("lang") == lang
                   and q and any(s.strip() and (q == s.strip() or
                       re.search(r'(?<![A-Za-z0-9])'+re.escape(s.strip())+r'(?![A-Za-z0-9])', q))
                       for s in (a, b))]
        if "edits" not in anchor and len(matches) == 1:
            selected.update(matches)
        else:
            print("请按引文核对批注", nid, "。未自动排除其他修订，可用 --named 指定。")
    groups = info.get("groups", {})
    linked = {groups.get(key, key) for key in selected} - set(info.get("ambiguous", ()))
    return selected | {key for key in edits if groups.get(key, key) in linked}


def edits_between(source, target):
    """Use source coordinates. Refine changed lines to the reader's word tokens."""
    if source == target:
        return
    a, b = source.splitlines(True), target.splitlines(True)
    offset = 0
    for tag, i, j, k, m in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        old = "".join(a[i:j])
        new = "".join(b[k:m])
        if tag == "replace":
            left, right = map(render.TOKEN.findall, (old, new))
            pos = offset
            for op, x, y, u, v in SequenceMatcher(str.isspace, left, right, autojunk=False).get_opcodes():
                end = pos + sum(map(len, left[x:y]))
                if op != "equal":
                    yield pos, end, "".join(right[u:v])
                pos = end
        elif tag == "delete":
            # A single deleted range may contain several independently reviewable paragraphs.
            start = offset
            for gap in re.finditer(r"(?m)^[ \t]*\r?\n", old):
                if start < offset + gap.start():
                    yield start, offset + gap.start(), ""
                    start = offset + gap.start()
            yield start, offset + len(old), ""
        elif tag == "insert":
            yield offset, offset, new
        offset += len(old)


def remaining(pending, active):
    """Keep independent edits, never cancel a new change or a reversion."""
    for start, end, text in pending:
        if any((i < end and start < j) or i == j == start == end
               for i, j, _ in active):
            continue
        yield start, end, text


def carry(tip, comparison, now, images, current):
    """Keep only the prior differences, relative to the real new starting point."""
    changes = {}
    for name in tip.keys() | comparison.keys():
        old, new = tip.get(name, ""), now.get(name, "")
        pending = edits_between(old, comparison.get(name, ""))
        # User edits between delivery and the next start belong to the new starting point.
        shifts = list(edits_between(old, new))
        for i, j, text in remaining(pending, shifts):
            d = sum(len(t) - (b-a) for a, b, t in shifts if b <= i)
            changes.setdefault(name, []).append([i+d, j+d, text])
    different = {key: item for key, item in images.items() if current.get(key) != item}
    return dict(changes=changes, graphics=graphics.encode(different)) if changes or different else {}


def comparison(saved, root, now, current):
    before = saved["sources"].copy()
    images = graphics.decode(saved.get("graphics", {}), root)
    if saved.get("increment"):
        inc = saved["increment"]
        images.update(graphics.decode(inc["graphics"],root))
        return inc["sources"].copy(), {k:images[k] for k in inc["images"]}
    extra = saved.get("carry", {})
    for name, spans in extra.get("changes", {}).items():
        source = before.get(name, "")
        active = list(edits_between(source, now.get(name, "")))
        for i, j, text in reversed(list(remaining(spans, active))):
            source = source[:i] + text + source[j:]
        if source or name in before:
            before[name] = source
    for key, item in graphics.decode(extra.get("graphics", {}), root).items():
        if current.get(key) == images.get(key):
            images[key] = item
    return before, images
