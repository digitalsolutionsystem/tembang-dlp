# cyphonic.spec
# ══════════════════════════════════════════════════════════════════════
# Build: pyinstaller cyphonic.spec
# Output: dist/cyphonic  (binary tunggal)
# ══════════════════════════════════════════════════════════════════════

import sys
from pathlib import Path

block_cipher = None

# Collect semua file data yang dibutuhkan runtime
datas = [
    ("frontend.html",   "."),
    ("config.json",     "."),
    ("themes",          "themes"),
]

a = Analysis(
    ["launcher.py"],
    pathex=[str(Path(".").resolve())],
    binaries=[],
    datas=datas,
    hiddenimports=[
        # FastAPI & uvicorn
        "uvicorn",
        "uvicorn.logging",
        "uvicorn.loops",
        "uvicorn.loops.auto",
        "uvicorn.loops.asyncio",
        "uvicorn.loops.uvloop",
        "uvicorn.protocols",
        "uvicorn.protocols.http",
        "uvicorn.protocols.http.auto",
        "uvicorn.protocols.http.h11_impl",
        "uvicorn.protocols.http.httptools_impl",
        "uvicorn.protocols.websockets",
        "uvicorn.protocols.websockets.auto",
        "uvicorn.protocols.websockets.websockets_impl",
        "uvicorn.protocols.websockets.wsproto_impl",
        "uvicorn.lifespan",
        "uvicorn.lifespan.off",
        "uvicorn.lifespan.on",
        "fastapi",
        "pydantic",
        "pydantic.v1",
        "anyio",
        "anyio._backends._asyncio",
        "anyio._backends._trio",
        "starlette",
        "starlette.routing",
        "starlette.staticfiles",
        "starlette.responses",
        "starlette.websockets",
        "websockets",
        "h11",
        # Core modules
        "core.server",
        "core.paths",
        "core.player",
        "core.search",
        "core.downloader",
        "core.queue_manager",
        "core.database",
        "core.library",
        "core.equalizer",
        "core.settings",
        "core.quick",
        # pywebview
        "webview",
        "webview.platforms.gtk",
        "webview.platforms.qt",
        # PIL
        "PIL",
        "PIL.Image",
        "PIL.ImageDraw",
        # Others
        "mutagen",
        "yt_dlp",
        "pystray",
        "sqlite3",
        "threading",
        "asyncio",
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # TUI yang sudah tidak dipakai
        "textual",
        "rich",
        "prompt_toolkit",
        # Test frameworks
        "pytest",
        "unittest",
        # Unused GUI
        "tkinter",
        "wx",
        "PyQt5",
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
    name="cyphonic",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,    # Tidak ada terminal window
    icon=None,        # Ganti dengan path .ico/.png kalau ada
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name="cyphonic",
)
