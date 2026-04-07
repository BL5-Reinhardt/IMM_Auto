"""
nexus_downloader.py — Icarus Automation Companion: NexusMods Downloader

Fetches file listings from the NexusMods API for any Icarus mod page,
saves the discovered download links to a local JSON cache, and can
download files whose names match a user-supplied pattern.

NexusMods API overview
-----------------------
Base URL : https://api.nexusmods.com/v1
Auth     : HTTP header  apikey: <your_api_key>
             Free for any registered NexusMods account.
             Generate one at https://www.nexusmods.com/users/myaccount?tab=api

Key endpoints used here:
    GET /v1/games/{game_domain}/mods/{mod_id}/files
        → List all files for a mod (name, version, category, file_id, …)

    GET /v1/games/{game_domain}/mods/{mod_id}/files/{file_id}/download_link
        → Returns a list of CDN download URLs for a specific file.
          Requires either a Premium account OR passing a specific nxm:// link
          token (free users can grab the URL from the NXM handler).

    GET /v1/games/{game_domain}/mods/{mod_id}
        → Mod metadata (name, author, version, description, …)

Game domain for Icarus: "icarus"

Example usage (FGAG Mod, mod_id=49):
    python nexus_downloader.py --mod-id 49 --pattern "FGAG" --dest ./downloads
"""

from __future__ import annotations

import configparser
import fnmatch
import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

NEXUS_API_BASE = "https://api.nexusmods.com/v1"
NEXUS_GAME_DOMAIN = "icarus"

# Default file where discovered links are persisted between runs.
DEFAULT_LINKS_CACHE = Path("nexus_links.json")
DEFAULT_DOWNLOAD_DIR = Path("downloads")


# ---------------------------------------------------------------------------
# Low-level API helpers
# ---------------------------------------------------------------------------

