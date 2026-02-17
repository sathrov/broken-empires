# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec for BrokenEmpires.exe (Broken Empires Connector UI).

Windowed application (no console). Uses ttkbootstrap for theming.
Shares _internal/ directory with be_cli.exe to avoid duplicating the
Python runtime.
"""

from PyInstaller.utils.hooks import collect_all
import os

block_cipher = None

# Collect ttkbootstrap assets (themes, widget images)
ttk_datas, ttk_binaries, ttk_hiddenimports = collect_all("ttkbootstrap")

a = Analysis(
    ["_entry_connector.py"],
    pathex=[os.path.join(SPECPATH, '..', 'be-client')],
    binaries=ttk_binaries,
    datas=ttk_datas + [
        (os.path.join(SPECPATH, '..', 'be-client', 'timod_manager', 'i18n', '*.json'), 'timod_manager/i18n'),
        (os.path.join(SPECPATH, '..', 'be-client', 'timod_manager', 'assets', '*'), 'timod_manager/assets'),
    ],
    hiddenimports=[
        "tw3_pipeline.mode",
        # timod_manager top-level
        "timod_manager",
        "timod_manager.app",
        "timod_manager.config",
        "timod_manager.constants",
        "timod_manager.i18n",
        "timod_manager.theme",
        # timod_manager.services
        "timod_manager.services",
        "timod_manager.services.api_client",
        "timod_manager.services.campaign_merger",
        "timod_manager.services.cli_wrapper",
        "timod_manager.services.config_manager",
        "timod_manager.services.custom_campaign_manager",
        "timod_manager.services.db_reader",
        "timod_manager.services.instance_lock",
        "timod_manager.services.live_upload_manager",
        "timod_manager.services.localisation",
        "timod_manager.services.session_manager",
        "timod_manager.services.sync_manager",
        "timod_manager.services.update_manager",
        # timod_manager.views
        "timod_manager.views",
        "timod_manager.views.account_view",
        "timod_manager.views.campaign_explorer_view",
        "timod_manager.views.campaigns_view",
        "timod_manager.views.custom_campaign_view",
        "timod_manager.views.explorer_view",
        "timod_manager.views.main_window",
        "timod_manager.views.settings_view",
        "timod_manager.views.share_live_view",
        "timod_manager.views.status_view",
        "timod_manager.views.whatif_view",
        # timod_manager.views.components
        "timod_manager.views.components",
        "timod_manager.views.components.dialogs",
        "timod_manager.views.components.footer_status",
        "timod_manager.views.components.update_dialogs",
    ] + ttk_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tsv_importer",
        "source_bdd_tw3",
        "matplotlib",
        "numpy",
        "scipy",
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
    name="BrokenEmpires",
    icon=os.path.join(SPECPATH, '..', 'be-client', 'timod_manager', 'assets', 'icon.ico'),
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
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
    name="BrokenEmpires",
)
