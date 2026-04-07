# Checkpoint — Icarus Automation Companion

Tracks implementation progress for the IMM automation layer.

---

## Status: COMPLETE ✓

All deliverables implemented and pushed to branch `claude/icarus-automation-companion-tHzCR`.

---

## Deliverables

| File | Status | Notes |
|------|--------|-------|
| `mod_downloader.py` | ✅ Done | Fetch/filter/download from JSON mod DB; configurable URL |
| `nexus_downloader.py` | ✅ Done | NexusMods API: list files, save link cache, download by pattern |
| `mod_merger.py` | ✅ Done | Read LastMergedMods.txt, build filelist, call UnrealPak, deploy PAK |
| `exmod_parser.py` | ✅ Done | Parse EXMOD/EXMODZ (ZIP+gzip+plain), diff, validate against data.zip |
| `update_checker.py` | ✅ Done | Detect game data updates via PAK mtime, extract via UnrealPak |
| `icarus_auto.py` | ✅ Done | Unified argparse CLI: list-mods, download, merge, parse, diff, validate, check-update |
| `requirements.txt` | ✅ Done | stdlib only; optional: packaging, requests, tqdm |
| `icarus_auto.ini.example` | ✅ Done | Documented config template for all three sections |
| `README.md` | ✅ Done | Setup guide + examples for every CLI command |
| `checkpoint.md` | ✅ Done | This file |

---

## Architecture Decisions

### mod_downloader.py
- Uses `urllib` (stdlib) — no requests dependency required.
- JSON database URL is fully configurable via `[downloader] mod_db_url` in `icarus_auto.ini`.
- Supports both `"mods"` and `"tools"` as the top-level array key — handles the current `toolinfo.json` format and any future dedicated mods DB.
- `check_for_update()` does lexicographic version comparison; adequate for `X.Y.Z` style tags without extra dependencies.

### mod_merger.py
- `build_filelist()` recursively collects all files from mod folders and generates a UnrealPak-compatible `filelist.txt` with correct mount-point paths (`../../../Content/...`).
- PAK is built in a `tempfile.TemporaryDirectory` then copied to the Mods folder — atomic, no partial writes to game directory.
- `use_alternative_unpack = true` wraps UnrealPak in `cmd /c "..."` (IMM's Alternative Unpack Method flag).
- `write_merged_mod_list()` writes `IMM_Merged_Mod.txt` alongside the PAK, mirroring what IMM itself produces.

### exmod_parser.py
- `parse_exmodz()` detects format by magic bytes: `PK` → ZIP, `\x1f\x8b` → gzip, else plain JSON.
- `diff_exmod()` indexes items by `Name`/`RowName`/`ItemName` (tries all three) to produce stable diffs even when item order changes.
- `validate_against_data_zip()` loads game JSON files from `data.zip`, builds a key index, and cross-references every item key in the EXMOD.

### nexus_downloader.py
- Uses only `urllib` (stdlib) — no requests dependency.
- `_api_request()` sets the `apikey` header required by all NexusMods API endpoints.
- `filter_files_by_pattern()` supports both plain substring and fnmatch glob patterns, with `latest_only` option to always grab the newest matching file.
- `save_links()` persists metadata to `nexus_links.json` keyed by mod_id — multiple mods share one cache file, and repeated runs update only the affected mod entry.
- `download_latest_match()` chains list → filter → get_links → save → download in one call.
- Premium-account restriction on the `/download_link` endpoint is handled gracefully: metadata is saved and a helpful message is printed rather than raising an error.
- FGAG Mod example: `mod_id=49`, `pattern="FGAG"` → fetches latest FGAG file, saves links, downloads if Premium available.

### update_checker.py
- Version detection strategy: compare `os.path.getmtime()` of the game's largest `.pak` file against the `pak_mtime` stored in `data_version.json`.
- `find_data_pak()` picks the largest `.pak` in `Content/Paks/` (excluding the Mods subfolder) — avoids hardcoding a filename that changes with game patches.
- `data_version.json` sentinel records timestamp, result, and any error message for audit/logging purposes.

### icarus_auto.py
- Lazy imports per sub-command — a missing optional module in one sub-command doesn't prevent other commands from running.
- `textwrap` imported at module level bottom (after all functions) to avoid circular reference with the epilog string.
- Exit codes follow Unix conventions: 0 = success, 1 = error, 2 = validation failure (non-fatal but noteworthy).

---

## Known Limitations / Future Work

- **Mod DB URL**: The live community mod database URL (400+ mods) is not publicly documented in the IMM repository. The default `mod_db_url` points to `toolinfo.json` (IMM/Editor tool downloads). When the dedicated mods endpoint becomes known, update `mod_db_url` in `icarus_auto.ini` — no code changes needed.
- **Version comparison**: Currently lexicographic. Install `packaging` and update `check_for_update()` in `mod_downloader.py` for full PEP-440 / semver support.
- **PAK mount points**: `build_filelist()` uses a heuristic for mount-point paths. If a specific mod's folder layout differs from the standard `Content/` tree, manual review of the generated `filelist.txt` is advisable before the first merge.
- **Windows-only**: `subprocess` calls use `cmd /c` and Windows path conventions. Running under WSL or Linux requires path adaptation.

---

## Commit History

| Date | Description |
|------|-------------|
| 2026-04-07 | Initial implementation — all modules, config, and docs |
| 2026-04-07 | Added nexus_downloader.py; wired nexus command into CLI; updated README, ini.example, checkpoint |
