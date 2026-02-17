-- turn_completion.lua
-- Ecriture du fichier marqueur _complete a la fin de chaque tour
--
-- Ce fichier signale au pipeline Python que toutes les donnees du tour
-- sont exportees et pretes a etre importees.
--
-- IMPORTANT: Ce fichier doit etre ecrit EN DERNIER apres tous les autres exports.
--
-- Structure JSON:
--   { "turn": N, "file_count": N, "generated_at": "ISO8601" }

require("json")
require("campaign_state")
local config = require("config")

--------------------------------------------------------------------------------
-- FONCTIONS PUBLIQUES
--------------------------------------------------------------------------------

--- Ecrit le fichier marqueur _complete pour un tour
-- DOIT ETRE APPELE EN DERNIER dans le workflow d'export
-- @param file_count number Nombre de fichiers generes ce tour (optionnel)
function write_completion_marker(file_count)
    local turn = cm:turn_number()
    local turn_path = get_turn_path(turn)

    if not turn_path then
        out("TIMOD [turn_completion] ERROR: Turn path not available - campaign_id initialized?")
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
        out("TIMOD [turn_completion] _complete marker written (turn " .. turn .. ", " .. (file_count or 0) .. " files) -> " .. file_path)
        return true
    else
        out("TIMOD [turn_completion] ERROR writing " .. file_path .. ": " .. tostring(err))
        return false
    end
end
