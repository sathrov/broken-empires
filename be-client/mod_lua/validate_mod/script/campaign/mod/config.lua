-- config.lua
-- Configuration centralisée pour le mod TIMOD (TW3 Pipeline)
-- Tous les chemins et constantes partagées sont définis ici
--
-- IMPORTANT : Chemins RELATIFS depuis <game_root>/
-- Le mod s'exécute depuis le répertoire racine du jeu.
--
-- STRUCTURE CIBLE (Directive 0):
--   timod/exchange/
--   ├── active_campaign.json
--   └── <campaign_id>/
--       ├── campaign_info.json
--       └── turn_<N>/
--           ├── {table}.json
--           ├── factions/{key}.json
--           └── _complete

-- When loaded via core:load_global_script, config must be global.
-- When loaded via require, the return value is used instead.
-- Both patterns are supported.
config = {}

--------------------------------------------------------------------------------
-- CHEMINS DE BASE (relatifs depuis game_root)
--------------------------------------------------------------------------------

-- Dossier racine du mod
config.timod_path = "timod/"

-- Dossier d'échange mod -> pipeline
config.exchange_path = config.timod_path .. "exchange/"

-- Dossier orders pipeline -> mod (futur)
config.orders_path = config.timod_path .. "orders/"

-- Dossier camp_all (global pour toutes les campagnes)
config.camp_all_path = config.exchange_path .. "camp_all/"

-- Fichier de configuration du mode pipeline (ecrit par le CLI)
config.conf_timod_path = config.exchange_path .. "conf_timod.json"

-- [DEPRECATED] Ancien chemin injection V1 - utiliser get_injection_paths()
config.injection_path = config.exchange_path .. "injection/"
config.injection_region_ownership = config.injection_path .. "region_ownership.json"

--------------------------------------------------------------------------------
-- UTILITAIRES DE CHEMINS
--------------------------------------------------------------------------------

--- Concatene plusieurs segments de chemin
-- @param ... string Segments de chemin
-- @return string Chemin concatene
function config.build_path(...)
    local parts = {...}
    local result = ""
    for i, part in ipairs(parts) do
        if part and part ~= "" then
            result = result .. part
            -- Ajouter "/" si absent a la fin (sauf dernier segment fichier)
            if i < #parts and not string.match(part, "/$") then
                result = result .. "/"
            end
        end
    end
    return result
end

--- Cree un dossier et tous ses parents si necessaire
-- Utilise os.execute avec mkdir (Windows)
-- @param path string Chemin du dossier a creer (relatif depuis game_root)
-- @return boolean true si succes ou deja existant
function config.ensure_directory_exists(path)
    if not path or path == "" then
        return false
    end

    -- Convertir les slashes pour Windows
    local win_path = string.gsub(path, "/", "\\")
    -- Supprimer le backslash final si present
    win_path = string.gsub(win_path, "\\$", "")

    -- mkdir cree les parents automatiquement sur Windows
    -- 2>nul supprime le message d'erreur si le dossier existe deja
    local cmd = 'mkdir "' .. win_path .. '" 2>nul'
    os.execute(cmd)

    -- Pas de retour fiable de os.execute en Lua 5.1
    -- On considere que c'est OK (mkdir ne fait rien si existe)
    return true
end

--- Extrait le chemin du dossier parent d'un chemin de fichier
-- @param file_path string Chemin complet du fichier
-- @return string Chemin du dossier parent
function config.get_parent_directory(file_path)
    if not file_path then
        return nil
    end
    -- Trouver le dernier / ou \
    local parent = string.match(file_path, "(.+)[/\\][^/\\]+$")
    return parent
end

--- Assure que le dossier parent d'un fichier existe avant ecriture
-- @param file_path string Chemin complet du fichier
-- @return boolean true si succes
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

--- Retourne le chemin du dossier injection global (camp_all)
-- @return string "timod/exchange/camp_all/injection/"
function config.get_camp_all_injection_path()
    return config.camp_all_path .. "injection/"
end

--- Retourne le chemin du dossier injection pour une campagne specifique
-- @param campaign_id string L'ID de la campagne (ex: "camp_20260128_143000")
-- @return string "timod/exchange/<campaign_id>/injection/"
function config.get_campaign_injection_path(campaign_id)
    if not campaign_id then
        return nil
    end
    return config.exchange_path .. campaign_id .. "/injection/"
end

--- Liste les fichiers dans un dossier (Windows)
-- @param directory string Chemin du dossier
-- @return table Liste des noms de fichiers
function config.list_files(directory)
    local files = {}

    -- Convertir slashes pour Windows
    local win_path = string.gsub(directory, "/", "\\")
    -- Supprimer backslash final
    win_path = string.gsub(win_path, "\\$", "")

    -- Utiliser dir /b pour lister les fichiers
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

--- Verifie si un fichier existe
-- @param file_path string Chemin du fichier
-- @return boolean
function config.file_exists(file_path)
    local file = io.open(file_path, "r")
    if file then
        file:close()
        return true
    end
    return false
end

--- Renomme un fichier
-- @param src string Chemin source
-- @param dst string Chemin destination
-- @return boolean
function config.rename_file(src, dst)
    -- Supprimer destination si existe
    os.remove(dst)
    local success = os.rename(src, dst)
    return success == true
end

--------------------------------------------------------------------------------
-- SOUS-DOSSIERS ORDERS (pipeline -> mod)
--------------------------------------------------------------------------------

-- Ordres du pipeline vers le mod
config.bddtomod_dir = config.orders_path .. "bddtomod/"

--------------------------------------------------------------------------------
-- FICHIERS STATIQUES (non lies a un tour specifique)
--------------------------------------------------------------------------------

-- Liste des régions (one-shot, structure statique)
config.region_list_file = config.exchange_path .. "region_list.json"

-- Mapping CQI/UID (global, pas par tour)
config.modtobdd_dir = config.exchange_path .. "modtobdd/"
config.uid_cqi_file = config.modtobdd_dir .. "UID_CQI.json"

--------------------------------------------------------------------------------
-- CHEMINS DEPRECIES (migration vers structure campaign_id/turn_N)
-- Ces chemins seront supprimes apres migration complete.
-- Utiliser campaign_state.lua pour les nouveaux chemins dynamiques.
--------------------------------------------------------------------------------

-- [DEPRECATED] Données faction par tour -> utiliser get_turn_subpath(turn, "factions")
config.factions_dir = config.exchange_path .. "factions/"

-- [DEPRECATED] Historique des batailles -> utiliser get_turn_subpath(turn, "battles")
config.battles_dir = config.exchange_path .. "battles/"

-- [DEPRECATED] Scan carte (dev only)
config.map_dir = config.exchange_path .. "map/"

-- [DEPRECATED] Métadonnées campagne -> utiliser get_campaign_path() .. "campaign_info.json"
config.campaign_info_file = config.exchange_path .. "campaign_info.json"

-- [DEPRECATED] Tour courant -> info dans _context de chaque JSON
config.current_tour_file = config.exchange_path .. "current_tour.txt"

-- [DEPRECATED] Propriété des régions -> utiliser get_turn_path(turn) .. "region_ownership.json"
config.region_owners_file = config.exchange_path .. "region_ownership.json"

-- [DEPRECATED] Liste des armées
config.army_list_file = config.exchange_path .. "army_list.txt"

return config
