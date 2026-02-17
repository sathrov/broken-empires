-- turn_completion.lua
-- Writes the _complete marker file at the end of each turn
--
-- This file signals to the Python pipeline that all turn data
-- has been exported and is ready for import.
--
-- IMPORTANT: This file must be written LAST after all other exports.
--
-- JSON structure:
--   { "turn": N, "file_count": N, "generated_at": "ISO8601" }

require("json")
require("campaign_state")
local config = require("config")

-- Module tag for timod_log
local M = "turn_completion"

--------------------------------------------------------------------------------
-- PUBLIC FUNCTIONS
--------------------------------------------------------------------------------

--- Writes the _complete marker file for a turn
-- MUST BE CALLED LAST in the export workflow
-- @param file_count number Number of files generated this turn (optional)
function write_completion_marker(file_count)
    local turn = cm:turn_number()
    local turn_path = get_turn_path(turn)

    if not turn_path then
        timod_log("ERROR", M, "Turn path not available - campaign_id initialized?")
        return false
    end

    local data = {
        turn = turn,
        file_count = file_count or 0,
        generated_at = get_iso_timestamp()
    }

    local file_path = turn_path .. "_complete"

    -- Note: turn folder created at init_turn_folder, no ensure_parent_exists needed

    local json_text = table_to_json(data)
    local file, err = io.open(file_path, "w")

    if file then
        file:write(json_text)
        file:close()
        timod_log("INFO", M, "_complete marker written (turn " .. turn .. ", " .. (file_count or 0) .. " files) -> " .. file_path)
        return true
    else
        timod_log("ERROR", M, "Writing " .. file_path .. ": " .. tostring(err))
        return false
    end
end
