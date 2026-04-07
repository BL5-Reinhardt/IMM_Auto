"""
exmod_parser.py — Icarus Mod Manager Automation: EXMOD / EXMODZ File Parser

EXMOD files are JSON documents that describe the changes a mod makes to the
game's data files.  EXMODZ files are the same JSON gzip-compressed (or stored
in a single-entry ZIP archive) — this module handles both transparently.

EXMOD JSON structure:
    {
        "ModName": "My Mod",
        "Author": "AuthorName",          # optional
        "Version": "1.0",                # optional
        "Files": [
            {
                "FileName": "Icarus/Content/Data/Items/D_ItemsStatic.json",
                "Items": [
                    { ... item JSON object ... },
                    ...
                ]
            },
            ...
        ]
    }

Public API:
    parse_exmod(path)           → dict
    parse_exmodz(path)          → dict
    load_mod_file(path)         → dict  (auto-detects format)
    diff_exmod(old, new)        → dict
    validate_against_data_zip(mod_data, data_zip_path)  → dict
    pretty_print(mod_data)
"""

from __future__ import annotations

import gzip
import json
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------

def parse_exmod(path: Path) -> dict:
    """
    Parse a plain (uncompressed) .EXMOD file.

    Args:
        path: Path to the .EXMOD file.

    Returns:
        Parsed JSON content as a dict.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError:        If the file is not valid JSON.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"EXMOD file not found: {path}")

    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in EXMOD file {path}: {exc}") from exc

    return data


def parse_exmodz(path: Path) -> dict:
    """
    Parse a .EXMODZ file.

    EXMODZ files are either:
      a) A ZIP archive containing a single .EXMOD (JSON) entry, or
      b) A raw gzip-compressed JSON blob.

    This function tries ZIP first, then falls back to gzip, then plain JSON.

    Args:
        path: Path to the .EXMODZ file.

    Returns:
        Parsed JSON content as a dict.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError:        If the content cannot be decoded.
    """
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"EXMODZ file not found: {path}")

    raw_bytes = path.read_bytes()

    # --- Attempt 1: ZIP archive ---
    if raw_bytes[:2] == b"PK":
        try:
            with zipfile.ZipFile(path, "r") as zf:
                names = zf.namelist()
                if not names:
                    raise ValueError(f"EXMODZ ZIP archive is empty: {path}")
                # Use the first entry (there should only be one)
                entry_name = names[0]
                inner = zf.read(entry_name).decode("utf-8")
            return json.loads(inner)
        except zipfile.BadZipFile:
            pass  # fall through to next attempt

    # --- Attempt 2: gzip-compressed JSON ---
    if raw_bytes[:2] == b"\x1f\x8b":
        try:
            inner = gzip.decompress(raw_bytes).decode("utf-8")
            return json.loads(inner)
        except (OSError, json.JSONDecodeError):
            pass  # fall through to final attempt

    # --- Attempt 3: treat as plain JSON (some tools save .exmodz uncompressed) ---
    try:
        return json.loads(raw_bytes.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(
            f"Cannot decode EXMODZ file {path}: not a valid ZIP, gzip, or JSON."
        ) from exc


def load_mod_file(path: Path) -> dict:
    """
    Auto-detect whether *path* is an .EXMOD or .EXMODZ and parse accordingly.

    Args:
        path: Path to the mod file.

    Returns:
        Parsed mod data dict.
    """
    path = Path(path)
    suffix = path.suffix.lower()

    if suffix == ".exmodz":
        return parse_exmodz(path)
    elif suffix == ".exmod":
        return parse_exmod(path)
    else:
        # Unknown extension — try EXMODZ logic (handles compressed files with
        # non-standard extensions), then fall back to plain JSON.
        try:
            return parse_exmodz(path)
        except ValueError:
            return parse_exmod(path)


# ---------------------------------------------------------------------------
# Human-readable output
# ---------------------------------------------------------------------------

def pretty_print(mod_data: dict, indent: int = 2) -> None:
    """
    Print *mod_data* as formatted JSON to stdout.

    Args:
        mod_data: Parsed EXMOD data dict.
        indent:   JSON indentation level.
    """
    print(json.dumps(mod_data, indent=indent, ensure_ascii=False))


def summarise(mod_data: dict) -> None:
    """
    Print a human-readable summary: mod name, file count, item counts.

    Args:
        mod_data: Parsed EXMOD data dict.
    """
    name = mod_data.get("ModName", "<unnamed>")
    author = mod_data.get("Author", "unknown")
    version = mod_data.get("Version", "?")
    files: List[dict] = mod_data.get("Files", [])

    print(f"Mod Name : {name}")
    print(f"Author   : {author}")
    print(f"Version  : {version}")
    print(f"Files    : {len(files)}")
    print()

    for entry in files:
        fname = entry.get("FileName", "<unnamed file>")
        items: list = entry.get("Items", [])
        print(f"  {fname}")
        print(f"    → {len(items)} item(s) modified")
        for item in items[:5]:  # preview first 5
            item_name = (
                item.get("Name")
                or item.get("RowName")
                or item.get("ItemName")
                or str(list(item.keys())[:1])
            )
            print(f"      • {item_name}")
        if len(items) > 5:
            print(f"      … and {len(items) - 5} more")


# ---------------------------------------------------------------------------
# Diff
# ---------------------------------------------------------------------------

def _items_by_key(items: List[dict]) -> Dict[str, dict]:
    """
    Build a lookup dict from a list of item dicts using the best available
    unique key (Name, RowName, ItemName, or stringified index).
    """
    result: Dict[str, dict] = {}
    for idx, item in enumerate(items):
        key = (
            item.get("Name")
            or item.get("RowName")
            or item.get("ItemName")
            or str(idx)
        )
        result[str(key)] = item
    return result


def diff_exmod(old_data: dict, new_data: dict) -> dict:
    """
    Compare two parsed EXMOD dicts and return a structured diff.

    Diff structure:
    {
        "mod_name": {"old": "...", "new": "..."},
        "files_added": ["FileName", ...],
        "files_removed": ["FileName", ...],
        "files_changed": {
            "FileName": {
                "items_added":   ["key", ...],
                "items_removed": ["key", ...],
                "items_changed": {
                    "key": {"field": {"old": val, "new": val}, ...},
                    ...
                }
            },
            ...
        }
    }

    Args:
        old_data: Parsed EXMOD dict from the older/previous version.
        new_data: Parsed EXMOD dict from the newer/current version.

    Returns:
        Diff dict as described above.
    """
    diff: Dict[str, Any] = {}

    # Top-level metadata changes
    for field in ("ModName", "Author", "Version"):
        old_val = old_data.get(field)
        new_val = new_data.get(field)
        if old_val != new_val:
            diff[field.lower()] = {"old": old_val, "new": new_val}

    # Index files by FileName
    old_files: Dict[str, dict] = {
        entry["FileName"]: entry
        for entry in old_data.get("Files", [])
        if "FileName" in entry
    }
    new_files: Dict[str, dict] = {
        entry["FileName"]: entry
        for entry in new_data.get("Files", [])
        if "FileName" in entry
    }

    old_keys = set(old_files)
    new_keys = set(new_files)

    diff["files_added"] = sorted(new_keys - old_keys)
    diff["files_removed"] = sorted(old_keys - new_keys)
    diff["files_changed"] = {}

    for fname in sorted(old_keys & new_keys):
        old_items = _items_by_key(old_files[fname].get("Items", []))
        new_items = _items_by_key(new_files[fname].get("Items", []))

        old_item_keys = set(old_items)
        new_item_keys = set(new_items)

        added = sorted(new_item_keys - old_item_keys)
        removed = sorted(old_item_keys - new_item_keys)
        changed: Dict[str, dict] = {}

        for key in sorted(old_item_keys & new_item_keys):
            field_diffs: Dict[str, dict] = {}
            all_fields = set(old_items[key]) | set(new_items[key])
            for field in all_fields:
                ov = old_items[key].get(field)
                nv = new_items[key].get(field)
                if ov != nv:
                    field_diffs[field] = {"old": ov, "new": nv}
            if field_diffs:
                changed[key] = field_diffs

        if added or removed or changed:
            diff["files_changed"][fname] = {
                "items_added": added,
                "items_removed": removed,
                "items_changed": changed,
            }

    return diff


def print_diff(diff: dict) -> None:
    """
    Print a human-readable version of a diff produced by :func:`diff_exmod`.

    Args:
        diff: Diff dict from diff_exmod().
    """
    if not diff:
        print("No differences found.")
        return

    for meta_key in ("mod_name", "author", "version"):
        if meta_key in diff:
            print(
                f"  {meta_key}: {diff[meta_key]['old']!r} → {diff[meta_key]['new']!r}"
            )

    added = diff.get("files_added", [])
    removed = diff.get("files_removed", [])
    changed = diff.get("files_changed", {})

    if added:
        print(f"\nFiles ADDED ({len(added)}):")
        for f in added:
            print(f"  + {f}")

    if removed:
        print(f"\nFiles REMOVED ({len(removed)}):")
        for f in removed:
            print(f"  - {f}")

    if changed:
        print(f"\nFiles CHANGED ({len(changed)}):")
        for fname, fdata in changed.items():
            print(f"  ≈ {fname}")
            for item_key in fdata.get("items_added", []):
                print(f"    + item: {item_key}")
            for item_key in fdata.get("items_removed", []):
                print(f"    - item: {item_key}")
            for item_key, fields in fdata.get("items_changed", {}).items():
                print(f"    ~ item: {item_key}")
                for field, vals in fields.items():
                    print(f"        {field}: {vals['old']!r} → {vals['new']!r}")


# ---------------------------------------------------------------------------
# Validation against data.zip
# ---------------------------------------------------------------------------

def _load_data_zip_index(data_zip_path: Path) -> Dict[str, List[str]]:
    """
    Open data.zip and build a dict mapping each JSON filename (basename) to
    the list of item row-name keys found within that file.

    Args:
        data_zip_path: Path to data.zip.

    Returns:
        Dict of {basename: [row_key, ...]}
    """
    index: Dict[str, List[str]] = {}
    with zipfile.ZipFile(data_zip_path, "r") as zf:
        for entry_name in zf.namelist():
            if not entry_name.lower().endswith(".json"):
                continue
            try:
                raw = zf.read(entry_name).decode("utf-8")
                parsed = json.loads(raw)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue  # skip malformed entries

            # Extract row keys — game JSON may be a list of row objects or a
            # dict with a "Rows" key (DataTable export format).
            rows: List[Any] = []
            if isinstance(parsed, list):
                rows = parsed
            elif isinstance(parsed, dict):
                rows = parsed.get("Rows", []) or list(parsed.values())

            keys: List[str] = []
            for row in rows:
                if isinstance(row, dict):
                    key = (
                        row.get("Name")
                        or row.get("RowName")
                        or row.get("ItemName")
                    )
                    if key:
                        keys.append(str(key))

            basename = Path(entry_name).name
            index[basename] = keys

    return index


def validate_against_data_zip(
    mod_data: dict,
    data_zip_path: Path,
) -> dict:
    """
    Validate that every item referenced by *mod_data* exists in *data_zip_path*.

    Args:
        mod_data:      Parsed EXMOD data dict.
        data_zip_path: Path to data.zip containing game JSON files.

    Returns:
        Validation report dict:
        {
            "valid": bool,
            "missing_files": ["FileName", ...],
            "unknown_items": {
                "FileName": ["item_key", ...],
                ...
            }
        }
    """
    data_zip_path = Path(data_zip_path)
    if not data_zip_path.exists():
        raise FileNotFoundError(f"data.zip not found at: {data_zip_path}")

    print(f"[exmod_parser] Loading data index from {data_zip_path} …")
    data_index = _load_data_zip_index(data_zip_path)

    report: Dict[str, Any] = {
        "valid": True,
        "missing_files": [],
        "unknown_items": {},
    }

    for file_entry in mod_data.get("Files", []):
        fname: str = file_entry.get("FileName", "")
        basename = Path(fname).name

        if basename not in data_index:
            report["missing_files"].append(fname)
            report["valid"] = False
            continue

        valid_keys = set(data_index[basename])
        mod_items = file_entry.get("Items", [])
        unknown: List[str] = []

        for item in mod_items:
            key = (
                item.get("Name")
                or item.get("RowName")
                or item.get("ItemName")
            )
            if key and str(key) not in valid_keys:
                unknown.append(str(key))

        if unknown:
            report["unknown_items"][fname] = unknown
            report["valid"] = False

    status = "PASS" if report["valid"] else "FAIL"
    print(f"[exmod_parser] Validation: {status}")
    return report


# ---------------------------------------------------------------------------
# Standalone usage
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python exmod_parser.py <file.exmod|file.exmodz> [file2.exmodz]")
        print("  With one file:  summarise and pretty-print")
        print("  With two files: diff old vs new")
        sys.exit(1)

    file1 = Path(sys.argv[1])
    data1 = load_mod_file(file1)

    if len(sys.argv) == 3:
        file2 = Path(sys.argv[2])
        data2 = load_mod_file(file2)
        print(f"=== DIFF: {file1.name} → {file2.name} ===\n")
        diff = diff_exmod(data1, data2)
        print_diff(diff)
    else:
        print(f"=== {file1.name} ===\n")
        summarise(data1)
        print("\n=== Full JSON ===\n")
        pretty_print(data1)
