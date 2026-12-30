# PyInstaller spec for Spotify Genre Searcher. Build from the repo root:
#   pyinstaller --noconfirm packaging/app.spec
# Output: dist/Spotify Genre Searcher/ (onedir, windowed).
import os

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))

datas = [(os.path.join(ROOT, "assets", "tray.png"), "assets")]  # the tray icon, read at runtime
binaries = []
hiddenimports = collect_submodules("winrt") + ["pystray._win32", "windows_smoke"]

# winrt is split across several distributions and loads .pyd files, so collect it fully too.
for package in ("webview", "winrt"):
    package_datas, package_binaries, package_imports = collect_all(package)
    datas += package_datas
    binaries += package_binaries
    hiddenimports += package_imports

a = Analysis(
    [os.path.join(SPECPATH, "entry.py")],
    pathex=[ROOT, os.path.join(ROOT, "tests")],
    binaries=binaries,
    datas=datas,
    hiddenimports=sorted(set(hiddenimports)),
    hookspath=[],
    runtime_hooks=[],
    # A local config.py holds your Client ID. The built app never reads it, so keep it out of the bundle.
    excludes=["config"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Spotify Genre Searcher",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon=os.path.join(ROOT, "assets", "icon.ico"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Spotify Genre Searcher",
)
