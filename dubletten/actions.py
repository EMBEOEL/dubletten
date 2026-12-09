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
        log(f"  [{entry.source_label}] {entry.path}")
    return planned


def execute_deletion(planned: list, permanent: bool, log=print) -> tuple[int, int]:
    ok = 0
    failed = 0
    for entry in planned:
        try:
            entry.delete(permanent=permanent)
            ok += 1
        except Exception as exc:
            failed += 1
            log(f"Fehler bei {entry.path}: {exc}")
    return ok, failed


def _fmt(num: float) -> str:
    from .model import format_size
    return format_size(num)
