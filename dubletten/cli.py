from __future__ import annotations

import argparse
import json
import sys

from .actions import execute_deletion, plan_deletion
from .app import ScanOptions, ScanSession
from .model import format_size
from .rules import KEEP_LABELS, KEEP_LARGEST, KEEP_NEWEST, KEEP_OLDEST, KeepRule, apply_rule


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dubletten",
        description="Findet doppelte Dateien in lokalen Ordnern – auch in "
                    "eingebundenen Cloud-Laufwerken (z. B. pCloud Drive, rclone mount).",
    )
    parser.add_argument("--scan", action="append", default=[],
                        help="Ordner zum Scannen (mehrfach angebbar, auch Cloud-Mounts)")
    parser.add_argument("--keep", choices=[KEEP_NEWEST, KEEP_OLDEST, KEEP_LARGEST],
                        default=KEEP_NEWEST, help="Welche Datei behalten wird")
    parser.add_argument("--prefer-folder", default="",
                        help="Dateien aus diesem Ordner bevorzugt behalten (Text im Pfad)")
    parser.add_argument("--types", default="bilder,musik,dokumente,videos",
                        help="Kommaliste aus: bilder, musik, dokumente, videos, alle "
                             "(Standard: bilder,musik,dokumente,videos)")
    parser.add_argument("--quick", action="store_true",
                        help="Schnellsuche: nur exakte Duplikate, ohne visuellen Bildvergleich")
    parser.add_argument("--include-hidden", action="store_true",
                        help="Versteckte Ordner einbeziehen")
    parser.add_argument("--min-size", type=int, default=0,
                        help="Dateien kleiner als diese Bytes überspringen")
    parser.add_argument("--permanent", action="store_true",
                        help="Endgültig löschen statt Papierkorb")
    parser.add_argument("--delete", action="store_true",
                        help="Gefundene Duplikate tatsächlich löschen "
                             "(ohne dieses Flag: nur anzeigen/Trockenlauf)")
    parser.add_argument("--all-types", action="store_true",
                        help="Alle Dateitypen prüfen (wie --types alle)")
    parser.add_argument("--report", metavar="DATEI",
                        help="Ergebnis als JSON in DATEI schreiben")
    parser.add_argument("--gui", action="store_true", help="Grafische Oberfläche starten")
    return parser


TYPE_ALIASES = {
    "bilder": "image", "image": "image",
    "musik": "audio", "audio": "audio",
    "dokumente": "doc", "dokument": "doc", "doc": "doc",
    "videos": "video", "video": "video",
}


def parse_types(value: str, all_types: bool) -> frozenset | None:
    if all_types:
        return None
    names = [name.strip().lower() for name in value.split(",") if name.strip()]
    if not names or "alle" in names or "all" in names:
        return None
    categories = set()
    for name in names:
        if name not in TYPE_ALIASES:
            raise SystemExit(
                f"Unbekannter Dateityp '{name}'. Erlaubt: bilder, musik, dokumente, "
                "videos, alle")
        categories.add(TYPE_ALIASES[name])
    return frozenset(categories)


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.gui or not args.scan:
        from .gui import run_gui
        return run_gui()

    options = ScanOptions(
        roots=args.scan,
        include_categories=parse_types(args.types, args.all_types),
        include_hidden=args.include_hidden,
        min_size=args.min_size,
        visual_compare=not args.quick,
        mode="exact" if args.quick else "both",
    )
    session = ScanSession(options, log=lambda msg: print(msg, flush=True))
    groups = session.run()

    rule = KeepRule(mode=args.keep, prefer_folder=args.prefer_folder)
    print()
    total_wasted = 0
    marked = apply_rule(groups, rule)
    for number, group in enumerate(groups, 1):
        keeper = rule.keeper(group.entries)
        total_wasted += group.wasted_size
        print(f"Gruppe {number} ({len(group.entries)} Dateien, "
              f"{format_size(group.wasted_size)} doppelt, "
              f"{'bestätigt' if group.verified else 'unverifiziert'}):")
        for entry in group.entries:
            role = "BEHALTEN" if entry is keeper else "löschen?"
            print(f"  [{role:8s}] {format_size(entry.size)} "
                  f"{entry.modified:%Y-%m-%d %H:%M} {entry.path}")
    print()
    print(f"{len(groups)} Gruppen, {format_size(total_wasted)} doppelter Speicherplatz.")

    if args.report:
        with open(args.report, "w", encoding="utf-8") as fh:
            json.dump(_report(groups, rule), fh, indent=2, ensure_ascii=False)
        print(f"Bericht geschrieben: {args.report}")

    planned = plan_deletion(marked, permanent=args.permanent, dry_run=not args.delete,
                            log=print)
    if not planned:
        return 0
    if not args.delete:
        print("Trockenlauf: Es wurde nichts gelöscht. Mit --delete tatsächlich löschen.")
        return 0
    answer = input(f"{len(planned)} Dateien "
                   f"{'ENDGÜLTIG löschen' if args.permanent else 'in den Papierkorb verschieben'}? "
                   "(ja/Nein): ").strip().lower()
    if answer not in ("ja", "j", "y", "yes"):
        print("Abgebrochen, nichts gelöscht.")
        return 0
    ok, failed, _deleted = execute_deletion(planned, permanent=args.permanent, log=print)
    print(f"Fertig: {ok} gelöscht, {failed} fehlgeschlagen.")
    return 0 if failed == 0 else 1


def _report(groups, rule: KeepRule) -> dict:
    result = []
    for number, group in enumerate(groups, 1):
        keeper = rule.keeper(group.entries)
        result.append({
            "group": number,
            "verified": group.verified,
            "keep": _entry_json(keeper),
            "duplicates": [_entry_json(e) for e in group.entries if e is not keeper],
        })
    return {"groups": result}


def _entry_json(entry) -> dict:
    return {
        "path": entry.path,
        "size": entry.size,
        "modified": entry.modified.isoformat(),
        "category": entry.category,
    }


if __name__ == "__main__":
    sys.exit(main())
