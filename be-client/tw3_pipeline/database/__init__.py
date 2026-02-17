"""
Module de gestion des bases de données SQLite.

Sous-modules:
- turn_db: Gestion des bases par tour (1 base = 1 tour)
- battles_db: Gestion des bases battles par campagne (historique batailles)
- schema_builder: Création dynamique des tables à partir des données JSON
- static_db: Gestion de la base tw3_static.db (données fixes du jeu)
"""

from .turn_db import TurnDatabase, TurnDatabaseError, open_turn_db
from .battles_db import BattlesDatabase, BattlesDatabaseError, open_battles_db, get_battles_db_path
from .schema_builder import SchemaBuilder
from .static_db import StaticDatabase

__all__ = [
    "TurnDatabase",
    "TurnDatabaseError",
    "open_turn_db",
    "BattlesDatabase",
    "BattlesDatabaseError",
    "open_battles_db",
    "get_battles_db_path",
    "SchemaBuilder",
    "StaticDatabase",
]
