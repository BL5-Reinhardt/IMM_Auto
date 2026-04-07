"""
icarus_auto.py — Icarus Automation Companion: Unified CLI Entry Point

Usage:
    python icarus_auto.py <command> [options]

Commands:
    list-mods      List all mods in the remote database (with optional filter)
    download       Download one or more mods from the remote database
    merge          Pack the current mod list into IMM_Merged_Mod_P.pak
    parse          Parse and inspect an EXMOD / EXMODZ file
    diff           Diff two EXMOD / EXMODZ files
    validate       Validate an EXMOD file against local data.zip
    check-update   Check whether the game data is up to date; extract if not
    nexus          Fetch / download files from a NexusMods mod page

Config file: icarus_auto.ini  (see icarus_auto.ini.example)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Lazy imports — only pull in sub-modules when the command needs them so
# that a missing optional dependency in one module doesn't break others.
# ---------------------------------------------------------------------------


def _cmd_list_mods(args: argparse.Namespace) -> int:
    """List mods from the remote database, with optional filters."""
    from mod_downloader import (
        fetch_mod_database,
        filter_mods,
        list_mods_table,
        load_mod_db_url_from_config,
    )

    config = Path(args.config)
    db_url = load_mod_db_url_from_config(config)

    try:
        mods = fetch_mod_database(db_url)
    except Exception as exc:
        print(f"[ERROR] Could not fetch mod database: {exc}", file=sys.stderr)
        return 1

    mods = filter_mods(
        mods,
        name=args.name or None,
        author=args.author or None,
        keyword=args.keyword or None,
    )

    if args.json:
        print(json.dumps([m.to_dict() for m in mods], indent=2, ensure_ascii=False))
    else:
        list_mods_table(mods)

    return 0


def _cmd_download(args: argparse.Namespace) -> int:
    """Download one or more mods by name (substring match)."""
    from mod_downloader import (
        download_mod,
        fetch_mod_database,
        filter_mods,
        load_mod_db_url_from_config,
    )

    config = Path(args.config)
    db_url = load_mod_db_url_from_config(config)

    try:
        mods = fetch_mod_database(db_url)
    except Exception as exc:
        print(f"[ERROR] Could not fetch mod database: {exc}", file=sys.stderr)
        return 1

    matched = filter_mods(mods, name=args.name or None, keyword=args.keyword or None)

    if not matched:
        print("[download] No mods matched the filter — nothing to download.")
        return 0

    dest = Path(args.dest)
    errors = 0
    for mod in matched:
        try:
            download_mod(mod, dest_dir=dest, overwrite=args.overwrite)
        except Exception as exc:
            print(f"[ERROR] Failed to download '{mod.name}': {exc}", file=sys.stderr)
            errors += 1

    return 1 if errors else 0


def _cmd_merge(args: argparse.Namespace) -> int:
    """Pack mods into IMM_Merged_Mod_P.pak."""
    from mod_merger import merge_mods

    mod_paths = args.mods if args.mods else None

    try:
        pak = merge_mods(mod_paths=mod_paths, config_path=Path(args.config))
        print(f"\n[merge] Success → {pak}")
        return 0
    except Exception as exc:
        print(f"[ERROR] Merge failed: {exc}", file=sys.stderr)
        return 1


def _cmd_parse(args: argparse.Namespace) -> int:
    """Parse and display an EXMOD or EXMODZ file."""
    from exmod_parser import load_mod_file, pretty_print, summarise

    path = Path(args.file)
    try:
        data = load_mod_file(path)
    except Exception as exc:
        print(f"[ERROR] Could not parse {path}: {exc}", file=sys.stderr)
        return 1

    if args.json:
        pretty_print(data)
    else:
        summarise(data)

    return 0


def _cmd_diff(args: argparse.Namespace) -> int:
    """Show the diff between two EXMOD / EXMODZ files."""
    from exmod_parser import diff_exmod, load_mod_file, print_diff

    old_path = Path(args.old)
    new_path = Path(args.new)

    try:
        old_data = load_mod_file(old_path)
        new_data = load_mod_file(new_path)
    except Exception as exc:
        print(f"[ERROR] Could not load files: {exc}", file=sys.stderr)
        return 1

    diff = diff_exmod(old_data, new_data)

    if args.json:
        print(json.dumps(diff, indent=2, ensure_ascii=False))
    else:
        print(f"=== DIFF: {old_path.name} → {new_path.name} ===\n")
        print_diff(diff)

    return 0


def _cmd_validate(args: argparse.Namespace) -> int:
    """Validate an EXMOD file against data.zip game files."""
    from exmod_parser import load_mod_file, validate_against_data_zip

    mod_path = Path(args.file)
    data_zip = Path(args.data_zip)

    try:
        mod_data = load_mod_file(mod_path)
        report = validate_against_data_zip(mod_data, data_zip)
    except Exception as exc:
        print(f"[ERROR] Validation error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        status = "PASS" if report["valid"] else "FAIL"
        print(f"\nValidation: {status}")
        if report["missing_files"]:
            print(f"  Missing files ({len(report['missing_files'])}):")
            for f in report["missing_files"]:
                print(f"    - {f}")
        if report["unknown_items"]:
            print(f"  Unknown items:")
            for fname, items in report["unknown_items"].items():
                print(f"    {fname}: {len(items)} unknown item(s)")
                for item in items[:10]:
                    print(f"      • {item}")
                if len(items) > 10:
                    print(f"      … and {len(items) - 10} more")

    return 0 if report["valid"] else 2


def _cmd_check_update(args: argparse.Namespace) -> int:
    """Check whether game data is current; extract new data if not."""
    from update_checker import check_and_update, print_update_result

    try:
        record = check_and_update(
            config_path=Path(args.config),
            force=args.force,
        )
        print_update_result(record)
        return 0 if record["result"] != "error" else 1
    except Exception as exc:
        print(f"[ERROR] Update check failed: {exc}", file=sys.stderr)
        return 1


def _cmd_nexus(args: argparse.Namespace) -> int:
    """Interact with a NexusMods mod page: list files, save links, download."""
    from nexus_downloader import (
        download_latest_match,
        filter_files_by_pattern,
        list_mod_files,
        load_nexus_config,
        save_links,
        _print_available_files,
    )

    config = Path(args.config)
    cfg = load_nexus_config(config)
    api_key = args.api_key or cfg["api_key"]
    dest_dir = Path(args.dest) if args.dest else cfg["dest_dir"]
    cache_path = Path(args.cache) if args.cache else cfg["cache_file"]

    if not api_key:
        print(
            "[ERROR] No NexusMods API key found.\n"
            "  Add 'api_key = <YOUR_KEY>' under [nexus] in icarus_auto.ini,\n"
            "  or pass --api-key on the command line.\n"
            "  Generate a key at https://www.nexusmods.com/users/myaccount?tab=api",
            file=sys.stderr,
        )
        return 1

    mod_id: int = args.mod_id

    # List-only mode: show files and (optionally) save the links, no download.
    if args.list_only:
        try:
            files = list_mod_files(mod_id, api_key)
        except Exception as exc:
            print(f"[ERROR] {exc}", file=sys.stderr)
            return 1

        if args.pattern:
            files = filter_files_by_pattern(files, args.pattern, latest_only=False)

        _print_available_files(files)

        if args.save_links:
            save_links(mod_id, files, {}, cache_path)

        return 0

    # Download mode (default when --pattern is supplied)
    pattern = args.pattern or ""
    if not pattern:
        print(
            "[ERROR] Supply --pattern to specify which file to download, "
            "or use --list-only to browse available files.",
            file=sys.stderr,
        )
        return 1

    try:
        result = download_latest_match(
            mod_id=mod_id,
            pattern=pattern,
            api_key=api_key,
            dest_dir=dest_dir,
            cache_path=cache_path,
            overwrite=args.overwrite,
        )
    except Exception as exc:
        print(f"[ERROR] NexusMods download failed: {exc}", file=sys.stderr)
        return 1

    if result:
        print(f"\n[nexus] Downloaded → {result}")
        return 0
    else:
        # Links were saved but no file was downloaded (Premium required or no match)
        return 2


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="icarus_auto",
        description="Icarus Automation Companion — CLI for IMM workflows.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=textwrap.dedent(
            """\
            Examples:
              python icarus_auto.py list-mods
              python icarus_auto.py list-mods --author Jimk72
              python icarus_auto.py download --name "Base Mod" --dest ./downloads
              python icarus_auto.py merge
              python icarus_auto.py merge --mods C:\\Mods\\ModA C:\\Mods\\ModB
              python icarus_auto.py parse MyMod.exmodz
              python icarus_auto.py diff v1.exmodz v2.exmodz
              python icarus_auto.py validate MyMod.exmodz --data-zip data.zip
              python icarus_auto.py check-update
              python icarus_auto.py check-update --force
              python icarus_auto.py nexus --mod-id 49 --list-only
              python icarus_auto.py nexus --mod-id 49 --pattern "FGAG"
              python icarus_auto.py nexus --mod-id 49 --pattern "FGAG" --save-links
            """
        ),
    )

    parser.add_argument(
        "--config",
        default="icarus_auto.ini",
        metavar="FILE",
        help="Path to icarus_auto.ini config file (default: ./icarus_auto.ini)",
    )

    subparsers = parser.add_subparsers(dest="command", metavar="COMMAND")
    subparsers.required = True

    # --- list-mods ---
    p_list = subparsers.add_parser(
        "list-mods",
        help="List all mods in the remote database.",
    )
    p_list.add_argument("--name", metavar="STR", help="Filter by name substring.")
    p_list.add_argument("--author", metavar="STR", help="Filter by author substring.")
    p_list.add_argument("--keyword", metavar="STR", help="Filter by keyword in name/author/description.")
    p_list.add_argument("--json", action="store_true", help="Output as JSON.")
    p_list.set_defaults(func=_cmd_list_mods)

    # --- download ---
    p_dl = subparsers.add_parser(
        "download",
        help="Download mods matching a name or keyword filter.",
    )
    p_dl.add_argument("--name", metavar="STR", help="Filter by name substring.")
    p_dl.add_argument("--keyword", metavar="STR", help="Filter by keyword.")
    p_dl.add_argument(
        "--dest",
        default="downloads",
        metavar="DIR",
        help="Destination folder (default: ./downloads).",
    )
    p_dl.add_argument(
        "--overwrite",
        action="store_true",
        help="Re-download even if the file already exists locally.",
    )
    p_dl.set_defaults(func=_cmd_download)

    # --- merge ---
    p_merge = subparsers.add_parser(
        "merge",
        help="Pack the mod list into IMM_Merged_Mod_P.pak.",
    )
    p_merge.add_argument(
        "--mods",
        nargs="+",
        metavar="PATH",
        help=(
            "Explicit mod folder paths to merge.  "
            "If omitted, reads LastMergedMods.txt from imm_folder."
        ),
    )
    p_merge.set_defaults(func=_cmd_merge)

    # --- parse ---
    p_parse = subparsers.add_parser(
        "parse",
        help="Parse and display an EXMOD or EXMODZ file.",
    )
    p_parse.add_argument("file", metavar="FILE", help="Path to .exmod or .exmodz file.")
    p_parse.add_argument("--json", action="store_true", help="Output full JSON.")
    p_parse.set_defaults(func=_cmd_parse)

    # --- diff ---
    p_diff = subparsers.add_parser(
        "diff",
        help="Show differences between two EXMOD / EXMODZ versions.",
    )
    p_diff.add_argument("old", metavar="OLD_FILE", help="Older version.")
    p_diff.add_argument("new", metavar="NEW_FILE", help="Newer version.")
    p_diff.add_argument("--json", action="store_true", help="Output diff as JSON.")
    p_diff.set_defaults(func=_cmd_diff)

    # --- validate ---
    p_val = subparsers.add_parser(
        "validate",
        help="Validate EXMOD item references against data.zip game files.",
    )
    p_val.add_argument("file", metavar="FILE", help="Path to .exmod or .exmodz file.")
    p_val.add_argument(
        "--data-zip",
        default="data.zip",
        metavar="FILE",
        help="Path to data.zip (default: ./data.zip).",
    )
    p_val.add_argument("--json", action="store_true", help="Output report as JSON.")
    p_val.set_defaults(func=_cmd_validate)

    # --- check-update ---
    p_upd = subparsers.add_parser(
        "check-update",
        help="Check game data version; extract new data if needed.",
    )
    p_upd.add_argument(
        "--force",
        action="store_true",
        help="Force re-extraction even if data appears current.",
    )
    p_upd.set_defaults(func=_cmd_check_update)

    # --- nexus ---
    p_nx = subparsers.add_parser(
        "nexus",
        help="Fetch / download files from a NexusMods Icarus mod page.",
    )
    p_nx.add_argument(
        "--mod-id",
        type=int,
        required=True,
        metavar="ID",
        help="NexusMods mod ID (e.g. 49 for the FGAG Mod).",
    )
    p_nx.add_argument(
        "--pattern",
        default="",
        metavar="PATTERN",
        help=(
            "File name substring or glob to match (e.g. 'FGAG', 'FGAG*latest*').  "
            "Omit to list all files (use with --list-only)."
        ),
    )
    p_nx.add_argument(
        "--api-key",
        default="",
        metavar="KEY",
        help="NexusMods API key (overrides [nexus] api_key in icarus_auto.ini).",
    )
    p_nx.add_argument(
        "--dest",
        default="",
        metavar="DIR",
        help="Download destination folder (default: downloads).",
    )
    p_nx.add_argument(
        "--cache",
        default="",
        metavar="FILE",
        help="Path to nexus_links.json cache (default: nexus_links.json).",
    )
    p_nx.add_argument(
        "--list-only",
        action="store_true",
        help="List matching files without downloading.",
    )
    p_nx.add_argument(
        "--save-links",
        action="store_true",
        help="Persist file metadata to the link cache (useful with --list-only).",
    )
    p_nx.add_argument(
        "--overwrite",
        action="store_true",
        help="Re-download even if the file already exists locally.",
    )
    p_nx.set_defaults(func=_cmd_nexus)

    return parser


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

import textwrap  # noqa: E402 — imported here to keep module-level imports minimal


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
