"""在 custom 上合入上游更新，保留 main 作为上游镜像。由根目录 update.bat 调用。"""

import subprocess
import sys
from pathlib import Path


PENDING = "refs/m7a/pending-custom"


def git(*args, capture=False):
    result = subprocess.run(
        ["git", *args],
        check=True,
        stdout=subprocess.PIPE if capture else None,
        encoding="utf-8",
        errors="replace",
        timeout=600,
    )
    return result.stdout.strip() if capture else None


def ref(name):
    return git("for-each-ref", "--format=%(objectname)", name, capture=True)


def check_workspace():
    if git("rev-parse", "--abbrev-ref", "HEAD", capture=True) != "custom":
        raise RuntimeError("请先切换到 custom 分支，更新脚本不会自动切换分支。")
    git_dir = Path(git("rev-parse", "--git-dir", capture=True))
    states = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-apply", "rebase-merge", "sequencer")
    if any((git_dir / state).exists() for state in states):
        raise RuntimeError("还有未完成的 Git 操作，请先处理后再更新。")
    changes = git("-c", "core.quotepath=false", "status", "--porcelain", "--ignore-submodules=none", capture=True)
    if changes:
        raise RuntimeError(f"以下文件有本地改动，请先提交并推送、暂存到 stash 或移走未跟踪的文件。\n{changes}")


def check_pip():
    subprocess.run([sys.executable, "-m", "pip", "--version"], check=True, timeout=30)


def fetch():
    origin = git("remote", "get-url", "origin", capture=True)
    upstream = git("remote", "get-url", "upstream", capture=True)
    push_urls = git("remote", "get-url", "--push", "--all", "origin", capture=True)
    if origin == upstream or push_urls != origin or "moesnow/march7thassistant" in origin.lower():
        raise RuntimeError("请检查远程地址。origin 应仅指向自己的 Fork，upstream 指向原项目。")
    for remote, branches in (("origin", ("custom", "main")), ("upstream", ("main",))):
        # 显式指定源分支，避免远端分支被删除后继续使用本地缓存。
        specs = [f"refs/heads/{b}:refs/remotes/{remote}/{b}" for b in branches]
        git("fetch", "--no-recurse-submodules", "--no-tags", remote, *specs)


def merge_updates():
    upstream = ref("refs/remotes/upstream/main")
    local_main = ref("refs/heads/main")
    for current in (local_main, ref("refs/remotes/origin/main")):
        if current and git("merge-base", current, upstream, capture=True) != current:
            raise RuntimeError("main 含有上游之外的提交，已停止更新以保留这些提交。")

    local = ref("refs/heads/custom")
    remote = ref("refs/remotes/origin/custom")
    if local != remote:
        base = git("merge-base", local, remote, capture=True)
        if base == local:
            git("merge", "--ff-only", "--no-overwrite-ignore", remote)
        elif base != remote or local != ref(PENDING):
            raise RuntimeError("custom 有未推送的提交或与 Fork 分叉，请先手动同步，避免意外公开本地提交。")

    before = ref("refs/heads/custom")
    try:
        git("merge", "--ff", "--no-overwrite-ignore", "--no-edit", "-m", "同步上游 main 到 custom", upstream)
    except subprocess.CalledProcessError:
        if Path(git("rev-parse", "--git-path", "MERGE_HEAD", capture=True)).exists():
            git("merge", "--abort")
            raise RuntimeError("合并上游失败，已撤销本次合并。请检查上方信息，手动处理冲突。") from None
        raise

    merged = ref("refs/heads/custom")
    if merged != before:
        # 安装或推送失败时，下一次只允许重试脚本自己生成的提交。
        git("update-ref", PENDING, merged)
    return local_main, upstream, merged


def install():
    print("[3/5] 更新子模块")
    try:
        git("submodule", "sync", "--recursive")
        git("submodule", "update", "--init", "--recursive")
    except subprocess.SubprocessError:
        raise RuntimeError(
            "子模块未完成更新。请检查网络及子模块内的本地改动，"
            "执行 git submodule update --init --recursive 成功后再运行更新脚本。"
        ) from None
    print("[4/5] 安装依赖并编译翻译文件")
    subprocess.run([sys.executable, "-m", "pip", "install", "-r", "requirements.txt"], check=True, timeout=1200)
    subprocess.run([sys.executable, "-m", "tools.i18n", "compile"], check=True, timeout=120)


def main():
    try:
        print("[1/5] 检查工作区并获取 Fork 和上游更新")
        check_workspace()
        check_pip()
        fetch()
        print("[2/5] 同步 custom 并合入上游 main")
        check_workspace()
        local_main, upstream, merged = merge_updates()
        install()
        print("[5/5] 同步 main 和 custom 到自己的 Fork")
        check_workspace()
        if ref("refs/heads/custom") != merged:
            raise RuntimeError("更新期间 custom 已改变，请检查本地提交后重试。")
        if local_main != upstream:
            if "branch refs/heads/main" in git("worktree", "list", "--porcelain", capture=True).splitlines():
                raise RuntimeError("main 正在另一个工作目录使用，请切换该目录的分支后重试。")
            # 只更新已检查过的旧值，不覆盖更新期间其他窗口在 main 上产生的提交。
            git("update-ref", "refs/heads/main", upstream, local_main)
        if ref("refs/remotes/origin/main") != upstream or ref("refs/remotes/origin/custom") != merged:
            # 任一分支不能快进时，服务器拒绝整次推送。
            git("push", "--atomic", "origin", f"{upstream}:refs/heads/main", f"{merged}:refs/heads/custom")
        git("update-ref", "-d", PENDING)
    except (OSError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"更新未完成。{error}", file=sys.stderr)
        return 1
    print(f"更新完成。main {upstream[:8]}，当前运行 custom {merged[:8]}。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
