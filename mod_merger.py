"""
mod_merger.py — Icarus Mod Manager Automation: Mod Merge Automator

Reads the current merge list (LastMergedMods.txt), accepts mod folder paths,
calls UnrealPak.exe to pack them into IMM_Merged_Mod_P.pak, and deposits the
result in the game's Mods folder.

UnrealPak CLI syntax used here:
    Standard pack:
        UnrealPak.exe "output.pak" -create="filelist.txt" -compress

    Alternative pack (wrapped via cmd /c for compatibility):
        cmd /c "UnrealPak.exe \"output.pak\" -create=\"filelist.txt\" -compress"

    Unpack / extract:
        UnrealPak.exe "input.pak" -extract "output_folder"
"""

from __future__ import annotations

import configparser
import os
import subprocess
import sys
import tempfile
import textwrap
from datetime import datetime
from pathlib import Path
from typing import List, Optional


# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MERGED_MOD_NAME = "IMM_Merged_Mod_P.pak"
MERGED_MOD_LIST_NAME = "IMM_Merged_Mod.txt"
LAST_MERGED_FILE = "LastMergedMods.txt"

DEFAULT_GAME_MODS_FOLDER = Path(
    r"C:\Program Files (x86)\Steam\steamapps\common\Icarus\Icarus\Content\Paks\Mods"
)
DEFAULT_IMM_FOLDER = Path(r"C:\IMM")


# ---------------------------------------------------------------------------
# Config loader
# ---------------------------------------------------------------------------

def load_merger_config(config_path: Path = Path("icarus_auto.ini")) -> dict:
    """
    Load merger settings from icarus_auto.ini.

    Returns a dict with keys:
        unrealpak_path, mods_output_folder, imm_folder,
        use_alternative_unpack (bool), icarus_install_path
    """
    cfg = configparser.ConfigParser()
    if config_path.exists():
        cfg.read(config_path)

    section = "merger"
    return {
        "unrealpak_path": Path(
            cfg.get(section, "unrealpak_path", fallback=str(DEFAULT_IMM_FOLDER / "UnrealPak.exe"))
        ),
        "mods_output_folder": Path(
            cfg.get(section, "mods_output_folder", fallback=str(DEFAULT_GAME_MODS_FOLDER))
        ),
        "imm_folder": Path(
            cfg.get(section, "imm_folder", fallback=str(DEFAULT_IMM_FOLDER))
        ),
        "use_alternative_unpack": cfg.getboolean(
            section, "use_alternative_unpack", fallback=False
        ),
        "icarus_install_path": Path(
            cfg.get(
                section,
                "icarus_install_path",
                fallback=r"C:\Program Files (x86)\Steam\steamapps\common\Icarus",
            )
        ),
    }


# ---------------------------------------------------------------------------
# LastMergedMods helpers
# ---------------------------------------------------------------------------

