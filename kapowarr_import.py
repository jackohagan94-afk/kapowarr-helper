"""
kapowarr-import  v1.0.0
CBL reading list → Kapowarr volume import pipeline.

Clones/updates the CBL-ReadingLists repo, finds all .cbl files,
extracts ComicVine volume IDs from each, and adds them as volumes
to a Kapowarr instance via its REST API.

Usage:
    python3 kapowarr_import.py [options]

Options:
    --config FILE           lists.json path (default: lists.json)
    --cbl-dir DIR           Local CBL repo directory (cloned if missing)
    --dry-run               preview only, no API calls to Kapowarr
    --log-file FILE         write logs to file (default: kapowarr_import.log)
    --no-log-file           disable file logging
    --delay SECONDS         pause between API calls (default: 2.0)
"""

from __future__ import annotations
import json
import sys
import os
import signal
import argparse
from log import log, summary, init_log_file, close_log
from kapowarr import KapowarrClient
from cbl_parser import find_cbl_files, extract_cv_ids
from persist import (has_imported, record_import, is_content_duplicate,
                     get_imported_cv_ids)
from ratelimit import TokenBucket

VERSION = "1.0.0"

_shutdown = False


def _handle_sigint(sig, frame):
    global _shutdown
    if _shutdown:
        sys.exit(1)
    _shutdown = True
    log("SYS", 0, 0, "Pipeline", "signal",
        "Ctrl+C received, finishing current operation...")


signal.signal(signal.SIGINT, _handle_sigint)


def _check_shutdown():
    if _shutdown:
        log("SYS", 0, 0, "Pipeline", "abort", "shutting down gracefully")
        close_log()
        sys.exit(0)


def load_config(path: str) -> dict:
    with open(path) as f:
        return json.load(f)


def _validate_config(config: dict) -> list[str]:
    errors = []
    if "kapowarr" not in config:
        errors.append("missing 'kapowarr' section in config")
    else:
        if "url" not in config["kapowarr"]:
            errors.append("kapowarr.url is required")
        if "api_key" not in config["kapowarr"]:
            errors.append("kapowarr.api_key is required")
    if "cbl_repo" not in config:
        errors.append("missing 'cbl_repo' section in config")
    else:
        if "url" not in config["cbl_repo"]:
            errors.append("cbl_repo.url is required")
    return errors


def _get_import_settings(config: dict) -> dict:
    defaults = {
        "root_folder_id": 1,
        "monitor": True,
        "monitoring_scheme": "all",
        "monitor_new_issues": True,
        "auto_search": False,
        "special_version": "auto",
    }
    settings = config.get("import", {})
    return {k: settings.get(k, v) for k, v in defaults.items()}


def _ensure_cbl_repo(config: dict, cbl_dir: str | None) -> str:
    repo_url = config["cbl_repo"]["url"]
    branch = config["cbl_repo"].get("branch", "main")
    target = cbl_dir or config["cbl_repo"].get("local_dir", "CBL-ReadingLists")

    if os.path.exists(os.path.join(target, ".git")):
        log("GIT", 0, 0, "CBL Repo", "update",
            f"pulling existing repo at {target}")
        os.system(f'git -C "{target}" pull origin {branch}')
    else:
        log("GIT", 0, 0, "CBL Repo", "clone",
            f"cloning {repo_url} to {target}")
        os.system(
            f'git clone --branch {branch} --depth 1 "{repo_url}" "{target}"'
        )

    return target


def _get_existing_volumes(kapowarr: KapowarrClient) -> dict[int, int]:
    """Get all existing volumes from Kapowarr, mapped by ComicVine ID."""
    result = kapowarr.get_volumes()
    if result.get("error"):
        log("API", 0, 0, "Kapowarr", "warn",
            f"could not fetch existing volumes: {result['error']}")
        return {}

    volumes = result.get("result", [])
    cv_to_volume = {}
    for vol in volumes:
        comicvine_id = vol.get("comicvine_id")
        volume_id = vol.get("id")
        if comicvine_id and volume_id:
            cv_to_volume[comicvine_id] = volume_id

    log("API", 0, 0, "Kapowarr", "volumes",
        f"{len(cv_to_volume)} existing volumes found")
    return cv_to_volume


