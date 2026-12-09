from __future__ import annotations

import os
from datetime import datetime, timezone

from .hashing import sha256_file
from .model import SOURCE_LOCAL, FileEntry, category_for

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".cache", ".venv", "venv", "$RECYCLE.BIN", "System Volume Information"}


def scan_local(
    roots: list[str],
    log=print,
    min_size: int = 0,
    only_media: bool = True,
    include_hidden: bool = False,
) -> list[FileEntry]:
    entries: list[FileEntry] = []
    for root in roots:
        root = os.path.abspath(os.path.expanduser(root))
        if not os.path.exists(root):
            log(f"Überspringe (nicht gefunden): {root}")
            continue
        if os.path.isfile(root):
            entry = _make_entry(root, min_size, only_media)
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
                entry = _make_entry(full, min_size, only_media)
                if entry:
                    entries.append(entry)
    log(f"{len(entries)} Dateien lokal gefunden.")
    return entries


def _make_entry(path: str, min_size: int, only_media: bool) -> FileEntry | None:
    try:
        stat = os.stat(path)
    except OSError:
        return None
    size = stat.st_size
    if size < min_size:
        return None
    name = os.path.basename(path)
    category = category_for(name)
    if only_media and size > 0 and category == "other":
        return None
    if only_media and size == 0:
        return None
    return FileEntry(
        source=SOURCE_LOCAL,
        path=path,
        ident=path,
        size=size,
        modified=datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc),
        category=category,
    )


def compute_local_digests(entries: list[FileEntry], log=print) -> None:
    for i, entry in enumerate(entries):
        if entry.digest is None:
            try:
                entry.digest = sha256_file(entry.ident)
                entry.digest_algo = "sha256"
            except OSError as exc:
                log(f"Nicht lesbar: {entry.path} ({exc})")
        if (i + 1) % 200 == 0:
            log(f"Prüfsummen: {i + 1}/{len(entries)}")
    log("Prüfsummen abgeschlossen.")
