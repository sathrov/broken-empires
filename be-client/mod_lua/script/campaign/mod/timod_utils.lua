------------------------------------------------------------------------
-- timod_utils.lua
--
-- Purpose:
-- Shared utility functions used across multiple TIMOD modules.
-- Eliminates code duplication for common patterns.
--
-- Main functions:
-- - get_context()                    : Builds export context (turn, campaign_type, timestamp)
-- - create_auto_descriptive_json()   : Builds self-descriptive JSON structure for SQLite import
-- - read_json_file()                 : Reads and parses a JSON file with error handling
-- - rename_with_status()             : Renames a file with DONE_ or FAIL_ prefix
--
-- Usage:
--   local timod_utils = require("timod_utils")
--   local ctx = timod_utils.get_context()
------------------------------------------------------------------------

local config = require("config")

-- Module tag for timod_log
local M = "utils"

local MOD = {}

--------------------------------------------------------------------------------
-- CONTEXT BUILDER
--------------------------------------------------------------------------------

--- Builds context data for JSON export.
-- Used by all data export modules to attach snapshot metadata.
-- @return table Context with turn, campaign_type, generated_at.
function MOD.get_context()
    return {
        turn = cm:turn_number(),
        campaign_type = cm:get_campaign_name(),
        generated_at = os.date("!%Y-%m-%dT%H:%M:%SZ")
    }
end

--------------------------------------------------------------------------------
-- AUTO-DESCRIPTIVE JSON BUILDER
--------------------------------------------------------------------------------

--- Creates self-descriptive JSON structure for SQLite import.
-- Wraps data with _meta (schema) and _context (snapshot metadata).
-- @param schema table The table schema with .table, .primary_key, .columns fields.
-- @param context table The context data (_context).
-- @param data table The array of records.
-- @return table The complete JSON structure.
function MOD.create_auto_descriptive_json(schema, context, data)
    return {
        _meta = {
            table = schema.table,
            primary_key = schema.primary_key,
            columns = schema.columns,
            row_count = #data,
            schema_version = (get_db_schema_version and get_db_schema_version()) or "1"
        },
        _context = context,
        data = data
    }
end

--------------------------------------------------------------------------------
-- FILE I/O HELPERS
--------------------------------------------------------------------------------

--- Read and parse a JSON file.
-- Opens the file, reads content, parses as JSON via pcall.
-- @param file_path string Full path to the JSON file.
-- @return table|nil Parsed data, or nil on error.
-- @return string|nil Error message if failed.
function MOD.read_json_file(file_path)
    local file, err = io.open(file_path, "r")
    if not file then
        return nil, "Cannot open: " .. tostring(err)
    end
    local content = file:read("*a")
    file:close()

    if not content or content == "" then
        return nil, "File is empty"
    end

    local ok, parsed = pcall(json_to_table, content)
    if not ok or not parsed then
        return nil, "Invalid JSON: " .. tostring(parsed)
    end

    return parsed, nil
end

--- Rename a file with DONE_ or FAIL_ status prefix.
-- Used by injection pipeline and custom campaign apply to mark processed files.
-- @param file_path string Original file path.
-- @param success boolean True for DONE_ prefix, false for FAIL_ prefix.
-- @return boolean True if rename succeeded.
function MOD.rename_with_status(file_path, success)
    local prefix = success and "DONE_" or "FAIL_"

    -- Extract directory and filename
    local dir = config.get_parent_directory(file_path)
    local filename = string.match(file_path, "[/\\]([^/\\]+)$")

    if not dir or not filename then
        timod_log("ERROR", M, "Cannot parse path for rename: " .. file_path)
        return false
    end

    local new_path = dir .. "/" .. prefix .. filename
    return config.rename_file(file_path, new_path)
end

return MOD
