# Kapowarr CBL Import

Import CBL reading lists from
[CBL-ReadingLists](https://github.com/DieselTech/CBL-ReadingLists)
into [Kapowarr](https://github.com/Casvt/Kapowarr).

```
CBL repo ──► Scan .cbl files ──► Extract CV IDs ──► Add volumes via API ──► Track progress
```

Unlike [mylar3-helper](https://github.com/jackohagan94-afk/mylar3-helper)
which uploads CBL files directly to Mylar3, this tool parses CBL XML files,
extracts ComicVine volume IDs, and adds each volume individually to Kapowarr
via its REST API.

## Quick Start

```bash
cp lists.example.json lists.json    # edit with your Kapowarr URL and API key
python3 kapowarr_import.py
```

## CLI Options

| Option | Default | Description |
|---|---|---|
| `--config FILE` | `lists.json` | Config file path |
| `--cbl-dir DIR` | from config | Local CBL repo directory |
| `--delay SECS` | `2.0` | Min delay between API calls |
| `--dry-run` | off | Preview only, no API calls |
| `--log-file FILE` | `kapowarr_import.log` | Log output path |
| `--no-log-file` | off | Disable file logging |

## Configuration

Copy `lists.example.json` to `lists.json`:

```json
{
  "kapowarr": {
    "url": "http://localhost:5656",
    "api_key": "your-api-key-here"
  },
  "cbl_repo": {
    "url": "https://github.com/DieselTech/CBL-ReadingLists.git",
    "branch": "main",
    "local_dir": "CBL-ReadingLists"
  },
  "import": {
    "root_folder_id": 1,
    "monitor": true,
    "monitoring_scheme": "all",
    "monitor_new_issues": true,
    "auto_search": false,
    "special_version": "auto"
  }
}
```

### Import settings

| Key | Type | Default | Description |
|---|---|---|---|
| `root_folder_id` | int | `1` | Kapowarr root folder ID |
| `monitor` | bool | `true` | Monitor added volumes |
| `monitoring_scheme` | string | `"all"` | `all`, `missing`, or `none` |
| `monitor_new_issues` | bool | `true` | Auto-monitor new issues |
| `auto_search` | bool | `false` | Trigger search on add |
| `special_version` | string | `"auto"` | `auto`, `tpb`, `one-shot`, `hard-cover`, `omnibus`, or `null` |

## How It Works

1. **Clone/Update** the CBL-ReadingLists repo from git
2. **Scan** all `.cbl` files in the repo (organized by publisher)
3. **Parse** each CBL XML to extract ComicVine volume IDs
4. **Deduplicate** against previously imported files (by name and SHA-256)
5. **Check** which CV IDs are already in Kapowarr or were imported from other lists
6. **Add** new volumes to Kapowarr via `POST /api/volumes`
7. **Track** progress in `mappings.json` for resume support

## Data Files

| File | Purpose |
|---|---|
| `mappings.json` | Cross-run dedup store — auto-created |
| `kapowarr_import.log` | Append-only log |
| `lists.json` | User config (gitignored) |
| `CBL-ReadingLists/` | Cloned CBL repo (gitignored) |

## Prerequisites

- Python 3.8+
- Kapowarr instance with a valid **ComicVine API key** configured
- At least one root folder configured in Kapowarr
- Kapowarr API key (found in Settings > General)

## Differences from mylar3-helper

| | mylar3-helper | kapowarr-helper |
|---|---|---|
| Target | Mylar3 | Kapowarr |
| Import method | Upload CBL file as-is | Extract CV IDs, add volumes |
| Auth | Session cookie or API key | API key (query param) |
| Reading list concept | Native CBL support | No reading lists — individual volumes |
| Config section | `mylar3` | `kapowarr` |
| Import settings | issuesonly, ignorearchived | monitor, monitoring_scheme, special_version, etc. |

## License

MIT
