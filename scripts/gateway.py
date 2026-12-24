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


def home():
    return Path(os.environ.get("BILINGUAL_REVIEW_HOME",
                               Path.home()/".local"/"state"/"bilingual-paper-diff")).resolve()


def label():
    return "org.bilingual-paper-diff.review." + sha256(str(home()).encode()).hexdigest()[:12]


def plist():
    folder = home() if os.environ.get("BILINGUAL_REVIEW_HOME") else Path.home()/"Library"/"LaunchAgents"
    return folder / (label() + ".plist")


def configuration(port):
    return {"Label": label(),
            "ProgramArguments": ["/usr/bin/python3", "-IB", str(Path(__file__).resolve()), "activate"],
            "EnvironmentVariables": {"BILINGUAL_REVIEW_HOME": str(home())},
            "Sockets": {"Review": {"SockFamily": "IPv4", "SockNodeName": review.HOST,
                                    "SockServiceName": str(port), "SockType": "stream"}}}


def installed():
    return sys.platform == "darwin" and plist().is_file()


def port_number():
    config = plistlib.loads(plist().read_bytes())
    port = int(config["Sockets"]["Review"]["SockServiceName"])
    if config != configuration(port):
        raise ValueError("本机审阅服务来自另一安装位置，请先核对原设置")
    return port


def configure(action):
    if sys.platform != 'darwin':
        raise ValueError("此按需启动方式适用于 macOS")
    target = plist()
    domain = f"gui/{os.getuid()}"
    command = ["/bin/launchctl"]
    exists = target.exists()
    if exists:
        port = port_number()
    else:
        if action == "uninstall":
            return
        with socket.socket() as probe:
            probe.bind((review.HOST, 0))
            port = probe.getsockname()[1]
    loaded = not subprocess.run(command + ["print", domain + "/" + label()],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode
    if action == "uninstall":
        if loaded:
            subprocess.run(command + ["bootout", domain + "/" + label()], check=True)
        target.unlink()
        return
    if not exists:
        review.save(target, plistlib.dumps(configuration(port)).decode())
    if not loaded:
        try:
            subprocess.run(command + ["bootstrap", domain, str(target)], check=True)
        except subprocess.CalledProcessError:
            if not exists:
                target.unlink()
            raise
    print("本机按需审阅已启用", port)


def publish(store, page):
    """Publish only a private rendering. A new batch keeps the previous capability."""
    folder = store.path.parent.parent
    with review.locked(folder):
        config = folder / "active.json"
        token = json.loads(config.read_text())["token"] if config.exists() else secrets.token_urlsafe(24)
        version = sha256(page.encode()).hexdigest()
        record = dict(epoch=store.epoch, token=token, version=version, page_id=store.page_id)
        copy = folder / "current.page"
        review.save(copy, page)
        review.save(config, json.dumps(record))
    return f"/{store.project}/{token}/", version


def current(route):
    match = re.fullmatch(r"/([0-9a-f]{24})/([a-zA-Z0-9_-]{32})/",route)
    if not match:
        return
    project, token = match.groups()
    folder = home() / project
    try:
        item = json.loads((folder/"active.json").read_text())
    except FileNotFoundError:
        return
    if not secrets.compare_digest(item["token"], token):
        return
    store = review.Store.bound(folder/"current.page", project, item["epoch"], item["page_id"])
    return store, item["version"]


def resolve(source):
    project = sha256(str(source.resolve()).encode()).hexdigest()[:24]
    file = home() / project / "active.json"
    if not file.exists():
        raise ValueError("此手稿尚无已发布的审阅页")
    return f'/{project}/{json.loads(file.read_text())["token"]}/'


def submit(route, version, new, before):
    active = current(route)
    if not active:
        raise review.Stale()
    with review.locked(active[0].path.parent.parent):
        active = current(route)
        if not active or version != active[1]:
            raise review.Stale()
        return active[0].write(new, before)


class Gateway(review.Handler):
    def allowed(self, suffix):
        if self.headers.get('Host') != self.server.host or not self.path.endswith(suffix):
            return False
        self.route = self.path.removesuffix(suffix)
        active = current(self.route)
        if not active:
            return False
        self.store, self.version = active
        return True

    def commit(self, data):
        return submit(self.route, data.get("revision"), data["next"], data["before"])


def activate():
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
        server.host = f"{host}:{port}"
        server.daemon_threads = False
        server.timeout = 1
        server.last = time.monotonic()
        while time.monotonic() - server.last < 60:
            server.handle_request()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["install", "uninstall", "activate"])
    args = parser.parse_args()
    if args.action == "activate":
        activate()
    else:
        configure(args.action)
