"""
Import tracking and persistence for kapowarr-helper.

Tracks CBL files already imported by filename and content hash,
and maps them to the Kapowarr volume IDs that were created.
"""

import json
import os
import shutil
import hashlib
from datetime import datetime, timezone

MAPPINGS_FILE = "mappings.json"


def _path():
    return os.environ.get("KAPOWARR_MAPPINGS", MAPPINGS_FILE)


def load() -> dict:
    fp = _path()
    if not os.path.exists(fp):
        return {"version": 1, "imports": {}, "content_hashes": {}}
    with open(fp) as f:
        return json.load(f)


def _save(data: dict) -> None:
    fp = _path()
    tmp = fp + ".tmp"
    with open(tmp, "w") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    shutil.move(tmp, fp)


def _file_hash(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def record_import(filename: str, publisher: str, file_path: str,
                  comicvine_ids: list[int],
                  volume_ids: dict[int, int]) -> None:
    """Record a successful import.

    Args:
        filename: The CBL file name.
        publisher: The publisher name extracted from path.
        file_path: Absolute path to the CBL file.
        comicvine_ids: List of CV IDs found in the CBL file.
        volume_ids: Mapping of CV ID -> Kapowarr volume ID created.
    """
    data = load()
    content_hash = _file_hash(file_path)
    data["imports"][filename] = {
        "publisher": publisher,
        "file_path": file_path,
        "content_hash": content_hash,
        "comicvine_ids": comicvine_ids,
        "volume_ids": volume_ids,
        "imported_at": datetime.now(timezone.utc).isoformat(),
    }
    data["content_hashes"][content_hash] = filename
    _save(data)


def has_imported(filename: str) -> bool:
    data = load()
    return filename in data.get("imports", {})


def is_content_duplicate(file_path: str) -> tuple[bool, str | None]:
    """Check if a file's content was already imported (handles renames)."""
    if not os.path.exists(file_path):
        return False, None
    content_hash = _file_hash(file_path)
    data = load()
    existing = data.get("content_hashes", {}).get(content_hash)
    if existing:
        return True, existing
    return False, None


def get_imported_cv_ids() -> set[int]:
    """Get all ComicVine IDs that have been imported across all CBL files."""
    data = load()
    all_cv_ids = set()
    for entry in data.get("imports", {}).values():
        if "comicvine_ids" in entry:
            all_cv_ids.update(entry["comicvine_ids"])
    return all_cv_ids


def get_imported_count() -> int:
    data = load()
    return len(data.get("imports", {}))
