"""
mod_downloader.py — Icarus Mod Manager Automation: Mod Database Downloader

Fetches the live mod/tool database from the same endpoint that IMM uses,
lists available entries, supports filtering, and downloads selected files.

Mod DB URL is configurable via icarus_auto.ini (mod_db_url key).
The default points to toolinfo.json on the Jimk72/Icarus_Software repo,
which is also the reference for IMM tool downloads.  When the community
publishes a dedicated mods JSON at a different URL, update mod_db_url in
icarus_auto.ini and the same code will work without changes.

Expected JSON schema (each entry in the top-level "tools" or "mods" array):
    {
        "name":        str,
        "author":      str,
        "version":     str,
        "compatibility": str,
        "description": str,
        "fileType":    str,   # e.g. "zip", "exmodz"
        "fileURL":     str,
        "imageURL":    str    # may be empty
    }
"""

from __future__ import annotations

import configparser
import json
import os
import sys
import urllib.request
import urllib.error
from pathlib import Path
from typing import List, Optional


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

DEFAULT_MOD_DB_URL = (
    "https://github.com/Jimk72/Icarus_Software/raw/main/toolinfo.json"
)
DEFAULT_DOWNLOAD_DIR = Path("downloads")


# ---------------------------------------------------------------------------
# Data class
# ---------------------------------------------------------------------------

class ModEntry:
    """Represents a single mod (or tool) entry from the remote database."""

    def __init__(self, data: dict):
        self.name: str = data.get("name", "")
        self.author: str = data.get("author", "")
        self.version: str = data.get("version", "")
        self.compatibility: str = data.get("compatibility", "")
        self.description: str = data.get("description", "")
        self.file_type: str = data.get("fileType", "")
        self.file_url: str = data.get("fileURL", "")
        self.image_url: str = data.get("imageURL", "")

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "author": self.author,
            "version": self.version,
            "compatibility": self.compatibility,
            "description": self.description,
            "fileType": self.file_type,
            "fileURL": self.file_url,
            "imageURL": self.image_url,
        }

    def __repr__(self) -> str:
        return (
            f"ModEntry(name={self.name!r}, author={self.author!r}, "
            f"version={self.version!r})"
        )


# ---------------------------------------------------------------------------
# Core functions
# ---------------------------------------------------------------------------

def fetch_mod_database(mod_db_url: str = DEFAULT_MOD_DB_URL) -> List[ModEntry]:
    """
    Download and parse the remote mod/tool database JSON.

    The JSON must contain either a top-level "mods" or "tools" key whose
    value is a list of mod entry objects.

    Args:
        mod_db_url: Full URL to the JSON database file.

    Returns:
        List of ModEntry objects.

    Raises:
        urllib.error.URLError: If the download fails.
        ValueError: If the JSON structure is unexpected.
    """
    print(f"[mod_downloader] Fetching database from: {mod_db_url}")

    try:
        with urllib.request.urlopen(mod_db_url, timeout=30) as response:
            raw = response.read().decode("utf-8")
    except urllib.error.URLError as exc:
        raise urllib.error.URLError(
            f"Failed to reach mod database at {mod_db_url}: {exc.reason}"
        ) from exc

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Mod database is not valid JSON: {exc}") from exc

    # Support both "mods" and "tools" as the top-level array key
    entries_raw: Optional[list] = None
    for key in ("mods", "tools"):
        if key in payload and isinstance(payload[key], list):
            entries_raw = payload[key]
            break

    if entries_raw is None:
        # Fall back: if the payload itself is a list, use it directly
        if isinstance(payload, list):
            entries_raw = payload
        else:
            raise ValueError(
                "Unexpected mod database format: expected a 'mods' or 'tools' "
                "list at the top level."
            )

    mods = [ModEntry(entry) for entry in entries_raw if isinstance(entry, dict)]
    print(f"[mod_downloader] Loaded {len(mods)} entries from database.")
    return mods


def filter_mods(
    mods: List[ModEntry],
    name: Optional[str] = None,
    author: Optional[str] = None,
    keyword: Optional[str] = None,
) -> List[ModEntry]:
    """
    Filter a list of ModEntry objects by name, author, or keyword.

    Matching is case-insensitive substring matching on all supplied criteria
    (AND logic — all supplied filters must match).

    Args:
        mods:    Full list of ModEntry objects to filter.
        name:    Substring to match against mod name.
        author:  Substring to match against mod author.
        keyword: Substring to match against name, author, OR description.

    Returns:
        Filtered list of ModEntry objects.
    """
    results = mods

    if name:
        name_lower = name.lower()
        results = [m for m in results if name_lower in m.name.lower()]

    if author:
        author_lower = author.lower()
        results = [m for m in results if author_lower in m.author.lower()]

    if keyword:
        kw_lower = keyword.lower()
        results = [
            m for m in results
            if kw_lower in m.name.lower()
            or kw_lower in m.author.lower()
            or kw_lower in m.description.lower()
        ]

    return results


