"""
core/server.py  —  FastAPI backend for HTML frontend
═══════════════════════════════════════════════════════
Menyediakan REST API + WebSocket untuk frontend HTML.
Port default: 45678
"""
from __future__ import annotations

import asyncio
import json
import threading
import time
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, HTMLResponse
from pydantic import BaseModel

from core.player import MPVPlayer
from core.queue_manager import QueueManager, Track
from core.search import search as yt_search
from core.downloader import Downloader
from core import database as db
from core.library import scan_library
from core.equalizer import (
    EQ_FREQS, save_eq_preset, delete_eq_preset,
    get_eq_presets, apply_preset, get_default_gains,
)
from core.paths import FRONTEND_HTML, ensure_dirs

# ─── Global instances ──────────────────────────────────────────────────────────

player = MPVPlayer()
queue  = QueueManager()

_current_track: Optional[Track] = None
_track_lock = threading.Lock()
_download_progress: dict[str, dict] = {}
_loop_ref: Optional[asyncio.AbstractEventLoop] = None

# Path frontend — resolved via core/paths.py (AppImage-safe)
FRONTEND_PATH = FRONTEND_HTML

# ─── App setup ─────────────────────────────────────────────────────────────────

app = FastAPI(title="YTMusic", version="2.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── WebSocket connection manager ─────────────────────────────────────────────

class WSManager:
    def __init__(self):
        self._connections: list[WebSocket] = []
        self._lock = threading.Lock()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        with self._lock:
            self._connections.append(ws)

    def disconnect(self, ws: WebSocket):
        with self._lock:
            try:
                self._connections.remove(ws)
            except ValueError:
                pass

    async def broadcast(self, data: dict):
        dead: list[WebSocket] = []
        with self._lock:
            conns = list(self._connections)
        for ws in conns:
            try:
                await ws.send_json(data)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(ws)

    @property
    def has_clients(self) -> bool:
        with self._lock:
            return bool(self._connections)

ws_manager = WSManager()

# ─── State helpers ─────────────────────────────────────────────────────────────

def _get_current() -> Optional[Track]:
    with _track_lock:
        return _current_track

def _set_current(t: Optional[Track]):
    global _current_track
    with _track_lock:
        _current_track = t

def _queue_snapshot() -> tuple[list, int]:
    with queue._lock:
        return list(queue._queue), queue._idx

def _build_state() -> dict:
    ct = _get_current()
    q_tracks, q_idx = _queue_snapshot()
    pos  = player.get_time_pos()
    dur  = player.get_duration()
    idle = player.is_idle()
    paused = player.is_paused()
    return {
        "type"      : "state",
        "playing"   : not idle and not paused,
        "paused"    : paused,
        "idle"      : idle,
        "position"  : round(pos, 2),
        "duration"  : round(dur, 2),
        "volume"    : player.get_volume(),
        "title"     : ct.title if ct else "",
        "artist"    : ct.artist if ct else "",
        "youtube_id": ct.youtube_id if ct else "",
        "local_path": ct.local_path if ct else "",
        "thumbnail" : (
            f"https://i.ytimg.com/vi/{ct.youtube_id}/mqdefault.jpg"
            if ct and ct.youtube_id else ""
        ),
        "queue"     : [
            {
                "title": t.title, "artist": t.artist,
                "duration_fmt": t.duration_fmt,
                "youtube_id": t.youtube_id,
            }
            for t in q_tracks
        ],
        "queue_idx" : q_idx,
        "downloads" : dict(_download_progress),
    }

# ─── History helper ────────────────────────────────────────────────────────────

def _log_history(t: Track):
    try:
        conn = db.get_conn()
        conn.execute(
            "INSERT INTO history (youtube_id, title) VALUES (?,?)",
            (t.youtube_id, t.title),
        )
        conn.commit()
        conn.close()
    except Exception:
        pass

# ─── Auto-advance on track end ─────────────────────────────────────────────────

def _on_track_end():
    nxt = queue.next()
    if nxt:
        _set_current(nxt)
        url = nxt.url or f"https://www.youtube.com/watch?v={nxt.youtube_id}"
        player.play(url)
        _log_history(nxt)

player.on_end_file = _on_track_end

# ─── Background state broadcaster ─────────────────────────────────────────────

def _broadcast_loop():
    while True:
        time.sleep(0.4)
        if ws_manager.has_clients and _loop_ref:
            try:
                asyncio.run_coroutine_threadsafe(
                    ws_manager.broadcast(_build_state()), _loop_ref
                )
            except Exception:
                pass

@app.on_event("startup")
async def _startup():
    global _loop_ref
    _loop_ref = asyncio.get_event_loop()
    ensure_dirs()   # pastikan ~/.local/share/cyphonic/ ada
    player.start()
    db.init_db()
    db.migrate_db()
    threading.Thread(target=_broadcast_loop, daemon=True).start()

# ─── Frontend serving ──────────────────────────────────────────────────────────

def _inject_port(html: str, port: int) -> str:
    """
    Ganti placeholder {{CYPHONIC_PORT}} di frontend.html dengan port aktual.
    Ini solusi paling reliable untuk AppImage di mana port bisa bergeser.
    Juga set BASE/WS_URL agar window.location.port tidak bergantung pada
    pywebview yang kadang return '' di beberapa versi.
    """
    injected = (
        f"const _host = window.location.hostname || '127.0.0.1';\n"
        f"const _port = window.location.port || '{port}';\n"
        f"const BASE   = `http://${{_host}}:${{_port}}`;\n"
        f"const WS_URL = `ws://${{_host}}:${{_port}}/ws`;"
    )
    # Ganti blok auto-detect yang sudah ada di frontend.html
    import re
    html = re.sub(
        r'// Auto-detect port.*?const WS_URL\s*=.*?;',
        injected,
        html,
        flags=re.DOTALL,
    )
    return html

@app.get("/")
def serve_frontend(request: Request):
    if not FRONTEND_PATH.exists():
        return JSONResponse({"error": "frontend.html not found"}, status_code=404)
    try:
        html = FRONTEND_PATH.read_text(encoding="utf-8")
        # Deteksi port aktual dari server
        server_port = request.url.port or PORT
        html = _inject_port(html, server_port)
        return HTMLResponse(content=html, status_code=200)
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

# ─── WebSocket ─────────────────────────────────────────────────────────────────

@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws_manager.connect(ws)
    try:
        await ws.send_json(_build_state())   # kirim state awal langsung
        while True:
            await ws.receive_text()          # keep-alive ping
    except WebSocketDisconnect:
        ws_manager.disconnect(ws)
    except Exception:
        ws_manager.disconnect(ws)

# ─── Status ────────────────────────────────────────────────────────────────────

@app.get("/api/status")
def api_status():
    return _build_state()

# ─── Search ────────────────────────────────────────────────────────────────────

class SearchReq(BaseModel):
    query: str
    max_results: int = 20   # default 20, frontend bisa kirim 10/20/30/50

@app.post("/api/search")
def api_search(req: SearchReq):
    if not req.query.strip():
        return {"results": []}
    # Clamp 1–50 untuk mencegah request berlebihan
    limit = max(1, min(50, req.max_results))
    try:
        results = yt_search(req.query.strip(), limit)
        for r in results:
            r["thumbnail"] = f"https://i.ytimg.com/vi/{r['youtube_id']}/mqdefault.jpg"
        return {"results": results}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

# ─── Playback ──────────────────────────────────────────────────────────────────

class PlayReq(BaseModel):
    youtube_id: str = ""
    url: str = ""
    title: str = "Unknown"
    artist: str = ""
    duration: int = 0
    duration_fmt: str = ""
    local_path: str = ""
    add_to_queue: bool = False

@app.post("/api/play")
def api_play(req: PlayReq):
    url = req.local_path or req.url or (
        f"https://www.youtube.com/watch?v={req.youtube_id}" if req.youtube_id else ""
    )
    if not url:
        return JSONResponse({"error": "No URL provided"}, status_code=400)

    t = Track(
        youtube_id=req.youtube_id,
        title=req.title,
        artist=req.artist,
        duration=req.duration,
        duration_fmt=req.duration_fmt,
        local_path=req.local_path,
        url=url,
    )

    if req.add_to_queue:
        queue.add(t)
        return {"ok": True, "queued": True, "queue_size": len(queue._queue)}

    # Main play: reset queue, play immediately
    queue.clear()
    queue.add(t)
    queue.next()
    _set_current(t)
    player.play(url)
    _log_history(t)
    return {"ok": True}

@app.post("/api/pause")
def api_pause():
    player.pause()
    return {"paused": player.is_paused()}

@app.post("/api/stop")
def api_stop():
    player.stop()
    _set_current(None)
    return {"ok": True}

@app.post("/api/next")
def api_next():
    nxt = queue.next()
    if nxt:
        _set_current(nxt)
        player.play(nxt.url or f"https://www.youtube.com/watch?v={nxt.youtube_id}")
        _log_history(nxt)
        return {"ok": True, "title": nxt.title}
    return {"ok": False, "msg": "Antrian kosong"}

@app.post("/api/prev")
def api_prev():
    prv = queue.previous()
    if prv:
        _set_current(prv)
        player.play(prv.url or f"https://www.youtube.com/watch?v={prv.youtube_id}")
        return {"ok": True}
    return {"ok": False, "msg": "Tidak ada lagu sebelumnya"}

class SeekReq(BaseModel):
    position: float

@app.post("/api/seek")
def api_seek(req: SeekReq):
    b = player._backend
    if b is None:
        return {"ok": False}
    try:
        if hasattr(b, '_mpv'):          # LibMPVPlayer
            b._mpv.seek(req.position, "absolute")
        elif hasattr(b, '_cmd'):        # SubprocessMPVPlayer
            b._cmd("seek", req.position, "absolute")
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}

