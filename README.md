# Icarus Automation Companion

A Python automation layer for the [Icarus Mod Manager (IMM)](https://github.com/Jimk72/Icarus_Software).  
Provides a unified CLI for downloading mods, merging mod packs, parsing EXMOD files, and checking game data updates — without needing to open the IMM GUI.

---

## Requirements

- Python 3.9 or later
- Windows (paths and subprocess calls target Windows; WSL is unsupported)
- UnrealPak.exe (bundled with IMM, or extracted from `UnrealPak.zip`)
- Icarus Mod Manager installed ([download here](https://github.com/Jimk72/Icarus_Software/raw/main/Icarus_Mod_Manager_2_4_0.zip))

No third-party Python packages are required for core functionality.  
See `requirements.txt` for optional extras.

---

## Setup

1. **Clone or copy** this repository into a folder of your choice.

2. **Copy the example config**:
   ```
   copy icarus_auto.ini.example icarus_auto.ini
   ```

3. **Edit `icarus_auto.ini`** — set the correct paths for your machine:
   - `unrealpak_path` — path to `UnrealPak.exe` (inside your IMM folder)
   - `imm_folder` — root folder where IMM is installed
   - `mods_output_folder` — game Mods directory (created automatically)
   - `icarus_install_path` — root of the Icarus Steam install
   - `data_folder` — where extracted game JSON files will be stored

4. *(Optional)* Install optional packages:
   ```
   pip install -r requirements.txt
   ```

---

## CLI Usage

All commands are accessed via `icarus_auto.py`:

```
python icarus_auto.py [--config FILE] <command> [options]
```

Global option:

| Option | Default | Description |
|--------|---------|-------------|
| `--config FILE` | `icarus_auto.ini` | Path to the config file |

---

### `list-mods` — List available mods

Fetch the remote mod database and display a table of all entries.

```bash
# Show all mods
python icarus_auto.py list-mods

# Filter by author name
python icarus_auto.py list-mods --author Jimk72

# Filter by mod name substring
python icarus_auto.py list-mods --name "Starter"

# Search descriptions and names by keyword
python icarus_auto.py list-mods --keyword resource

# Output as JSON (useful for scripting)
python icarus_auto.py list-mods --json
```

---

### `download` — Download mods

Download mods that match a name or keyword filter to a local folder.

```bash
# Download all mods matching "Mod Manager" in the name
python icarus_auto.py download --name "Mod Manager" --dest ./downloads

# Download by keyword, force overwrite of existing files
python icarus_auto.py download --keyword editor --dest C:\IMM\downloads --overwrite
```

Downloaded files land in the `--dest` folder (default: `./downloads`).  
Existing files are skipped unless `--overwrite` is passed.

---

### `merge` — Merge mods into a PAK

Pack the current mod list into `IMM_Merged_Mod_P.pak` and deploy it to the game Mods folder.

```bash
# Use mod list from LastMergedMods.txt (same list IMM last used)
python icarus_auto.py merge

# Specify mod folders explicitly
python icarus_auto.py merge --mods "C:\IMM\Mods\ModA" "C:\IMM\Mods\ModB"
```

The resulting PAK is placed in `mods_output_folder` (configured in `icarus_auto.ini`).  
A companion `IMM_Merged_Mod.txt` is written alongside it listing the included mods.

---

### `parse` — Inspect an EXMOD / EXMODZ file

Read and display the contents of an `.EXMOD` or `.EXMODZ` mod file.

```bash
# Summary view (default)
python icarus_auto.py parse MyMod.exmodz

# Full JSON output
python icarus_auto.py parse MyMod.exmod --json
```

---

### `diff` — Compare two EXMOD versions

Show what changed between two versions of the same mod.

```bash
# Human-readable diff
python icarus_auto.py diff MyMod_v1.exmodz MyMod_v2.exmodz

# JSON diff (suitable for further processing)
python icarus_auto.py diff MyMod_v1.exmodz MyMod_v2.exmodz --json
```

The diff reports:
- Files added / removed
- Items added / removed within each file
- Field-level changes for each modified item

---

### `validate` — Validate EXMOD against game data

Check that every item key referenced in an EXMOD file exists in the current game data.

```bash
# Validate against the local data.zip
python icarus_auto.py validate MyMod.exmodz --data-zip data.zip

# Output full validation report as JSON
python icarus_auto.py validate MyMod.exmodz --data-zip C:\IMM\data.zip --json
```

Exit codes:
- `0` — all references valid
- `2` — validation failed (missing files or unknown items)
- `1` — unexpected error

---

### `check-update` — Check / apply game data update

Compare the game's data PAK modification time with the last recorded extraction.  
If the game has been updated, extract fresh JSON data files using UnrealPak.

```bash
# Normal check (only extracts if game data is newer)
python icarus_auto.py check-update

# Force re-extraction regardless of timestamps
python icarus_auto.py check-update --force
```

A `data_version.json` sentinel file is written to `data_folder` after each run,
recording the timestamp and result.

---

### `nexus` — NexusMods file fetcher / downloader

Browse, save links for, and download files from any Icarus mod page on NexusMods.

**Prerequisites:** A free NexusMods account and personal API key.  
Generate one at `https://www.nexusmods.com/users/myaccount?tab=api`, then add it to `icarus_auto.ini`:

```ini
[nexus]
api_key = YOUR_API_KEY_HERE
```

```bash
# List all files for the FGAG Mod (mod ID 49)
python icarus_auto.py nexus --mod-id 49 --list-only

# List files matching "FGAG" and save metadata to nexus_links.json
python icarus_auto.py nexus --mod-id 49 --list-only --pattern FGAG --save-links

# Download the latest file matching "FGAG" (saves links + downloads file)
python icarus_auto.py nexus --mod-id 49 --pattern FGAG

# Download with an explicit API key and custom destination
python icarus_auto.py nexus --mod-id 49 --pattern FGAG --api-key YOUR_KEY --dest C:\Downloads

# Re-download even if the file already exists
python icarus_auto.py nexus --mod-id 49 --pattern "FGAG*" --overwrite
```

File metadata (name, version, file_id, download URLs) is persisted to `nexus_links.json`  
so you can review available links without hitting the API again.

> **Note on Premium accounts:** The NexusMods API's download-link endpoint requires a  
> Premium membership.  Free users can still use `--list-only --save-links` to cache metadata,  
> then obtain the actual download URL via the NexusMods website or NXM link handler.

---

## Module Reference

| File | Purpose |
|------|---------|
| `icarus_auto.py` | Unified CLI entry point |
| `mod_downloader.py` | Fetch / filter / download from the IMM mod database |
| `mod_merger.py` | Build filelist and call UnrealPak to create the merged PAK |
| `exmod_parser.py` | Parse, diff, and validate `.EXMOD` / `.EXMODZ` files |
| `update_checker.py` | Detect game updates and extract fresh data files |
| `nexus_downloader.py` | Browse, save links for, and download files from NexusMods |

Each module can also be run directly:

```bash
python mod_downloader.py        # list all mods in DB
python mod_merger.py            # merge using LastMergedMods.txt
python exmod_parser.py MyMod.exmodz          # parse single file
python exmod_parser.py v1.exmodz v2.exmodz   # diff two files
python update_checker.py [--force]           # check/apply update
python nexus_downloader.py --mod-id 49 --pattern FGAG    # download FGAG Mod latest
python nexus_downloader.py --mod-id 49 --list-only       # list all files for mod 49
```

---

## EXMODZ File Format

`.EXMODZ` files are ZIP-compressed `.EXMOD` files.  
`.EXMOD` files are JSON documents with this structure:

```json
{
    "ModName": "My Mod",
    "Author":  "AuthorName",
    "Version": "1.0",
    "Files": [
        {
            "FileName": "Icarus/Content/Data/Items/D_ItemsStatic.json",
            "Items": [
                { "RowName": "Stick", "Weight": 0.1 }
            ]
        }
    ]
}
```

---

## Notes

- **Never** modify files outside the game's `Paks\Mods` folder — the automation only writes to that directory.
- The `mods_output_folder` is created automatically if it does not exist.
- `use_alternative_unpack = true` wraps UnrealPak calls via `cmd /c` for Windows configurations where the direct subprocess call fails.
- Version comparison for update checks is lexicographic; versions like `2.4.0` compare correctly. For complex semver, install the `packaging` package.