def download_mod(
    mod: ModEntry,
    dest_dir: Path = DEFAULT_DOWNLOAD_DIR,
    overwrite: bool = False,
) -> Path:
    """
    Download a single mod file to *dest_dir*.

    Args:
        mod:       The ModEntry to download.
        dest_dir:  Local folder to save the file into (created if absent).
        overwrite: If False, skip download when the file already exists.

    Returns:
        Path to the downloaded file.

    Raises:
        ValueError:            If the mod has no fileURL.
        urllib.error.URLError: If the download fails.
    """
    if not mod.file_url:
        raise ValueError(f"Mod '{mod.name}' has no fileURL — cannot download.")

    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    # Derive a safe local filename from the URL
    filename = mod.file_url.split("/")[-1] or f"{mod.name}.{mod.file_type}"
    dest_path = dest_dir / filename

    if dest_path.exists() and not overwrite:
        print(
            f"[mod_downloader] Skipping '{mod.name}' — already at {dest_path}"
        )
        return dest_path

    print(f"[mod_downloader] Downloading '{mod.name}' → {dest_path} …")

    try:
        urllib.request.urlretrieve(mod.file_url, dest_path)
    except urllib.error.URLError as exc:
        raise urllib.error.URLError(
            f"Download failed for '{mod.name}': {exc.reason}"
        ) from exc

    size_kb = dest_path.stat().st_size // 1024
    print(f"[mod_downloader] Done — {size_kb} KB saved to {dest_path}")
    return dest_path


def check_for_update(
    mod: ModEntry,
    installed_version: str,
) -> bool:
    """
    Check whether the remote version of *mod* is newer than *installed_version*.

    Version comparison is lexicographic (works for simple "X.Y.Z" strings).
    For more nuanced semver logic, integrate the `packaging` library.

    Args:
        mod:               ModEntry from the remote database.
        installed_version: Version string of the locally installed copy.

    Returns:
        True if the remote version is strictly greater than the installed one.
    """
    remote = mod.version.strip()
    local = installed_version.strip()
    is_newer = remote > local  # lexicographic; adequate for "2.4.0" style tags
    if is_newer:
        print(
            f"[mod_downloader] Update available for '{mod.name}': "
            f"{local} → {remote}"
        )
    else:
        print(
            f"[mod_downloader] '{mod.name}' is up to date (version {local})."
        )
    return is_newer


def list_mods_table(mods: List[ModEntry]) -> None:
    """Print a formatted table of mod entries to stdout."""
    if not mods:
        print("[mod_downloader] No mods to display.")
        return

    col_w = {"name": 30, "author": 20, "version": 10, "compat": 8}
    header = (
        f"{'Name':<{col_w['name']}} "
        f"{'Author':<{col_w['author']}} "
        f"{'Version':<{col_w['version']}} "
        f"{'Compat':<{col_w['compat']}} "
        f"Description"
    )
    separator = "-" * (len(header) + 20)
    print(separator)
    print(header)
    print(separator)
    for m in mods:
        desc_preview = m.description[:60] + "…" if len(m.description) > 60 else m.description
        print(
            f"{m.name:<{col_w['name']}} "
            f"{m.author:<{col_w['author']}} "
            f"{m.version:<{col_w['version']}} "
            f"{m.compatibility:<{col_w['compat']}} "
            f"{desc_preview}"
        )
    print(separator)
    print(f"Total: {len(mods)} entries")


# ---------------------------------------------------------------------------
# Config helper
# ---------------------------------------------------------------------------

def load_mod_db_url_from_config(config_path: Path = Path("icarus_auto.ini")) -> str:
    """
    Read mod_db_url from icarus_auto.ini [downloader] section.
    Falls back to DEFAULT_MOD_DB_URL if the file or key is absent.
    """
    cfg = configparser.ConfigParser()
    if config_path.exists():
        cfg.read(config_path)
    return cfg.get("downloader", "mod_db_url", fallback=DEFAULT_MOD_DB_URL)


# ---------------------------------------------------------------------------
# Standalone usage
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    db_url = load_mod_db_url_from_config()
    all_mods = fetch_mod_database(db_url)
    list_mods_table(all_mods)
