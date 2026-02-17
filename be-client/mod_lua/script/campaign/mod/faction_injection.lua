-- faction_injection.lua
-- Handler for factions injection type
--
-- Purpose:
--   Registers a handler for "factions" injection type in the injection pipeline.
--   In custom_campaign mode, factions data is consumed directly by custom_campaign_apply.
--   This handler exists for future standard-mode injection support.
--
-- IMPORTANT: Must be loaded with core:load_global_script (NOT require)
--   Requires global function register_injection_handler from injection_pipeline.lua
--
-- Global functions exported:
--   register_factions_handler() - Registers factions injection handler

-- Module tag for timod_log
local M = "factions_injection"

--------------------------------------------------------------------------------
-- HANDLER
--------------------------------------------------------------------------------

--- Handler for factions injection type
-- @param file_path string Path to injection file
-- @param data table Parsed JSON data
-- @return table {success=bool, errors={}}
local function handle_factions(file_path, data)
    timod_log("INFO", M, "Processing factions injection...")

    if not data.data or type(data.data) ~= "table" then
        timod_log("ERROR", M, "Missing 'data' array")
        return {success = false, errors = {"Missing 'data' array in injection file"}}
    end

    -- Log source info
    if data._export then
        timod_log("INFO", M, "Source: " .. tostring(data._export.source_db or "unknown"))
        timod_log("INFO", M, "Rows: " .. tostring(data._export.row_count or #data.data))
    elseif data._meta then
        timod_log("INFO", M, "Source: " .. tostring(data._meta.table or "unknown"))
        timod_log("INFO", M, "Rows: " .. tostring(#data.data))
    end

    timod_log("INFO", M, "Factions data received (" .. #data.data .. " records)")
    timod_log("INFO", M, "Note: In custom_campaign mode, apply is handled by custom_campaign_apply")

    return {success = true, errors = {}}
end

--------------------------------------------------------------------------------
-- PUBLIC REGISTRATION (GLOBAL)
--------------------------------------------------------------------------------

--- Register the factions handler with injection pipeline
function register_factions_handler()
    timod_log("INFO", M, "Registering handler...")
    if not register_injection_handler then
        timod_log("ERROR", M, "register_injection_handler not found")
        return false
    end
    register_injection_handler("factions", handle_factions)
    timod_log("INFO", M, "Handler registered OK")
    return true
end

timod_log("INFO", "faction_injection", "Module loaded (global: register_factions_handler)")
