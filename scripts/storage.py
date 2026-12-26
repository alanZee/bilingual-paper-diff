"""Keep manuscript review files in the project, with a stable local service alias."""
import ctypes
import json
import mmap
import os
from pathlib import Path
import re
import subprocess
import sys

import gateway
import review

DIRECTORY = ".bilingual-paper-diff"
IDENTIFIER = re.compile("[0-9a-f]{24}")


def _exchange(old, link):
    """Swap the old directory with its forwarding link without a gap for live writers."""
    libc = ctypes.CDLL(None, use_errno=True)
    a, b = os.fsencode(old), os.fsencode(link)
    if sys.platform == "darwin":
        error = libc.renamex_np(a, b, 2)  # RENAME_SWAP
    elif sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        error = libc.renameat2(-100, a, -100, b, 2)  # AT_FDCWD, RENAME_EXCHANGE
    else:
        raise ValueError("系统不支持原子迁移，已保留旧目录")
    if error:
        raise OSError(ctypes.get_errno(), "无法原子迁移，请核对权限和磁盘，旧目录未改动")


def _private_root(repo):
    root = repo / DIRECTORY
    git = ["git", "--no-optional-locks", "-C", str(repo)]
    if root.is_symlink() or subprocess.check_output(git + ["ls-files", "-z", "--", DIRECTORY]):
        raise ValueError("审阅目录是链接或包含 Git 已跟踪的文件，未写入审阅数据")
    root.mkdir(mode=0o700, exist_ok=True)
    exclude = root / ".gitignore"
    if exclude.is_symlink():
        raise ValueError("审阅目录的忽略规则不能是链接")
    if not exclude.exists():
        with exclude.open("x", encoding="utf-8") as handle:
            handle.write("*\n")
    if exclude.read_text(encoding="utf-8").strip() != "*":
        raise ValueError("审阅目录缺少完整的 Git 忽略规则，未写入审阅数据")
    return root


def session(repo, hub, project, action):
    """Status without changes is read-only. Explicit legacy sessions bypass this."""
    base = repo / DIRECTORY
    folder = base / project
    old = hub / project
    if base.is_symlink() or not IDENTIFIER.fullmatch(project):
        raise ValueError("审阅目录或稿件标识无效")
    if old.is_symlink() and Path(os.readlink(old)) != folder:
        raise ValueError("本机入口已指向其他位置，未更改任何记录")
    # An interrupted swap can leave the uninstalled link pointing to itself.
    pending = (folder.is_symlink() and Path(os.readlink(folder)) == folder
               and not old.is_symlink() and old.is_dir())
    if folder.is_symlink() and not pending:
        raise ValueError("拒绝使用链接作为项目数据目录")
    if action == "status":
        return folder if not pending and folder.is_dir() else old
    if action == "migrate" and not (old.is_dir() or folder.is_dir()):
        raise ValueError("找不到此稿件的审阅数据")
    if old.is_symlink() and not folder.is_dir():
        raise ValueError("本机入口所指的项目数据已缺失，未创建空白记录")
    if old.exists() and not old.is_symlink() and not pending and folder.exists() and old != folder:
        raise ValueError("项目与旧目录均有数据，未合并或覆盖")
    _private_root(repo)
    if old.is_symlink():
        return folder
    if old == folder or not old.exists():
        folder.mkdir(mode=0o700, exist_ok=True)
        if old != folder:
            hub.mkdir(mode=0o700, parents=True, exist_ok=True)
            old.symlink_to(folder, target_is_directory=True)
        return folder
    # The service holds the same lock for every publication and feedback write.
    with review.locked(old):
        if old.is_symlink():
            if not old.samefile(folder):
                raise ValueError("审阅入口已变，请重试")
            return folder
        if old.stat().st_dev != base.stat().st_dev:
            raise ValueError("旧记录与项目位于不同磁盘，未移动或删除数据")
        start = old / "round.json"
        if start.exists() and json.loads(start.read_text(encoding="utf-8"))["project"] != project:
            raise ValueError("旧记录属于另一稿件")
        if not pending:
            folder.symlink_to(folder, target_is_directory=True)
        try:
            _exchange(old, folder)
        finally:
            if folder.is_symlink() and Path(os.readlink(folder)) == folder:
                folder.unlink()
    return folder


def prune(folder, project, version):
    """Only remove unlisted, tool-owned pages. An uncertain manifest keeps every file."""
    removed = 0
    try:
        with review.locked(folder):
            item = json.loads((folder / "active.json").read_text(encoding="utf-8"))
            if item["version"] != version:
                return 0
            listed = gateway.versions(item)
            if "batches" in item and "selected" not in item:
                raise ValueError("分批清单不完整")
            if "selected" in item:
                current = listed[item["selected"]]
                if (current["epoch"], current["version"]) != (item["epoch"], item["version"]):
                    raise ValueError("分批清单与当前页不符")
            keep = {item["epoch"]} | {entry["epoch"] for entry in listed.values()}
            for key in keep:
                if not IDENTIFIER.fullmatch(key):
                    raise ValueError("批次标识无效")
                page = folder / "current.page" if key == item["epoch"] else folder / key / "review.page"
                if not page.is_file() or page.is_symlink() or page.parent.is_symlink():
                    raise ValueError("活动审阅页缺失或路径异常")
            marker = f'name="paper-review" content="{project}"'.encode()
            for batch in folder.iterdir():
                if (not IDENTIFIER.fullmatch(batch.name) or batch.name in keep
                        or batch.is_symlink() or not batch.is_dir()):
                    continue
                page = batch / "review.page"
                state = batch / "review-state.json"
                if (not page.is_file() or page.is_symlink() or not state.is_file() or state.is_symlink()):
                    continue
                with page.open("rb") as handle:
                    if marker not in handle.read(1024):
                        continue
                    with mmap.mmap(handle.fileno(), 0, access=mmap.ACCESS_READ) as content:
                        info = review.settings(content)
                        size = len(content)
                if not info.get("git") or info.get("project") != project or info.get("epoch") != batch.name:
                    continue
                data = json.loads(state.read_text(encoding="utf-8"))
                if data.get("project") != project or data.get("epoch") != batch.name:
                    continue
                page.unlink()
                removed += size
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        print("已暂停清理旧页，审阅记录保留。", error, file=sys.stderr)
    return removed
