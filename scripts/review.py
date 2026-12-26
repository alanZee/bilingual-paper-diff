#!/usr/bin/env python3
"""Serve one trusted review on loopback and read its private, round-specific feedback."""
import argparse
import base64
from contextlib import contextmanager
from hashlib import sha256
from http.client import HTTPConnection, HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import tempfile
import time

import storage

LIMIT = 8 * 1024 * 1024
FIELDS = ("notes", "approvals")
HOST = "127.0.0.1"


def save(path, body):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(body.encode("utf-8"))
    os.replace(f.name, path)


class Stale(ValueError):
    """The page has been superseded by another batch."""


class Conflict(ValueError):
    """An edit was based on an obsolete version of the same record."""


def state_file(project, epoch, root):
    if not all(isinstance(s, str) and re.fullmatch("[0-9a-f]{24}", s) for s in (project, epoch)):
        raise ValueError("无效稿件或轮次")
    folder = storage.session(root, project) / epoch
    if folder.is_symlink():
        raise ValueError("审阅轮次目录不能是链接")
    return folder / "review-state.json"


@contextmanager
def locked(folder):
    # Separate local links to two batches of the same round can write concurrently.
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder / ".lock").open("a+b") as handle:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def settings(page):
    marker = '<script type="application/json" id="settings">'
    end = "</script>"
    if not isinstance(page, str):  # read metadata directly from a mapped archive
        marker, end = marker.encode(), end.encode()
    start = page.rfind(marker)
    if start < 0 or (stop := page.find(end, start)) < 0:
        raise ValueError("此文件没有交互审阅信息")
    return json.loads(page[start + len(marker):stop])


def script_hash(script):
    return "script-src 'sha256-" + base64.b64encode(sha256(script.encode()).digest()).decode() + "'"


