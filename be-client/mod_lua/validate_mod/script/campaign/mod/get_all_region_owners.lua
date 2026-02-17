-- get_all_region_owners.lua
-- Extraction de la propriété des régions par faction
-- Format: JSON auto-descriptif pour import SQLite
--
-- Structure JSON:
--   _meta    : schéma de la table SQLite (table, primary_key, columns)
--   _context : données globales du snapshot (turn, campaign_type, generated_at)
--   data     : array des rows (sans les champs globaux)

--TODO 16-01-2026 : rewrite commentaires en anglais + header + fonctions principales following :
-- Coding guidelines:
-- - All functions must have a comment header.
-- - Obsolete functions must be removed.
-- - All comments must be written in English.
--
-- Script documentation requirements (for AI agents):
-- The script must include a general header containing at least:
-- - Purpose of the script (brief description)
-- - List of main functions (one-line description each)
-- Do not touch existing code below this line onlys comments. (except TODOs)

require("json")
require("campaign_state")
local config = require("config")

-- Définition du schéma de la table SQLite
-- Note: faction_key can be empty string for abandoned regions (ruins)
local TABLE_SCHEMA = {
    table = "region_ownership",
    primary_key = {"region_key"},
    columns = {
        region_key = "TEXT NOT NULL",
        faction_key = "TEXT",  -- Empty string = abandoned/ruin
        building_key = "TEXT"  -- Primary slot building name, empty for ruins
    }
}

-- Récupère la liste de toutes les régions avec leur faction propriétaire
-- Note: le champ "turn" n'est pas inclus dans chaque row, il est dans _context
local function get_all_region_owners()
    local regions = cm:model():world():region_manager():region_list()
    local data = {}

    for i = 0, regions:num_items() - 1 do
        local region = regions:item_at(i)
        if region and not region:is_null_interface() then
            local faction = region:owning_faction()
            local faction_key = ""
            if faction and not faction:is_null_interface() then
                faction_key = faction:name()
            end

            -- Extract primary slot building key (empty for ruins)
            local building_key = ""
            local settlement = region:settlement()
            if settlement and not settlement:is_null_interface() then
                local primary_slot = settlement:primary_slot()
                if primary_slot and not primary_slot:is_null_interface() and primary_slot:has_building() then
                    building_key = primary_slot:building():name()
                end
            end

            -- Include all regions: owned (faction_key filled) and ruins (faction_key empty)
            table.insert(data, {
                region_key = region:name(),
                faction_key = faction_key,
                building_key = building_key
            })
        end
    end

    return data
end

-- Récupère les données de contexte global du snapshot
local function get_context()
    return {
        turn = cm:turn_number(),
        campaign_type = cm:get_campaign_name(), --TODO : must be replaced by id define in campaign_state.lua get_campaign_id()
         generated_at = os.date("!%Y-%m-%dT%H:%M:%SZ")
    }
end

-- Crée la structure JSON auto-descriptive
local function create_auto_descriptive_json(schema, context, data)
    return {
        _meta = {
            table = schema.table,
            primary_key = schema.primary_key,
            columns = schema.columns,
            row_count = #data
        },
        _context = context,
        data = data
    }
end

-- Écrit la propriété des régions dans region_ownership.json
-- Appelé depuis ManageListeners.lua à chaque début de tour
-- Chemin: timod/exchange/<campaign_id>/turn_<N>/region_ownership.json
function write_region_owners_to_json()
    local turn = cm:turn_number()
    local turn_path = get_turn_path(turn)

    if not turn_path then
        out("TIMOD [region_owners] ERROR: Turn path not available - campaign_id initialized?")
        return
    end

    local context = get_context()
    local region_owners = get_all_region_owners()
    local output = create_auto_descriptive_json(TABLE_SCHEMA, context, region_owners)

    local json_text = table_to_json(output)
    local file_path = turn_path .. "region_ownership.json"

    -- Note: turn folder created at init_turn_folder, no ensure_parent_exists needed

    local file, err = io.open(file_path, "w")
    if file then
        file:write(json_text)
        file:close()
        out("TIMOD [region_owners] region_ownership.json (" .. #region_owners .. " rows, turn " .. turn .. ") -> " .. file_path)
    else
        out("TIMOD [region_owners] ERROR writing " .. file_path .. ": " .. tostring(err))
    end
end
