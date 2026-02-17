------------------------------------------------------------------------
-- timod_log.lua
--
-- Purpose:
-- Dual logging module for TIMOD. Replaces direct out() calls with a
-- structured logger that always calls out() (backward compatible) and
-- optionally writes to a dedicated debug log file.
--
-- Global functions:
-- - timod_log(level, module, msg)  : Main logging function
-- - init_timod_log()               : Open debug log file (call once per session)
-- - close_timod_log()              : Close debug log file handle
--
-- Log levels: INFO, WARN, ERROR, DEBUG
--
-- Behavior:
-- - ALWAYS calls out() with "TIMOD [module] msg" format (backward compatible)
-- - When debug mode is enabled (conf_timod.json "debug": true):
--   also writes timestamped lines to <exchange>/timod_debug.log
-- - DEBUG level messages only appear in the file, not in out()
--
-- Loading:
-- - Must be loaded FIRST via require("timod_log") in ManageListeners.lua
-- - Defines global functions (like json.lua pattern) so all modules can use it
------------------------------------------------------------------------

local config = require("config")

--------------------------------------------------------------------------------
-- LOG LEVEL CONSTANTS
--------------------------------------------------------------------------------

local LEVEL_INFO  = "INFO"
local LEVEL_WARN  = "WARN"
local LEVEL_ERROR = "ERROR"
local LEVEL_DEBUG = "DEBUG"

--------------------------------------------------------------------------------
-- FILE HANDLE (stored in _G to persist across module boundaries)
--------------------------------------------------------------------------------

-- _G.timod_log_file_handle : file handle for debug log (nil if not open)
-- _G.timod_log_initialized : boolean, true after init_timod_log() called

--------------------------------------------------------------------------------
-- LOCAL HELPERS
--------------------------------------------------------------------------------

--- Build the out() message string (backward-compatible format)
-- @param module string Module name (e.g., "campaign_state")
-- @param msg string Log message
-- @return string Formatted message for out()
local function format_out_message(module, msg)
    if module and module ~= "" then
        return "TIMOD [" .. module .. "] " .. msg
    else
        return "TIMOD " .. msg
    end
end

--- Build the file log line with ISO timestamp and level
-- @param level string Log level
-- @param module string Module name
-- @param msg string Log message
-- @return string Formatted line for file output
local function format_file_line(level, module, msg)
    local timestamp = os.date("!%Y-%m-%dT%H:%M:%SZ")
    local mod_part = ""
    if module and module ~= "" then
        mod_part = "[" .. module .. "] "
    end
    return timestamp .. " " .. level .. " " .. mod_part .. msg .. "\n"
end

--- Write a line to the debug log file (if open)
-- @param line string The formatted log line
local function write_to_file(line)
    local fh = _G.timod_log_file_handle
    if not fh then
        return
    end

    local ok, err = pcall(function()
        fh:write(line)
        fh:flush()
    end)

    if not ok then
        -- Cannot write to log file; do not recurse, just use out()
        out("TIMOD [timod_log] WARNING: Failed to write to debug log: " .. tostring(err))
    end
end

--------------------------------------------------------------------------------
-- PUBLIC API (GLOBAL FUNCTIONS)
--------------------------------------------------------------------------------

--- Main logging function. Replaces direct out() calls across the codebase.
-- Always calls out() for standard TW3 script_log output.
-- When debug mode is active, also writes to the debug log file.
--
-- @param level string One of: "INFO", "WARN", "ERROR", "DEBUG"
-- @param module string Module name for context (e.g., "campaign_state")
-- @param msg string The log message
function timod_log(level, module, msg)
    -- Normalize inputs
    level = level or LEVEL_INFO
    module = module or ""
    msg = msg or ""

    -- Always call out() for backward compatibility (except DEBUG level)
    if level ~= LEVEL_DEBUG then
        local out_msg = format_out_message(module, msg)
        out(out_msg)
    end

    -- Write to debug log file if debug mode is active and file is open
    -- Check is_debug_mode at call time (lazy), not at load time
    local debug_active = _G.timod_debug_mode
    if debug_active and _G.timod_log_file_handle then
        local line = format_file_line(level, module, msg)
        write_to_file(line)
    end
end

--- Initialize the debug log file.
-- Opens the log file in write mode (recreated each session).
-- Call once per session from world_is_created after load_timod_mode.
-- No-op if debug mode is not active.
function init_timod_log()
    -- Guard: only init once per session
    if _G.timod_log_initialized then
        return
    end

    _G.timod_log_initialized = true

    -- Check debug mode (set by load_timod_mode)
    if not _G.timod_debug_mode then
        return
    end

    -- Build path: <exchange>/timod_debug.log
    local log_path = config.exchange_path .. "timod_debug.log"

    local fh, err = io.open(log_path, "w")
    if not fh then
        out("TIMOD [timod_log] WARNING: Cannot open debug log file: " .. tostring(err))
        return
    end

    _G.timod_log_file_handle = fh

    -- Write header
    local header = format_file_line(LEVEL_INFO, "timod_log", "Debug log session started")
    write_to_file(header)

    out("TIMOD [timod_log] Debug log file opened: " .. log_path)
end

--- Close the debug log file handle.
-- Call at end of session or before save if needed.
function close_timod_log()
    local fh = _G.timod_log_file_handle
    if fh then
        pcall(function()
            fh:write(format_file_line(LEVEL_INFO, "timod_log", "Debug log session ended"))
            fh:flush()
            fh:close()
        end)
        _G.timod_log_file_handle = nil
    end
end