def read_last_merged_mods(imm_folder: Path) -> List[str]:
    """
    Parse LastMergedMods.txt from *imm_folder*.

    The file contains one mod folder path per line (may be relative or
    absolute).  Blank lines and lines starting with '#' are ignored.

    Returns:
        List of mod folder path strings (order preserved).
    """
    merge_file = imm_folder / LAST_MERGED_FILE
    if not merge_file.exists():
        print(f"[mod_merger] {merge_file} not found — returning empty list.")
        return []

    paths: List[str] = []
    with merge_file.open("r", encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if stripped and not stripped.startswith("#"):
                paths.append(stripped)

    print(f"[mod_merger] Read {len(paths)} mod path(s) from {merge_file}")
    return paths


def write_merged_mod_list(
    mod_paths: List[str],
    output_folder: Path,
) -> Path:
    """
    Write IMM_Merged_Mod.txt to *output_folder* listing the merged mods.

    Args:
        mod_paths:     Ordered list of mod folder paths included in the pack.
        output_folder: Destination directory for the text file.

    Returns:
        Path to the written file.
    """
    output_folder.mkdir(parents=True, exist_ok=True)
    out_file = output_folder / MERGED_MOD_LIST_NAME

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with out_file.open("w", encoding="utf-8") as fh:
        fh.write(f"# IMM Merged Mod List — generated {timestamp}\n")
        fh.write(f"# Total mods: {len(mod_paths)}\n\n")
        for path in mod_paths:
            fh.write(f"{path}\n")

    print(f"[mod_merger] Wrote merged mod list → {out_file}")
    return out_file


# ---------------------------------------------------------------------------
# UnrealPak wrappers
# ---------------------------------------------------------------------------

def unpack_pak(
    unrealpak_path: Path,
    pak_file: Path,
    output_folder: Path,
    use_alternative: bool = False,
) -> subprocess.CompletedProcess:
    """
    Extract *pak_file* to *output_folder* using UnrealPak.

    Args:
        unrealpak_path: Path to UnrealPak.exe.
        pak_file:       Source .pak file to unpack.
        output_folder:  Destination directory for extracted content.
        use_alternative: Wrap the call via ``cmd /c`` for compatibility.

    Returns:
        CompletedProcess result from subprocess.

    Raises:
        FileNotFoundError: If UnrealPak.exe does not exist.
        subprocess.CalledProcessError: If UnrealPak exits with a non-zero code.
    """
    if not unrealpak_path.exists():
        raise FileNotFoundError(
            f"UnrealPak.exe not found at: {unrealpak_path}"
        )

    output_folder.mkdir(parents=True, exist_ok=True)

    cmd: List[str]
    if use_alternative:
        # cmd /c wraps the inner command string; all inner paths are quoted
        inner = (
            f'"{unrealpak_path}" "{pak_file}" -extract "{output_folder}"'
        )
        cmd = ["cmd", "/c", inner]
    else:
        cmd = [str(unrealpak_path), str(pak_file), "-extract", str(output_folder)]

    print(f"[mod_merger] Unpacking: {pak_file.name} → {output_folder}")
    print(f"[mod_merger] Command: {' '.join(cmd)}")

    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        check=True,
    )
    if result.stdout:
        print(result.stdout)
    return result


def build_filelist(mod_folders: List[Path], staging_dir: Path) -> Path:
    """
    Collect all files from *mod_folders* (recursively) and write a
    UnrealPak-compatible filelist.txt to *staging_dir*.

    Each line in filelist.txt has the format:
        "absolute\\path\\to\\file" "../../../MountPoint/relative/path"

    IMM uses the relative path rooted at the Content folder for Icarus mods.
    Files are staged under staging_dir / "Content" to preserve the PAK
    mount-point layout expected by the game.

    Args:
        mod_folders: List of mod source directories to include.
        staging_dir: Temporary work directory for staging files.

    Returns:
        Path to the generated filelist.txt.
    """
    staging_dir.mkdir(parents=True, exist_ok=True)
    filelist_path = staging_dir / "filelist.txt"

    entries: List[str] = []
    for mod_folder in mod_folders:
        mod_folder = Path(mod_folder)
        if not mod_folder.exists():
            print(f"[mod_merger] WARNING: mod folder not found, skipping: {mod_folder}")
            continue

        for file_path in sorted(mod_folder.rglob("*")):
            if not file_path.is_file():
                continue

            # Build the mount-point-relative path.
            # Mods typically live under Content/… inside the mod folder;
            # if the file is already under a "Content" sub-tree, preserve it;
            # otherwise place under Content/<mod_folder_name>/…
            try:
                rel = file_path.relative_to(mod_folder)
            except ValueError:
                rel = Path(file_path.name)

            parts = rel.parts
            if parts and parts[0].lower() == "content":
                mount_rel = "/".join(parts)
            else:
                mount_rel = "Content/" + "/".join(parts)

            mount_point = f"../../../{mount_rel}"
            entries.append(f'"{file_path}" "{mount_point}"\n')

    with filelist_path.open("w", encoding="utf-8") as fh:
        fh.writelines(entries)

    print(f"[mod_merger] filelist.txt written with {len(entries)} file(s) → {filelist_path}")
    return filelist_path


