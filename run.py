#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
╔══════════════════════════════════════════════════════════════════════════════╗
║  CYPHONIC — PyQt6 Desktop Music Player                                       ║
║  Frontend untuk backend FastAPI (yt-dlp / mpv / EasyEffects)                ║
║  Siap run di CachyOS + Hyprland (Wayland)                                    ║
╚══════════════════════════════════════════════════════════════════════════════╝

Paket yang dibutuhkan:
    sudo pacman -S python-pyqt6
    # atau
    pip install PyQt6

Jalankan:
    python3 cyphonic_pyqt6.py
"""

import sys
import socket
import subprocess
import threading
import time
import json
import math
import random
import re
import os
from datetime import datetime
from urllib.parse import quote
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any

from PyQt6.QtWidgets import *
from PyQt6.QtCore import *
from PyQt6.QtGui import *
from PyQt6.QtNetwork import (
    QNetworkAccessManager, QNetworkRequest, QNetworkReply, QAbstractSocket
)

# QWebSocket bisa jadi tidak tersedia di semua install PyQt6
# Fallback: gunakan websocket-client via thread
try:
    from PyQt6.QtWebSockets import QWebSocket
    HAS_QT_WS = True
except ImportError:
    HAS_QT_WS = False

try:
    import websocket
    HAS_WS_LIB = True
except ImportError:
    HAS_WS_LIB = False

# ── Config ───────────────────────────────────────────────────────────────────
HOST = "127.0.0.1"
_DEFAULT_PORT = 45678
PORT = str(_DEFAULT_PORT)          # mutable — diupdate saat backend start
BASE_URL = f"http://{HOST}:{PORT}"
WS_URL = f"ws://{HOST}:{PORT}/ws"


# ── Backend helpers (sama seperti launcher.py) ────────────────────────────────
def _find_free_port(default: int = _DEFAULT_PORT) -> int:
    for p in range(default, default + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((HOST, p))
                return p
            except OSError:
                continue
    raise RuntimeError("No free port in range 45678-45697")


def _is_backend_running(port: int) -> bool:
    """Return True jika sudah ada server di port ini."""
    try:
        with socket.create_connection((HOST, port), timeout=0.5):
            return True
    except (ConnectionRefusedError, OSError):
        return False


def _wait_for_server(port: int, timeout: float = 20.0) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if _is_backend_running(port):
            return True
        time.sleep(0.2)
    return False


_backend_server = None

def _start_backend(port: int) -> None:
    global _backend_server
    try:
        import uvicorn
        # Tambah root ke sys.path agar 'core' bisa di-import
        root = os.path.dirname(os.path.abspath(__file__))
        if root not in sys.path:
            sys.path.insert(0, root)
        from core.server import app as fastapi_app
        config = uvicorn.Config(
            fastapi_app, host=HOST, port=port,
            log_level="warning", access_log=False,
        )
        _backend_server = uvicorn.Server(config)
        _backend_server.run()
    except Exception as e:
        print(f"[CYPHONIC] Backend error: {e}")


def _ensure_backend() -> int:
    """
    Pastikan backend berjalan.
    - Jika sudah ada sesuatu di port default → pakai itu (launcher.py sudah jalan).
    - Jika belum → cari port bebas, start backend di thread daemon.
    Kembalikan port yang aktif.
    """
    if _is_backend_running(_DEFAULT_PORT):
        print(f"[CYPHONIC] Backend sudah berjalan di port {_DEFAULT_PORT}")
        return _DEFAULT_PORT

    port = _find_free_port(_DEFAULT_PORT)
    print(f"[CYPHONIC] Memulai backend di port {port}...")
    bt = threading.Thread(target=_start_backend, args=(port,), daemon=True, name="cyphonic-backend")
    bt.start()

    if not _wait_for_server(port, timeout=25.0):
        print("[CYPHONIC] FATAL: Backend tidak merespons dalam 25 detik.")
        sys.exit(1)

    print(f"[CYPHONIC] Backend siap → http://{HOST}:{port}")
    return port

NEON = QColor(0, 242, 255)
NEON2 = QColor(255, 0, 255)
BG = QColor(6, 6, 9)
BG2 = QColor(13, 13, 18)
BG3 = QColor(18, 18, 26)
TEXT = QColor(200, 208, 224)
TEXT_DIM = QColor(74, 85, 104)
BORDER = QColor(0, 242, 255, 20)
BORDER_HOVER = QColor(0, 242, 255, 64)
GREEN = QColor(0, 255, 136)
RED = QColor(255, 68, 68)

FONT_FAMILY = "Rajdhani"
FONT_FAMILY_HEAD = "Orbitron"

EQ_FREQS = [
    "16", "20", "25", "32", "40", "50", "63", "80",
    "100", "125", "160", "200", "250", "315", "400", "500",
    "630", "800", "1K", "1.2K", "1.6K", "2K", "2.5K", "3.2K",
    "4K", "5K", "6.3K", "8K", "10K", "12K", "16K", "20K",
]


# ── Data Classes ─────────────────────────────────────────────────────────────
@dataclass
class Track:
    youtube_id: str = ""
    url: str = ""
    title: str = "Unknown"
    artist: str = ""
    duration: int = 0
    duration_fmt: str = ""
    thumbnail: str = ""
    local_path: str = ""

    def to_dict(self):
        return {
            "youtube_id": self.youtube_id,
            "url": self.url,
            "title": self.title,
            "artist": self.artist,
            "duration": self.duration,
            "duration_fmt": self.duration_fmt,
            "thumbnail": self.thumbnail,
            "local_path": self.local_path,
        }


@dataclass
class AppState:
    playing: bool = False
    paused: bool = False
    idle: bool = True
    position: float = 0.0
    duration: float = 0.0
    volume: int = 70
    title: str = ""
    artist: str = ""
    youtube_id: str = ""
    thumbnail: str = ""
    local_path: str = ""
    queue: List[Track] = field(default_factory=list)
    queue_idx: int = -1
    downloads: Dict[str, Any] = field(default_factory=dict)


# ── Utilities ────────────────────────────────────────────────────────────────
def fmt_time(s: float) -> str:
    t = int(s)
    m, sec = divmod(t, 60)
    return f"{m}:{sec:02d}"


def truncate(s: str, max_len: int = 30) -> str:
    if not s:
        return ""
    return s if len(s) <= max_len else s[:max_len] + "…"


def esc(s: str) -> str:
    if not s:
        return ""
    return (s.replace("&", "&amp;")
             .replace("<", "&lt;")
             .replace(">", "&gt;")
             .replace('"', "&quot;"))


# ── Custom Widgets ───────────────────────────────────────────────────────────
class NeonButton(QPushButton):
    """Tombol dengan border neon cyan."""
    def __init__(self, text: str = "", icon: str = "", parent=None):
        super().__init__(text, parent)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(f"""
            QPushButton {{
                background: transparent;
                border: 1px solid rgba(0,242,255,0.3);
                color: #00f2ff;
                padding: 7px 18px;
                border-radius: 6px;
                font-family: "{FONT_FAMILY}", "DejaVu Sans", sans-serif;
                font-size: 12px;
                font-weight: 600;
                letter-spacing: 1px;
            }}
            QPushButton:hover {{
                background: rgba(0,242,255,0.1);
                border-color: rgba(0,242,255,0.6);
            }}
        """)
        if icon:
            self.setText(f"{icon}  {text}" if text else icon)


class IconButton(QPushButton):
    """Tombol icon only."""
    def __init__(self, icon: str, size: int = 28, parent=None):
        super().__init__(icon, parent)
        self.setFixedSize(size, size)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("""
            QPushButton {
                background: transparent;
                border: 1px solid rgba(0,242,255,0.08);
                color: #4a5568;
                border-radius: 6px;
                font-size: 11px;
            }
            QPushButton:hover {
                color: #00f2ff;
                border-color: rgba(0,242,255,0.25);
            }
        """)


class PlayButton(QPushButton):
    """Tombol play bulat."""
    def __init__(self, parent=None):
        super().__init__("▶", parent)
        self.setFixedSize(40, 40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("""
            QPushButton {
                background: #00f2ff;
                color: #000;
                border: none;
                border-radius: 20px;
                font-size: 14px;
                font-weight: bold;
            }
            QPushButton:hover {
                background: #33f5ff;
            }
        """)


class SeekBar(QFrame):
    """Custom seek bar dengan fill neon."""
    seek_requested = pyqtSignal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(14)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pct = 0.0
        self.setStyleSheet("background: transparent;")

    def set_pct(self, pct: float):
        self._pct = max(0.0, min(1.0, pct))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self.height()
        y = (h - 3) // 2

        # Track
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 20))
        p.drawRoundedRect(0, y, self.width(), 3, 1.5, 1.5)

        # Fill
        w = int(self.width() * self._pct)
        if w > 0:
            p.setBrush(NEON)
            p.drawRoundedRect(0, y, w, 3, 1.5, 1.5)

        # Thumb
        if w > 0:
            p.setBrush(Qt.GlobalColor.white)
            p.drawEllipse(w - 5, h // 2 - 5, 10, 10)
        p.end()

    def mousePressEvent(self, e):
        pct = max(0.0, min(1.0, e.pos().x() / self.width()))
        self.seek_requested.emit(pct)


class VolumeBar(QFrame):
    """Custom volume bar."""
    vol_changed = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(100, 14)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._pct = 0.7
        self.setStyleSheet("background: transparent;")

    def set_pct(self, pct: float):
        self._pct = max(0.0, min(1.0, pct))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        h = self.height()
        y = (h - 3) // 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 20))
        p.drawRoundedRect(0, y, self.width(), 3, 1.5, 1.5)
        w = int(self.width() * self._pct)
        if w > 0:
            p.setBrush(QColor(255, 255, 255, 180))
            p.drawRoundedRect(0, y, w, 3, 1.5, 1.5)
        p.end()

    def mousePressEvent(self, e):
        pct = max(0.0, min(1.0, e.pos().x() / self.width()))
        self.vol_changed.emit(int(pct * 100))


class VisualizerWidget(QWidget):
    """Audio visualizer dengan mirror effect."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(160)
        self._bars = 80
        self._heights = [0.0] * self._bars
        self._targets = [0.0] * self._bars
        self._peaks = [0.0] * self._bars
        self._peak_timers = [0] * self._bars
        self._hue_shift = 0.0
        self._active = False
        self._beat_energy = 0.0
        self._beat_cooldown = 0
        self._beat_flash = 0.0

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._update_frame)
        self._timer.start(16)  # ~60fps

    def set_active(self, active: bool):
        self._active = active
        self.update()

    def _update_frame(self):
        if self._active:
            self._hue_shift = (self._hue_shift + 0.08) % 360
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx = h / 2
        bar_w = w / self._bars
        gap = 1.5 if bar_w > 5 else 0.8
        total_energy = 0.0

        for i in range(self._bars):
            if self._active:
                pos = i / (self._bars - 1)
                envelope = math.sin(pos * math.pi)
                base = 0.06 + envelope * 0.94
                if random.random() < 0.08 + base * 0.12:
                    self._targets[i] = (6 + random.random() * (cx * 1.7 - 6)) * base
                total_energy += self._targets[i]
            else:
                self._targets[i] = math.sin(
                    (datetime.now().timestamp() * 1000) / 800 + i * 0.3
                ) * 4 + 4

            diff = self._targets[i] - self._heights[i]
            self._heights[i] += diff * (0.22 if diff > 0 else 0.10)

            if self._heights[i] >= self._peaks[i]:
                self._peaks[i] = self._heights[i]
                self._peak_timers[i] = 28
            else:
                self._peak_timers[i] -= 1
                if self._peak_timers[i] <= 0:
                    self._peaks[i] *= 0.94

            bar_h = self._heights[i]
            x = i * bar_w
            aw = max(0.5, bar_w - gap)

            hue1 = (self._hue_shift + i * (180 / self._bars)) % 360
            hue2 = (hue1 + 140) % 360
            col1 = QColor.fromHsvF(hue1 / 360, 1.0, 1.0)
            col2 = QColor.fromHsvF(hue2 / 360, 1.0, 1.0)

            # Upper
            grad_up = QLinearGradient(0, cx, 0, cx - bar_h)
            grad_up.setColorAt(0, QColor(col1.red(), col1.green(), col1.blue(), 204))
            grad_up.setColorAt(1, QColor(col2.red(), col2.green(), col2.blue(), 255))
            p.setBrush(grad_up)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(int(x), int(cx - bar_h), int(aw), int(bar_h), 2, 2)

            # Lower
            grad_dn = QLinearGradient(0, cx, 0, cx + bar_h)
            grad_dn.setColorAt(0, QColor(col1.red(), col1.green(), col1.blue(), 204))
            grad_dn.setColorAt(1, QColor(col2.red(), col2.green(), col2.blue(), 68))
            p.setBrush(grad_dn)
            p.drawRoundedRect(int(x), int(cx), int(aw), int(bar_h), 2, 2)

            # Peak
            if self._peaks[i] > 4:
                p.setBrush(QColor(255, 255, 255, 136))
                p.drawRect(int(x), int(cx - self._peaks[i] - 1.5), int(aw), 2)

        # Center line
        p.setPen(QColor(255, 255, 255, 15))
        p.drawLine(0, int(cx), w, int(cx))

        # Beat flash
        if self._active:
            avg_energy = total_energy / self._bars
            if self._beat_cooldown <= 0 and avg_energy > self._beat_energy * 1.6 and avg_energy > 20:
                self._beat_flash = 1.0
                self._beat_cooldown = 18
            self._beat_energy = self._beat_energy * 0.85 + avg_energy * 0.15
            self._beat_cooldown = max(0, self._beat_cooldown - 1)
            self._beat_flash *= 0.75
            if self._beat_flash > 0.02:
                p.fillRect(self.rect(), QColor(0, 242, 255, int(self._beat_flash * 15)))
        p.end()


