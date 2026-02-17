# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for be_cli.exe (Broken Empires Pipeline CLI).

Console application launched as a subprocess by BrokenEmpires.exe.
Shares _internal/ directory with BrokenEmpires.exe to avoid duplicating
the Python runtime.

Hidden imports cover all deferred imports in file_watcher.py and the
full tw3_pipeline submodule tree.
"""
import os

block_cipher = None

a = Analysis(
    ["_entry_cli.py"],
    pathex=[os.path.join(SPECPATH, '..', 'be-client')],
    binaries=[],
    datas=[],
    hiddenimports=[
        # Top-level modules
        "tw3_pipeline.config",
        "tw3_pipeline.main",
        "tw3_pipeline.mode",
        # Database subpackage
        "tw3_pipeline.database",
        "tw3_pipeline.database.turn_db",
        "tw3_pipeline.database.static_db",
        "tw3_pipeline.database.battles_db",
        "tw3_pipeline.database.schema_builder",
        # JSON parser subpackage
        "tw3_pipeline.json_parser",
        "tw3_pipeline.json_parser.autodesc_parser",
        # Exporter subpackage
        "tw3_pipeline.exporter",
        "tw3_pipeline.exporter.injection_exporter",
        # Utils subpackage
        "tw3_pipeline.utils",
        "tw3_pipeline.utils.file_watcher",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tsv_importer",
        "source_bdd_tw3",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="be_cli",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=True,
    disable_windowed_traceback=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="be_cli",
)