class VolumeReq(BaseModel):
    volume: int

@app.post("/api/volume")
def api_volume(req: VolumeReq):
    player.set_volume(req.volume)
    return {"volume": player.get_volume()}

# ─── Queue ─────────────────────────────────────────────────────────────────────

@app.get("/api/queue")
def api_get_queue():
    tracks, idx = _queue_snapshot()
    return {
        "tracks": [
            {"title": t.title, "artist": t.artist,
             "duration_fmt": t.duration_fmt, "youtube_id": t.youtube_id}
            for t in tracks
        ],
        "current_idx": idx,
    }

@app.post("/api/queue/clear")
def api_queue_clear():
    queue.clear()
    return {"ok": True}

class RemoveReq(BaseModel):
    index: int

@app.post("/api/queue/remove")
def api_queue_remove(req: RemoveReq):
    with queue._lock:
        if 0 <= req.index < len(queue._queue):
            queue._queue.pop(req.index)
            if queue._idx >= req.index and queue._idx > 0:
                queue._idx -= 1
    return {"ok": True}

@app.post("/api/queue/play/{index}")
def api_queue_play_index(index: int):
    with queue._lock:
        if not (0 <= index < len(queue._queue)):
            return {"ok": False}
        queue._idx = index
        t = queue._queue[index]
    _set_current(t)
    player.play(t.url or f"https://www.youtube.com/watch?v={t.youtube_id}")
    _log_history(t)
    return {"ok": True}

