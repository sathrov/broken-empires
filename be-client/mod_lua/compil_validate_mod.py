# compil_validate_mod.py
# Stages production Lua scripts into validate_mod/ for .pack creation.
#
# - Copies ONLY files listed in PROD_FILES (whitelist approach)
# - Removes any files/folders in validate_mod/ not in the list (exact mirror)
# - New files must be explicitly added to PROD_FILES to be included
#
# Usage: python compil_validate_mod.py
#
# Excluded (dev-only, NOT shipped in brokenempiresmod.pack):
#   - ManageListeners_devtools.lua
#   - get_list_region_devtools.lua
#   - get_list_region_tool.lua

import os
import shutil

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = SCRIPT_DIR

# -- Production file whitelist (18 files) --
# When adding a new Lua module, add it here explicitly.
PROD_FILES = [
    # Entry point
    "script/campaign/mod/ManageListeners.lua",
    # Core utilities
    "script/campaign/mod/json.lua",
    "script/campaign/mod/config.lua",
    "script/campaign/mod/timod_utils.lua",
    # Debug logging and test suite
    "script/campaign/mod/timod_log.lua",
    "script/campaign/mod/timod_test.lua",
    # Mode and versioning
    "script/campaign/mod/timod_mode.lua",
    # Campaign state management
    "script/campaign/mod/campaign_state.lua",
    "script/campaign/mod/campaign_info.lua",
    # Data extraction
    "script/campaign/mod/get_all_region_owners.lua",
    "script/campaign/mod/get_army.lua",
    "script/campaign/mod/get_faction.lua",
    "script/campaign/mod/turn_completion.lua",
    "script/campaign/mod/battle_log.lua",
    # Injection
    "script/campaign/mod/injection_pipeline.lua",
    "script/campaign/mod/region_injection.lua",
    "script/campaign/mod/faction_injection.lua",
    "script/campaign/mod/custom_campaign_apply.lua",
]

BASE_VALIDATE_PATH = os.path.join(PROJECT_ROOT, "validate_mod")


def clean_unspecified_files():
    """
    Remove any files and empty folders in validate_mod/ that are not in PROD_FILES.
    Returns count of removed files.
    """
    removed = 0
    if not os.path.isdir(BASE_VALIDATE_PATH):
        return removed

    # Normalize expected paths
    expected_files = set(
        os.path.normpath(os.path.join(BASE_VALIDATE_PATH, rel_path))
        for rel_path in PROD_FILES
    )

    # Collect all existing files
    existing_files = []
    for root, dirs, files in os.walk(BASE_VALIDATE_PATH):
        for filename in files:
            existing_files.append(os.path.join(root, filename))

    # Delete files not in PROD_FILES
    for file_path in existing_files:
        if os.path.normpath(file_path) not in expected_files:
            os.remove(file_path)
            rel_path = os.path.relpath(file_path, BASE_VALIDATE_PATH)
            print(f"  [DEL] {rel_path}")
            removed += 1

    # Remove empty directories (bottom-up)
    for root, dirs, files in os.walk(BASE_VALIDATE_PATH, topdown=False):
        for dir_name in dirs:
            dir_path = os.path.join(root, dir_name)
            if not os.listdir(dir_path):
                os.rmdir(dir_path)
                rel_path = os.path.relpath(dir_path, BASE_VALIDATE_PATH)
                print(f"  [DEL] empty dir: {rel_path}")

    return removed


def copy_prod_files():
    """
    Copy all PROD_FILES from source to validate_mod/.
    Returns (copied_count, warn_count).
    """
    copied = 0
    warnings = 0
    for rel_path in PROD_FILES:
        src_path = os.path.join(PROJECT_ROOT, rel_path)

        if not os.path.isfile(src_path):
            print(f"  [WARN] Not found: {src_path}")
            warnings += 1
            continue

        dest_path = os.path.join(BASE_VALIDATE_PATH, rel_path)
        os.makedirs(os.path.dirname(dest_path), exist_ok=True)

        shutil.copy2(src_path, dest_path)
        print(f"  [OK] {rel_path}")
        copied += 1

    return copied, warnings


def sync_validate_mod():
    """
    Synchronize validate_mod/ folder to match exactly PROD_FILES.
    """
    print(f"=== Staging {len(PROD_FILES)} production files to validate_mod/ ===")
    print()

    print("-- Cleaning stale files --")
    removed = clean_unspecified_files()
    if removed == 0:
        print("  (nothing to remove)")
    print()

    print("-- Copying production files --")
    copied, warnings = copy_prod_files()
    print()

    print(f"=== Done: {copied} copied, {removed} removed, {warnings} warnings ===")
    if warnings > 0:
        print("WARNING: Some source files were not found. Check the list above.")


if __name__ == "__main__":
    sync_validate_mod()
