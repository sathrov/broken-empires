-- config.lua
-- Centralized configuration for the TIMOD mod (TW3 Pipeline)
-- All shared paths and constants are defined here
--
-- IMPORTANT: Paths are RELATIVE from <game_root>/
-- The mod runs from the game's root directory.
--
-- TARGET STRUCTURE (Directive 0):
--   timod/exchange/
--   +-- active_campaign.json
--   +-- <campaign_id>/
--       +-- campaign_info.json
--       +-- turn_<N>/
--           +-- {table}.json
--           +-- factions/{key}.json
--           +-- _complete

-- When loaded via core:load_global_script, config must be global.
-- When loaded via require, the return value is used instead.
-- Both patterns are supported.
config = {}

--------------------------------------------------------------------------------
-- BASE PATHS (relative from game_root)
--------------------------------------------------------------------------------

-- Mod root folder
config.timod_path = "timod/"

-- Exchange folder: mod -> pipeline
config.exchange_path = config.timod_path .. "exchange/"

-- Orders folder: pipeline -> mod (future)
config.orders_path = config.timod_path .. "orders/"

-- camp_all folder (global for all campaigns)
config.camp_all_path = config.exchange_path .. "camp_all/"

-- Pipeline mode configuration file (written by the CLI)
config.conf_timod_path = config.exchange_path .. "conf_timod.json"

-- Debug and test paths
config.debug_log_path = config.exchange_path .. "timod_debug.log"
config.test_flag_path = config.exchange_path .. "run_test.flag"
config.test_done_path = config.exchange_path .. "run_test.done"
config.test_report_path = config.exchange_path .. "test_report.json"

--------------------------------------------------------------------------------
-- PATH UTILITIES
--------------------------------------------------------------------------------

--- Concatenates multiple path segments
-- @param ... string Path segments
-- @return string Concatenated path
function config.build_path(...)
    local parts = {...}
    local result = ""
    for i, part in ipairs(parts) do
        if part and part ~= "" then
            result = result .. part
            -- Append "/" if missing at end (except for last segment which may be a file)
            if i < #parts and not string.match(part, "/$") then
                result = result .. "/"
            end
        end
    end
    return result
end

--- Creates a directory and all its parents if needed
-- Uses os.execute with mkdir (Windows)
-- @param path string Directory path to create (relative from game_root)
-- @return boolean true if success or already exists
function config.ensure_directory_exists(path)
    if not path or path == "" then
        return false
    end

    -- Convert slashes for Windows
    local win_path = string.gsub(path, "/", "\\")
    -- Remove trailing backslash if present
    win_path = string.gsub(win_path, "\\$", "")

    -- mkdir creates parent directories automatically on Windows
    -- 2>nul suppresses error message if directory already exists
    local cmd = 'mkdir "' .. win_path .. '" 2>nul'
    os.execute(cmd)

    -- No reliable return value from os.execute in Lua 5.1
    -- We assume success (mkdir is a no-op if directory already exists)
    return true
end

--- Extracts the parent directory path from a file path
-- @param file_path string Full file path
-- @return string Parent directory path
function config.get_parent_directory(file_path)
    if not file_path then
        return nil
    end
    -- Find the last / or \
    local parent = string.match(file_path, "(.+)[/\\][^/\\]+$")
    return parent
end

--- Ensures that the parent directory of a file exists before writing
-- @param file_path string Full file path
-- @return boolean true if success
function config.ensure_parent_exists(file_path)
    local parent = config.get_parent_directory(file_path)
    if parent then
        return config.ensure_directory_exists(parent)
    end
    return true
end

--------------------------------------------------------------------------------
-- INJECTION PATHS (CLI -> mod)
--------------------------------------------------------------------------------

--- Returns the path to the global injection directory (camp_all)
-- @return string "timod/exchange/camp_all/injection/"
function config.get_camp_all_injection_path()
    return config.camp_all_path .. "injection/"
end

--- Returns the path to the injection directory for a specific campaign
-- @param campaign_id string The campaign ID (e.g., "camp_20260128_143000")
-- @return string "timod/exchange/<campaign_id>/injection/"
function config.get_campaign_injection_path(campaign_id)
    if not campaign_id then
        return nil
    end
    return config.exchange_path .. campaign_id .. "/injection/"
end

--- Lists files in a directory (Windows)
-- @param directory string Directory path
-- @return table List of filenames
function config.list_files(directory)
    local files = {}

    -- Convert slashes for Windows
    local win_path = string.gsub(directory, "/", "\\")
    -- Remove trailing backslash
    win_path = string.gsub(win_path, "\\$", "")

    -- Use dir /b to list files
    local cmd = 'dir /b "' .. win_path .. '" 2>nul'
    local handle = io.popen(cmd)

    if handle then
        for line in handle:lines() do
            if line and line ~= "" then
                table.insert(files, line)
            end
        end
        handle:close()
    end

    return files
end

--- Checks if a file exists
-- @param file_path string File path
-- @return boolean
function config.file_exists(file_path)
    local file = io.open(file_path, "r")
    if file then
        file:close()
        return true
    end
    return false
end

--- Renames a file
-- @param src string Source path
-- @param dst string Destination path
-- @return boolean
function config.rename_file(src, dst)
    -- Remove destination if it exists
    os.remove(dst)
    local success = os.rename(src, dst)
    return success == true
end

--------------------------------------------------------------------------------
-- REMOVED (2026-02-13): Deprecated paths and unused static file paths.
-- Removed: injection_path, injection_region_ownership, region_list_file,
--   bddtomod_dir, modtobdd_dir, uid_cqi_file, factions_dir, battles_dir,
--   map_dir, campaign_info_file, current_tour_file, region_owners_file,
--   army_list_file.
-- All functionality migrated to campaign_state.lua dynamic paths.
--------------------------------------------------------------------------------

return config
