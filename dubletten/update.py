from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_DIR = PACKAGE_DIR.parent
MAIN_BRANCH = "main"


def _git(repo: Path, *args, timeout: float = 120):
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=timeout,
    )


def is_updatable(repo: Path | None = None) -> bool:
    repo = repo or REPO_DIR
    return (repo / ".git").exists() and shutil.which("git") is not None


def current_commit(repo: Path | None = None) -> str | None:
    repo = repo or REPO_DIR
    if not is_updatable(repo):
        return None
    result = _git(repo, "rev-parse", "--short", "HEAD")
    return result.stdout.strip() if result.returncode == 0 else None


def version_number(repo: Path | None = None) -> int | None:
    repo = repo or REPO_DIR
    if not is_updatable(repo):
        return None
    result = _git(repo, "rev-list", "--count", "HEAD")
    if result.returncode != 0:
        return None
    try:
        return int(result.stdout.strip())
    except ValueError:
        return None


def check_for_updates(repo: Path | None = None) -> dict | None:
    repo = repo or REPO_DIR
    if not is_updatable(repo):
        return None
    status = _git(repo, "status", "--porcelain")
    if status.returncode != 0:
        return None
    fetch = _git(repo, "fetch", "origin", MAIN_BRANCH)
    if fetch.returncode != 0:
        return {"error": fetch.stderr.strip() or "git fetch fehlgeschlagen"}
    branch = _git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    current = _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()
    remote = _git(repo, "rev-parse", "--short", f"origin/{MAIN_BRANCH}").stdout.strip()
    count = _git(repo, "rev-list", "--count", f"HEAD..origin/{MAIN_BRANCH}")
    behind = int(count.stdout.strip() or 0) if count.returncode == 0 else 0
    return {
        "branch": branch,
        "current": current,
        "remote": remote,
        "behind": behind,
        "dirty": bool(status.stdout.strip()),
    }


def perform_update(repo: Path | None = None, log=print) -> dict:
    repo = repo or REPO_DIR
    info = check_for_updates(repo)
    if info is None:
        return {"updated": False, "error": "Kein git-Repository – bitte ZIP neu laden."}
    if "error" in info:
        return {"updated": False, "error": info["error"]}
    if info["behind"] == 0:
        return {"updated": False, "info": "Bereits auf dem neuesten Stand."}
    if info["dirty"]:
        return {"updated": False, "error": "Lokale Änderungen vorhanden – bitte zuerst sichern oder verwerfen."}

    if info["branch"] != MAIN_BRANCH:
        log(f"Wechsle von '{info['branch']}' auf '{MAIN_BRANCH}' ...")
        checkout = _git(repo, "checkout", MAIN_BRANCH)
        if checkout.returncode != 0:
            checkout = _git(repo, "checkout", "-b", MAIN_BRANCH, f"origin/{MAIN_BRANCH}")
        if checkout.returncode != 0:
            return {"updated": False, "error": checkout.stderr.strip()}

    log("Lade Updates ...")
    merge = _git(repo, "merge", "--ff-only", f"origin/{MAIN_BRANCH}")
    if merge.returncode != 0:
        return {"updated": False, "error": merge.stderr.strip() or "Update fehlgeschlagen."}

    new_version = _git(repo, "rev-parse", "--short", "HEAD").stdout.strip()
    log(f"Update abgeschlossen: {info['current']} → {new_version}")
    return {"updated": True, "previous": info["current"], "current": new_version}