class Store:
    def __init__(self, page, root=None):
        self.page = page.resolve(strict=True)
        self.page_id = sha256(str(self.page).encode()).hexdigest()[:24]
        info = settings(self.page.read_text(encoding="utf-8"))
        self.project = info["project"]
        # Older pages had no epoch. Never join two such pages by title alone.
        self.epoch = info.get("epoch", self.page_id)
        self.path = state_file(self.project, self.epoch, root or storage.root_for(self.page))
        self.embedded = info.get("state")
        if isinstance(self.embedded, dict):
            self.embedded.setdefault("notes", {})

    @classmethod
    def bound(cls, page, project, epoch, page_id, root):
        obj = cls.__new__(cls)
        obj.page, obj.project, obj.epoch, obj.page_id = page, project, epoch, page_id
        obj.path = state_file(project, epoch, root)
        return obj

    def validate(self, data, legacy=False):
        if (not isinstance(data, dict) or data.get("version") != 1
                or data.get("project") != self.project
                or data.get("epoch", self.epoch if legacy else None) != self.epoch):
            raise ValueError("记录与稿件或轮次不匹配")
        for field in FIELDS:
            rows = data.get(field)
            if not isinstance(rows, dict):
                raise ValueError("缺少记录字段")
            for key, row in rows.items():
                if (not re.fullmatch("[a-zA-Z0-9-]{8,80}", key) or not isinstance(row, dict)
                        or type(row.get("at")) is not int or not 0 < row["at"] < 2**53):
                    raise ValueError("错误的记录编号或时间")
                if field == "approvals":
                    if (type(row.get("yes")) is not bool or type(row.get("rejected", False)) is not bool
                            or (row["yes"] and row.get("rejected"))):
                        raise ValueError("无效批准记录")
                elif row.get("deleted") is not True:
                    anchor = row.get("anchor")
                    if (row.get("deleted") or not isinstance(row.get("text"), str)
                            or not isinstance(anchor, dict) or not isinstance(anchor.get("quote"), str)):
                        raise ValueError("无效批注")
                    edits = anchor.get("edits", [])
                    if not isinstance(edits, list) or any(not isinstance(i, str) for i in edits):
                        raise ValueError("无效批注选区")
        return data

    def read(self):
        if not self.path.exists():
            return dict(version=1, project=self.project, epoch=self.epoch, notes={}, approvals={})
        return self.validate(json.loads(self.path.read_text(encoding="utf-8")))

    def write(self, data, before=None):
        """Merge independent edits. A retry after a lost response is idempotent."""
        self.validate(data, legacy=before is None)
        if before is not None:
            self.validate(before)
        with locked(self.path.parent):
            current = self.read()
            changed = not self.path.exists()
            for field in FIELDS:
                for key, new in data[field].items():
                    old = current[field].get(key)
                    if old == new:
                        continue
                    if before is None:  # explicit import of a previous export
                        if old and old["at"] > new["at"]:
                            continue
                    else:
                        base = before[field].get(key)
                        if base == new:
                            continue
                        if base != old:
                            raise Conflict("另一页面已修改同一条记录")
                    if old and new["at"] <= old["at"]:
                        raise Conflict("记录时间冲突")
                    current[field][key] = new
                    changed = True
            if changed:
                save(self.path, json.dumps(current, ensure_ascii=False, indent=2, allow_nan=False))
            return current

    def source(self, version=None):
        page = self.page.read_text(encoding="utf-8")
        if version and sha256(page.encode()).hexdigest() != version:
            raise Stale()
        info = settings(page)
        if (info["project"], info.get("epoch", self.page_id)) != (self.project, self.epoch):
            raise Conflict("稿件或轮次已变，请使用新链接")
        return page

    def html(self, version=None):
        """Adapt only the in-memory copy, including older interactive pages."""
        page = self.source(version)
        head, _, rest = page.rpartition("<script>")
        script, _, tail = rest.partition("</script>")
        original = script_hash(script)
        if original not in head[:2048] or "  function read(){" not in script or "  const notes=()" not in script:
            raise ValueError("无法识别此版本的审阅脚本")
        sync = Path(__file__).with_name("sync.js").read_text(encoding="utf-8")
        if hasattr(self, "choices"):
            options = "".join(f'<option value="{url}"{" selected" if url=="./" else ""}>{label}</option>'
                              for label, url in self.choices)
            head = re.sub(r'(<nav\b[^>]*>\s*)<strong>.*?</strong>',
                          lambda m: m[1] + '<select id="batchSelect" aria-label="选择修订批次" '
                          'style="max-width:100%;border:1px solid #b4cbd0;border-radius:7px;padding:7px;'
                          'font:600 14px var(--sans);color:#174d5b;background:white;cursor:pointer">'
                          + options + '</select>', head, count=1)
            sync += """
  const batchSelect = document.querySelector('#batchSelect');
  batchSelect?.addEventListener('change', () => {
    const url = batchSelect.value;
    batchSelect.value = './';
    if (busy || dirty || failed) {
      alert('请先完成当前批次的同步，再切换。');
      return;
    }
    if (typeof drafts !== 'undefined' && drafts.size &&
        !confirm('切换批次会丢弃未保存的批注草稿。仍要切换吗？')) return;
    if (url !== './') location.assign(url);
  });
"""
        snapshot = json.dumps(self.read(), ensure_ascii=True).replace("<", "\\u003c")
        # The inline adapter is shared by current and pre-sync offline manuscripts.
        script = (script[:script.index("  function read(){")] + sync
                  + script[script.index("  const notes=()"):])
        script = re.sub(r"  const key='paper-review\.v1\.'\+config\.project[^\n]*;", "", script, count=1)
        script = re.sub(r"  window.addEventListener\('storage',[^\n]*\n[^\n]*\n  \}\}?\);", "", script, count=1, flags=re.S)
        script = re.sub(r"    el\('p',persistent\?.*?\);\n",
                        "    el('p','批注与批准自动写入本机。导出仅用于备份或跨设备交接。');\n", script, count=1)
        script = script.replace("data.version!==1", "data.version!==1 || (data.epoch && data.epoch!==state.epoch)", 1)
        script = script.replace("请导出审阅记录后重新编译", "请重新生成审阅稿")
        script = script.replace("null /*VERSION*/", json.dumps(version), 1)
        script = script.replace("null /*RECORD*/", snapshot, 1)
        head = head.replace(original, script_hash(script) + "; connect-src 'self'", 1)
        return head + "<script>" + script + "</script>" + tail


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Never log the private link or its contents.

    def setup(self):
        super().setup()
        self.connection.settimeout(10)

    def reply(self, status, body="", kind="text/plain", download=False):
        data = body.encode("utf-8")
        self.send_response(status)
        if download:
            self.send_header("Content-Disposition", 'attachment; filename="review-offline.html"')
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def allowed(self, suffix):
        self.store, self.version = self.server.store, None
        return self.headers.get("Host") == self.server.host and self.path == self.server.route + suffix

    def do_HEAD(self):
        if not self.allowed(""):
            return self.reply(404)
        try:
            source = self.store.source(self.version)
            version = self.version or sha256(source.encode()).hexdigest()
        except (OSError, ValueError, KeyError):
            return self.reply(409)
        self.send_response(200)
        self.send_header("Cache-Control", "no-store")
        self.send_header("ETag", f'"{version}"')
        self.end_headers()

    def do_GET(self):
        if self.allowed("ready"):
            return self.reply(200, "ready")
        if self.allowed("offline.html"):
            try:
                page = self.store.source(self.version)
                return self.reply(200, page, "text/html", download=True)
            except (OSError, ValueError):
                return self.reply(409)
        if not self.allowed(""):
            return self.reply(404)
        self.server.last = time.monotonic()
        try:
            page = self.store.html(self.version)
        except (OSError, ValueError, KeyError):
            return self.reply(409, "审阅页已变更或无法读取，请刷新页面。")
        self.reply(200, page, "text/html")

    def commit(self, data):
        return self.store.write(data["next"], data["before"])

    def do_POST(self):
        if (not self.allowed("state") or self.headers.get("Origin") != "http://" + self.server.host
                or self.headers.get_content_type() != "application/json"):
            return self.reply(403)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= LIMIT:
                return self.reply(413)
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict) or not isinstance(data.get("before"), dict):
                return self.reply(400)
            current = self.commit(data)
        except Stale:
            return self.reply(412)
        except Conflict:
            return self.reply(409)
        except (KeyError, ValueError, RecursionError):
            return self.reply(400)
        except OSError:
            return self.reply(500)
        self.server.last = time.monotonic()
        self.reply(200, json.dumps(current, ensure_ascii=False), "application/json")


