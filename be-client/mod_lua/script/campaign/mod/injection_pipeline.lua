-- injection_pipeline.lua
-- Generic injection pipeline for processing CLI -> mod data
--
-- Purpose:
--   Detect and process injection files on campaign load.
--   Supports global (camp_all) and campaign-specific injection.
--
-- IMPORTANT: Must be loaded with core:load_global_script (NOT require)
--   TW3's require() does NOT share globals between scripts.
--   core:load_global_script() shares the global environment.
--
-- Usage:
--   core:load_global_script("injection_pipeline")
--   run_injection_pipeline()  -- Called from ManageListeners.lua
--
-- Global functions exported:
--   register_injection_handler(type, handler) - Register a handler for injection type
--   run_injection_pipeline(allowed_types)     - Process pending injection files
--
-- Injection file lifecycle:
--   1. CLI creates: <type>.json
--   2. Mod processes and renames to: DONE_<type>.json or FAIL_<type>.json
--   3. CLI detects completion via prefix

-- Module tag for timod_log
local M_TAG = "injection"

--------------------------------------------------------------------------------
-- INJECTION HANDLERS REGISTRY
-- Note: Loaded via core:load_global_script to share global environment
--------------------------------------------------------------------------------

-- Map of injection type -> handler function
-- Handler signature: function(file_path, data) -> {success=bool, errors={}}
local injection_handlers = {}

--- Register a handler for an injection type (GLOBAL function)
-- @param injection_type string The type (e.g., "map_ownership")
-- @param handler function The handler function
function register_injection_handler(injection_type, handler)
    timod_log("DEBUG", M_TAG, "register_injection_handler called with type: " .. tostring(injection_type))
    injection_handlers[injection_type] = handler
    timod_log("INFO", M_TAG, "Registered handler for type: " .. injection_type)
end

--------------------------------------------------------------------------------
-- DEPENDENCIES
--------------------------------------------------------------------------------

local config = require("config")
local timod_utils = require("timod_utils")
require("json")
require("campaign_state")

--------------------------------------------------------------------------------
-- LOCAL HELPERS
--------------------------------------------------------------------------------

--- Extract injection type from filename
-- @param filename string e.g., "map_ownership.json"
-- @return string|nil e.g., "map_ownership"
local function get_injection_type(filename)
    -- Skip already processed files
    if string.match(filename, "^DONE_") or string.match(filename, "^FAIL_") then
        return nil
    end

    -- Extract type from filename (remove .json extension)
    local injection_type = string.match(filename, "^(.+)%.json$")
    return injection_type
end

--- Write response data back to JSON file
-- @param file_path string Path to write
-- @param data table Data with _response added
-- @return boolean
local function write_response_json(file_path, data)
    local json_text = table_to_json(data)
    local file, err = io.open(file_path, "w")

    if not file then
        timod_log("ERROR", M_TAG, "Cannot write response to " .. file_path)
        return false
    end

    file:write(json_text)
    file:close()
    return true
end

--- Check if injection type is in allowed list
-- @param injection_type string The type to check
-- @param allowed_types table|nil List of allowed types, or nil for all
-- @return boolean True if allowed
local function is_type_allowed(injection_type, allowed_types)
    if not allowed_types then
        return true  -- No filter = all allowed
    end

    for _, allowed in ipairs(allowed_types) do
        if allowed == injection_type then
            return true
        end
    end

    return false
end

--- Process a single injection file
-- @param directory string Directory containing the file
-- @param filename string Name of the file
-- @param allowed_types table|nil List of allowed types, or nil for all
-- @return boolean True if processed successfully
-- @return boolean True if file was skipped (not in allowed_types)
local function process_single_injection(directory, filename, allowed_types)
    local injection_type = get_injection_type(filename)
    if not injection_type then
        return false, false  -- Skip non-injection files
    end

    -- Check if type is allowed
    if not is_type_allowed(injection_type, allowed_types) then
        timod_log("INFO", M_TAG, "Skipping (not in filter): " .. filename)
        return false, true  -- Skipped, not processed
    end

    local file_path = directory .. filename
    timod_log("INFO", M_TAG, "Processing: " .. file_path)

    -- Find handler for this type
    local handler = injection_handlers[injection_type]
    if not handler then
        timod_log("WARN", M_TAG, "No handler for type: " .. injection_type)
        timod_utils.rename_with_status(file_path, false)
        return false
    end

    -- Read JSON data
    local data, read_error = timod_utils.read_json_file(file_path)
    if not data then
        timod_log("ERROR", M_TAG, tostring(read_error))
        timod_utils.rename_with_status(file_path, false)
        return false
    end

    -- Validate data field exists (required for both _meta and _export formats)
    if not data.data or type(data.data) ~= "table" then
        timod_log("ERROR", M_TAG, "Missing or invalid 'data' field in " .. filename)
        timod_utils.rename_with_status(file_path, false)
        return false
    end

    -- Log detected format
    if data._export then
        timod_log("INFO", M_TAG, "Format: _export (source: " .. tostring(data._export.source_db or "unknown") .. ")")
    elseif data._meta then
        timod_log("INFO", M_TAG, "Format: _meta (table: " .. tostring(data._meta.table or "unknown") .. ")")
    end

    -- Call handler
    local result = handler(file_path, data)

    -- Handle result
    local success = result and result.success
    if result and result.errors and #result.errors > 0 then
        -- Add response to JSON
        data._response = {
            status = success and "success" or "failed",
            errors = result.errors
        }
        write_response_json(file_path, data)
    end

    -- Rename with status prefix
    timod_utils.rename_with_status(file_path, success)

    if success then
        timod_log("INFO", M_TAG, "OK: " .. injection_type)
    else
        timod_log("ERROR", M_TAG, "FAILED: " .. injection_type)
    end

    return success, false  -- processed (not skipped)