def pack_mods(
    unrealpak_path: Path,
    output_pak: Path,
    filelist_path: Path,
    use_alternative: bool = False,
) -> subprocess.CompletedProcess:
    """
    Pack files listed in *filelist_path* into *output_pak* using UnrealPak.

    Args:
        unrealpak_path:  Path to UnrealPak.exe.
        output_pak:      Destination .pak file path (will be overwritten).
        filelist_path:   Path to filelist.txt produced by :func:`build_filelist`.
        use_alternative: Wrap the call via ``cmd /c`` for compatibility.

    Returns:
        CompletedProcess result.

    Raises:
        FileNotFoundError: If UnrealPak.exe does not exist.
        subprocess.CalledProcessError: If UnrealPak exits non-zero.
    """
    if not unrealpak_path.exists():
        raise FileNotFoundError(
            f"UnrealPak.exe not found at: {unrealpak_path}"
        )

    output_pak.parent.mkdir(parents=True, exist_ok=True)

    cmd: List[str]
    if use_alternative:
        inner = (
            f'"{unrealpak_path}" "{output_pak}" '
            f'-create="{filelist_path}" -compress'
        )
        cmd = ["cmd", "/c", inner]
    else:
        cmd = [
            str(unrealpak_path),
            str(output_pak),
            f'-create={filelist_path}',
            "-compress",
        ]

    print(f"[mod_merger] Packing → {output_pak.name}")
    print(f"[mod_merger] Command: {' '.join(cmd)}")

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
# High-level merge orchestrator
# ---------------------------------------------------------------------------

def merge_mods(
    mod_paths: Optional[List[str]] = None,
    config_path: Path = Path("icarus_auto.ini"),
) -> Path:
    """
    Full merge pipeline:

    1. Load config from *config_path*.
    2. If *mod_paths* is None, read them from LastMergedMods.txt.
    3. Build a filelist.txt in a temporary staging directory.
    4. Call UnrealPak to produce IMM_Merged_Mod_P.pak.
    5. Move the PAK to the game's Mods folder.
    6. Write IMM_Merged_Mod.txt next to the PAK.

    Args:
        mod_paths:   Explicit list of mod folder paths, or None to use
                     LastMergedMods.txt.
        config_path: Path to icarus_auto.ini.

    Returns:
        Path to the final IMM_Merged_Mod_P.pak in the game Mods folder.
    """
    cfg = load_merger_config(config_path)
    unrealpak = cfg["unrealpak_path"]
    mods_folder = cfg["mods_output_folder"]
    imm_folder = cfg["imm_folder"]
    alt_unpack = cfg["use_alternative_unpack"]

    # Step 1 – resolve mod list
    if mod_paths is None:
        mod_paths = read_last_merged_mods(imm_folder)

    if not mod_paths:
        raise ValueError("No mod paths provided and LastMergedMods.txt is empty.")

    mod_folder_objs = [Path(p) for p in mod_paths]
    print(f"[mod_merger] Merging {len(mod_folder_objs)} mod(s):")
    for p in mod_folder_objs:
        print(f"  • {p}")

    # Step 2 – staging area
    with tempfile.TemporaryDirectory(prefix="imm_merge_") as tmp:
        tmp_path = Path(tmp)

        # Step 3 – filelist
        filelist = build_filelist(mod_folder_objs, tmp_path)

        # Step 4 – pack
        tmp_pak = tmp_path / MERGED_MOD_NAME
        pack_mods(unrealpak, tmp_pak, filelist, use_alternative=alt_unpack)

        # Step 5 – move PAK to game Mods folder
        mods_folder.mkdir(parents=True, exist_ok=True)
        final_pak = mods_folder / MERGED_MOD_NAME

        import shutil
        shutil.copy2(str(tmp_pak), str(final_pak))
        print(f"[mod_merger] PAK deployed → {final_pak}")

    # Step 6 – write mod list
    write_merged_mod_list(mod_paths, mods_folder)

    return final_pak


# ---------------------------------------------------------------------------
# Standalone usage
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    result_pak = merge_mods()
    print(f"\n[mod_merger] Merge complete: {result_pak}")
