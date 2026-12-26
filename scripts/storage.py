"""Keep manuscript review files in the project, without redirects through user storage."""
import json
import mmap
from pathlib import Path
import re
import subprocess
import sys


DIRECTORY = ".bilingual-paper-diff"
IDENTIFIER = re.compile("[0-9a-f]{24}")


def root_for(source, create=False):
    """Resolve a file's worktree, independently of the command's working directory."""
    path = source.resolve()
    result = subprocess.run(["git", "--no-optional-locks", "-C", str(path.parent),
                             "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    if result.returncode:
        # A standalone HTML can also be served outside version control.
        if path.suffix.lower() not in (".html", ".htm"):
            raise ValueError("无法定位手稿所属 Git 项目")
        repo = path.parent
    else:
        repo = Path(result.stdout.rstrip("\n")).resolve()
    root = repo / DIRECTORY
    if root.is_symlink():
        raise ValueError("审阅目录不能是链接")
    if create:
        _private_root(repo, tracked=not result.returncode)
    return root


def _private_root(repo, tracked=True):
    root = repo / DIRECTORY
    git = ["git", "--no-optional-locks", "-C", str(repo)]
    if root.is_symlink() or (tracked and subprocess.check_output(git + ["ls-files", "-z", "--", DIRECTORY])):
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


def session(root, project):
    folder = root / project
    if root.is_symlink() or folder.is_symlink() or not IDENTIFIER.fullmatch(project):
        raise ValueError("审阅目录或稿件标识无效")
    return folder


def prune(folder, project, version):
    """Only remove unlisted, tool-owned pages. An uncertain manifest keeps every file."""
    import gateway
    import review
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
