"""
core/paths.py  —  Resolusi path terpusat untuk semua mode runtime
═══════════════════════════════════════════════════════════════════

Mode yang ditangani:
  A) Source  → python3 launcher.py       (dev)
  B) Frozen  → PyInstaller bundle        (dist/cyphonic/cyphonic)
  C) AppImage→ ./CYPHONIC-x86_64.AppImage (produksi)

Aturan sederhana:
  - APP_DIR   = tempat kode/aset berada  (read-only, ikut binary)
  - DATA_DIR  = ~/.local/share/cyphonic  (read-write, ikut user)
  - CACHE_DIR = ~/.cache/cyphonic        (read-write, bisa dihapus)

Dengan aturan ini, AppImage bisa diletakkan DI MANA SAJA dan
dijalankan DARI MANA SAJA — data user tetap di tempatnya.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

# ─── Deteksi mode runtime ──────────────────────────────────────────────────────

def _resolve_app_dir() -> Path:
    """
    Kembalikan direktori ROOT yang berisi kode & aset aplikasi.

    Priority:
      1. sys._MEIPASS     → PyInstaller one-dir / AppImage (ekstrak ke /tmp)
      2. $APPDIR          → AppImage env var (mount point AppImage)
      3. __file__         → Sumber (dev mode)
    """
    # PyInstaller menetapkan sys._MEIPASS saat frozen
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass).resolve()

    # AppImage menetapkan $APPDIR saat dijalankan
    appdir = os.environ.get("APPDIR")
    if appdir:
        return Path(appdir).resolve()

    # Dev mode: launcher.py ada di root project
    # __file__ di sini adalah core/paths.py → naik satu level
    return Path(__file__).parent.parent.resolve()


# ─── Direktori aplikasi (read-only) ────────────────────────────────────────────

APP_DIR: Path = _resolve_app_dir()

# Aset bawaan
FRONTEND_HTML: Path = APP_DIR / "frontend.html"
CONFIG_DEFAULT: Path = APP_DIR / "config.json"
THEMES_DIR: Path = APP_DIR / "themes"

# ─── Direktori data user (read-write, TIDAK ikut binary) ──────────────────────

# Ikuti XDG Base Directory spec
_XDG_DATA  = Path(os.environ.get("XDG_DATA_HOME",  Path.home() / ".local" / "share"))
_XDG_CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache"))

DATA_DIR:  Path = _XDG_DATA  / "cyphonic"
CACHE_DIR: Path = _XDG_CACHE / "cyphonic"
LOG_DIR:   Path = DATA_DIR   / "logs"

# File-file penting
CONFIG_FILE:  Path = DATA_DIR / "config.json"
DATABASE:     Path = DATA_DIR / "cyphonic.db"
DOWNLOAD_DIR: Path = DATA_DIR / "downloads"

# ─── Buat direktori yang dibutuhkan ───────────────────────────────────────────

def ensure_dirs() -> None:
    """Buat semua direktori user data jika belum ada."""
    for d in (DATA_DIR, CACHE_DIR, LOG_DIR, DOWNLOAD_DIR):
        d.mkdir(parents=True, exist_ok=True)

    # Salin config default ke DATA_DIR jika belum ada
    if not CONFIG_FILE.exists() and CONFIG_DEFAULT.exists():
        import shutil
        shutil.copy2(str(CONFIG_DEFAULT), str(CONFIG_FILE))

# ─── Diagnostik ───────────────────────────────────────────────────────────────

def log_paths() -> None:
    """Print semua path penting untuk debugging."""
    import logging
    log = logging.getLogger("paths")
    log.info("Runtime mode : %s",
             "frozen/AppImage" if getattr(sys, "_MEIPASS", None) or os.environ.get("APPDIR")
             else "source")
    log.info("APP_DIR      : %s", APP_DIR)
    log.info("DATA_DIR     : %s", DATA_DIR)
    log.info("CONFIG_FILE  : %s", CONFIG_FILE)
    log.info("DATABASE     : %s", DATABASE)
    log.info("DOWNLOAD_DIR : %s", DOWNLOAD_DIR)
    log.info("FRONTEND_HTML: %s (exists=%s)", FRONTEND_HTML, FRONTEND_HTML.exists())
