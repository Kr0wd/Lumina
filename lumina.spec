# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.config import CONF
from PyInstaller.utils.hooks import collect_all

# Rebuilds replace dist/LUMINA without an interactive prompt (no TTY in CI/scripts).
CONF['noconfirm'] = True

datas = [('static', 'static'), ('assets', 'assets')]
binaries = []
hiddenimports = ['_cffi_backend', 'pystray._win32', 'winsdk',
                 'engine.fx_physics', 'engine.fx_rivers', 'engine.fx_beat', 'engine.fx_ambient',
                 'engine.fx_audio', 'engine.fx_motion',
                 'engine.window', 'engine.palettes', 'engine.config_manager', 'engine.wled_bridge']

for pkg in ('soundcard', 'webview', 'clr_loader', 'pythonnet'):
    pkg_ret = collect_all(pkg)
    datas += pkg_ret[0]
    binaries += pkg_ret[1]
    hiddenimports += pkg_ret[2]

a = Analysis(
    ['tray_app.py'],
    pathex=['.'],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='LUMINA',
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
    icon='assets/lumina.ico',
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='LUMINA',
)

