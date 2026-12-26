"""用本地 Git 仓库验证自用分支更新，不访问 GitHub 或安装依赖。"""
from pathlib import Path
from subprocess import check_output
from unittest.mock import Mock

import pytest

from tools import update_custom


def git(*args):
    return check_output(["git", *args], encoding="utf-8").strip()


def commit(name, content):
    Path(name).write_text(content, encoding="utf-8")
    git("add", name)
    git("commit", "-m", content)


def remote(branch):
    return git("--git-dir=../origin.git", "rev-parse", branch)


@pytest.fixture
def fork(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    monkeypatch.chdir(tmp_path)
    git("init", "--bare", "upstream.git")
    git("init", "--bare", "origin.git")
    git("init", "work")
    monkeypatch.chdir(tmp_path / "work")
    git("config", "user.name", "Test")
    git("config", "user.email", "test@example.invalid")
    git("remote", "add", "origin", "../origin.git")
    git("remote", "add", "upstream", "../upstream.git")
    git("symbolic-ref", "HEAD", "refs/heads/main")
    commit("source.txt", "base")
    git("checkout", "-b", "custom")
    commit("custom.txt", "custom")
    git("push", "-u", "origin", "main", "custom")
    git("checkout", "-b", "author", "main")
    commit("source.txt", "official")
    git("push", "../upstream.git", "HEAD:refs/heads/main")
    git("checkout", "custom")
    install = Mock()
    monkeypatch.setattr(update_custom, "check_pip", Mock())
    monkeypatch.setattr(update_custom, "install", install)
    return install


def test_sync_keeps_both_sides_and_is_idempotent(fork):
    git("checkout", "-b", "other-machine")
    commit("other.txt", "remote change")
    git("push", "../origin.git", "HEAD:refs/heads/custom")
    git("checkout", "custom")

    assert update_custom.main() == 0
    assert git("rev-parse", "main") == remote("main") == git("rev-parse", "author")
    assert git("symbolic-ref", "--short", "HEAD") == "custom"
    assert Path("source.txt").read_text(encoding="utf-8") == "official"
    assert Path("custom.txt").read_text(encoding="utf-8") == "custom"
    assert Path("other.txt").read_text(encoding="utf-8") == "remote change"
    synced = git("rev-parse", "HEAD")
    assert remote("custom") == synced
    assert update_custom.main() == 0
    assert git("rev-parse", "HEAD") == remote("custom") == synced


def test_conflict_aborts_only_the_new_merge(fork):
    commit("source.txt", "custom change")
    git("push", "origin", "custom")
    before = remote("main"), remote("custom")
    assert update_custom.main() != 0
    assert not Path(".git/MERGE_HEAD").exists()
    assert git("status", "--porcelain") == ""
    assert git("rev-parse", "HEAD") == before[1]
    assert (remote("main"), remote("custom")) == before
    fork.assert_not_called()


@pytest.mark.parametrize("case", ["dirty", "local_commit", "wrong_branch"])
def test_unsafe_start_preserves_local_state_and_does_not_push(fork, case):
    if case == "dirty":
        Path("custom.txt").write_text("work in progress", encoding="utf-8")
    elif case == "local_commit":
        commit("private.txt", "unpublished")
    else:
        git("checkout", "main")
    before = remote("main"), remote("custom")
    head, diff = git("rev-parse", "HEAD"), git("diff")
    assert update_custom.main() != 0
    assert (git("rev-parse", "HEAD"), git("diff")) == (head, diff)
    assert (remote("main"), remote("custom")) == before
    fork.assert_not_called()


def test_install_failure_defers_both_pushes_until_retry(fork):
    before = remote("main"), remote("custom")
    fork.side_effect = RuntimeError("install failed")
    assert update_custom.main() != 0
    assert (remote("main"), remote("custom")) == before
    fork.side_effect = None
    assert update_custom.main() == 0
    assert fork.call_count == 2
    assert remote("main") == git("rev-parse", "author")
    assert remote("custom") == git("rev-parse", "HEAD") != before[1]


def test_concurrent_fork_update_rejects_both_pushes(fork):
    git("checkout", "-b", "other-machine")
    commit("changed.txt", "another push")
    git("checkout", "custom")
    original_main = remote("main")
    fork.side_effect = lambda: git("push", "../origin.git", "other-machine:refs/heads/custom")

    assert update_custom.main() != 0
    assert remote("main") == original_main
    assert remote("custom") == git("rev-parse", "other-machine")
    assert git("symbolic-ref", "--short", "HEAD") == "custom"
    assert git("status", "--porcelain") == ""


def test_rejected_push_can_retry_without_another_merge(fork):
    before = remote("main"), remote("custom")
    git("--git-dir=../origin.git", "config", "receive.denyCurrentBranch", "refuse")
    git("--git-dir=../origin.git", "config", "core.bare", "false")
    git("--git-dir=../origin.git", "symbolic-ref", "HEAD", "refs/heads/custom")
    assert update_custom.main() != 0
    assert (remote("main"), remote("custom")) == before
    merged = git("rev-parse", "HEAD")
    assert merged != before[1]

    git("--git-dir=../origin.git", "config", "core.bare", "true")
    assert update_custom.main() == 0
    assert remote("custom") == merged
    assert remote("main") == git("rev-parse", "author")
