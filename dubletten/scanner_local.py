from __future__ import annotations

import os
from datetime import datetime, timezone

from .hashing import sha256_file
from .model import FileEntry, category_for

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".cache", ".venv", "venv", "$RECYCLE.BIN", "System Volume Information"}


class ScanCancelled(Exception):
    pass


def scan_local(
    roots: list[str],
    log=print,
    min_size: int = 0,
    categories: frozenset | None = None,
    include_hidden: bool = False,
    progress=None,
    should_stop=None,
) -> list[FileEntry]:
    entries: list[FileEntry] = []
    for root in roots:
        root = os.path.abspath(os.path.expanduser(root))
        if not os.path.exists(root):
            log(f"Überspringe (nicht gefunden): {root}")
            continue
        if os.path.isfile(root):
            entry = _make_entry(root, min_size, categories)
            if entry:
                entries.append(entry)
            continue
        log(f"Scanne Ordner: {root}")
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            dirnames[:] = sorted(
                d for d in dirnames
                if (include_hidden or not d.startswith(".")) and d not in SKIP_DIRS
            )
            for name in sorted(filenames):
                full = os.path.join(dirpath, name)
                if os.path.islink(full):
                    continue
                entry = _make_entry(full, min_size, categories)
                if entry:
                    entries.append(entry)
                if should_stop and should_stop():
                    raise ScanCancelled
                if progress and len(entries) % 250 == 0:
                    progress("Suche Dateien", len(entries), None)
    log(f"{len(entries)} Dateien gefunden.")
    return entries


def _make_entry(path: str, min_size: int, categories: frozenset | None) -> FileEntry | None:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    size = stat.st_size
    if size < min_size:
        return None
    category = category_for(os.path.basename(path))
    if categories is None:
        return FileEntry(
            path=path,
            ident=path,
            size=size,
            modified=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
            category=category,
        )
    if category not in categories or size == 0:
        return None
    return FileEntry(
        path=path,
        ident=path,
        size=size,
        modified=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
        category=category,
    )


def compute_local_digests(entries: list[FileEntry], log=print, progress=None, should_stop=None) -> None:
    total = len(entries)
    step = max(1, total // 200)
    for i, entry in enumerate(entries):
        if should_stop and should_stop():
            raise ScanCancelled
        if entry.digest is None:
            try:
                entry.digest = sha256_file(entry.ident)
                entry.digest_algo = "sha256"
            except OSError as exc:
                log(f"Nicht lesbar: {entry.path} ({exc})")
        if progress and ((i + 1) % step == 0 or i + 1 == total):
            progress("Prüfsummen berechnen", i + 1, total)
    log("Prüfsummen abgeschlossen.")