def _api_request(endpoint: str, api_key: str, timeout: int = 30) -> Any:
    """
    Perform an authenticated GET request to the NexusMods API.

    Args:
        endpoint: Path relative to NEXUS_API_BASE (e.g. "/games/icarus/mods/49/files").
        api_key:  NexusMods personal API key.
        timeout:  Request timeout in seconds.

    Returns:
        Parsed JSON response (dict or list).

    Raises:
        urllib.error.HTTPError: On 4xx / 5xx responses.
        ValueError:             If the response is not valid JSON.
    """
    url = f"{NEXUS_API_BASE}{endpoint}"
    req = urllib.request.Request(
        url,
        headers={
            "apikey": api_key,
            "Accept": "application/json",
            "User-Agent": "IcarusAutomationCompanion/1.0",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")

    try:
        return json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"NexusMods API returned non-JSON for {url}: {exc}") from exc


# ---------------------------------------------------------------------------
# Public API functions
# ---------------------------------------------------------------------------

def get_mod_info(mod_id: int, api_key: str) -> dict:
    """
    Fetch top-level metadata for a NexusMods mod.

    Args:
        mod_id:  Numeric NexusMods mod ID (e.g. 49 for the FGAG Mod).
        api_key: NexusMods API key.

    Returns:
        Dict containing name, author, version, description, etc.
    """
    endpoint = f"/games/{NEXUS_GAME_DOMAIN}/mods/{mod_id}"
    print(f"[nexus] Fetching mod metadata: mod_id={mod_id}")
    data = _api_request(endpoint, api_key)
    return data


def list_mod_files(mod_id: int, api_key: str) -> List[dict]:
    """
    Retrieve the list of all uploaded files for a NexusMods mod.

    Each entry includes:
        file_id, name, version, category_name, file_name,
        uploaded_time, size_kb, description, is_primary

    Args:
        mod_id:  NexusMods mod ID.
        api_key: NexusMods API key.

    Returns:
        List of file entry dicts (sorted newest first by uploaded_time).
    """
    endpoint = f"/games/{NEXUS_GAME_DOMAIN}/mods/{mod_id}/files"
    print(f"[nexus] Fetching file list: mod_id={mod_id}")
    payload = _api_request(endpoint, api_key)

    # The API returns {"files": [...], "file_updates": [...]}
    files: List[dict] = payload if isinstance(payload, list) else payload.get("files", [])

    # Sort newest first
    files.sort(
        key=lambda f: f.get("uploaded_timestamp", 0),
        reverse=True,
    )
    print(f"[nexus] Found {len(files)} file(s) for mod {mod_id}.")
    return files


def get_download_links(mod_id: int, file_id: int, api_key: str) -> List[dict]:
    """
    Retrieve CDN download links for a specific mod file.

    Note: NexusMods restricts direct download link generation to Premium
    members via the public API.  Free users can still obtain the link through
    the browser NXM handler — or by passing the nxm_key/expiry returned from
    the browser redirect as query parameters.  This function attempts the API
    call and returns whatever the server provides.

    Args:
        mod_id:  NexusMods mod ID.
        file_id: Numeric file ID from list_mod_files().
        api_key: NexusMods API key.

    Returns:
        List of dicts, each with "name" (CDN name) and "URI" (download URL).
    """
    endpoint = f"/games/{NEXUS_GAME_DOMAIN}/mods/{mod_id}/files/{file_id}/download_link"
    print(f"[nexus] Requesting download link: mod_id={mod_id}, file_id={file_id}")
    try:
        links = _api_request(endpoint, api_key)
        return links if isinstance(links, list) else [links]
    except urllib.error.HTTPError as exc:
        if exc.code == 403:
            print(
                "[nexus] WARNING: 403 Forbidden — download link API requires a "
                "NexusMods Premium account.  The file metadata has been saved; "
                "use a browser or NXM handler to obtain the actual download URL."
            )
            return []
        raise


def filter_files_by_pattern(
    files: List[dict],
    pattern: str,
    latest_only: bool = True,
) -> List[dict]:
    """
    Filter a list of mod file entries by a name/version pattern.

    Matching is performed against both ``name`` and ``file_name`` fields
    using case-insensitive substring search AND fnmatch glob patterns.

    Args:
        files:       File entry list from list_mod_files().
        pattern:     A plain substring or glob pattern (e.g. "FGAG*", "latest").
                     The special token ``"latest"`` matches only the file with
                     the highest ``version`` string among the filtered results.
        latest_only: When True and pattern is not already narrowed to one file,
                     return only the most-recently-uploaded matching entry.

    Returns:
        Filtered (and optionally deduplicated) list of file entry dicts.
    """
    pattern_lower = pattern.lower()
    is_glob = any(c in pattern for c in ("*", "?", "["))

    matched: List[dict] = []
    for f in files:
        name = f.get("name", "")
        file_name = f.get("file_name", "")
        haystack_name = name.lower()
        haystack_file = file_name.lower()

        if is_glob:
            hit = fnmatch.fnmatch(haystack_name, pattern_lower) or \
                  fnmatch.fnmatch(haystack_file, pattern_lower)
        else:
            # Plain substring match
            hit = pattern_lower in haystack_name or pattern_lower in haystack_file

        if hit:
            matched.append(f)

    if not matched:
        return []

    if latest_only and len(matched) > 1:
        # Return only the one with the highest uploaded_timestamp
        matched = [max(matched, key=lambda f: f.get("uploaded_timestamp", 0))]

    return matched


# ---------------------------------------------------------------------------
# Link cache (persistence)
# ---------------------------------------------------------------------------

def save_links(
    mod_id: int,
    files: List[dict],
    download_links_map: Dict[int, List[dict]],
    cache_path: Path = DEFAULT_LINKS_CACHE,
) -> Path:
    """
    Persist discovered file metadata and download links to a JSON cache file.

    The cache is keyed by mod_id so multiple mods can share one file.
    Existing entries for a mod_id are replaced on each save.

    Args:
        mod_id:             NexusMods mod ID.
        files:              File entry list from list_mod_files().
        download_links_map: Dict mapping file_id → list of link dicts
                            (from get_download_links()).
        cache_path:         Where to write the JSON cache.

    Returns:
        Path to the written cache file.
    """
    cache_path = Path(cache_path)

    # Load existing cache if present
    existing: dict = {}
    if cache_path.exists():
        try:
            with cache_path.open("r", encoding="utf-8") as fh:
                existing = json.load(fh)
        except (json.JSONDecodeError, OSError):
            existing = {}

    # Build the entry for this mod
    entry = {
        "mod_id": mod_id,
        "game_domain": NEXUS_GAME_DOMAIN,
        "saved_at": datetime.now().isoformat(timespec="seconds"),
        "files": [],
    }
    for f in files:
        fid = f.get("file_id", f.get("id"))
        entry["files"].append(
            {
                **f,
                "download_links": download_links_map.get(int(fid), []) if fid else [],
            }
        )

    existing[str(mod_id)] = entry

    with cache_path.open("w", encoding="utf-8") as fh:
        json.dump(existing, fh, indent=2, ensure_ascii=False)

    print(f"[nexus] Links saved → {cache_path}  ({len(files)} file(s) for mod {mod_id})")
    return cache_path


def load_links(
    mod_id: int,
    cache_path: Path = DEFAULT_LINKS_CACHE,
) -> Optional[dict]:
    """
    Load a previously saved mod entry from the link cache.

    Args:
        mod_id:     NexusMods mod ID.
        cache_path: Path to the JSON cache file.

    Returns:
        The mod entry dict, or None if not found.
    """
    cache_path = Path(cache_path)
    if not cache_path.exists():
        return None
    with cache_path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    return data.get(str(mod_id))


# ---------------------------------------------------------------------------
# Download
# ---------------------------------------------------------------------------

def download_file_from_link(
    link_url: str,
    dest_dir: Path,
    file_name: Optional[str] = None,
    overwrite: bool = False,
) -> Path:
    """
    Download a single file from a CDN URL to *dest_dir*.

    Args:
        link_url:  Direct HTTPS download URL.
        dest_dir:  Local destination directory (created if absent).
        file_name: Override the filename; if None, derived from the URL.
        overwrite: Re-download even if the local file exists.

    Returns:
        Path to the saved file.

    Raises:
        urllib.error.URLError: On network error.
    """
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)

    if not file_name:
        # Strip query string, then take the last URL path segment
        clean_url = link_url.split("?")[0]
        file_name = clean_url.split("/")[-1] or "nexus_download"

    dest = dest_dir / file_name

    if dest.exists() and not overwrite:
        print(f"[nexus] Skipping '{file_name}' — already exists at {dest}")
        return dest

    print(f"[nexus] Downloading '{file_name}' → {dest} …")

    req = urllib.request.Request(
        link_url,
        headers={"User-Agent": "IcarusAutomationCompanion/1.0"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as out:
        while True:
            chunk = resp.read(65536)
            if not chunk:
                break
            out.write(chunk)

    size_kb = dest.stat().st_size // 1024
    print(f"[nexus] Done — {size_kb} KB saved.")
    return dest


def download_latest_match(
    mod_id: int,
    pattern: str,
    api_key: str,
    dest_dir: Path = DEFAULT_DOWNLOAD_DIR,
    cache_path: Path = DEFAULT_LINKS_CACHE,
    overwrite: bool = False,
) -> Optional[Path]:
    """
    High-level helper: fetch file list, find the latest file matching *pattern*,
    save the link info to cache, and download the file.

    Args:
        mod_id:     NexusMods mod ID (e.g. 49 for FGAG Mod).
        pattern:    Name/glob pattern to match (e.g. "FGAG", "FGAG*latest*").
        api_key:    NexusMods API key.
        dest_dir:   Local folder for the downloaded file.
        cache_path: Where to persist link metadata.
        overwrite:  Re-download if file already exists locally.

    Returns:
        Path to the downloaded file, or None if no matching file found or
        download links are unavailable (Premium-only).
    """
    # 1 — Fetch file list
    files = list_mod_files(mod_id, api_key)
    if not files:
        print(f"[nexus] No files found for mod {mod_id}.")
        return None

    # 2 — Filter
    matched = filter_files_by_pattern(files, pattern, latest_only=True)
    if not matched:
        print(f"[nexus] No files match pattern '{pattern}' for mod {mod_id}.")
        _print_available_files(files)
        return None

    target = matched[0]
    file_id = target.get("file_id", target.get("id"))
    print(
        f"[nexus] Matched file: '{target.get('name', '?')}' "
        f"(version={target.get('version', '?')}, file_id={file_id})"
    )

    # 3 — Get download links
    dl_links: List[dict] = []
    if file_id:
        dl_links = get_download_links(mod_id, int(file_id), api_key)

    # 4 — Persist to cache
    save_links(mod_id, [target], {int(file_id): dl_links} if file_id else {}, cache_path)

    # 5 — Download (requires at least one CDN link)
    if not dl_links:
        print(
            "[nexus] No CDN download links available (Premium account required "
            "for API-based downloads).  File metadata saved to cache."
        )
        return None

    # Use the first CDN link (prefer "Nexus CDN" if available)
    preferred = next(
        (lnk for lnk in dl_links if "nexus" in lnk.get("name", "").lower()),
        dl_links[0],
    )
    link_url: str = preferred.get("URI", "")
    if not link_url:
        print("[nexus] CDN link entry has no URI — cannot download.")
        return None

    file_name: Optional[str] = target.get("file_name")
    return download_file_from_link(link_url, dest_dir, file_name, overwrite)


def _print_available_files(files: List[dict]) -> None:
    """Print available file names to help the user refine their pattern."""
    print("[nexus] Available files on this mod page:")
    for f in files:
        print(
            f"  [{f.get('file_id', '?'):>6}]  "
            f"{f.get('name', '?'):<50}  "
            f"v{f.get('version', '?')}"
        )


# ---------------------------------------------------------------------------
# Config helper
# ---------------------------------------------------------------------------

def load_nexus_config(config_path: Path = Path("icarus_auto.ini")) -> dict:
    """
    Read NexusMods settings from the [nexus] section of icarus_auto.ini.

    Keys:
        api_key    — NexusMods personal API key (required for all API calls)
        cache_file — path to the nexus_links.json cache (default: nexus_links.json)
        dest_dir   — default download destination (default: downloads)

    Returns:
        Dict of config values.
    """
    cfg = configparser.ConfigParser()
    if config_path.exists():
        cfg.read(config_path)

    return {
        "api_key": cfg.get("nexus", "api_key", fallback=""),
        "cache_file": Path(cfg.get("nexus", "cache_file", fallback=str(DEFAULT_LINKS_CACHE))),
        "dest_dir": Path(cfg.get("nexus", "dest_dir", fallback=str(DEFAULT_DOWNLOAD_DIR))),
    }


# ---------------------------------------------------------------------------
# Standalone usage
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse
    import sys

    parser = argparse.ArgumentParser(
        description=(
            "Fetch and download files from a NexusMods Icarus mod page.\n"
            "Example: python nexus_downloader.py --mod-id 49 --pattern FGAG"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--mod-id", type=int, required=True, help="NexusMods mod ID (e.g. 49).")
    parser.add_argument("--pattern", default="", help="File name/glob pattern to match.")
    parser.add_argument("--api-key", default="", help="NexusMods API key (overrides icarus_auto.ini).")
    parser.add_argument("--dest", default="", help="Download destination folder.")
    parser.add_argument("--cache", default="", help="Path to nexus_links.json cache.")
    parser.add_argument("--list-only", action="store_true", help="List files without downloading.")
    parser.add_argument("--overwrite", action="store_true", help="Re-download existing files.")
    parser.add_argument("--config", default="icarus_auto.ini", help="Config file path.")
    args = parser.parse_args()

    cfg = load_nexus_config(Path(args.config))
    api_key = args.api_key or cfg["api_key"]
    dest_dir = Path(args.dest) if args.dest else cfg["dest_dir"]
    cache_path = Path(args.cache) if args.cache else cfg["cache_file"]

    if not api_key:
        print(
            "[nexus] ERROR: No API key supplied.\n"
            "  Set api_key in icarus_auto.ini [nexus] or pass --api-key.\n"
            "  Generate one at https://www.nexusmods.com/users/myaccount?tab=api",
            file=sys.stderr,
        )
        sys.exit(1)

    if args.list_only:
        files = list_mod_files(args.mod_id, api_key)
        if args.pattern:
            files = filter_files_by_pattern(files, args.pattern, latest_only=False)
        _print_available_files(files)
        sys.exit(0)

    result = download_latest_match(
        mod_id=args.mod_id,
        pattern=args.pattern,
        api_key=api_key,
        dest_dir=dest_dir,
        cache_path=cache_path,
        overwrite=args.overwrite,
    )

    sys.exit(0 if result else 1)