class EQCanvas(QWidget):
    """Canvas untuk frequency response curve."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self._values = [0.0] * 32
        self.setMinimumHeight(120)

    def set_values(self, vals: List[float]):
        self._values = vals[:32]
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        cx = h / 2
        step = w / 31

        p.fillRect(self.rect(), QColor(13, 13, 18, 153))

        # Grid
        p.setPen(QPen(QColor(255, 255, 255, 10), 1, Qt.PenStyle.DashLine))
        p.drawLine(0, int(cx), w, int(cx))

        # Curve
        def get_y(v):
            return cx - (v / 15) * (h / 2.3)

        path = QPainterPath()
        path.moveTo(0, get_y(self._values[0]))
        for i in range(31):
            x0, y0 = i * step, get_y(self._values[i])
            x1, y1 = (i + 1) * step, get_y(self._values[i + 1])
            cpx = (x0 + x1) / 2
            path.cubicTo(cpx, y0, cpx, y1, x1, y1)

        p.setPen(QPen(NEON, 2.5))
        p.drawPath(path)

        # Fill
        fill_path = QPainterPath(path)
        fill_path.lineTo(w, h)
        fill_path.lineTo(0, h)
        fill_path.closeSubpath()
        grad = QLinearGradient(0, 0, 0, h)
        grad.setColorAt(0, QColor(0, 242, 255, 46))
        grad.setColorAt(1, QColor(255, 0, 255, 10))
        p.fillPath(fill_path, grad)

        # Dots
        p.setBrush(Qt.GlobalColor.white)
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(32):
            p.drawEllipse(int(i * step) - 2, int(get_y(self._values[i])) - 2, 5, 5)
        p.end()


class TrackRow(QFrame):
    """Baris track yang reusable."""
    play_clicked = pyqtSignal(object)
    queue_clicked = pyqtSignal(object)
    download_clicked = pyqtSignal(object)

    def __init__(self, track: Track, idx: int = 0, show_thumb: bool = True,
                 show_dl: bool = True, is_playing: bool = False, parent=None):
        super().__init__(parent)
        self.track = track
        self.setFixedHeight(60)
        self.setStyleSheet(f"""
            QFrame {{
                background: rgba(13,13,18,0.3);
                border: 1px solid {'rgba(0,242,255,0.2)' if is_playing else 'transparent'};
                border-radius: 8px;
            }}
            QFrame:hover {{
                background: rgba(0,242,255,0.04);
                border-color: rgba(0,242,255,0.08);
            }}
        """)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(10)

        # Index
        idx_lbl = QLabel(str(idx + 1) if not is_playing else "♪")
        idx_lbl.setFixedWidth(24)
        idx_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        idx_lbl.setStyleSheet(f"font-family: monospace; font-size: 11px; color: {'#00f2ff' if is_playing else '#4a5568'};")
        layout.addWidget(idx_lbl)

        # Thumbnail
        if show_thumb and track.thumbnail:
            thumb = QLabel()
            thumb.setFixedSize(52, 38)
            thumb.setScaledContents(True)
            thumb.setStyleSheet("border-radius: 5px; border: 1px solid rgba(0,242,255,0.08);")
            self._load_thumb(thumb, track.thumbnail)
            layout.addWidget(thumb)

        # Info
        info = QVBoxLayout()
        info.setSpacing(2)
        title = QLabel(truncate(track.title, 50))
        title.setStyleSheet("font-size: 13px; font-weight: 600; color: #c8d0e0;")
        title.setWordWrap(False)
        meta = QLabel(f'<span style="color:rgba(0,242,255,0.6)">{esc(track.artist or "—")}</span>')
        meta.setStyleSheet("font-size: 11px;")
        info.addWidget(title)
        info.addWidget(meta)
        layout.addLayout(info, 1)

        # Duration
        if track.duration_fmt:
            dur = QLabel(track.duration_fmt)
            dur.setStyleSheet("font-family: monospace; font-size: 10px; color: #4a5568; min-width: 44px;")
            dur.setAlignment(Qt.AlignmentFlag.AlignRight)
            layout.addWidget(dur)

        # Actions
        btn_layout = QHBoxLayout()
        btn_layout.setSpacing(5)

        play_btn = IconButton("▶", 28)
        play_btn.setToolTip("Putar")
        play_btn.clicked.connect(lambda: self.play_clicked.emit(self.track))
        btn_layout.addWidget(play_btn)

        queue_btn = IconButton("+", 28)
        queue_btn.setToolTip("Tambah ke antrian")
        queue_btn.clicked.connect(lambda: self.queue_clicked.emit(self.track))
        btn_layout.addWidget(queue_btn)

        if show_dl and track.youtube_id:
            dl_btn = IconButton("⬇", 28)
            dl_btn.setToolTip("Download")
            dl_btn.clicked.connect(lambda: self.download_clicked.emit(self.track))
            btn_layout.addWidget(dl_btn)

        layout.addLayout(btn_layout)

    def _load_thumb(self, lbl: QLabel, url: str):
        mgr = QNetworkAccessManager(lbl)
        req = QNetworkRequest(QUrl(url))
        reply = mgr.get(req)
        reply.finished.connect(lambda: self._on_thumb(reply, lbl))

    def _on_thumb(self, reply: QNetworkReply, lbl: QLabel):
        if reply.error() == QNetworkReply.NetworkError.NoError:
            data = reply.readAll()
            pix = QPixmap()
            pix.loadFromData(data)
            if not pix.isNull():
                lbl.setPixmap(pix.scaled(52, 38, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
        reply.deleteLater()


class Toast(QLabel):
    """Toast notification."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("""
            QLabel {
                background: #12121a;
                border: 1px solid rgba(0,242,255,0.2);
                color: #c8d0e0;
                padding: 10px 20px;
                border-radius: 8px;
                font-size: 12px;
                font-weight: 600;
            }
        """)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_msg(self, msg: str, ok: bool = True):
        self.setText(msg)
        color = "#00ff88" if ok else "#ff4444"
        self.setStyleSheet(f"""
            QLabel {{
                background: #12121a;
                border: 1px solid {color};
                color: {color};
                padding: 10px 20px;
                border-radius: 8px;
                font-size: 12px;
                font-weight: 600;
            }}
        """)
        self.adjustSize()
        if self.parent():
            self.move(
                (self.parent().width() - self.width()) // 2,
                self.parent().height() - 140
            )
        self.show()
        self._timer.start(3000)


# ── API Client ───────────────────────────────────────────────────────────────
class ApiClient(QObject):
    response_ready = pyqtSignal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._mgr = QNetworkAccessManager(self)

    def get(self, endpoint: str, tag: str = ""):
        req = QNetworkRequest(QUrl(BASE_URL + endpoint))
        reply = self._mgr.get(req)
        reply.finished.connect(lambda: self._handle_reply(reply, tag or endpoint))

    def post(self, endpoint: str, data: dict, tag: str = ""):
        req = QNetworkRequest(QUrl(BASE_URL + endpoint))
        req.setHeader(QNetworkRequest.KnownHeaders.ContentTypeHeader, "application/json")
        body = json.dumps(data).encode("utf-8")
        reply = self._mgr.post(req, body)
        reply.finished.connect(lambda: self._handle_reply(reply, tag or endpoint))

    def delete(self, endpoint: str, tag: str = ""):
        req = QNetworkRequest(QUrl(BASE_URL + endpoint))
        reply = self._mgr.deleteResource(req)
        reply.finished.connect(lambda: self._handle_reply(reply, tag or endpoint))

    def _handle_reply(self, reply: QNetworkReply, tag: str):
        if reply.error() == QNetworkReply.NetworkError.NoError:
            try:
                data = json.loads(bytes(reply.readAll()).decode("utf-8"))
            except Exception:
                data = {"raw": bytes(reply.readAll()).decode("utf-8")}
        else:
            data = {"error": reply.errorString()}
        self.response_ready.emit(data, tag)
        reply.deleteLater()


# ── WebSocket Client ─────────────────────────────────────────────────────────
class WSClient(QObject):
    state_changed = pyqtSignal(dict)
    connected_changed = pyqtSignal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._ws = None
        self._thread = None
        self._reconnect_timer = QTimer(self)
        self._reconnect_timer.setSingleShot(True)
        self._reconnect_timer.timeout.connect(self.connect)
        self._ping_timer = QTimer(self)
        self._ping_timer.timeout.connect(self._ping)
        self._ping_timer.setInterval(20000)

    def connect(self):
        if HAS_QT_WS:
            self._connect_qt()
        elif HAS_WS_LIB:
            self._connect_thread()
        else:
            print("[CYPHONIC] WebSocket tidak tersedia, gunakan polling manual")

    def _connect_qt(self):
        if self._ws:
            self._ws.close()
            self._ws.deleteLater()
        self._ws = QWebSocket()
        self._ws.connected.connect(self._on_connected)
        self._ws.disconnected.connect(self._on_disconnected)
        self._ws.textMessageReceived.connect(self._on_msg)
        self._ws.open(QUrl(WS_URL))

    def _connect_thread(self):
        if self._thread and self._thread.isRunning():
            return
        self._thread = WSThread()
        self._thread.message_received.connect(self._on_msg_str)
        self._thread.conn_changed.connect(self._on_connected if True else self._on_disconnected)
        self._thread.start()

    def _on_connected(self):
        self.connected_changed.emit(True)
        self._ping_timer.start()

    def _on_disconnected(self):
        self.connected_changed.emit(False)
        self._ping_timer.stop()
        self._reconnect_timer.start(2500)

    def _on_msg(self, msg: str):
        try:
            data = json.loads(msg)
            self.state_changed.emit(data)
        except Exception:
            pass

    def _on_msg_str(self, msg: str):
        self._on_msg(msg)

    def _ping(self):
        if HAS_QT_WS and self._ws and self._ws.state() == QAbstractSocket.SocketState.ConnectedState:
            self._ws.sendTextMessage("ping")
        elif HAS_WS_LIB and self._thread:
            self._thread.send("ping")


class WSThread(QThread):
    message_received = pyqtSignal(str)
    conn_changed = pyqtSignal(bool)

    def __init__(self):
        super().__init__()
        self._ws = None
        self._running = True

    def run(self):
        while self._running:
            try:
                self._ws = websocket.create_connection(WS_URL, ping_interval=20)
                self.conn_changed.emit(True)
                while self._running:
                    msg = self._ws.recv()
                    if msg:
                        self.message_received.emit(msg)
            except Exception:
                self.conn_changed.emit(False)
                self.msleep(2500)

    def send(self, msg: str):
        if self._ws:
            try:
                self._ws.send(msg)
            except Exception:
                pass

    def stop(self):
        self._running = False
        if self._ws:
            try:
                self._ws.close()
            except Exception:
                pass


# ── Main Window ──────────────────────────────────────────────────────────────
class CyphonicWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("CYPHONIC — Terminal Music")
        self.setMinimumSize(1100, 750)
        self.resize(1400, 900)

        self._state = AppState()
        self._api = ApiClient(self)
        self._api.response_ready.connect(self._on_api_response)
        self._ws = WSClient(self)
        self._ws.state_changed.connect(self._on_ws_state)
        self._ws.connected_changed.connect(self._on_ws_conn)
        self._repeat_mode = "off"
        self._search_limit = 20
        self._eq_values = [0.0] * 32
        self._sidebar_visible = True
        self._current_view = "now-playing"
        self._ws_connected = False  # Fix #5: tracking WS status

        self._setup_ui()
        self._setup_styles()

        # Fix #5: Polling fallback timer - aktif saat WS tidak tersambung
        self._poll_timer = QTimer(self)
        self._poll_timer.setInterval(3000)
        self._poll_timer.timeout.connect(self._poll_status)
        self._poll_timer.start()  # Mulai polling sampai WS connect

        self._ws.connect()
        self._api.get("/api/status", "status")
        self._load_eq_presets()

    def _setup_styles(self):
        self.setStyleSheet(f"""
            QMainWindow {{
                background: #060609;
            }}
            QWidget {{
                font-family: "{FONT_FAMILY}", "DejaVu Sans", sans-serif;
                color: #c8d0e0;
            }}
            QScrollBar:vertical {{
                background: transparent;
                width: 4px;
            }}
            QScrollBar::handle:vertical {{
                background: rgba(0,242,255,0.2);
                border-radius: 2px;
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            QLineEdit {{
                background: #12121a;
                border: 1px solid rgba(0,242,255,0.08);
                color: #c8d0e0;
                padding: 10px 14px;
                border-radius: 8px;
                font-size: 14px;
            }}
            QLineEdit:focus {{
                border-color: rgba(0,242,255,0.4);
            }}
            QComboBox {{
                background: #12121a;
                border: 1px solid rgba(0,242,255,0.08);
                color: #c8d0e0;
                padding: 8px 12px;
                border-radius: 8px;
                font-size: 13px;
            }}
            QListWidget {{
                background: transparent;
                border: none;
                outline: none;
            }}
            QListWidget::item {{
                border: none;
            }}
        """)

    def _setup_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # Body (sidebar + content)
        body = QHBoxLayout()
        body.setSpacing(0)
        body.setContentsMargins(0, 0, 0, 0)

        # Sidebar
        self._sidebar = self._create_sidebar()
        self._sidebar.setFixedWidth(220)
        body.addWidget(self._sidebar)

        # Main content stacked
        self._stack = QStackedWidget()
        self._stack.setStyleSheet("background: #060609;")

        self._views = {}
        for key, builder in [
            ("now-playing", self._build_now_playing),
            ("search", self._build_search),
            ("queue", self._build_queue),
            ("library", self._build_library),
            ("history", self._build_history),
            ("downloads", self._build_downloads),
            ("equalizer", self._build_equalizer),
        ]:
            w = builder()
            self._views[key] = w
            self._stack.addWidget(w)

        body.addWidget(self._stack, 1)
        main_layout.addLayout(body, 1)

        # Player bar
        self._player_bar = self._create_player_bar()
        self._player_bar.setFixedHeight(88)
        main_layout.addWidget(self._player_bar)

        # Toast
        self._toast = Toast(self)

        # Toggle sidebar button
        self._toggle_btn = QPushButton("◀", self._sidebar)
        self._toggle_btn.setFixedSize(20, 44)
        self._toggle_btn.setStyleSheet("""
            QPushButton {
                background: #0d0d12;
                border: 1px solid rgba(0,242,255,0.08);
                border-left: none;
                color: #4a5568;
                font-size: 10px;
                border-radius: 0 8px 8px 0;
            }
            QPushButton:hover {
                color: #00f2ff;
                background: #12121a;
            }
        """)
        self._toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle_btn.clicked.connect(self._toggle_sidebar)
        self._toggle_btn.move(220, self._sidebar.height() // 2 - 22)

        self.showView("now-playing")

    def _create_sidebar(self) -> QWidget:
        w = QWidget()
        w.setStyleSheet("background: #0d0d12; border-right: 1px solid rgba(0,242,255,0.08);")
        layout = QVBoxLayout(w)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Logo
        logo = QWidget()
        logo.setStyleSheet("border-bottom: 1px solid rgba(0,242,255,0.08);")
        logo_l = QVBoxLayout(logo)
        logo_l.setContentsMargins(20, 20, 20, 16)
        title = QLabel("CYPH<span style='color:#fff'>ONIC</span>")
        title.setStyleSheet("font-size: 17px; font-weight: 900; color: #00f2ff; letter-spacing: 2px;")
        title.setTextFormat(Qt.TextFormat.RichText)
        sub = QLabel("Sound Interface v2.0")
        sub.setStyleSheet("font-size: 9px; letter-spacing: 5px; color: #ff00ff; opacity: 0.7; margin-top: 3px;")
        logo_l.addWidget(title)
        logo_l.addWidget(sub)
        layout.addWidget(logo)

        # Nav
        nav = QVBoxLayout()
        nav.setContentsMargins(10, 12, 10, 12)
        nav.setSpacing(4)

        sections = [
            ("Putar", [
                ("Sedang Diputar", "now-playing", "▶"),
                ("Cari Lagu", "search", "🔍"),
                ("Antrian", "queue", "☰"),
            ]),
            ("Koleksi", [
                ("Perpustakaan", "library", "♪"),
                ("Riwayat", "history", "↺"),
                ("Unduhan", "downloads", "⬇"),
            ]),
            ("Sistem", [
                ("Equalizer", "equalizer", "≡"),
            ]),
        ]

        self._nav_buttons = {}
        for sec_name, items in sections:
            sec = QLabel(sec_name)
            sec.setStyleSheet("font-size: 9px; color: #4a5568; letter-spacing: 3px; text-transform: uppercase; padding: 14px 10px 6px;")
            nav.addWidget(sec)
            for txt, key, icon in items:
                if key == "queue":
                    # Fix #3: Nav button "Antrian" dengan badge counter
                    btn_wrapper = QWidget()
                    btn_wrapper.setStyleSheet("background: transparent;")
                    btn_layout_h = QHBoxLayout(btn_wrapper)
                    btn_layout_h.setContentsMargins(0, 0, 0, 0)
                    btn_layout_h.setSpacing(0)

                    btn = QPushButton(f"{icon}  {txt}")
                    btn.setStyleSheet("""
                        QPushButton {
                            width: 100%; text-align: left;
                            padding: 10px 12px; border-radius: 8px;
                            font-size: 13px; font-weight: 500; letter-spacing: 0.5px;
                            color: #4a5568; background: transparent;
                            border: 1px solid transparent;
                        }
                        QPushButton:hover {
                            background: rgba(0,242,255,0.04);
                            color: #c8d0e0;
                            border-color: rgba(0,242,255,0.08);
                        }
                    """)
                    btn.setProperty("view", key)
                    btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn.clicked.connect(lambda checked, k=key: self.showView(k))
                    btn_layout_h.addWidget(btn, 1)

                    self._queue_badge = QLabel("0")
                    self._queue_badge.setStyleSheet("""
                        QLabel {
                            background: #00f2ff;
                            color: #000;
                            font-size: 9px;
                            font-weight: 700;
                            padding: 1px 5px;
                            border-radius: 10px;
                            min-width: 18px;
                        }
                    """)
                    self._queue_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    self._queue_badge.setFixedHeight(18)
                    self._queue_badge.hide()
                    btn_layout_h.addWidget(self._queue_badge)

                    nav.addWidget(btn_wrapper)
                    self._nav_buttons[key] = btn
                else:
                    btn = QPushButton(f"{icon}  {txt}")
                    btn.setStyleSheet("""
                        QPushButton {
                            width: 100%; text-align: left;
                            padding: 10px 12px; border-radius: 8px;
                            font-size: 13px; font-weight: 500; letter-spacing: 0.5px;
                            color: #4a5568; background: transparent;
                            border: 1px solid transparent;
                        }
                        QPushButton:hover {
                            background: rgba(0,242,255,0.04);
                            color: #c8d0e0;
                            border-color: rgba(0,242,255,0.08);
                        }
                    """)
                    btn.setProperty("view", key)
                    btn.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn.clicked.connect(lambda checked, k=key: self.showView(k))
                    nav.addWidget(btn)
                    self._nav_buttons[key] = btn

        nav.addStretch()
        layout.addLayout(nav)

        # Mini player
        self._sidebar_mini = QWidget()
        self._sidebar_mini.setStyleSheet("border-top: 1px solid rgba(0,242,255,0.08);")
        mini_l = QHBoxLayout(self._sidebar_mini)
        mini_l.setContentsMargins(14, 10, 14, 10)
        mini_l.setSpacing(10)
        self._mini_art = QLabel()
        self._mini_art.setFixedSize(36, 36)
        self._mini_art.setStyleSheet("border-radius: 6px; background: #12121a; border: 1px solid rgba(0,242,255,0.08);")
        self._mini_art.setScaledContents(True)
        mini_l.addWidget(self._mini_art)
        mini_info = QVBoxLayout()
        mini_info.setSpacing(1)
        self._mini_title = QLabel("—")
        self._mini_title.setStyleSheet("font-size: 12px; font-weight: 600; color: #c8d0e0;")
        self._mini_title.setWordWrap(False)
        self._mini_artist = QLabel("—")
        self._mini_artist.setStyleSheet("font-size: 10px; color: #00f2ff;")
        mini_info.addWidget(self._mini_title)
        mini_info.addWidget(self._mini_artist)
        mini_l.addLayout(mini_info, 1)
        layout.addWidget(self._sidebar_mini)
        self._sidebar_mini.hide()

        # Connection status
        conn = QWidget()
        conn_l = QHBoxLayout(conn)
        conn_l.setContentsMargins(16, 10, 16, 12)
        conn_l.setSpacing(6)
        self._conn_dot = QLabel("●")
        self._conn_dot.setStyleSheet("font-size: 10px; color: #ff4444;")
        self._conn_lbl = QLabel("Menghubungkan...")
        self._conn_lbl.setStyleSheet("font-size: 10px; color: #4a5568;")
        conn_l.addWidget(self._conn_dot)
        conn_l.addWidget(self._conn_lbl)
        conn_l.addStretch()
        layout.addWidget(conn)

        return w

    def _create_player_bar(self) -> QWidget:
        bar = QWidget()
        bar.setStyleSheet("background: #0d0d12; border-top: 1px solid rgba(0,242,255,0.08);")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(20, 0, 20, 0)
        layout.setSpacing(20)

        # Left: info
        left = QHBoxLayout()
        left.setSpacing(12)
        self._bar_art = QLabel()
        self._bar_art.setFixedSize(52, 52)
        self._bar_art.setStyleSheet("border-radius: 8px; background: #12121a; border: 1px solid rgba(0,242,255,0.08);")
        self._bar_art.setScaledContents(True)
        left.addWidget(self._bar_art)
        info = QVBoxLayout()
        info.setSpacing(2)
        self._bar_title = QLabel("Tidak ada lagu")
        self._bar_title.setStyleSheet("font-size: 13px; font-weight: 600; color: #c8d0e0;")
        self._bar_title.setWordWrap(False)
        self._bar_artist = QLabel("—")
        self._bar_artist.setStyleSheet("font-size: 11px; color: #00f2ff; opacity: 0.8;")
        info.addWidget(self._bar_title)
        info.addWidget(self._bar_artist)
        left.addLayout(info, 1)
        layout.addLayout(left, 1)

        # Center: controls + seek
        center = QVBoxLayout()
        center.setAlignment(Qt.AlignmentFlag.AlignCenter)
        center.setSpacing(8)

        ctrls = QHBoxLayout()
        ctrls.setSpacing(18)
        ctrls.setAlignment(Qt.AlignmentFlag.AlignCenter)

        self._btn_prev = QPushButton("⏮")
        self._btn_prev.setStyleSheet("background: none; border: none; color: #4a5568; font-size: 15px;")
        self._btn_prev.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_prev.clicked.connect(self._prev_track)
        ctrls.addWidget(self._btn_prev)

        self._btn_play = PlayButton()
        self._btn_play.clicked.connect(self._toggle_play)
        ctrls.addWidget(self._btn_play)

        self._btn_next = QPushButton("⏭")
        self._btn_next.setStyleSheet("background: none; border: none; color: #4a5568; font-size: 15px;")
        self._btn_next.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_next.clicked.connect(self._next_track)
        ctrls.addWidget(self._btn_next)

        self._btn_repeat = QPushButton("🔁")
        self._btn_repeat.setStyleSheet("background: none; border: none; color: #4a5568; font-size: 13px;")
        self._btn_repeat.setCursor(Qt.CursorShape.PointingHandCursor)
        self._btn_repeat.clicked.connect(self._toggle_repeat)
        ctrls.addWidget(self._btn_repeat)

        center.addLayout(ctrls)

        seek = QHBoxLayout()
        seek.setSpacing(8)
        self._time_cur = QLabel("0:00")
        self._time_cur.setStyleSheet("font-family: monospace; font-size: 9px; color: #4a5568; min-width: 34px;")
        self._time_cur.setAlignment(Qt.AlignmentFlag.AlignRight)
        seek.addWidget(self._time_cur)

        self._seek_bar = SeekBar()
        self._seek_bar.setFixedHeight(14)
        self._seek_bar.seek_requested.connect(self._on_seek)
        seek.addWidget(self._seek_bar, 1)

        self._time_dur = QLabel("0:00")
        self._time_dur.setStyleSheet("font-family: monospace; font-size: 9px; color: #4a5568; min-width: 34px;")
        seek.addWidget(self._time_dur)
        center.addLayout(seek)
        layout.addLayout(center, 2)

        # Right: volume
        right = QHBoxLayout()
        right.setSpacing(10)
        right.setAlignment(Qt.AlignmentFlag.AlignRight)
        vol_low = QLabel("🔈")
        vol_low.setStyleSheet("font-size: 12px; color: #4a5568;")
        right.addWidget(vol_low)
        self._vol_bar = VolumeBar()
        self._vol_bar.set_pct(0.7)
        self._vol_bar.vol_changed.connect(self._on_vol)
        right.addWidget(self._vol_bar)
        vol_high = QLabel("🔊")
        vol_high.setStyleSheet("font-size: 12px; color: #4a5568;")
        right.addWidget(vol_high)
        layout.addLayout(right, 1)

        return bar

    # ── Views ──────────────────────────────────────────────────────────────
    def _build_now_playing(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(28, 28, 28, 0)
        layout.setSpacing(16)

        top = QHBoxLayout()
        top.setSpacing(20)
        top.setAlignment(Qt.AlignmentFlag.AlignTop)

        # Art
        art_wrap = QWidget()
        art_wrap.setMinimumWidth(300)
        art_l = QVBoxLayout(art_wrap)
        art_l.setContentsMargins(0, 0, 0, 0)
        self._np_art = QLabel()
        self._np_art.setMinimumSize(300, 300)
        self._np_art.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._np_art.setText("♪")
        self._np_art.setStyleSheet("""
            QLabel {
                background: #0d0d12;
                border-radius: 16px;
                border: 1px solid rgba(0,242,255,0.08);
                font-size: 72px;
                color: #222;
            }
        """)
        art_l.addWidget(self._np_art)
        top.addWidget(art_wrap)

        # Info
        info = QVBoxLayout()
        info.setSpacing(0)
        info.setAlignment(Qt.AlignmentFlag.AlignTop)
        info.addSpacing(80)

        self._np_title = QLabel("—")
        self._np_title.setStyleSheet("font-size: 22px; font-weight: 800; color: #00f2ff; line-height: 1.35;")
        self._np_title.setWordWrap(True)
        info.addWidget(self._np_title)

        self._np_artist = QLabel("—")
        self._np_artist.setStyleSheet("font-size: 15px; letter-spacing: 4px; color: #ff00ff; text-transform: uppercase;")
        info.addWidget(self._np_artist)

        info.addSpacing(20)

        meta = QVBoxLayout()
        meta.setSpacing(6)
        meta.setContentsMargins(0, 0, 0, 14)
        for key, val in [("FORMAT", "STREAM / YT-DLP"), ("BACKEND", "—")]:
            row = QHBoxLayout()
            k = QLabel(key)
            k.setStyleSheet("font-size: 9px; letter-spacing: 3px; color: #00f2ff; font-weight: 700;")
            v = QLabel(val)
            v.setStyleSheet("font-size: 9px; letter-spacing: 3px; color: #4a5568;")
            if key == "BACKEND":
                self._np_backend = v
            row.addWidget(k)
            row.addWidget(v)
            row.addStretch()
            meta.addLayout(row)
        info.addLayout(meta)

        info.addStretch()

        # Actions
        acts = QHBoxLayout()
        acts.setSpacing(8)

        self._np_btn_dl = NeonButton("", "⬇")
        self._np_btn_dl.setToolTip("Download")
        self._np_btn_dl.clicked.connect(self._np_download)
        acts.addWidget(self._np_btn_dl)

        btn_q = NeonButton("", "+")
        btn_q.setToolTip("Tambah ke Antrian")
        btn_q.clicked.connect(self._np_add_queue)
        acts.addWidget(btn_q)

        self._np_btn_yt = NeonButton("", "▶")
        self._np_btn_yt.setToolTip("Buka di YouTube")
        self._np_btn_yt.clicked.connect(self._np_open_yt)
        self._np_btn_yt.hide()
        acts.addWidget(self._np_btn_yt)

        acts.addStretch()
        info.addLayout(acts)

        # DL options
        self._np_dl_opts = QWidget()
        dl_l = QHBoxLayout(self._np_dl_opts)
        dl_l.setSpacing(6)
        dl_l.setContentsMargins(0, 0, 0, 0)
        dl_l.addWidget(QLabel("KUALITAS:"))
        for q in ["128", "320", "FLAC"]:
            b = NeonButton(q)
            b.clicked.connect(lambda _, qq=q.lower(): self._np_start_dl(qq))
            dl_l.addWidget(b)
        dl_l.addStretch()
        self._np_dl_opts.hide()
        info.addWidget(self._np_dl_opts)

        top.addLayout(info, 1)
        layout.addLayout(top, 1)

        # Visualizer
        self._vis = VisualizerWidget()
        layout.addWidget(self._vis)

        return w

    def _build_search(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(28, 28, 28, 28)
        layout.setSpacing(0)

        title = QLabel("CARI LAGU")
        title.setStyleSheet("font-size: 22px; font-weight: 700; color: #00f2ff; letter-spacing: 2px;")
        layout.addWidget(title)
        sub = QLabel("Pencarian YouTube via yt-dlp")
        sub.setStyleSheet("font-size: 10px; letter-spacing: 3px; color: #4a5568; text-transform: uppercase; margin-bottom: 24px;")
        layout.addWidget(sub)

        # Search input
        search_row = QHBoxLayout()
        self._search_input = QLineEdit()
        self._search_input.setPlaceholderText("Judul lagu, artis, atau URL YouTube...")
        self._search_input.returnPressed.connect(self._do_search)
        search_row.addWidget(self._search_input)
        btn = NeonButton("", "🔍")
        btn.setFixedSize(36, 36)
        btn.clicked.connect(self._do_search)
        search_row.addWidget(btn)
        layout.addLayout(search_row)

        # Limit buttons
        lim = QHBoxLayout()
        lim.addWidget(QLabel("HASIL:"))
        self._limit_btns = {}
        for n in [10, 20, 30, 50]:
            b = QPushButton(str(n))
            b.setFixedWidth(40)
            active = n == 20
            b.setStyleSheet(f"""
                QPushButton {{
                    background: {'rgba(0,242,255,0.1)' if active else 'transparent'};
                    border: 1px solid {'rgba(0,242,255,0.3)' if active else 'rgba(0,242,255,0.08)'};
                    color: {'#00f2ff' if active else '#4a5568'};
                    border-radius: 5px;
                    font-size: 11px;
                    font-family: monospace;
                }}
            """)
            b.clicked.connect(lambda _, nn=n, bb=b: self._set_limit(nn, bb))
            lim.addWidget(b)
            self._limit_btns[n] = b
        lim.addStretch()
        layout.addLayout(lim)

        self._search_status = QLabel("")
        self._search_status.setStyleSheet("font-size: 12px; color: #4a5568; margin: 8px 0;")
        layout.addWidget(self._search_status)

        self._search_results = QVBoxLayout()
        self._search_results.setSpacing(4)
        self._search_results.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")
        inner = QWidget()
        inner.setLayout(self._search_results)
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        # Empty state
        self._search_empty = self._empty_widget("🔍", "Ketik dan tekan Enter")
        self._search_results.insertWidget(0, self._search_empty)

        return w

    def _build_queue(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(28, 28, 28, 28)

        hdr = QHBoxLayout()
        t = QLabel("ANTRIAN")
        t.setStyleSheet("font-size: 22px; font-weight: 700; color: #00f2ff; letter-spacing: 2px;")
        hdr.addWidget(t)
        hdr.addStretch()
        btn = NeonButton("Kosongkan")
        btn.clicked.connect(self._clear_queue)
        hdr.addWidget(btn)
        layout.addLayout(hdr)
        sub = QLabel("Lagu yang akan diputar")
        sub.setStyleSheet("font-size: 10px; letter-spacing: 3px; color: #4a5568; text-transform: uppercase; margin-bottom: 20px;")
        layout.addWidget(sub)

        self._queue_list = QVBoxLayout()
        self._queue_list.setSpacing(4)
        self._queue_list.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")
        inner = QWidget()
        inner.setLayout(self._queue_list)
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        self._queue_empty = self._empty_widget("☰", "Antrian kosong")
        self._queue_list.insertWidget(0, self._queue_empty)
        return w

    def _build_library(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(28, 28, 28, 28)

        hdr = QHBoxLayout()
        t = QLabel("PERPUSTAKAAN")
        t.setStyleSheet("font-size: 22px; font-weight: 700; color: #00f2ff; letter-spacing: 2px;")
        hdr.addWidget(t)
        hdr.addStretch()
        btn = NeonButton("Scan Ulang")
        btn.clicked.connect(self._load_library)
        hdr.addWidget(btn)
        layout.addLayout(hdr)
        sub = QLabel("File audio lokal")
        sub.setStyleSheet("font-size: 10px; letter-spacing: 3px; color: #4a5568; text-transform: uppercase; margin-bottom: 20px;")
        layout.addWidget(sub)

        self._lib_list = QVBoxLayout()
        self._lib_list.setSpacing(4)
        self._lib_list.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")
        inner = QWidget()
        inner.setLayout(self._lib_list)
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        self._lib_empty = self._empty_widget("♪", "Tidak ada file lokal")
        self._lib_list.insertWidget(0, self._lib_empty)
        return w

    def _build_history(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(28, 28, 28, 28)

        hdr = QHBoxLayout()
        t = QLabel("RIWAYAT")
        t.setStyleSheet("font-size: 22px; font-weight: 700; color: #00f2ff; letter-spacing: 2px;")
        hdr.addWidget(t)
        hdr.addStretch()
        btn = NeonButton("Hapus Semua")
        btn.clicked.connect(self._clear_history)
        hdr.addWidget(btn)
        layout.addLayout(hdr)
        sub = QLabel("Lagu yang pernah diputar")
        sub.setStyleSheet("font-size: 10px; letter-spacing: 3px; color: #4a5568; text-transform: uppercase; margin-bottom: 20px;")
        layout.addWidget(sub)

        self._hist_list = QVBoxLayout()
        self._hist_list.setSpacing(4)
        self._hist_list.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")
        inner = QWidget()
        inner.setLayout(self._hist_list)
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        self._hist_empty = self._empty_widget("↺", "Riwayat kosong")
        self._hist_list.insertWidget(0, self._hist_empty)
        return w

    def _build_downloads(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(28, 28, 28, 28)

        t = QLabel("UNDUHAN")
        t.setStyleSheet("font-size: 22px; font-weight: 700; color: #00f2ff; letter-spacing: 2px;")
        layout.addWidget(t)
        sub = QLabel("Download audio ke lokal")
        sub.setStyleSheet("font-size: 10px; letter-spacing: 3px; color: #4a5568; text-transform: uppercase; margin-bottom: 20px;")
        layout.addWidget(sub)

        # URL input
        inp_row = QHBoxLayout()
        self._dl_url = QLineEdit()
        self._dl_url.setPlaceholderText("URL YouTube atau ID video...")
        inp_row.addWidget(self._dl_url)
        self._dl_quality = QComboBox()
        self._dl_quality.addItems(["128 kbps", "320 kbps", "FLAC"])
        self._dl_quality.setCurrentIndex(1)
        inp_row.addWidget(self._dl_quality)
        btn = NeonButton("Download", "⬇")
        btn.clicked.connect(self._start_dl_from_input)
        inp_row.addWidget(btn)
        layout.addLayout(inp_row)

        # Active downloads
        self._active_dl_label = QLabel("Proses Berjalan")
        self._active_dl_label.setStyleSheet("font-size: 10px; letter-spacing: 3px; color: #4a5568; text-transform: uppercase; margin: 16px 0 8px;")
        layout.addWidget(self._active_dl_label)
        self._active_dl_label.hide()

        self._active_dl_list = QVBoxLayout()
        self._active_dl_list.setSpacing(6)
        layout.addLayout(self._active_dl_list)

        hist_label = QLabel("Riwayat Unduhan")
        hist_label.setStyleSheet("font-size: 10px; letter-spacing: 3px; color: #4a5568; text-transform: uppercase; margin: 16px 0 8px;")
        layout.addWidget(hist_label)

        self._dl_list = QVBoxLayout()
        self._dl_list.setSpacing(4)
        self._dl_list.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setStyleSheet("background: transparent; border: none;")
        inner = QWidget()
        inner.setLayout(self._dl_list)
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)

        self._dl_empty = self._empty_widget("⬇", "Belum ada unduhan")
        self._dl_list.insertWidget(0, self._dl_empty)
        return w

    def _build_equalizer(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)
        layout.setContentsMargins(28, 28, 28, 28)

        hdr = QHBoxLayout()
        t = QLabel("DSP EQUALIZER")
        t.setStyleSheet("font-size: 22px; font-weight: 700; color: #00f2ff; letter-spacing: 2px;")
        hdr.addWidget(t)
        hdr.addStretch()
        self._eq_preset = QComboBox()
        self._eq_preset.setMinimumWidth(160)
        hdr.addWidget(self._eq_preset)

        btn_load = NeonButton("Muat")
        btn_load.clicked.connect(self._load_eq_preset)
        hdr.addWidget(btn_load)

        btn_apply = NeonButton("Terapkan")
        btn_apply.clicked.connect(self._apply_eq_preset)
        hdr.addWidget(btn_apply)

        btn_save = NeonButton("Simpan")
        btn_save.clicked.connect(self._show_save_eq)
        hdr.addWidget(btn_save)

        btn_r = NeonButton("Reset")
        btn_r.setStyleSheet("""
            QPushButton {
                background: transparent; border: 1px solid rgba(255,0,255,0.3);
                color: #ff00ff; padding: 7px 18px; border-radius: 6px;
                font-size: 11px; font-weight: 600;
            }
            QPushButton:hover { background: rgba(255,0,255,0.1); }
        """)
        btn_r.clicked.connect(self._reset_eq)
        hdr.addWidget(btn_r)
        layout.addLayout(hdr)
        sub = QLabel("32-Band · EasyEffects Integration")
        sub.setStyleSheet("font-size: 10px; letter-spacing: 3px; color: #4a5568; text-transform: uppercase; margin-bottom: 16px;")
        layout.addWidget(sub)

        # Curve
        self._eq_canvas = EQCanvas()
        self._eq_canvas.setStyleSheet("""
            background: rgba(13,13,18,0.6);
            border: 1px solid rgba(0,242,255,0.08);
            border-radius: 12px;
        """)
        layout.addWidget(self._eq_canvas)

        # Sliders
        sliders = QWidget()
        sliders.setStyleSheet("""
            background: rgba(13,13,18,0.6);
            border: 1px solid rgba(0,242,255,0.08);
            border-radius: 12px;
        """)
        s_l = QHBoxLayout(sliders)
        s_l.setSpacing(2)
        s_l.setContentsMargins(12, 16, 12, 12)
        self._eq_sliders = []
        self._eq_labels = []
        for i, freq in enumerate(EQ_FREQS):
            col = QVBoxLayout()
            col.setAlignment(Qt.AlignmentFlag.AlignHCenter)
            col.setSpacing(4)
            db = QLabel("0")
            db.setStyleSheet("font-family: monospace; font-size: 8px; color: #00f2ff; min-width: 22px; text-align: center;")
            db.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._eq_labels.append(db)
            col.addWidget(db)

            sl = QSlider(Qt.Orientation.Vertical)
            sl.setRange(-30, 30)  # -15 to 15 * 2 for finer control
            sl.setValue(0)
            sl.setFixedHeight(140)
            sl.setStyleSheet("""
                QSlider::groove:vertical {
                    background: rgba(255,255,255,0.06);
                    width: 4px;
                    border-radius: 2px;
                }
                QSlider::handle:vertical {
                    background: #00f2ff;
                    width: 12px;
                    height: 12px;
                    border-radius: 3px;
                    margin: 0 -4px;
                }
            """)
            sl.valueChanged.connect(lambda v, idx=i: self._on_eq_change(idx, v / 2.0))
            self._eq_sliders.append(sl)
            col.addWidget(sl)

            fr = QLabel(freq)
            fr.setStyleSheet("font-family: monospace; font-size: 7px; color: #4a5568;")
            fr.setAlignment(Qt.AlignmentFlag.AlignCenter)
            col.addWidget(fr)
            s_l.addLayout(col)
        layout.addWidget(sliders, 1)

        # Save dialog
        self._eq_dialog = QDialog(self)
        self._eq_dialog.setWindowTitle("Simpan Preset")
        self._eq_dialog.setStyleSheet("background: #060609;")
        dl = QVBoxLayout(self._eq_dialog)
        dl.addWidget(QLabel("NAMA PRESET"))
        dl.itemAt(0).widget().setStyleSheet("font-size: 14px; color: #00f2ff; font-weight: 700;")
        self._eq_preset_name = QLineEdit()
        self._eq_preset_name.setPlaceholderText("Nama preset...")
        dl.addWidget(self._eq_preset_name)
        btns = QHBoxLayout()
        save_btn = NeonButton("Simpan")
        save_btn.clicked.connect(self._save_eq_preset)
        btns.addWidget(save_btn)
        cancel_btn = NeonButton("Batal")
        cancel_btn.clicked.connect(self._eq_dialog.reject)
        btns.addWidget(cancel_btn)
        dl.addLayout(btns)

        return w

    def _empty_widget(self, icon: str, text: str) -> QWidget:
        w = QWidget()
        l = QVBoxLayout(w)
        l.setAlignment(Qt.AlignmentFlag.AlignCenter)
        ico = QLabel(icon)
        ico.setStyleSheet("font-size: 36px; color: #4a5568;")
        ico.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l.addWidget(ico)
        t = QLabel(text)
        t.setStyleSheet("font-size: 13px; font-family: monospace; letter-spacing: 2px; color: #4a5568;")
        t.setAlignment(Qt.AlignmentFlag.AlignCenter)
        l.addWidget(t)
        return w

    # ── Navigation ─────────────────────────────────────────────────────────
    def showView(self, view_id: str):
        self._current_view = view_id
        idx = list(self._views.keys()).index(view_id)
        self._stack.setCurrentIndex(idx)
        for k, btn in self._nav_buttons.items():
            if k == view_id:
                btn.setStyleSheet("""
                    QPushButton {
                        width: 100%; text-align: left;
                        padding: 10px 12px; border-radius: 8px;
                        font-size: 13px; font-weight: 500; letter-spacing: 0.5px;
                        color: #00f2ff; background: rgba(0,242,255,0.08);
                        border: 1px solid rgba(0,242,255,0.2);
                    }
                    QPushButton:hover {
                        background: rgba(0,242,255,0.12);
                        color: #c8d0e0;
                        border-color: rgba(0,242,255,0.3);
                    }
                """)
            else:
                btn.setStyleSheet("""
                    QPushButton {
                        width: 100%; text-align: left;
                        padding: 10px 12px; border-radius: 8px;
                        font-size: 13px; font-weight: 500; letter-spacing: 0.5px;
                        color: #4a5568; background: transparent;
                        border: 1px solid transparent;
                    }
                    QPushButton:hover {
                        background: rgba(0,242,255,0.04);
                        color: #c8d0e0;
                        border-color: rgba(0,242,255,0.08);
                    }
                """)

        if view_id == "library":
            self._load_library()
        elif view_id == "history":
            self._load_history()
        elif view_id == "downloads":
            self._load_downloads()
        elif view_id == "queue":
            self._render_queue()
        elif view_id == "equalizer":
            self._eq_canvas.set_values(self._eq_values)
        elif view_id == "now-playing":
            self._vis.update()

    def _toggle_sidebar(self):
        self._sidebar_visible = not self._sidebar_visible
        if self._sidebar_visible:
            self._sidebar.setFixedWidth(220)
            self._toggle_btn.setText("◀")
            self._toggle_btn.move(220, self._sidebar.height() // 2 - 22)
        else:
            self._sidebar.setFixedWidth(0)
            self._toggle_btn.setText("▶")
            self._toggle_btn.move(0, self._sidebar.height() // 2 - 22)

    # ── API Handlers ───────────────────────────────────────────────────────
    def _on_api_response(self, data: dict, tag: str):
        if "error" in data:
            self._toast.show_msg(f"Error: {data['error']}", ok=False)
            return

        if tag == "/api/status" or tag == "status":
            self._update_state(data)
        elif tag == "/api/search":
            self._on_search_results(data)
        elif tag == "/api/library":
            self._on_library(data)
        elif tag == "/api/history":
            self._on_history(data)
        elif tag == "/api/downloads":
            self._on_downloads(data)
        elif tag == "/api/eq/presets":
            self._on_eq_presets(data)
        elif tag.startswith("eq_load:"):
            name = tag.split(":", 1)[1]
            for p in data.get("presets", []):
                if p.get("name") == name:
                    gains = p.get("gains", [])
                    if isinstance(gains, str):
                        gains = json.loads(gains)
                    for i, g in enumerate(gains[:32]):
                        self._eq_values[i] = g
                        self._eq_sliders[i].setValue(int(g * 2))
                        self._eq_labels[i].setText(f"{g:+.1f}" if g != 0 else "0")
                    self._eq_canvas.set_values(self._eq_values)
                    self._toast.show_msg(f"Preset dimuat: {name}", ok=True)
                    break
        elif tag == "/api/play":
            if data.get("ok"):
                self._toast.show_msg("▶ Memutar", ok=True)
            else:
                self._toast.show_msg(data.get("msg", "Gagal memutar"), ok=False)
        elif tag == "queue_remove":
            # Fix #2: Refresh queue setelah hapus item
            self._api.get("/api/status", "status")
        elif tag == "/api/download":
            if data.get("ok"):
                self._toast.show_msg("⬇ Download dimulai", ok=True)
            else:
                self._toast.show_msg(data.get("msg", "Gagal mengunduh"), ok=False)
        elif tag == "/api/eq/save":
            if data.get("ok"):
                self._toast.show_msg("✓ Preset disimpan", ok=True)
                self._eq_dialog.reject()
                self._load_eq_presets()
            else:
                self._toast.show_msg("Gagal menyimpan", ok=False)
        elif tag == "/api/eq/apply":
            self._toast.show_msg(
                "✓ Preset diterapkan" if data.get("ok") else "✗ Gagal (EasyEffects tidak berjalan?)",
                ok=data.get("ok", False)
            )

    def _on_ws_state(self, data: dict):
        self._update_state(data)

    def _on_ws_conn(self, connected: bool):
        # Fix #5: kontrol polling fallback berdasarkan status WS
        self._ws_connected = connected
        self._conn_dot.setStyleSheet(f"font-size: 10px; color: {'#00ff88' if connected else '#ff4444'};")
        self._conn_lbl.setText("Terhubung" if connected else "Menghubungkan...")
        if connected:
            self._poll_timer.stop()   # WS aktif, matikan polling
        else:
            self._poll_timer.start()  # WS mati, aktifkan polling

    def _poll_status(self):
        """Fix #5: Polling HTTP saat WebSocket tidak tersambung."""
        if not self._ws_connected:
            self._api.get("/api/status", "status")

    def _update_state(self, s: dict):
        self._state.playing = s.get("playing", False)
        self._state.paused = s.get("paused", False)
        self._state.idle = s.get("idle", True)
        self._state.position = s.get("position", 0)
        self._state.duration = s.get("duration", 0)
        self._state.volume = s.get("volume", 70)
        self._state.title = s.get("title", "")
        self._state.artist = s.get("artist", "")
        self._state.youtube_id = s.get("youtube_id", "")
        self._state.thumbnail = s.get("thumbnail", "")
        self._state.local_path = s.get("local_path", "")
        self._state.queue = [Track(**t) for t in s.get("queue", [])]
        self._state.queue_idx = s.get("queue_idx", -1)
        self._state.downloads = s.get("downloads", {})

        self._update_bar()
        self._update_np()
        self._update_sidebar_mini()
        self._vis.set_active(self._state.playing and not self._state.paused)

        # Fix #3: Update queue badge counter di nav
        if hasattr(self, '_queue_badge'):
            q_len = len(self._state.queue)
            if q_len > 0:
                self._queue_badge.setText(str(q_len))
                self._queue_badge.show()
            else:
                self._queue_badge.hide()

        if self._current_view == "queue":
            self._render_queue()
        elif self._current_view == "downloads":
            self._update_active_downloads()

    def _update_bar(self):
        s = self._state
        self._bar_title.setText(s.title or "Tidak ada lagu")
        self._bar_artist.setText(s.artist or "—")

        if s.thumbnail:
            self._load_image(self._bar_art, s.thumbnail)

        self._btn_play.setText("⏸" if (s.playing and not s.paused) else "▶")

        if s.duration > 0:
            pct = min(1.0, s.position / s.duration)
            self._seek_bar.set_pct(pct)
            self._time_cur.setText(fmt_time(s.position))
            self._time_dur.setText(fmt_time(s.duration))

        self._vol_bar.set_pct(s.volume / 100.0)

    def _update_np(self):
        s = self._state
        self._np_title.setText(s.title or "—")
        self._np_artist.setText(f"❱ {s.artist}" if s.artist else "—")
        self._np_backend.setText("IDLE" if s.idle else "MPV / YT-DLP")

        if s.thumbnail:
            self._load_image(self._np_art, s.thumbnail)
            self._np_art.setText("")
        else:
            self._np_art.setText("♪")
            self._np_art.setPixmap(QPixmap())

        # Download button state
        dl_info = s.downloads.get(s.youtube_id) if s.youtube_id else None
        if dl_info and dl_info.get("status") == "done":
            self._np_btn_dl.setText("✓")
            self._np_btn_dl.setEnabled(False)
        elif dl_info and dl_info.get("status") == "downloading":
            self._np_btn_dl.setText("⟳")
            self._np_btn_dl.setEnabled(False)
        else:
            self._np_btn_dl.setText("⬇")
            self._np_btn_dl.setEnabled(bool(s.youtube_id))

        self._np_btn_yt.setVisible(bool(s.youtube_id))

    def _update_sidebar_mini(self):
        s = self._state
        if s.title:
            self._sidebar_mini.show()
            self._mini_title.setText(truncate(s.title, 22))
            self._mini_artist.setText(s.artist or "—")
            if s.thumbnail:
                self._load_image(self._mini_art, s.thumbnail)
        else:
            self._sidebar_mini.hide()

    def _load_image(self, lbl: QLabel, url: str):
        mgr = QNetworkAccessManager(lbl)
        req = QNetworkRequest(QUrl(url))
        reply = mgr.get(req)
        reply.finished.connect(lambda: self._on_image(reply, lbl))

    def _on_image(self, reply: QNetworkReply, lbl: QLabel):
        if reply.error() == QNetworkReply.NetworkError.NoError:
            data = reply.readAll()
            pix = QPixmap()
            pix.loadFromData(data)
            if not pix.isNull():
                lbl.setPixmap(pix.scaled(lbl.width(), lbl.height(), Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
        reply.deleteLater()

    # ── Playback Controls ──────────────────────────────────────────────────
    def _toggle_play(self):
        self._api.post("/api/pause", {}, "/api/pause")

    def _next_track(self):
        self._api.post("/api/next", {}, "/api/next")

    def _prev_track(self):
        self._api.post("/api/prev", {}, "/api/prev")

    def _toggle_repeat(self):
        # Fix #6: Sinkronkan ikon, warna, dan tooltip sesuai mode
        modes = ["off", "all", "one"]
        self._repeat_mode = modes[(modes.index(self._repeat_mode) + 1) % 3]
        labels = {
            "off": ("🔁", "#4a5568", "Ulangi: Mati"),
            "all": ("🔁", "#00f2ff", "Ulangi: Semua"),
            "one": ("🔂", "#00f2ff", "Ulangi: Satu"),
        }
        icon, color, tooltip = labels[self._repeat_mode]
        self._btn_repeat.setText(icon)
        self._btn_repeat.setStyleSheet(
            f"color: {color}; background: none; border: none; font-size: 13px;"
        )
        self._btn_repeat.setToolTip(tooltip)
        self._toast.show_msg(tooltip, ok=True)

    def _on_seek(self, pct: float):
        pos = pct * (self._state.duration or 0)
        self._api.post("/api/seek", {"position": pos}, "/api/seek")

    def _on_vol(self, vol: int):
        self._api.post("/api/volume", {"volume": vol}, "/api/volume")

    # ── Search ─────────────────────────────────────────────────────────────
    def _set_limit(self, n: int, btn: QPushButton):
        self._search_limit = n
        for b in self._limit_btns.values():
            b.setStyleSheet("""
                QPushButton {
                    background: transparent;
                    border: 1px solid rgba(0,242,255,0.08);
                    color: #4a5568;
                    border-radius: 5px;
                    font-size: 11px;
                    font-family: monospace;
                }
            """)
        btn.setStyleSheet("""
            QPushButton {
                background: rgba(0,242,255,0.1);
                border: 1px solid rgba(0,242,255,0.3);
                color: #00f2ff;
                border-radius: 5px;
                font-size: 11px;
                font-family: monospace;
            }
        """)

    def _do_search(self):
        q = self._search_input.text().strip()
        if not q:
            return
        self._search_status.setText(f"Mencari — maks {self._search_limit} hasil...")
        self._clear_layout(self._search_results)
        self._search_results.addWidget(self._empty_widget("⟳", "Mencari..."))
        self._api.post("/api/search", {"query": q, "max_results": self._search_limit}, "/api/search")

    def _on_search_results(self, data: dict):
        self._clear_layout(self._search_results)
        results = data.get("results", [])
        self._search_status.setText(f"{len(results)} hasil ditemukan" if results else "Tidak ada hasil")

        if not results:
            self._search_results.addWidget(self._empty_widget("🔍", "Tidak ada hasil"))
            return

        for i, r in enumerate(results):
            t = Track(**r)
            row = TrackRow(t, i, is_playing=t.youtube_id == self._state.youtube_id)
            row.play_clicked.connect(self._play_track)
            row.queue_clicked.connect(self._add_queue)
            row.download_clicked.connect(self._download_track)
            self._search_results.addWidget(row)
        self._search_results.addStretch()

    # ── Queue ──────────────────────────────────────────────────────────────
    def _render_queue(self):
        self._clear_layout(self._queue_list)
        q = self._state.queue
        if not q:
            self._queue_list.addWidget(self._empty_widget("☰", "Antrian kosong"))
            return
        for i, t in enumerate(q):
            # Fix #2: Bungkus row + tombol hapus per item dalam satu HBox
            wrapper = QWidget()
            wrapper.setStyleSheet("background: transparent;")
            h = QHBoxLayout(wrapper)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(6)

            row = TrackRow(t, i, show_thumb=False, show_dl=False,
                          is_playing=i == self._state.queue_idx)
            row.play_clicked.connect(
                lambda _, idx=i: self._api.post(f"/api/queue/play/{idx}", {}, f"/api/queue/play/{idx}")
            )
            h.addWidget(row, 1)

            # Tombol ✕ hapus per item
            rm_btn = IconButton("✕", 26)
            rm_btn.setToolTip("Hapus dari antrian")
            rm_btn.setStyleSheet("""
                QPushButton {
                    background: transparent;
                    border: 1px solid rgba(255,68,68,0.2);
                    color: #4a5568;
                    border-radius: 6px;
                    font-size: 11px;
                }
                QPushButton:hover {
                    color: #ff4444;
                    border-color: rgba(255,68,68,0.6);
                    background: rgba(255,68,68,0.08);
                }
            """)
            rm_btn.clicked.connect(lambda _, idx=i: self._remove_queue_item(idx))
            h.addWidget(rm_btn)

            self._queue_list.addWidget(wrapper)
        self._queue_list.addStretch()

    def _remove_queue_item(self, idx: int):
        """Fix #2: Hapus satu item dari antrian berdasarkan index."""
        self._api.post("/api/queue/remove", {"index": idx}, "queue_remove")
        self._toast.show_msg("Dihapus dari antrian", ok=True)

    def _clear_queue(self):
        self._api.post("/api/queue/clear", {}, "/api/queue/clear")
        self._toast.show_msg("Antrian dikosongkan", ok=True)

    # ── Library ────────────────────────────────────────────────────────────
    def _load_library(self):
        self._api.get("/api/library", "/api/library")

    def _on_library(self, data: dict):
        self._clear_layout(self._lib_list)
        tracks = data.get("tracks", [])
        if not tracks:
            self._lib_list.addWidget(self._empty_widget("♪", "Tidak ada file lokal"))
            return
        for i, t in enumerate(tracks):
            tr = Track(**t)
            row = TrackRow(tr, i, show_thumb=False, show_dl=False)
            row.play_clicked.connect(self._play_track)
            row.queue_clicked.connect(self._add_queue)
            self._lib_list.addWidget(row)
        self._lib_list.addStretch()

    # ── History ────────────────────────────────────────────────────────────
    def _load_history(self):
        self._api.get("/api/history", "/api/history")

    def _on_history(self, data: dict):
        self._clear_layout(self._hist_list)
        hist = data.get("history", [])
        if not hist:
            self._hist_list.addWidget(self._empty_widget("↺", "Riwayat kosong"))
            return
        for i, h in enumerate(hist):
            t = Track(title=h.get("title", "—"), youtube_id=h.get("youtube_id", ""))
            row = TrackRow(t, i, show_thumb=False, show_dl=False)
            if t.youtube_id:
                row.play_clicked.connect(self._play_track)
            self._hist_list.addWidget(row)
        self._hist_list.addStretch()

    def _clear_history(self):
        self._api.delete("/api/history", "/api/history")
        self._toast.show_msg("Riwayat dihapus", ok=True)
        self._load_history()

    # ── Downloads ──────────────────────────────────────────────────────────
    def _load_downloads(self):
        self._api.get("/api/downloads", "/api/downloads")

    def _on_downloads(self, data: dict):
        self._clear_layout(self._dl_list)
        dls = data.get("downloads", [])
        if not dls:
            self._dl_list.addWidget(self._empty_widget("⬇", "Belum ada unduhan"))
            return
        for i, d in enumerate(dls):
            t = Track(title=d.get("title", d.get("youtube_id", "—")), local_path=d.get("local_path", ""))
            row = TrackRow(t, i, show_thumb=False, show_dl=False)
            if t.local_path:
                row.play_clicked.connect(self._play_track)
            self._dl_list.addWidget(row)
        self._dl_list.addStretch()

    def _update_active_downloads(self):
        dls = self._state.downloads
        active = [(vid, info) for vid, info in dls.items() if info.get("status") in ("downloading", "starting")]
        self._active_dl_label.setVisible(bool(active))
        self._clear_layout(self._active_dl_list)
        for vid, info in active:
            w = QWidget()
            w.setStyleSheet("background: rgba(13,13,18,0.6); border: 1px solid rgba(0,242,255,0.08); border-radius: 8px;")
            l = QVBoxLayout(w)
            l.setContentsMargins(10, 10, 10, 10)
            top = QHBoxLayout()
            title = QLabel(truncate(info.get("title", vid), 40))
            title.setStyleSheet("font-size: 12px; font-weight: 600;")
            status = QLabel(f"{info.get('speed', '')} · ETA {info.get('eta', '—')} · {info.get('pct', '0%')}")
            status.setStyleSheet("font-size: 10px; color: #00f2ff;")
            top.addWidget(title)
            top.addStretch()
            top.addWidget(status)
            l.addLayout(top)
            bar = QProgressBar()
            bar.setTextVisible(False)
            bar.setFixedHeight(2)
            bar.setStyleSheet("""
                QProgressBar { background: #12121a; border-radius: 2px; }
                QProgressBar::chunk { background: qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 #00f2ff,stop:1 #ff00ff); border-radius: 2px; }
            """)
            pct_str = info.get("pct", "0%")
            try:
                pct = float(pct_str.replace("%", "")) if "%" in pct_str else 0
            except ValueError:
                pct = 0
            bar.setValue(int(pct))
            l.addWidget(bar)
            self._active_dl_list.addWidget(w)

    def _start_dl_from_input(self):
        url = self._dl_url.text().strip()
        if not url:
            return
        youtube_id = url
        if "youtube.com" in url or "youtu.be" in url:
            m = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})", url)
            if m:
                youtube_id = m.group(1)
        quality = ["128", "320", "flac"][self._dl_quality.currentIndex()]
        self._api.post("/api/download", {"youtube_id": youtube_id, "title": youtube_id, "quality": quality}, "/api/download")
        self._dl_url.clear()

    def _download_track(self, track: Track):
        quality = ["128", "320", "flac"][self._dl_quality.currentIndex()] if hasattr(self, '_dl_quality') else "320"
        self._api.post("/api/download", {
            "youtube_id": track.youtube_id,
            "title": track.title,
            "artist": track.artist,
            "quality": quality,
        }, "/api/download")

    # ── Equalizer ──────────────────────────────────────────────────────────
    def _load_eq_presets(self):
        self._api.get("/api/eq/presets", "/api/eq/presets")

    def _on_eq_presets(self, data: dict):
        self._eq_preset.clear()
        self._eq_preset.addItem("— Pilih Preset —")
        for p in data.get("presets", []):
            self._eq_preset.addItem(p.get("name", "Unnamed"))

    def _load_eq_preset(self):
        name = self._eq_preset.currentText()
        if not name or name.startswith("—"):
            return
        self._api.get("/api/eq/presets", f"eq_load:{name}")

    def _apply_eq_preset(self):
        name = self._eq_preset.currentText()
        if not name or name.startswith("—"):
            self._toast.show_msg("Pilih preset terlebih dahulu", ok=False)
            return
        self._api.post("/api/eq/apply", {"name": name}, "/api/eq/apply")

    def _show_save_eq(self):
        self._eq_preset_name.clear()
        self._eq_dialog.exec()

    def _save_eq_preset(self):
        name = self._eq_preset_name.text().strip()
        if not name:
            return
        self._api.post("/api/eq/save", {"name": name, "gains": self._eq_values, "apply": True}, "/api/eq/save")

    def _reset_eq(self):
        for i in range(32):
            self._eq_values[i] = 0.0
            self._eq_sliders[i].setValue(0)
            self._eq_labels[i].setText("0")
        self._eq_canvas.set_values(self._eq_values)

    def _on_eq_change(self, idx: int, val: float):
        self._eq_values[idx] = val
        self._eq_labels[idx].setText(f"{val:+.1f}" if val != 0 else "0")
        self._eq_canvas.set_values(self._eq_values)

    # ── Now Playing Actions ────────────────────────────────────────────────
    def _np_download(self):
        self._np_dl_opts.setVisible(not self._np_dl_opts.isVisible())

    def _np_start_dl(self, quality: str):
        self._np_dl_opts.hide()
        self._api.post("/api/download", {
            "youtube_id": self._state.youtube_id,
            "title": self._state.title,
            "artist": self._state.artist,
            "quality": quality,
        }, "/api/download")

    def _np_add_queue(self):
        if not self._state.title:
            return
        self._add_queue(Track(
            youtube_id=self._state.youtube_id,
            title=self._state.title,
            artist=self._state.artist,
            local_path=self._state.local_path,
        ))

    def _np_open_yt(self):
        if not self._state.youtube_id:
            return
        url = f"https://www.youtube.com/watch?v={self._state.youtube_id}"
        QDesktopServices.openUrl(QUrl(url))

    # ── Common Track Actions ───────────────────────────────────────────────
    def _play_track(self, track: Track):
        self._api.post("/api/play", track.to_dict(), "/api/play")

    def _add_queue(self, track: Track):
        d = track.to_dict()
        d["add_to_queue"] = True
        self._api.post("/api/play", d, "/api/play")
        self._toast.show_msg("+ Ditambah ke antrian", ok=True)

    # ── Utilities ──────────────────────────────────────────────────────────
    def _clear_layout(self, layout: QLayout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
            elif item.layout():
                self._clear_layout(item.layout())

    def keyPressEvent(self, e: QKeyEvent):
        focused = QApplication.focusWidget()
        if focused and isinstance(focused, (QLineEdit, QComboBox)):
            super().keyPressEvent(e)
            return

        if e.key() == Qt.Key.Key_Space:
            self._toggle_play()
        elif e.key() == Qt.Key.Key_Right:
            self._next_track()
        elif e.key() == Qt.Key.Key_Left:
            self._prev_track()
        elif e.key() == Qt.Key.Key_Up:
            self._adjust_vol(5)
        elif e.key() == Qt.Key.Key_Down:
            self._adjust_vol(-5)
        elif e.modifiers() == Qt.KeyboardModifier.ControlModifier and e.key() == Qt.Key.Key_B:
            self._toggle_sidebar()
        else:
            super().keyPressEvent(e)

    def _adjust_vol(self, delta: int):
        new_vol = max(0, min(100, self._state.volume + delta))
        self._api.post("/api/volume", {"volume": new_vol}, "/api/volume")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, '_toggle_btn') and self._toggle_btn:
            y = self._sidebar.height() // 2 - 22
            x = 220 if self._sidebar_visible else 0
            self._toggle_btn.move(x, y)


# ── Entry Point ──────────────────────────────────────────────────────────────
def main():
    # ── 1. Pastikan backend berjalan SEBELUM window dibuat ────────────────────
    global PORT, BASE_URL, WS_URL
    active_port = _ensure_backend()
    PORT    = str(active_port)
    BASE_URL = f"http://{HOST}:{PORT}"
    WS_URL   = f"ws://{HOST}:{PORT}/ws"
    # ─────────────────────────────────────────────────────────────────────────

    app = QApplication(sys.argv)
    app.setStyle("Fusion")

    # ── Fix #1: Load custom fonts via QFontDatabase ──────────────────────────
    # Solusi A: font akan di-load jika sudah terinstal di sistem (yay -S ttf-rajdhani ttf-orbitron)
    # Solusi B: load dari folder ./fonts/ jika ada (portabel, tanpa install sistem)
    font_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fonts")
    if os.path.isdir(font_dir):
        for ttf in [
            "Rajdhani-Regular.ttf", "Rajdhani-SemiBold.ttf", "Rajdhani-Bold.ttf",
            "Rajdhani-Medium.ttf", "Rajdhani-Light.ttf",
            "Orbitron-Regular.ttf", "Orbitron-Bold.ttf", "Orbitron-Black.ttf",
        ]:
            path = os.path.join(font_dir, ttf)
            if os.path.exists(path):
                fid = QFontDatabase.addApplicationFont(path)
                if fid == -1:
                    print(f"[CYPHONIC] Gagal load font: {ttf}")
    # ─────────────────────────────────────────────────────────────────────────

    # Dark palette
    pal = QPalette()
    pal.setColor(QPalette.ColorRole.Window, BG)
    pal.setColor(QPalette.ColorRole.WindowText, TEXT)
    pal.setColor(QPalette.ColorRole.Base, BG3)
    pal.setColor(QPalette.ColorRole.AlternateBase, BG2)
    pal.setColor(QPalette.ColorRole.Text, TEXT)
    pal.setColor(QPalette.ColorRole.Button, BG2)
    pal.setColor(QPalette.ColorRole.ButtonText, TEXT)
    app.setPalette(pal)

    # Font
    font = QFont("DejaVu Sans", 10)
    font.setStyleHint(QFont.StyleHint.SansSerif)
    app.setFont(font)

    win = CyphonicWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
