-- campaign_info.lua
-- Export des métadonnées de la campagne au démarrage
-- Format: JSON auto-descriptif pour initialisation de la base SQLite
--
-- Structure JSON:
--   _meta    : type "metadata", table "_campaign_info"
--   _context : turn, campaign_type, generated_at
--   data     : objet (pas array) avec les métadonnées de la campagne
--
-- Appelé une seule fois à l'événement FirstTickAfterWorldCreated

require("json")
require("campaign_state")
local config = require("config")

--------------------------------------------------------------------------------
-- TODO: Réfléchir comment récupérer difficulty_battle
--
-- La difficulté bataille n'est pas accessible depuis le contexte campagne.
-- Elle est uniquement disponible en bataille via army:army_handicap()
-- Valeurs bataille: 1=easy, 0=normal, -1=hard, -2=very hard
--
-- Pistes possibles:
-- 1. Lire une variable sauvegardée au premier combat
-- 2. Utiliser un effect bundle ou script value
-- 3. Parser les fichiers de configuration du jeu
-- 4. Demander à l'utilisateur via UI (peu élégant)
--
-- Pour l'instant, on exporte "unknown" et on documente la limitation.
--------------------------------------------------------------------------------

-- TIMOD_VERSION is defined in timod_mode.lua and exposed via get_timod_version().
-- At runtime (callback time), that global is available from the shared _G.
-- Fallback to 0 if somehow unavailable (should not happen).

-- Récupère les données de contexte global
local function get_context()
    return {
        turn = cm:turn_number(),
        campaign_type = cm:get_campaign_name(),
        generated_at = os.date("!%Y-%m-%dT%H:%M:%SZ")
    }
end

-- Récupère le nom localisé du leader de faction
local function get_leader_name(faction)
    if not faction:has_faction_leader() then
        return ""
    end

    local leader = faction:faction_leader()
    if not leader or leader:is_null_interface() then
        return ""
    end

    local forename_key = leader:get_forename()
    if forename_key and forename_key ~= "" then
        local localized = common.get_localised_string(forename_key)
        if localized and localized ~= "" then
            return localized
        end
        return forename_key
    end

    return ""
end

-- Récupère les métadonnées de la campagne
local function get_campaign_metadata()
    local player_faction_key = cm:get_local_faction_name()
    local faction = cm:get_faction(player_faction_key)

    local player_name = ""
    if faction and not faction:is_null_interface() then
        player_name = get_leader_name(faction)
    end

    return {
        player_faction = player_faction_key,
        --player_name = player_name,
        difficulty_campaign = cm:get_difficulty(true),
        --difficulty_battle = "unknown",  -- TODO: voir commentaire en haut du fichier
        game_version = common.game_version(),
        mod_version = (get_timod_version and get_timod_version()) or 0
    }
end

-- Crée la structure JSON pour campaign_info (format metadata)
local function create_campaign_info_json(context, metadata)
    return {
        _meta = {
            table = "_campaign_info",
            type = "metadata"
        },
        _context = context,
        data = metadata  -- Objet, pas array (métadonnées)
    }
end

-- Exporte les informations de campagne dans campaign_info.json
-- Appelé depuis ManageListeners.lua à FirstTickAfterWorldCreated
-- Chemin: timod/exchange/<campaign_id>/campaign_info.json
function export_campaign_info()
    local campaign_path = get_campaign_path()
    if not campaign_path then
        out("TIMOD [campaign_info] ERROR: Campaign path not available - init_campaign_id() called?")
        return
    end

    local context = get_context()
    local metadata = get_campaign_metadata()
    local output = create_campaign_info_json(context, metadata)

    local json_text = table_to_json(output)
    local file_path = campaign_path .. "campaign_info.json"

    -- Note: campaign folder created at init_exchange_folders, no ensure_parent_exists needed

    local file, err = io.open(file_path, "w")
    if file then
        file:write(json_text)
        file:close()
        out("TIMOD [campaign_info] campaign_info.json -> " .. file_path)
        out("TIMOD [campaign_info]   player_faction = " .. metadata.player_faction)
        out("TIMOD [campaign_info]   difficulty_campaign = " .. metadata.difficulty_campaign)
    else
        out("TIMOD [campaign_info] ERROR writing " .. file_path .. ": " .. tostring(err))
    end
end