end

--- Process all injection files in a directory
-- @param directory string Path to injection directory
-- @param allowed_types table|nil List of types to process, or nil for all
-- @return table {processed=int, success=int, failed=int, skipped=int}
local function process_injection_directory(directory, allowed_types)
    local stats = {processed = 0, success = 0, failed = 0, skipped = 0}

    -- List files in directory
    local files = config.list_files(directory)

    if #files == 0 then
        timod_log("INFO", M_TAG, "No files in: " .. directory)
        return stats
    end

    timod_log("INFO", M_TAG, "Found " .. #files .. " files in: " .. directory)

    for _, filename in ipairs(files) do
        local injection_type = get_injection_type(filename)
        if injection_type then
            local ok, skipped = process_single_injection(directory, filename, allowed_types)
            if skipped then
                stats.skipped = stats.skipped + 1
            else
                stats.processed = stats.processed + 1
                if ok then
                    stats.success = stats.success + 1
                else
                    stats.failed = stats.failed + 1
                end
            end
        end
    end

    return stats
end

--------------------------------------------------------------------------------
-- PUBLIC API
--------------------------------------------------------------------------------

--- Main entry point - run the full injection pipeline
-- Called from ManageListeners.lua on campaign load
-- Processing order: camp_all first, then campaign-specific
-- @param allowed_types table|nil List of injection types to process (e.g., {"map_ownership"})
--                                If nil, processes ALL pending injection files
function run_injection_pipeline(allowed_types)
    timod_log("INFO", M_TAG, "=== INJECTION PIPELINE START ===")

    -- Debug: list registered handlers
    timod_log("DEBUG", M_TAG, "Registered handlers:")
    local handler_count = 0
    for handler_type, _ in pairs(injection_handlers) do
        timod_log("DEBUG", M_TAG, "  - " .. handler_type)
        handler_count = handler_count + 1
    end
    timod_log("DEBUG", M_TAG, "Total handlers: " .. handler_count)

    if allowed_types then
        timod_log("INFO", M_TAG, "Filter: " .. table.concat(allowed_types, ", "))
    else
        timod_log("INFO", M_TAG, "Filter: ALL")
    end

    local campaign_id = get_campaign_id()
    if not campaign_id then
        timod_log("ERROR", M_TAG, "No campaign_id available")
        return
    end

    local total_stats = {processed = 0, success = 0, failed = 0, skipped = 0}

    -- Phase 1: Global injection (camp_all)
    local camp_all_path = config.get_camp_all_injection_path()
    timod_log("INFO", M_TAG, "Phase 1: Global (camp_all)")
    local stats1 = process_injection_directory(camp_all_path, allowed_types)
    total_stats.processed = total_stats.processed + stats1.processed
    total_stats.success = total_stats.success + stats1.success
    total_stats.failed = total_stats.failed + stats1.failed
    total_stats.skipped = total_stats.skipped + stats1.skipped

    -- Phase 2: Campaign-specific injection
    local campaign_path = config.get_campaign_injection_path(campaign_id)
    timod_log("INFO", M_TAG, "Phase 2: Campaign-specific (" .. campaign_id .. ")")
    local stats2 = process_injection_directory(campaign_path, allowed_types)
    total_stats.processed = total_stats.processed + stats2.processed
    total_stats.success = total_stats.success + stats2.success
    total_stats.failed = total_stats.failed + stats2.failed
    total_stats.skipped = total_stats.skipped + stats2.skipped

    -- Summary
    timod_log("INFO", M_TAG, "=== INJECTION PIPELINE COMPLETE ===")
    timod_log("INFO", M_TAG, "Total: " .. total_stats.processed .. " processed, "
        .. total_stats.success .. " success, " .. total_stats.failed .. " failed, "
        .. total_stats.skipped .. " skipped")
end

timod_log("INFO", "injection_pipeline", "Module loaded (globals: register_injection_handler, run_injection_pipeline)")
