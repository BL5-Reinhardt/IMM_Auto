"""
update_checker.py — Icarus Mod Manager Automation: Weekly Update Checker

Compares the version of the local data folder against the game install and,
if the game has been updated, extracts the new data.pak using UnrealPak so
that other tools (EXMOD validator, mod editor) always work with current data.

Version tracking strategy
--------------------------
The game updates weekly and IMM names its data dumps "DUMP_Week_NNN".  We
detect whether the local data is stale by comparing the *last-modified time*
of the game's data PAK file against the timestamp stored in a local
version sentinel file (data_version.json in the IMM/data folder).

If the game's data PAK is *newer* than the sentinel, we re-extract.

data_version.json schema:
    {
        "last_checked":  "2024-01-15T12:34:56",
        "pak_mtime":     1705318496.0,          # float — os.path.getmtime()
        "result":        "updated" | "up_to_date" | "error",
        "error_message": ""                     # populated on failure
    }
"""

from __future__ import annotations

import configparser
import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Relative path inside the Icarus Content folder where the main data PAK lives.
# The exact filename varies between releases; we search for any *WindowsNoEditor*
# PAK that is not the Mods folder.
DATA_PAK_GLOB = "Paks/*.pak"

# The sentinel file we maintain in the local data folder.
VERSION_SENTINEL = "data_version.json"

# Default output folder for extracted game JSON (relative to imm_folder)
DEFAULT_DATA_FOLDER = Path("data")

DEFAULT_IMM_FOLDER = Path(r"C:\IMM")
DEFAULT_ICARUS_CONTENT = Path(
    r"C:\Program Files (x86)\Steam\steamapps\common\Icarus\Icarus\Content"
)


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def load_update_config(config_path: Path = Path("icarus_auto.ini")) -> dict:
    """
    Read update-checker settings from icarus_auto.ini.

    Returns a dict with keys:
        icarus_install_path, imm_folder, unrealpak_path, data_folder
    """
    cfg = configparser.ConfigParser()
    if config_path.exists():
        cfg.read(config_path)

    section = "updater"
    icarus_install = Path(
        cfg.get(
            section,
            "icarus_install_path",
            fallback=r"C:\Program Files (x86)\Steam\steamapps\common\Icarus",
        )
    )

    return {
        "icarus_install_path": icarus_install,
        "icarus_content_path": icarus_install / "Icarus" / "Content",
        "imm_folder": Path(
            cfg.get(section, "imm_folder", fallback=str(DEFAULT_IMM_FOLDER))
        ),
        "unrealpak_path": Path(
            cfg.get(
                section,
                "unrealpak_path",
                fallback=str(DEFAULT_IMM_FOLDER / "UnrealPak.exe"),
            )
        ),
        "data_folder": Path(
            cfg.get(
                section,
                "data_folder",
                fallback=str(DEFAULT_IMM_FOLDER / "data"),
            )
        ),
    }


# ---------------------------------------------------------------------------
# PAK detection
# ---------------------------------------------------------------------------

def find_data_pak(icarus_content_path: Path) -> Optional[Path]:
    """
    Locate the primary game data PAK inside the Icarus Content/Paks directory.

    We pick the *largest* .pak file that is not inside the Mods sub-folder,
    as that is invariably the main content PAK.

    Args:
        icarus_content_path: Path to ``…/Icarus/Content``.

    Returns:
        Path to the data PAK, or None if not found.
    """
    paks_dir = icarus_content_path / "Paks"
    if not paks_dir.exists():
        print(f"[update_checker] Paks directory not found: {paks_dir}")
        return None

    candidates = [
        p for p in paks_dir.glob("*.pak")
        if p.is_file() and "Mods" not in p.parts
    ]

    if not candidates:
        print(f"[update_checker] No .pak files found in {paks_dir}")
        return None

    # Choose the largest one (main content pak)
    best = max(candidates, key=lambda p: p.stat().st_size)
    print(f"[update_checker] Data PAK identified: {best} ({best.stat().st_size // (1024*1024)} MB)")
    return best


# ---------------------------------------------------------------------------
# Sentinel helpers
# ---------------------------------------------------------------------------

def _read_sentinel(data_folder: Path) -> dict:
    """Return the contents of data_version.json, or an empty dict if absent."""
    sentinel_path = data_folder / VERSION_SENTINEL
    if not sentinel_path.exists():
        return {}
    try:
        with sentinel_path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (json.JSONDecodeError, OSError):
        return {}


def _write_sentinel(data_folder: Path, record: dict) -> None:
    """Write *record* to data_version.json in *data_folder*."""
    data_folder.mkdir(parents=True, exist_ok=True)
    sentinel_path = data_folder / VERSION_SENTINEL
    with sentinel_path.open("w", encoding="utf-8") as fh:
        json.dump(record, fh, indent=2)
    print(f"[update_checker] Version sentinel updated: {sentinel_path}")


# ---------------------------------------------------------------------------
# Extraction
# ---------------------------------------------------------------------------

