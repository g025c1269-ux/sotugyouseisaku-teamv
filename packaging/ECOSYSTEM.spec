# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller ビルド定義 (ポータブル版 --onedir / GUI ウィンドウアプリ)。

プロジェクトルートから実行:
    pyinstaller --noconfirm --clean --distpath dist --workpath build packaging/ECOSYSTEM.spec
"""
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

ROOT = Path(SPECPATH).resolve().parent
ICON_PATH = Path(SPECPATH).resolve() / "ecosystem.ico"

# 同梱する読み取り専用データ
datas = [
    (str(ROOT / "data"), "data"),
]
for optional_dir in ("assets", "fonts"):
    folder = ROOT / optional_dir
    if folder.is_dir():
        datas.append((str(folder), optional_dir))

# japanize_matplotlib が同梱している日本語フォント (ipaexg.ttf 等) を含める
datas += collect_data_files("japanize_matplotlib")

# 遅延インポート・内部参照されるモジュールを漏れなく同梱
hiddenimports = [
    "app_paths",
    "display_manager",
    "theme",
    "config",
    "world",
    "organism",
    "pixel_art",
    "season_effects",
    "title_screen",
    "startup_guide",
    "settings_screen",
    "advanced_settings",
    "explanation_settings",
    "stage_select",
    "stage_setup",
    "help_screen",
    "result_screen",
    "game_panel",
    "skills",
    "skill_art",
    "meteor",
    "save_load",
    "navigator_panel",
    "navigator_explainer",
    "status_panel",
    "status_explainer",
    "ai_navigator",
    "ai_diagnostics",
    "annual_report",
    "annual_ai_context",
    "ollama_explainer",
    "pygame._sdl2",
    "pygame._sdl2.video",
    "matplotlib.backends.backend_agg",
    "japanize_matplotlib",
]

a = Analysis(
    [str(ROOT / "main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "_tkinter"],
    noarchive=False,
    optimize=0,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ECOSYSTEM",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON_PATH) if ICON_PATH.is_file() else None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="ECOSYSTEM",
)
