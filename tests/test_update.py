import subprocess

from dubletten import update as updater


def run(*args, cwd=None):
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result


def make_repo_with_remote(tmp_path):
    bare = tmp_path / "origin.git"
    run("git", "init", "--bare", "-b", "main", str(bare))
    work = tmp_path / "work"
    run("git", "clone", str(bare), str(work))
    run("git", "config", "user.email", "test@example.com", cwd=work)
    run("git", "config", "user.name", "Test", cwd=work)
    (work / "datei.txt").write_text("v1")
    run("git", "add", "datei.txt", cwd=work)
    run("git", "commit", "-m", "v1", cwd=work)
    run("git", "push", "-u", "origin", "main", cwd=work)
    return work, bare


def push_new_commit(tmp_path, bare):
    other = tmp_path / "other"
    run("git", "clone", str(bare), str(other))
    run("git", "config", "user.email", "test@example.com", cwd=other)
    run("git", "config", "user.name", "Test", cwd=other)
    (other / "datei.txt").write_text("v2")
    run("git", "add", "datei.txt", cwd=other)
    run("git", "commit", "-m", "v2", cwd=other)
    run("git", "push", "origin", "main", cwd=other)


def test_check_and_perform_update(tmp_path):
    work, bare = make_repo_with_remote(tmp_path)
    assert updater.is_updatable(work)

    info = updater.check_for_updates(work)
    assert info is not None
    assert info["behind"] == 0
    assert not info["dirty"]

    push_new_commit(tmp_path, bare)
    info = updater.check_for_updates(work)
    assert info["behind"] == 1
    assert info["remote"] != info["current"]

    result = updater.perform_update(work, log=lambda *a: None)
    assert result["updated"]
    assert result["current"] == info["remote"]

    after = updater.check_for_updates(work)
    assert after["behind"] == 0
    assert (work / "datei.txt").read_text() == "v2"


def test_update_switches_branch_to_main(tmp_path):
    work, bare = make_repo_with_remote(tmp_path)
    run("git", "checkout", "-b", "feature", cwd=work)
    push_new_commit(tmp_path, bare)

    result = updater.perform_update(work, log=lambda *a: None)
    assert result["updated"]

    branch = run("git", "rev-parse", "--abbrev-ref", "HEAD", cwd=work).stdout.strip()
    assert branch == "main"
    assert (work / "datei.txt").read_text() == "v2"


def test_update_refuses_with_local_changes(tmp_path):
    work, bare = make_repo_with_remote(tmp_path)
    (work / "lokal.txt").write_text("ungepushed")
    run("git", "add", "lokal.txt", cwd=work)
    push_new_commit(tmp_path, bare)

    result = updater.perform_update(work, log=lambda *a: None)
    assert not result["updated"]
    assert "Lokale Änderungen" in result["error"]


def test_version_number(tmp_path):
    work, bare = make_repo_with_remote(tmp_path)
    number = updater.version_number(work)
    assert isinstance(number, int)
    assert number >= 1

    push_new_commit(tmp_path, bare)
    result = updater.perform_update(work, log=lambda *a: None)
    assert result["updated"]
    assert updater.version_number(work) == number + 1

    plain = tmp_path / "plain"
    plain.mkdir()
    assert updater.version_number(plain) is None


def test_current_commit(tmp_path):
    work, bare = make_repo_with_remote(tmp_path)
    commit = updater.current_commit(work)
    assert commit is not None
    assert len(commit) == 7

    plain = tmp_path / "plain"
    plain.mkdir()
    assert updater.current_commit(plain) is None


def test_check_returns_none_without_git(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    (plain / "datei.txt").write_text("kein repo")
    assert updater.check_for_updates(plain) is None