def main():
    global _shutdown

    parser = argparse.ArgumentParser(
        description="Kapowarr CBL reading list import pipeline"
    )
    parser.add_argument("--config", default="lists.json")
    parser.add_argument("--cbl-dir", default=None)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--log-file", default="kapowarr_import.log")
    parser.add_argument("--no-log-file", action="store_true")
    parser.add_argument("--delay", type=float, default=2.0)
    parser.add_argument("--version", action="version",
                        version=f"kapowarr-import v{VERSION}")
    args = parser.parse_args()

    if not args.no_log_file:
        init_log_file(args.log_file)

    try:
        config = load_config(args.config)
    except FileNotFoundError:
        print(f"ERROR: config not found: {args.config}")
        sys.exit(1)
    except json.JSONDecodeError as e:
        print(f"ERROR: invalid JSON: {e}")
        sys.exit(1)

    config_errors = _validate_config(config)
    if config_errors:
        for e in config_errors:
            log("CFG", 0, 0, "Config", "error", e)
        sys.exit(1)
    log("CFG", 0, 0, "Config", "ok", f"loaded {args.config}")

    import_settings = _get_import_settings(config)
    log("CFG", 0, 0, "Import", "settings",
        f"root_folder_id={import_settings['root_folder_id']} "
        f"monitor={import_settings['monitor']} "
        f"scheme={import_settings['monitoring_scheme']} "
        f"special_version={import_settings['special_version']} "
        f"auto_search={import_settings['auto_search']}")

    cbl_dir = _ensure_cbl_repo(config, args.cbl_dir)
    _check_shutdown()

    cbl_files = find_cbl_files(cbl_dir)
    log("SCAN", 0, 0, "CBL Files", "found",
        f"{len(cbl_files)} .cbl files in {cbl_dir}")

    before = len(cbl_files)
    filtered = []
    content_skipped = 0
    for f in cbl_files:
        if has_imported(f["name"]):
            continue
        is_dup, orig_name = is_content_duplicate(f["path"])
        if is_dup:
            content_skipped += 1
            log("DEDUP", 0, 0, f["name"], f["publisher"],
                f"content matches already-imported '{orig_name}', skipping")
            continue
        filtered.append(f)
    cbl_files = filtered
    skipped = before - len(cbl_files)
    if skipped:
        log("RESUME", 0, 0, "Resume", "skip",
            f"{skipped} already imported "
            f"({content_skipped} by content hash)")

    if not cbl_files:
        log("SYS", 0, 0, "Pipeline", "done", "nothing to import")
        close_log()
        return

    kapowarr_cfg = config["kapowarr"]
    kapowarr = KapowarrClient(
        url=kapowarr_cfg["url"],
        api_key=kapowarr_cfg["api_key"],
    )

    if not args.dry_run:
        try:
            about = kapowarr.get_version()
            version = about.get("result", {}).get("version", "unknown")
            log("SYS", 0, 0, "Kapowarr", "connected", f"version={version}")
        except Exception as e:
            log("SYS", 0, 0, "Kapowarr", "warn",
                f"connectivity check failed: {e}")

    existing_cv = {}
    if not args.dry_run:
        existing_cv = _get_existing_volumes(kapowarr)

    imported_cv = get_imported_cv_ids()
    combined_existing = existing_cv.keys() | imported_cv
    log("DEDUP", 0, 0, "ComicVine", "known",
        f"{len(combined_existing)} CV IDs already known "
        f"({len(existing_cv)} in Kapowarr, "
        f"{len(imported_cv)} in mappings)")

    _check_shutdown()

    total = len(cbl_files)
    agg = {"lists_processed": 0, "lists_skipped": 0, "volumes_added": 0,
           "volumes_skipped": 0, "errors": 0, "dry_run": 0}
    bucket = TokenBucket(
        rate=1.0 / args.delay if args.delay > 0 else 10.0,
        burst=3,
    )

    for i, cbl_file in enumerate(cbl_files, 1):
        path = cbl_file["path"]
        name = cbl_file["name"]
        publisher = cbl_file["publisher"]

        log("IMPORT", i, total, name, publisher, "processing...")

        cv_ids = extract_cv_ids(path)
        if not cv_ids:
            log("IMPORT", i, total, name, publisher,
                "no ComicVine IDs found in CBL, skipping")
            agg["lists_skipped"] += 1
            continue

        new_cv_ids = [cid for cid in cv_ids
                      if cid not in combined_existing]
        already = [cid for cid in cv_ids if cid in combined_existing]

        if already:
            log("IMPORT", i, total, name, publisher,
                f"{len(already)} CV IDs already in Kapowarr: {already}")

        if not new_cv_ids:
            log("IMPORT", i, total, name, publisher,
                "all volumes already in Kapowarr, skipping")
            agg["lists_skipped"] += 1
            record_import(name, publisher, path, cv_ids, {})
            continue

        log("IMPORT", i, total, name, publisher,
            f"{len(new_cv_ids)} new CV IDs to add: {new_cv_ids}")

        if args.dry_run:
            log("IMPORT", i, total, name, publisher,
                f"[DRY RUN] would add {len(new_cv_ids)} volumes")
            agg["dry_run"] += 1
            agg["volumes_added"] += len(new_cv_ids)
            continue

        volume_ids = {}
        list_errors = 0

        for cid in new_cv_ids:
            _check_shutdown()
            bucket.acquire()

            sv = (import_settings["special_version"]
                  if import_settings["special_version"] != "auto"
                  else None)

            try:
                result = kapowarr.add_volume(
                    comicvine_id=cid,
                    root_folder_id=import_settings["root_folder_id"],
                    monitor=import_settings["monitor"],
                    monitoring_scheme=import_settings["monitoring_scheme"],
                    monitor_new_issues=import_settings["monitor_new_issues"],
                    special_version=sv,
                    auto_search=import_settings["auto_search"],
                )
            except Exception as e:
                log("IMPORT", i, total, name, publisher,
                    f"CV ID {cid}: API error: {e}")
                list_errors += 1
                agg["errors"] += 1
                continue

            error = result.get("error")
            if error:
                log("IMPORT", i, total, name, publisher,
                    f"CV ID {cid}: Kapowarr error: {error}")
                list_errors += 1
                agg["errors"] += 1
                continue

            vol_result = result.get("result", {})
            volume_id = vol_result.get("id")
            vol_title = vol_result.get("title", "unknown")

            if volume_id:
                volume_ids[cid] = volume_id
                combined_existing.add(cid)
                log("IMPORT", i, total, name, publisher,
                    f"CV ID {cid}: added as volume {volume_id} \"{vol_title}\"")
                agg["volumes_added"] += 1
            else:
                log("IMPORT", i, total, name, publisher,
                    f"CV ID {cid}: unexpected response (no volume id)")
                list_errors += 1
                agg["errors"] += 1

        if list_errors == 0:
            record_import(name, publisher, path, cv_ids, volume_ids)
            agg["lists_processed"] += 1
            log("IMPORT", i, total, name, publisher,
                f"successfully added {len(volume_ids)} volumes")
        else:
            log("IMPORT", i, total, name, publisher,
                f"partial success: {len(volume_ids)} added, "
                f"{list_errors} errors — not marking as done, "
                f"will retry on next run")
            agg["lists_processed"] += 1

        _check_shutdown()

    summary("Summary", agg)
    log("SYS", 0, 0, "Pipeline", "done",
        f"processed {total} lists, added {agg['volumes_added']} volumes")
    close_log()


if __name__ == "__main__":
    main()
