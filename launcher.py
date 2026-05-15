#!/usr/bin/env python3
"""
launcher.py  —  CYPHONIC v2.1
═══════════════════════════════════════════════════════════════════
Fix v2.1:
  - Pystray dihapus total (konflik GTK main loop di semua skenario)
  - Wayland/Hyprland: GDK_BACKEND=x11 otomatis via XWayland
  - webview.start() jalan di main thread tanpa gangguan apapun
"""

from __future__ import annotations

import os
import sys
import socket
import threading
import time
import logging
from pathlib import Path

# ── Bootstrap sys.path ────────────────────────────────────────────────
def _bootstrap() -> Path:
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        root = Path(meipass).resolve()
    elif os.environ.get("APPDIR"):
        root = Path(os.environ["APPDIR"]).resolve()
    else:
        root = Path(__file__).parent.resolve()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    return root

_APP_ROOT = _bootstrap()

# ── Wayland → paksa XWayland SEBELUM GTK/GLib disentuh ──────────────
# Harus diset sebelum import apapun yang menyentuh GTK
_WAYLAND_DISPLAY = os.environ.get("WAYLAND_DISPLAY", "")
_IS_WAYLAND = bool(_WAYLAND_DISPLAY)
if _IS_WAYLAND and not os.environ.get("GDK_BACKEND"):
    os.environ["GDK_BACKEND"] = "x11"   # paksa XWayland
if _IS_WAYLAND and not os.environ.get("QT_QPA_PLATFORM"):
    os.environ["QT_QPA_PLATFORM"] = "xcb"

from core.paths import LOG_DIR, ensure_dirs, log_paths  # noqa: E402

# ── Logging ───────────────────────────────────────────────────────────
ensure_dirs()
logging.basicConfig(
    level=logging.INFO,
    format="[%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(str(LOG_DIR / "cyphonic.log"), encoding="utf-8"),
    ],
)
log = logging.getLogger("launcher")

HOST = "127.0.0.1"
PORT = 45678


# ── Port helper ───────────────────────────────────────────────────────
def _find_free_port(default: int) -> int:
    for p in range(default, default + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((HOST, p))
                return p
            except OSError:
                continue
    raise RuntimeError("Tidak ada port bebas di range 45678-45697")


def _wait_for_server(port: int, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, port), timeout=0.5):
                return True
        except (ConnectionRefusedError, OSError):
            time.sleep(0.2)
    return False


# ── Backend ───────────────────────────────────────────────────────────
_server = None

def _start_backend(port: int) -> None:
    global _server
    import uvicorn
    from core.server import app
    config = uvicorn.Config(
        app, host=HOST, port=port,
        log_level="warning", access_log=False,
    )
    _server = uvicorn.Server(config)
    _server.run()


def _stop_backend() -> None:
    global _server
    if _server:
        _server.should_exit = True


# ── NativeAPI (JS ↔ Python) ───────────────────────────────────────────
class _NativeAPI:
    def __init__(self, port: int):
        self._port = port

    def get_port(self) -> int:
        return self._port

    def show_open_dialog(self):
        import webview
        r = webview.active_window().create_file_dialog(
            webview.OPEN_DIALOG, allow_multiple=False,
            file_types=("Audio (*.mp3;*.flac;*.m4a;*.opus;*.wav;*.ogg)",),
        )
        return r[0] if r else None

    def show_folder_dialog(self):
        import webview
        r = webview.active_window().create_file_dialog(webview.FOLDER_DIALOG)
        return r[0] if r else None

    def toggle_fullscreen(self):
        import webview
        webview.active_window().toggle_fullscreen()


# ── pywebview window — HARUS di main thread ───────────────────────────
def _open_webview(port: int) -> None:
    import webview

    # Deteksi versi
    wv_ver = (
        getattr(webview, "__version__", None)
        or getattr(webview, "version", "?")
    )
    log.info("pywebview: %s | wayland: %s | GDK_BACKEND: %s",
             wv_ver, _IS_WAYLAND, os.environ.get("GDK_BACKEND", "—"))

    # Set setting yang valid saja (pywebview ≥5 strict)
    for k, v in {"ALLOW_DOWNLOADS": True}.items():
        try:
            webview.settings[k] = v
        except Exception:
            pass

    win = webview.create_window(
        title            = "CYPHONIC",
        url              = f"http://{HOST}:{port}/",
        width            = 1280,
        height           = 780,
        min_size         = (960, 600),
        text_select      = False,
        background_color = "#060609",
        js_api           = _NativeAPI(port),
    )
    win.events.closed += lambda: _stop_backend()

    # gui backend: bisa override via env CYPHONIC_GUI=qt
    gui = os.environ.get("CYPHONIC_GUI", "gtk")
    log.info("Membuka window [gui=%s]...", gui)

    # webview.start() blocking — GTK main loop jalan di sini
    webview.start(debug=("--debug" in sys.argv), gui=gui)


# ── Main ──────────────────────────────────────────────────────────────
def main() -> None:
    log.info("=== CYPHONIC v2.1 ===")
    if _IS_WAYLAND:
        log.info("Wayland terdeteksi (%s) → GDK_BACKEND=x11 (XWayland)",
                 _WAYLAND_DISPLAY)
    log_paths()

    # 1. Port
    try:
        port = _find_free_port(PORT)
    except RuntimeError as e:
        log.error(e); sys.exit(1)
    if port != PORT:
        log.warning("Port %d terpakai → pakai %d", PORT, port)

    # 2. Backend di thread terpisah
    bt = threading.Thread(
        target=_start_backend, args=(port,),
        daemon=True, name="backend",
    )
    bt.start()
    log.info("Backend dimulai di port %d", port)

    # 3. Tunggu siap
    if not _wait_for_server(port, timeout=20.0):
        log.error("Backend tidak merespons. Keluar.")
        sys.exit(1)
    log.info("Backend siap → http://%s:%d", HOST, port)

    # 4. Buka window (blocking, main thread, NO tray)
    try:
        _open_webview(port)
    except ImportError:
        log.warning("pywebview tidak ada → buka browser")
        import webbrowser
        webbrowser.open(f"http://{HOST}:{port}/")
        try:
            while bt.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    except Exception as e:
        log.error("pywebview error: %s", e, exc_info=True)
        log.info("")
        log.info("━━━ Coba salah satu di bawah ━━━")
        log.info("  Qt backend : CYPHONIC_GUI=qt ./CYPHONIC-x86_64.AppImage")
        log.info("  Browser    : buka http://%s:%d di browser", HOST, port)
        log.info("  (backend masih berjalan, tekan Ctrl+C untuk keluar)")
        try:
            while bt.is_alive():
                time.sleep(1)
        except KeyboardInterrupt:
            pass

    _stop_backend()
    log.info("Selesai.")


if __name__ == "__main__":
    main()
