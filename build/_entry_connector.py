"""PyInstaller entry point for ti_connector.exe."""
import sys
from pathlib import Path

# In dev mode, add be-client/ to sys.path so timod_manager is importable.
# When frozen (PyInstaller), packages are bundled, so this is a harmless no-op.
if not getattr(sys, "frozen", False):
    _be_client = str(Path(__file__).resolve().parent.parent / "be-client")
    if _be_client not in sys.path:
        sys.path.insert(0, _be_client)

from timod_manager.__main__ import main

main()
