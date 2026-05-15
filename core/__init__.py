"""
core/__init__.py — Re-export path constants dari core/paths.py
Modul lain yang import APP_DIR/CACHE_DIR/DL_DIR dari sini tetap berfungsi.
"""
from core.paths import (
    APP_DIR,
    DATA_DIR,
    CACHE_DIR,
    DOWNLOAD_DIR as DL_DIR,
    ensure_dirs,
)

# Pastikan direktori ada saat modul diimport
ensure_dirs()
