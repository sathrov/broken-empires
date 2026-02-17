# generate_exec_lua.py
# This script copies one script to test ingame to a special exec.lua file in the specified path
# exec.lua is used by external mod "Execute External Lua File (Modding Tool)"
#
# generate_exec_lua is used to test quickly one script ingame without packaging a full mod every time
# Once a script is validated it should be added to compil_validate_mod.py to be included in the mod package
#
# Usage:
#   python generate_exec_lua.py                         # Uses SCRIPT_TO_TEST
#   python generate_exec_lua.py path/to/script.lua      # Uses provided path

import os
import sys
import shutil

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PROJECT_ROOT = SCRIPT_DIR

# Target path for exec.lua (used by Execute External Lua File mod)
EXEC_LUA_PATH = r"C:\Program Files (x86)\Steam\steamapps\common\Total War WARHAMMER III\twmm\exec.lua"

# Default script to test (relative to PROJECT_ROOT)
# Change this to the script you want to test
SCRIPT_TO_TEST = "script/campaign/mod/get_list_region_tool.lua"


def generate_exec_lua(script_rel_path: str) -> bool:
    """
    Copy the specified script to exec.lua for in-game testing.

    Args:
        script_rel_path: Relative path from PROJECT_ROOT to the script to test

    Returns:
        True if successful, False otherwise
    """
    src_path = os.path.join(PROJECT_ROOT, script_rel_path)

    if not os.path.isfile(src_path):
        print(f"[ERROR] Source file not found: {src_path}")
        return False

    # Ensure target directory exists
    target_dir = os.path.dirname(EXEC_LUA_PATH)
    if not os.path.isdir(target_dir):
        print(f"[ERROR] Target directory does not exist: {target_dir}")
        print("        Is Total War WARHAMMER III installed?")
        return False

    try:
        shutil.copy2(src_path, EXEC_LUA_PATH)
        print(f"[OK] Copied: {script_rel_path}")
        print(f"     -> {EXEC_LUA_PATH}")
        return True
    except PermissionError:
        print(f"[ERROR] Permission denied. Try running as administrator.")
        return False
    except Exception as e:
        print(f"[ERROR] Failed to copy: {e}")
        return False


def main():
    # Use command line argument if provided, otherwise use default
    if len(sys.argv) > 1:
        script_path = sys.argv[1]
    else:
        script_path = SCRIPT_TO_TEST
        print(f"[INFO] Using default script: {script_path}")

    success = generate_exec_lua(script_path)
    sys.exit(0 if success else 1)


if __name__ == "__main__":
    main()