# ─── Library ───────────────────────────────────────────────────────────────────

@app.get("/api/library")
def api_library():
    tracks = scan_library()
    return {"tracks": tracks}

# ─── History ───────────────────────────────────────────────────────────────────

@app.get("/api/history")
def api_history():
    return {"history": db.get_history(100)}

@app.delete("/api/history")
def api_clear_history():
    try:
        conn = db.get_conn()
        conn.execute("DELETE FROM history")
        conn.commit()
        conn.close()
        return {"ok": True}
    except Exception as e:
        return JSONResponse({"error": str(e)}, status_code=500)

# ─── Downloads ─────────────────────────────────────────────────────────────────

@app.get("/api/downloads")
def api_downloads():
    return {"downloads": db.get_downloads(100)}

class DownloadReq(BaseModel):
    youtube_id: str
    title: str = ""
    artist: str = ""
    quality: str = "320"

@app.post("/api/download")
def api_download(req: DownloadReq):
    vid = req.youtube_id
    if vid in _download_progress and _download_progress[vid].get("status") == "downloading":
        return {"ok": False, "msg": "Sudah dalam proses download"}

    _download_progress[vid] = {"status": "starting", "pct": "0%", "speed": "", "eta": "", "title": req.title}

    def _prog(pct, spd, eta):
        _download_progress[vid].update({"status": "downloading", "pct": pct, "speed": spd, "eta": eta})

    def _done(path):
        _download_progress[vid].update({"status": "done", "pct": "100%", "path": path})

    def _err(msg):
        _download_progress[vid].update({"status": "error", "msg": msg})

    def _run():
        dl = Downloader(quality=req.quality, on_progress=_prog, on_done=_done, on_error=_err)
        dl.download(vid, req.title, req.artist)

    threading.Thread(target=_run, daemon=True).start()
    return {"ok": True, "youtube_id": vid}

# ─── Equalizer ─────────────────────────────────────────────────────────────────

@app.get("/api/eq/presets")
def api_eq_presets():
    presets = get_eq_presets()
    # Parse gains JSON string → list
    for p in presets:
        if isinstance(p.get("gains"), str):
            try:
                p["gains"] = json.loads(p["gains"])
            except Exception:
                p["gains"] = get_default_gains()
    return {"presets": presets, "freqs": EQ_FREQS}

class EQSaveReq(BaseModel):
    name: str
    gains: list
    is_default: bool = False
    apply: bool = True

@app.post("/api/eq/save")
def api_eq_save(req: EQSaveReq):
    ok = save_eq_preset(req.name, req.gains, req.is_default)
    if ok and req.apply:
        apply_preset(req.name)
    return {"ok": ok}

class EQApplyReq(BaseModel):
    name: str

@app.post("/api/eq/apply")
def api_eq_apply(req: EQApplyReq):
    ok = apply_preset(req.name)
    return {"ok": ok}

@app.delete("/api/eq/preset/{name}")
def api_eq_delete(name: str):
    ok = delete_eq_preset(name)
    return {"ok": ok}

# ─── Settings ──────────────────────────────────────────────────────────────────

@app.get("/api/settings")
def api_get_settings():
    from core.settings import settings
    return {
        "volume"      : settings.volume,
        "quality"     : settings.quality,
        "theme"       : settings.theme,
        "download_dir": str(settings.get("download_dir", "~/Music/YTMusic")),
        "auto_lyrics" : settings.get("auto_lyrics", True),
        "sponsorblock": settings.get("sponsorblock", True),
    }

class SettingReq(BaseModel):
    key: str
    value: Any

@app.post("/api/settings")
def api_update_setting(req: SettingReq):
    from core.settings import settings
    settings.set(req.key, req.value)
    # Apply volume immediately
    if req.key == "volume":
        player.set_volume(int(req.value))
    return {"ok": True}