def serve(store):
    folder = store.path.parent
    endpoint = folder / (store.page_id + ".json")
    with locked(folder):
        link = json.loads(endpoint.read_text()) if endpoint.exists() else {}
        port = link.get("port", 0)
        route = link.get("route", "/" + secrets.token_urlsafe(24) + "/")
        try:
            server = ThreadingHTTPServer((HOST, port), Handler)
        except OSError:
            if not port:
                raise
            conn = HTTPConnection(HOST, port, timeout=1)
            try:
                conn.request("GET", route + "ready")
                if conn.getresponse().read(12) == b"ready":
                    print(f"http://{HOST}:{port}{route}", flush=True)
                    return
            except (OSError, HTTPException):
                pass
            finally:
                conn.close()
            raise ValueError("原端口被占用，请关闭占用进程后重试")
        server.host = f"{HOST}:{server.server_port}"
        server.store, server.route = store, route
        save(endpoint, json.dumps(dict(port=server.server_port, route=route)))
    with server:
        server.timeout = 5
        server.last = time.monotonic()
        print("http://" + server.host + route, flush=True)
        while time.monotonic() - server.last < 12 * 3600:
            server.handle_request()


def check_link(url, version):
    """仅向本机固定入口核验当前版本，不下载或写入批注。"""
    match = re.fullmatch(r"http://127\.0\.0\.1:(\d+)(/[a-zA-Z0-9_/-]+/)", url)
    if not match:
        raise ValueError("审阅链接格式不正确")
    conn = HTTPConnection(HOST, int(match[1]), timeout=12)
    try:
        conn.request("HEAD", match[2])
        response = conn.getresponse()
        if response.status != 200 or response.getheader("ETag") != f'"{version}"':
            raise ValueError(f"本机审阅页不可用或与本次出稿不符（HTTP {response.status}）")
    except (OSError, HTTPException) as error:
        raise ValueError("本机审阅链接验证失败，请检查本机服务") from error
    finally:
        conn.close()


