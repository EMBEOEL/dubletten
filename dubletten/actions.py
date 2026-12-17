from __future__ import annotations

import os


def delete_local(path: str, permanent: bool = False) -> None:
    if permanent:
        os.remove(path)
        return
    from send2trash import send2trash
    send2trash(path)


def plan_deletion(marked: dict[int, object], permanent: bool, dry_run: bool, log=print):
    planned = list(marked.values())
    total = sum(e.size for e in planned)
    mode = "ENDGÜLTIG löschen" if permanent else "in den Papierkorb verschieben"
    verb = "Würde" if dry_run else "Lösche"
    log(f"{verb} {len(planned)} Dateien ({_fmt(total)}) {mode}:")
    for entry in planned:
        log(f"  {entry.path}")
    return planned


def execute_deletion(planned: list, permanent: bool, log=print,
                     progress=None, should_stop=None) -> tuple[int, int, list]:
    ok = 0
    failed = 0
    deleted = []
    total = len(planned)
    for index, entry in enumerate(planned, 1):
        if should_stop is not None and should_stop():
            break
        try:
            entry.delete(permanent=permanent)
            ok += 1
            deleted.append(entry)
        except Exception as exc:
            failed += 1
            log(f"Fehler bei {entry.path}: {exc}")
        if progress is not None:
            progress("Löschen", index, total)
    return ok, failed, deleted


def _fmt(num: float) -> str:
    from .model import format_size
    return format_size(num)