def extract_data_pak(
    unrealpak_path: Path,
    pak_file: Path,
    output_folder: Path,
    use_alternative: bool = False,
) -> subprocess.CompletedProcess:
    """
    Run UnrealPak to extract JSON data files from *pak_file* into *output_folder*.

    Args:
        unrealpak_path: Path to UnrealPak.exe.
        pak_file:       The game data .pak to extract.
        output_folder:  Where to place extracted files.
        use_alternative: Wrap via ``cmd /c`` (Alternative Unpack Method).

    Returns:
        CompletedProcess result.

    Raises:
        FileNotFoundError:           If UnrealPak.exe is missing.
        subprocess.CalledProcessError: If UnrealPak exits non-zero.
    """
    if not unrealpak_path.exists():
        raise FileNotFoundError(
            f"UnrealPak.exe not found at: {unrealpak_path}"
        )

    output_folder.mkdir(parents=True, exist_ok=True)

    if use_alternative:
        inner = f'"{unrealpak_path}" "{pak_file}" -extract "{output_folder}"'
        cmd = ["cmd", "/c", inner]
    else:
        cmd = [str(unrealpak_path), str(pak_file), "-extract", str(output_folder)]

    print(f"[update_checker] Extracting data PAK → {output_folder}")
    print(f"[update_checker] Command: {' '.join(cmd)}")

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=True,
    )
    if result.stdout:
        print(result.stdout)
    return result


# ---------------------------------------------------------------------------
# Main check-update logic
# ---------------------------------------------------------------------------

def check_and_update(
    config_path: Path = Path("icarus_auto.ini"),
    force: bool = False,
) -> dict:
    """
    Compare the local data folder version against the game install.

    If the game's data PAK has been modified more recently than the last
    recorded extraction, run UnrealPak to pull fresh JSON data files.

    Args:
        config_path: Path to icarus_auto.ini.
        force:       If True, re-extract even when the data appears current.

    Returns:
        A result dict with keys:
            result        ("updated" | "up_to_date" | "error")
            timestamp     ISO-8601 string
            pak_mtime     float (epoch seconds of the game data PAK)
            error_message str   (empty on success)
    """
    cfg = load_update_config(config_path)
    icarus_content = cfg["icarus_content_path"]
    unrealpak = cfg["unrealpak_path"]
    data_folder = cfg["data_folder"]

    result_record = {
        "last_checked": datetime.now().isoformat(timespec="seconds"),
        "pak_mtime": 0.0,
        "result": "error",
        "error_message": "",
    }

    # Step 1 — locate the data PAK
    pak_file = find_data_pak(icarus_content)
    if pak_file is None:
        msg = (
            f"Could not locate a data PAK in {icarus_content / 'Paks'}. "
            "Check that icarus_install_path is correct in icarus_auto.ini."
        )
        print(f"[update_checker] ERROR: {msg}")
        result_record["error_message"] = msg
        _write_sentinel(data_folder, result_record)
        return result_record

    pak_mtime = pak_file.stat().st_mtime
    result_record["pak_mtime"] = pak_mtime

    # Step 2 — compare with sentinel
    sentinel = _read_sentinel(data_folder)
    last_known_mtime: float = sentinel.get("pak_mtime", 0.0)

    pak_mtime_str = datetime.fromtimestamp(pak_mtime).strftime("%Y-%m-%d %H:%M:%S")
    last_str = (
        datetime.fromtimestamp(last_known_mtime).strftime("%Y-%m-%d %H:%M:%S")
        if last_known_mtime else "never"
    )

    print(f"[update_checker] Game PAK mtime  : {pak_mtime_str}")
    print(f"[update_checker] Last extraction : {last_str}")

    if not force and pak_mtime <= last_known_mtime:
        print("[update_checker] Data folder is up to date — no extraction needed.")
        result_record["result"] = "up_to_date"
        _write_sentinel(data_folder, result_record)
        return result_record

    # Step 3 — extract
    print("[update_checker] Game data has been updated — extracting …")
    try:
        extract_data_pak(unrealpak, pak_file, data_folder)
        result_record["result"] = "updated"
        print("[update_checker] Extraction complete.")
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        msg = str(exc)
        print(f"[update_checker] ERROR during extraction: {msg}")
        result_record["error_message"] = msg
        result_record["result"] = "error"

    _write_sentinel(data_folder, result_record)
    return result_record


def print_update_result(record: dict) -> None:
    """Print a human-readable summary of a check_and_update() result."""
    status_icon = {
        "updated": "[UPDATED]",
        "up_to_date": "[OK]",
        "error": "[ERROR]",
    }.get(record.get("result", "error"), "[?]")

    ts = record.get("last_checked", "?")
    print(f"\n{status_icon}  Update check at {ts}")

    if record.get("result") == "updated":
        pak_ts = datetime.fromtimestamp(record["pak_mtime"]).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        print(f"  Data PAK timestamp: {pak_ts}")
        print("  New data files have been extracted successfully.")
    elif record.get("result") == "up_to_date":
        print("  Local data folder is current — nothing to do.")
    else:
        print(f"  Error: {record.get('error_message', 'unknown error')}")


# ---------------------------------------------------------------------------
# Standalone usage
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Check / apply Icarus data update.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-extract data even if local folder appears current.",
    )
    parser.add_argument(
        "--config",
        default="icarus_auto.ini",
        help="Path to icarus_auto.ini (default: ./icarus_auto.ini)",
    )
    args = parser.parse_args()

    record = check_and_update(
        config_path=Path(args.config),
        force=args.force,
    )
    print_update_result(record)
    sys.exit(0 if record["result"] != "error" else 1)
