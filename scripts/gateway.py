"""One private link per manuscript, activated by the macOS user launch manager."""
import argparse
import ctypes
from hashlib import sha256
import json
import os
from pathlib import Path
import plistlib
import re
import secrets
import socket
import subprocess
import sys
import time
from http.server import ThreadingHTTPServer

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
import review
import storage


def label(root):
    return "org.bilingual-paper-diff.review." + sha256(str(root).encode()).hexdigest()[:12]


def plist(root):
    folder = Path.home()/"Library"/"LaunchAgents"
    return folder / (label(root) + ".plist")


def configuration(root, port):
    return {"Label": label(root),
            "ProgramArguments": ["/usr/bin/python3", "-IB", str(Path(__file__).resolve()), "activate", str(root)],
            "Sockets": {"Review": {"SockFamily": "IPv4", "SockNodeName": review.HOST,
                                    "SockServiceName": str(port), "SockType": "stream"}}}


def installed(root):
    return sys.platform == "darwin" and plist(root).is_file()


def port_number(root):
    config = plistlib.loads(plist(root).read_bytes())
    port = int(config["Sockets"]["Review"]["SockServiceName"])
    if config != configuration(root, port):
        raise ValueError("本机审阅服务来自另一安装位置，请先核对原设置")
    return port


def configure(root, action):
    if sys.platform != 'darwin':
        raise ValueError("此按需启动方式适用于 macOS")
    target = plist(root)
    domain = f"gui/{os.getuid()}"
    command = ["/bin/launchctl"]
    exists = target.exists()
    if exists:
        port = port_number(root)
    else:
        if action == "uninstall":
            return
        with socket.socket() as probe:
            probe.bind((review.HOST, 0))
            port = probe.getsockname()[1]
    loaded = not subprocess.run(command + ["print", domain + "/" + label(root)],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    if action == "uninstall":
        if loaded:
            subprocess.run(command + ["bootout", domain + "/" + label(root)], check=True)
        target.unlink()
        return
    if not exists:
        review.save(target, plistlib.dumps(configuration(root, port)).decode())
    if not loaded:
        try:
            subprocess.run(command + ["bootstrap", domain, str(target)], check=True)
        except subprocess.CalledProcessError:
            if not exists:
                target.unlink()
            raise
    print("本机按需审阅已启用", port)


def selected_number(item):
    return item.get("selected", item.get("feedback", item.get("batch")))


def versions(item):
    """Numbered increments, including manifests from the two-batch viewer."""
    if "selected" in item:
        return {int(n): entry for n, entry in item["batches"].items()}
    if "previous" in item:
        n = item["batch"]
        selected = item.get("feedback", n)
        active = {k: item[k] for k in ("epoch", "version", "page_id")}
        active["feedback"] = "feedback" in item
        return {selected: active, (n if "feedback" in item else n-1): item["previous"]}
    return {}


def entries(item):
    """Keep original routes live, even after a mixed version has been split."""
    extra = item.get("rounds", {})
    if any(not re.fullmatch(r"[1-9][0-9]*-[1-9][0-9]*(?:-all)?", k) for k in extra):
        raise ValueError("分批列表中的轮次编号无效")
    return {**versions(item), **extra}


def round_key(item, number, iteration=1, original=False, total=False):
    key = f"{number}-{iteration}" + ("-all" if total else "")
    if not original and (key in item.get("rounds", {}) or iteration != 1 or total):
        return key
    return number


def sort_key(key):
    parts = str(key).split("-")
    return (int(parts[0]), int(parts[1]) if len(parts)>1 else 1, -len(parts))


def check_batch(item, epoch, number):
    if not item or item["epoch"] != epoch:
        raise ValueError("本机入口与上批不符，无法分批展示")
    batches = versions(item)
    if number < 2 or (batches and number != max(batches) + 1):
        raise ValueError("请使用相邻的下一批编号，首次选择列表从第 2 批或更高开始")


def prepare_batch(root, project, epoch, number):
    """Check the opt-in before editing. Recheck the predecessor on publication."""
    folder = storage.session(root, project)
    if not installed(root) or not (folder / "active.json").exists():
        raise ValueError("分批展示需要已发布上批的本机按需服务")
    with review.locked(folder):
        item = json.loads((folder / "active.json").read_text())
        check_batch(item, epoch, number)
        info = review.settings((folder / "current.page").read_text(encoding="utf-8"))
        if "reviewPatch" in info or not info.get("git"):
            raise ValueError("上一页不是独立的本批差异，不能将合并稿标为新增差异")
    return dict(number=number, previous=epoch)


def mark_batches(source, numbers, reviewed, iteration=1):
    """Record only an explicit decision about complete batches, never individual edits."""
    project = sha256(str(source.resolve()).encode()).hexdigest()[:24]
    folder = storage.session(storage.root_for(source), project)
    config = folder / "active.json"
    if not config.is_file() or config.is_symlink():
        raise ValueError("此手稿尚无已发布的分批审阅页")
    with review.locked(folder):
        item = json.loads(config.read_text(encoding="utf-8"))
        listed = entries(item)
        keys = [round_key(item,n,iteration) for n in numbers]
        missing = set(keys) - listed.keys()
        if missing:
            raise ValueError("列表中没有以下批次，未作更改 " + ", ".join(map(str,sorted(missing,key=str))))
        marked = set(item.get("reviewedEpochs", ()))
        targets = {listed[n]["epoch"] for n in keys}
        item["reviewedEpochs"] = sorted(marked | targets if reviewed else marked - targets)
        review.save(config, json.dumps(item))


def publish(store, page, selection=None):
    folder = store.path.parent.parent
    with review.locked(folder):
        config = folder / "active.json"
        old = json.loads(config.read_text()) if config.exists() else {}
        token = old.get("token") or secrets.token_urlsafe(24)
        version = sha256(page.encode()).hexdigest()
        entry = dict(epoch=store.epoch, version=version, page_id=store.page_id)
        record = dict(entry, token=token)
        copy = folder / "current.page"
        batches = versions(old)
        same = old.get("epoch") == store.epoch
        selected = selected_number(old)
        # Retain compatibility with publishers using the original two-batch options.
        batch = os.environ.get("BILINGUAL_REVIEW_BATCH")
        feedback = os.environ.get("BILINGUAL_REVIEW_FEEDBACK")
        if same and batches:
            if f"{selected}-1" in old.get("rounds", {}):
                raise ValueError("该混合批次已拆分，不能覆盖原始版本")
            if batches[selected].get("feedback"):
                entry["feedback"] = True
        elif not same and (selection or batch or feedback):
            if selection:
                number = selection["number"]
                check_batch(old, selection["previous"], number)
            elif feedback:
                if (batch or not feedback.isdecimal() or int(feedback) < 1
                        or selected != int(feedback)+1 or int(feedback) not in batches):
                    raise ValueError("批注处理须与当前待审批次相邻")
                number = int(feedback)
                entry["feedback"] = True
            else:
                number = int(batch)
                check_batch(old, old.get("epoch"), number)
            if not batches:
                batches[number-1] = {k: old[k] for k in ("epoch", "version", "page_id")}
            # Only the immutable HTML needs retaining. Notes stay in their original stores.
            archive = review.state_file(store.project, old["epoch"], folder.parent).parent / "review.page"
            archive.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if not archive.exists():
                os.link(copy, archive)
            elif not os.path.samefile(copy, archive):
                raise ValueError("该批已归档其他版本，请核对审阅入口")
            selected = number
        else:
            batches = {}
        if batches:
            batches[selected] = entry
            record.update(selected=selected, batches=batches)
            if old.get("rounds"):
                record["rounds"] = old["rounds"]
            # Carry only explicitly reviewed versions, never a reused batch number.
            kept = set(old.get("reviewedEpochs", ())) & {b["epoch"] for b in entries(record).values()}
            if kept:
                record["reviewedEpochs"] = sorted(kept)
        review.save(copy, page)
        review.save(config, json.dumps(record))
    return f"/{store.project}/{token}/", version


def current(root, route):
    match = re.fullmatch(r"/([0-9a-f]{24})/([a-zA-Z0-9_-]{32})/(?:([1-9][0-9]*(?:-[1-9][0-9]*(?:-all)?)?)/)?", route)
    if not match:
        return
    project, token, batch = match.groups()
    folder = storage.session(root, project)
    try:
        item = json.loads((folder/"active.json").read_text())
    except FileNotFoundError:
        return
    if not secrets.compare_digest(item["token"], token):
        return
    batches = entries(item)
    selected = selected_number(item)
    page = folder/"current.page"
    number = round_key(item,selected) if selected else None
    reviewed = set(item.get("reviewedEpochs", ()))
    if batch:
        number = next((n for n in batches if str(n) == batch), None)
        if number is None:
            return
    if number is not None and number != selected:
        item = batches[number]
        page = review.state_file(project, item["epoch"], root).parent / "review.page"
    store = review.Store.bound(page, project, item["epoch"], item["page_id"], root)
    if batches:
        if not batch:
            store.versions = {entry["version"]: n for n, entry in batches.items()}
        store.choices = []
        prefix = "../" if batch else ""
        for n in sorted(batches, key=sort_key, reverse=True):
            label = "批注处理新增差异" if batches[n].get("feedback") else "新增差异"
            url = "./" if n == number else f"{prefix}{n}/"
            if n == selected and number != selected and batches[n].get("feedback"):
                url = "../"
            raw = isinstance(n, int) and f"{n}-1" in batches
            done = batches[n]["epoch"] in reviewed
            if raw:
                title = f"第 {n} 批 · 原始混合稿（已拆分）"
            elif isinstance(n, str):
                batch_no, iteration, *_ = n.split("-")
                scope = "全部差异" if n.endswith("-all") else "新增差异"
                title = f"第 {batch_no} 批第 {iteration} 轮 · {scope}"
            elif f"{n}-2" in batches:
                title = f"第 {n} 批第 1 轮 · {label}"
            else:
                title = f"第 {n} 批 · {label}"
            store.choices.append((title + ("（已审查）" if done else ""), url, done or raw))
    return store, item["version"]


def resolve(source):
    project = sha256(str(source.resolve()).encode()).hexdigest()[:24]
    file = storage.session(storage.root_for(source), project) / "active.json"
    if not file.exists():
        raise ValueError("此手稿尚无已发布的审阅页")
    return f'/{project}/{json.loads(file.read_text())["token"]}/'


def submit(root, route, version, new, before):
    active = current(root, route)
    if not active:
        raise review.Stale()
    with review.locked(active[0].path.parent.parent):
        active = current(root, route)
        if active and version != active[1] and isinstance(version, str):
            # A tab opened at the stable URL can finish its original increment.
            number = getattr(active[0], "versions", {}).get(version)
            if number is not None:
                active = current(root, route + str(number) + "/")
        if not active or version != active[1]:
            raise review.Stale()
        return active[0].write(new, before)


class Gateway(review.Handler):
    def allowed(self, suffix):
        if self.headers.get('Host') != self.server.host or not self.path.endswith(suffix):
            return False
        self.route = self.path.removesuffix(suffix)
        active = current(self.server.root, self.route)
        if not active:
            return False
        self.store, self.version = active
        return True

    def commit(self, data):
        return submit(self.server.root, self.route, data.get("revision"), data["next"], data["before"])


def activate(root):
    if root.name != storage.DIRECTORY or root.is_symlink() or not root.is_absolute():
        raise ValueError("本机服务的项目目录无效")
    lib = ctypes.CDLL(None)
    fds = ctypes.POINTER(ctypes.c_int)()
    count = ctypes.c_size_t()
    error = lib.launch_activate_socket(b"Review", ctypes.byref(fds), ctypes.byref(count))
    if error or count.value != 1:
        raise OSError(error, "无法取得用户审阅套接字")
    listener = socket.socket(fileno=fds[0])
    lib.free(fds)
    host, port = listener.getsockname()
    if host != review.HOST:
        raise ValueError("仅允许本机访问")
    with ThreadingHTTPServer((host, port), Gateway, bind_and_activate=False) as server:
        server.socket.close()
        server.socket = listener
        server.root = root
        server.host = f"{host}:{port}"
        server.daemon_threads = False
        server.timeout = 1
        server.last = time.monotonic()
        while time.monotonic() - server.last < 60:
            server.handle_request()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "uninstall", "activate"])
    parser.add_argument("path", type=Path, help="手稿入口，例如 /project/main.tex")
    args = parser.parse_args()
    if args.action == "activate":
        activate(args.path)
    else:
        configure(storage.root_for(args.path), args.action)