def launch(page, imported=None, foreground=False, selection=None, source=None):
    import gateway
    root = storage.root_for(source or page, create=True)
    if not foreground and not gateway.installed(root):
        expected = sha256(page.read_text(encoding="utf-8").encode()).hexdigest()
        cmd = [sys.executable, str(Path(__file__).resolve()), "serve", str(page), "--foreground"]
        if source:
            cmd.extend(["--manuscript", str(source)])
        if imported:
            cmd.extend(["--import-state", str(imported)])
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, start_new_session=True, text=True)
        with proc.stdout:
            url = proc.stdout.readline().strip()
            if not url.startswith("http://127.0.0.1:"):
                raise ValueError(url + proc.stdout.read())
            check_link(url, expected)
            print(url, flush=True)
            print("本机审阅记录", Store(page, root).path)
            return
    store = Store(page, root)
    store.html()  # Check template compatibility before importing anything.
    if imported:
        store.write(json.loads(imported.read_text(encoding="utf-8")))
    if store.embedded or not store.path.exists():
        store.write(store.embedded or store.read())
    if gateway.installed(root):
        port = gateway.port_number(root)
        route, version = gateway.publish(store, store.source(), selection)
        url = f"http://{HOST}:{port}{route}"
        check_link(url, version)
        print(url, flush=True)
        return url
    serve(store)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("serve", "read", "link"))
    parser.add_argument("page", type=Path)
    parser.add_argument("--import-state", type=Path, help="首次迁入旧页导出的记录")
    parser.add_argument("--manuscript", type=Path, help="独立 HTML 所对应的项目手稿")
    parser.add_argument("--foreground", action="store_true", help="前台运行，Ctrl-C 停止")
    parser.add_argument("--batch", type=int, help="按列表编号读取该批的审阅记录")
    args = parser.parse_args()
    if args.batch is not None and (args.action != "read" or args.page.suffix.lower() not in (".tex", ".md", ".txt")):
        parser.error("--batch 只用于 read 手稿入口")
    try:
        if args.manuscript and (args.action == "link" or args.page.suffix.lower() not in (".html", ".htm")):
            raise ValueError("--manuscript 仅用于独立 HTML")
        if args.action == "link":
            root = storage.root_for(args.page)
            import gateway
            print(f"http://{HOST}:{gateway.port_number(root)}{gateway.resolve(args.page)}")
        elif args.action == "read":
            if args.page.suffix.lower() in (".tex", ".md", ".txt"):
                import gateway
                route = gateway.resolve(args.page)
                if args.batch is not None:
                    route += f"{args.batch}/"
                active = gateway.current(storage.root_for(args.page), route)
                if active is None:
                    raise ValueError("本机入口未提供该批次")
                store, _ = active
            else:
                store = Store(args.page, storage.root_for(args.manuscript or args.page))
            if not store.path.exists():
                raise ValueError("本轮没有同步文件，请核查是否使用了本机审阅链接")
            print(json.dumps(store.read(), ensure_ascii=False, indent=2))
        else:
            launch(args.page, args.import_state, args.foreground, source=args.manuscript)
    except (OSError, ValueError, KeyError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
