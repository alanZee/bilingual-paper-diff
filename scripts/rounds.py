"""Publish isolated increments from trusted manuscript versions without opening a new batch."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import tempfile

import gateway
import graphics
import manuscript
import review
import storage


def key(value):
    if not re.fullmatch(r"[1-9][0-9]*\.[1-9][0-9]*",value):
        raise ValueError("轮次须写为 批次.轮次，例如 7.2")
    return value.replace(".", "-")


def load(path, name):
    path = path.resolve(strict=True)
    if path.name != name:
        raise ValueError("各版本的入口文件名须相同")
    texts = manuscript.collect(path)
    return texts, graphics.files_for(path, texts, None, "")


def fingerprint(version):
    texts, images = version
    assets = {k: [name,sha256(body).hexdigest()] for k,(name,body) in images.items()}
    return sha256(json.dumps([texts,assets],sort_keys=True).encode()).hexdigest()


def increment(source, saved, folder, requested):
    """Keep the original start intact. Cache only the intermediate text and changed assets."""
    prior = saved.get("increment")
    if prior:
        if requested and prior["key"] != key(requested):
            raise ValueError("本批已使用其他轮次作为展示基准")
        return
    manifest = folder / "active.json"
    if not manifest.is_file() and not requested:
        return
    item = json.loads(manifest.read_text())
    candidates = {k:v for k,v in item.get("rounds",{}).items() if v.get("start") == saved["epoch"]}
    if not requested:
        if candidates:
            raise ValueError("本批已有前置轮次，请指定 --after-round 批次.轮次，避免重复展示")
        return
    selected = key(requested)
    if selected not in candidates:
        raise ValueError("前置轮次与本批起点不匹配")
    entry = candidates[selected]
    middle = load(Path(entry["middle"]), source.name)
    if fingerprint(middle) != entry["tip"]:
        raise ValueError("前置轮次的中间稿或图片已变更，未出稿")
    texts, images = middle
    original = graphics.decode(saved["graphics"], source.parent)
    changed = {k:v for k,v in images.items() if original.get(k) != v}
    saved["increment"] = dict(key=selected, sources=texts, images=list(images),
                              graphics=graphics.encode(changed))


def render_page(args, directory, identifier, old, new):
    if old == new:
        raise ValueError("该轮起止稿相同，未生成空白差异")
    epoch = secrets.token_hex(12)
    scope = "全部差异" if identifier.endswith("-all") else "新增差异"
    page = manuscript.generate(args.source,old[0],new[0],args.project,epoch,
                               scope+"起点",args,(old[1],new[1]))
    manuscript.check_page(page,args.project,epoch,old[0],new[0],None,args.compile)
    marker = '<meta name="paper-review" content="'+args.project+'">'
    page = page.replace("<head>","<head>\n"+marker,1)
    path = directory / epoch / "review.page"
    review.save(path,page)
    store = review.Store(path,args.root)
    store.html()
    review.save(path.with_name("review-state.json"), json.dumps(store.read()))
    print(identifier.replace("-","."),scope,"· 变化文件",
          ", ".join(k for k in sorted(old[0].keys()|new[0].keys()) if old[0].get(k)!=new[0].get(k)),
          "· 变化图片",", ".join(k for k in sorted(old[1].keys()|new[1].keys()) if old[1].get(k)!=new[1].get(k)) or "无")
    return dict(epoch=epoch, version=sha256(page.encode()).hexdigest(), page_id=epoch,
                tip=fingerprint(new))


def publish(args):
    args.source = args.source.resolve(strict=True)
    args.root = storage.root_for(args.source,create=True)
    args.project = manuscript.digest(str(args.source))
    folder = storage.session(args.root,args.project)
    config = folder/"active.json"
    start = folder/"round.json"
    original = json.loads(config.read_bytes())
    saved = json.loads(start.read_bytes())
    if not gateway.installed(args.root) or not gateway.versions(original) or saved["project"]!=args.project:
        raise ValueError("需要此稿已启用的分批列表和对应起点")
    url = f"http://{review.HOST}:{gateway.port_number(args.root)}{gateway.resolve(args.source)}"
    listed = gateway.entries(original)
    identifier = key(args.version)
    number, iteration = map(int, identifier.split("-"))
    if args.from_start:
        selection = saved.get("selection")
        if (saved.get("page") or not selection or args.total or
                selection["previous"] != original["epoch"] or number >= selection["number"]):
            raise ValueError("只有本批尚未出稿且已开启分批查看，才能先单独发布较早批次的后续轮次")
        if any(v.get("start") == saved["epoch"] for v in original.get("rounds",{}).values()):
            raise ValueError("此起点已有前置轮次，不重复添加")
    if args.total:
        identifier += "-all"
    elif iteration < 2 or gateway.round_key(original, number, iteration-1) not in listed:
        raise ValueError("请按已有批次的下一轮编号添加")
    if identifier in listed:
        raise ValueError("该轮已存在，不覆盖原页面或记录")
    if args.from_start:
        old = saved["sources"], graphics.decode(saved["graphics"], args.source.parent)
    else:
        old = load(args.before, args.source.name)
    new = load(args.after, args.source.name)
    if args.total:
        ref = gateway.round_key(original, number, iteration)
        if ref not in listed or listed[ref].get("tip") != fingerprint(new):
            raise ValueError("全部差异必须与该轮新增差异使用相同终点")
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        directory = Path(tmp)
        entry = render_page(args, directory, identifier, old, new)
        if args.from_start:
            entry.update(start=saved["epoch"], middle=str(args.after.resolve()))
        if (load(args.after, args.source.name) != new or
                (args.before and load(args.before, args.source.name) != old)):
            raise ValueError("出稿期间有输入变更，请重试")
        with review.locked(folder):
            if json.loads(config.read_bytes()) != original or json.loads(start.read_bytes()) != saved:
                raise ValueError("期间有其他批次操作，请重试")
            updated = dict(original, rounds={**original.get("rounds",{}), identifier:entry})
            path = folder / entry["epoch"]
            if path.exists() or path.is_symlink():
                raise ValueError("轮次标识冲突")
            os.rename(directory/path.name, path)
            try:
                review.save(config, json.dumps(updated))
                review.check_link(url + identifier + "/", entry["version"])
            except BaseException:
                review.save(config, json.dumps(original))
                os.rename(path, directory/path.name)
                raise
    print("已核验新增入口。原始页面、审阅记录及本批起点保持不变。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    add = sub.add_parser("add",help="独立发布指定批次的一轮差异")
    add.add_argument("--version",required=True)
    group = add.add_mutually_exclusive_group(required=True)
    group.add_argument("--before",type=Path)
    group.add_argument("--from-start",action="store_true")
    add.add_argument("--after",required=True,type=Path)
    add.add_argument("--total",action="store_true",help="明确给出本批累计差异的独立起点")
    add.add_argument("source",type=Path)
    add.add_argument("--compile",choices=("pdflatex","xelatex","lualatex"))
    add.set_defaults(view="inline",state=None)
    try:
        publish(parser.parse_args())
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as error:
        parser.error(str(error))


if __name__=="__main__":
    main()
