from __future__ import annotations

import base64
import json
from pathlib import Path

CACHE_PATH = Path.home() / ".cache" / "dubletten-cache.json"


def load(path: Path | None = None) -> dict:
    cache_file = path or CACHE_PATH
    try:
        with open(cache_file, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save(cache: dict, path: Path | None = None) -> None:
    cache_file = path or CACHE_PATH
    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        with open(cache_file, "w", encoding="utf-8") as fh:
            json.dump(cache, fh)
    except Exception:
        pass


def _matches(hit: dict, entry) -> bool:
    if hit.get("size") != entry.size:
        return False
    try:
        if abs(float(hit.get("mtime", 0)) - entry.modified.timestamp()) > 1.5:
            return False
    except (TypeError, ValueError):
        return False
    return True


def apply(entries: list, cache: dict) -> int:
    reused = 0
    for entry in entries:
        hit = cache.get(entry.path)
        if not hit or not _matches(hit, entry):
            continue
        if entry.digest is None and hit.get("digest"):
            entry.digest = hit["digest"]
            entry.digest_algo = hit.get("algo", "sha256")
            reused += 1
        if entry.phashes is None and hit.get("phashes"):
            entry.phashes = tuple(hit["phashes"])
        if "thumb" not in entry.extra and hit.get("thumb"):
            try:
                entry.extra["thumb"] = base64.b64decode(hit["thumb"])
            except Exception:
                pass
        if "chist" not in entry.extra and hit.get("chist"):
            try:
                entry.extra["chist"] = base64.b64decode(hit["chist"])
            except Exception:
                pass
    return reused


def update(cache: dict, entries: list) -> None:
    for entry in entries:
        if entry.digest is None and entry.phashes is None:
            continue
        thumb = entry.extra.get("thumb")
        chist = entry.extra.get("chist")
        cache[entry.path] = {
            "size": entry.size,
            "mtime": round(entry.modified.timestamp(), 3),
            "digest": entry.digest,
            "algo": entry.digest_algo,
            "phashes": list(entry.phashes) if entry.phashes else None,
            "thumb": base64.b64encode(thumb).decode("ascii") if thumb else None,
            "chist": base64.b64encode(chist).decode("ascii") if chist else None,
        }
