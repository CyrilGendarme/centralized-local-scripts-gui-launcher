# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec file for building the Scripts Launcher executable.

Build command:
    pyinstaller scripts_launcher.spec

Or use the build script:
    python build.py
"""

import os
from glob import glob

block_cipher = None

# Shared UI kit (git submodule, see README "Clone with the UI kit submodule").
# SPECPATH is the directory of this spec file, provided by PyInstaller.
UI_KIT_DIR = os.path.join(SPECPATH, 'libs', 'tkinter-ui-kit')
UI_KIT_PKG_DIR = os.path.join(UI_KIT_DIR, 'qt_ui_kit')
if not os.path.isfile(os.path.join(UI_KIT_PKG_DIR, '__init__.py')):
    raise SystemExit(
        'qt_ui_kit not found in libs/tkinter-ui-kit: run "git submodule update --init" first.'
    )

# qt_ui_kit loads its fonts from Path(__file__).parent (qt_ui_kit/fonts) and the
# check/arrow icons of its style sheet from qt_ui_kit/icons. In a frozen build these
# resolve under <_MEIPASS>/qt_ui_kit/: ship the TTFs (and their OFL licences) and SVGs there.
ui_kit_datas = [
    (path, 'qt_ui_kit/' + subdir)
    for subdir, patterns in (('fonts', ('*.ttf', '*.txt')), ('icons', ('*.svg',)))
    for pattern in patterns
    for path in glob(os.path.join(UI_KIT_PKG_DIR, subdir, pattern))
]

a = Analysis(
    ['main.py'],
    pathex=[UI_KIT_DIR],
    binaries=[],
    datas=[
        ('config.json', '.'),
    ] + ui_kit_datas,
    hiddenimports=[
        'PyQt6.QtCore',
        'PyQt6.QtGui',
        'PyQt6.QtWidgets',
        'PyQt6.QtSvg',
        'qt_ui_kit',
        'qt_ui_kit.theme',
        'qt_ui_kit.fonts',
        'qt_ui_kit.ui_thread',
        'qt_ui_kit.tab_system',
        'qt_ui_kit.widgets',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludedimports=[],
    excludes=['tkinter', 'tk_ui_kit'],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='ScriptsLauncher',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,  # Set to False for GUI app (no console window)
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=None,  # Set to your icon path if desired
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='ScriptsLauncher',
)
