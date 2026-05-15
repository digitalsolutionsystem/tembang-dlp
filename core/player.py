"""
core/player.py  —  Audio playback backend  v2
══════════════════════════════════════════════

Two backends, tried in order:

  1. python-mpv  — libmpv via ctypes (pip install python-mpv)
                   Zero IPC overhead, native event callbacks.

  2. Subprocess MPV  — mpv process with a *persistent* JSON-IPC socket.
                        Fixes all bugs in the previous single-shot-socket design:
                        • One persistent reader connection (no per-command socket)
                        • Separate command connection pool (thread-safe)
                        • Correct end-file event subscription
                        • stderr fully drained so pipe never blocks
                        • Explicit audio output + yt-dlp format

Install python-mpv (recommended):
    pip install python-mpv
    # also needs libmpv:
    #   Arch:   sudo pacman -S mpv
    #   Debian: sudo apt install libmpv2
    #   Fedora: sudo dnf install mpv-libs
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import socket
import subprocess
import threading
import time
from typing import Callable

# ─── Public interface ─────────────────────────────────────────────────────────

class MPVPlayer:
    """
    Unified interface.  Internally delegates to LibMPVPlayer or
    SubprocessMPVPlayer depending on what is available.
    """

    def __init__(self):
        self._backend: _PlayerBackend | None = None
        self._started = False
        self.on_end_file: Callable[[], None] | None = None
        self._volume = 70

    # ── Lifecycle ──────────────────────────────────────────────────────────────

    def start(self):
        if self._backend is not None:
            self._started = True
            return

        # Try python-mpv (libmpv) first
        try:
            import mpv as _mpv  # noqa: F401
            b = LibMPVPlayer()
            b.start()
            b.set_volume(self._volume)
            b.on_end_file = self._relay_end
            self._backend = b
            self._started = True
            return
        except Exception:
            pass

        # Fallback: subprocess mpv
        if shutil.which("mpv") is None:
            return  # _started stays False

        b = SubprocessMPVPlayer()
        b.start()
        if b.ready:
            b.set_volume(self._volume)
            b.on_end_file = self._relay_end
            self._backend = b
            self._started = True

    def quit(self):
        if self._backend:
            self._backend.quit()
        self._started = False
        self._backend = None

    # ── Playback ───────────────────────────────────────────────────────────────

    def play(self, url: str):
        if not self._started:
            self.start()
        if self._backend:
            self._backend.play(url)

    def pause(self):
        if self._backend:
            self._backend.pause()

    def stop(self):
        if self._backend:
            self._backend.stop()

    # ── State ──────────────────────────────────────────────────────────────────

    def get_time_pos(self) -> float:
        return self._backend.get_time_pos() if self._backend else 0.0

    def get_duration(self) -> float:
        return self._backend.get_duration() if self._backend else 0.0

    def is_paused(self) -> bool:
        return self._backend.is_paused() if self._backend else False

    def get_volume(self) -> int:
        return self._backend.get_volume() if self._backend else self._volume

    def set_volume(self, vol: int):
        self._volume = max(0, min(100, vol))
        if self._backend:
            self._backend.set_volume(self._volume)

    def is_idle(self) -> bool:
        return self._backend.is_idle() if self._backend else True

    @property
    def backend_name(self) -> str:
        if isinstance(self._backend, LibMPVPlayer):
            return "libmpv"
        if isinstance(self._backend, SubprocessMPVPlayer):
            return "mpv-ipc"
        return "none"

    # ── Internal ───────────────────────────────────────────────────────────────

    def _relay_end(self):
        if self.on_end_file:
            try:
                self.on_end_file()
            except Exception:
                pass


# ─── Backend base ─────────────────────────────────────────────────────────────

class _PlayerBackend:
    on_end_file: Callable[[], None] | None = None

    def start(self):     ...
    def quit(self):      ...
    def play(self, url): ...
    def pause(self):     ...
    def stop(self):      ...
    def set_volume(self, v: int): ...
    def get_volume(self) -> int:  return 70
    def get_time_pos(self) -> float: return 0.0
    def get_duration(self) -> float: return 0.0
    def is_paused(self) -> bool:  return False
    def is_idle(self) -> bool:    return True


# ─── Backend 1: python-mpv (libmpv) ──────────────────────────────────────────

class LibMPVPlayer(_PlayerBackend):
    """
    Uses the python-mpv library which wraps libmpv via ctypes.
    Zero socket overhead, proper event callbacks, no subprocess.
    """

    def __init__(self):
        import mpv
        self._mpv = mpv.MPV(
            ytdl=True,
            video=False,
            audio_display=False,
            terminal=False,
            really_quiet=True,
        )
        # Best audio quality, prefer opus/aac for streaming
        self._mpv["ytdl-format"] = "bestaudio[ext=opus]/bestaudio[ext=m4a]/bestaudio/best"

        # Register end-file event — fires when a track finishes naturally
        @self._mpv.event_callback("end-file")
        def _on_end(event):
            # reason 0 = EOF (natural end), 2 = error; ignore stop/quit
            reason = getattr(event, "reason", None)
            if reason is None:
                try:
                    reason = event.event.get("reason", 0)
                except Exception:
                    reason = 0
            if reason in (0, "eof") and self.on_end_file:
                try:
                    self.on_end_file()
                except Exception:
                    pass

    def start(self):
        pass  # MPV() already initialised

    def quit(self):
        try:
            self._mpv.quit()
        except Exception:
            pass

    def play(self, url: str):
        try:
            self._mpv.play(url)
        except Exception:
            self._mpv.loadfile(url)

    def pause(self):
        self._mpv.pause = not self._mpv.pause

    def stop(self):
        try:
            self._mpv.stop()
        except Exception:
            self._mpv.command("stop")

    def set_volume(self, v: int):
        self._mpv.volume = max(0, min(100, v))

    def get_volume(self) -> int:
        try:
            return int(self._mpv.volume or 70)
        except Exception:
            return 70

    def get_time_pos(self) -> float:
        try:
            v = self._mpv.time_pos
            return float(v) if v is not None else 0.0
        except Exception:
            return 0.0

    def get_duration(self) -> float:
        try:
            v = self._mpv.duration
            return float(v) if v is not None else 0.0
        except Exception:
            return 0.0

    def is_paused(self) -> bool:
        try:
            return bool(self._mpv.pause)
        except Exception:
            return False

    def is_idle(self) -> bool:
        try:
            return bool(self._mpv.idle_active)
        except Exception:
            return True


# ─── Backend 2: Subprocess MPV + persistent JSON-IPC ─────────────────────────

_SOCK = "/tmp/ytmusic-mpv2.sock"

_MPV_CMD = [
    "mpv",
    "--idle=yes",
    "--no-video",
    "--audio-display=no",
    "--force-window=no",
    "--really-quiet",
    "--no-terminal",
    "--ytdl=yes",
    "--ytdl-format=bestaudio[ext=opus]/bestaudio[ext=m4a]/bestaudio/best",
    # Try common audio outputs in priority order; mpv picks first that works
    "--ao=pulse,pipewire,alsa,jack,openal,sdl",
    f"--input-ipc-server={_SOCK}",
    "--keep-open=no",
    "--gapless-audio=yes",
]


class SubprocessMPVPlayer(_PlayerBackend):
    """
    Spawns mpv as a subprocess and communicates via a *persistent* Unix-domain
    socket using the JSON IPC protocol.

    Design:
      • _reader_thread  — one long-lived socket that receives all events
      • _cmd_send()     — short-lived connections for fire-and-forget commands
      • _cmd_query()    — short-lived connections for get_property requests
      • _drain_stderr() — background thread drains stderr so the pipe never fills
    """

    def __init__(self):
        self._proc:   subprocess.Popen | None = None
        self._lock    = threading.Lock()
        self._ready   = threading.Event()
        self.ready    = False
        self._req_id  = 0
        self._pending: dict[int, queue.Queue] = {}

    def start(self):
        self._cleanup_sock()
        try:
            self._proc = subprocess.Popen(
                _MPV_CMD,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
        except FileNotFoundError:
            return

        # Drain stderr in background (CRITICAL — pipe fills and blocks otherwise)
        threading.Thread(target=self._drain_stderr, daemon=True).start()

        # Wait for socket (up to 8 s)
        for _ in range(80):
            if self._proc.poll() is not None:
                return  # mpv died
            if os.path.exists(_SOCK):
                break
            time.sleep(0.1)
        else:
            return  # timeout

        time.sleep(0.05)  # brief settle

        # Start persistent event reader
        threading.Thread(target=self._reader_loop, daemon=True).start()

        self._ready.wait(timeout=3)
        self.ready = self._ready.is_set()

    # ── Playback ──────────────────────────────────────────────────────────────

    def play(self, url: str):
        self._cmd("loadfile", url, "replace")

    def pause(self):
        self._cmd("cycle", "pause")

    def stop(self):
        self._cmd("stop")

    def quit(self):
        try:
            self._cmd("quit")
        except Exception:
            pass
        if self._proc:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=2)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        self._cleanup_sock()

    # ── State ──────────────────────────────────────────────────────────────────

    def set_volume(self, v: int):
        self._prop("volume", max(0, min(100, v)))

    def get_volume(self) -> int:
        r = self._get("volume")
        return int(r) if r is not None else 70

    def get_time_pos(self) -> float:
        r = self._get("time-pos")
        return float(r) if r is not None else 0.0

    def get_duration(self) -> float:
        r = self._get("duration")
        return float(r) if r is not None else 0.0

    def is_paused(self) -> bool:
        return bool(self._get("pause"))

    def is_idle(self) -> bool:
        return bool(self._get("idle-active"))

    # ── IPC helpers ───────────────────────────────────────────────────────────

    def _connect(self) -> socket.socket:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(3.0)
        s.connect(_SOCK)
        return s

    def _cmd(self, *args):
        """Fire-and-forget command on a short-lived connection."""
        payload = json.dumps({"command": list(args)}) + "\n"
        try:
            s = self._connect()
            s.sendall(payload.encode())
            # Read and discard the response so the socket closes cleanly
            try:
                s.recv(4096)
            except Exception:
                pass
            s.close()
        except Exception:
            pass

    def _get(self, prop: str):
        """Synchronous get_property via a short-lived connection."""
        with self._lock:
            self._req_id += 1
            rid = self._req_id
        q: queue.Queue = queue.Queue(maxsize=1)
        with self._lock:
            self._pending[rid] = q

        payload = json.dumps({
            "command": ["get_property", prop],
            "request_id": rid,
        }) + "\n"

        try:
            s = self._connect()
            s.sendall(payload.encode())
            # Read responses until we find ours
            buf = b""
            deadline = time.time() + 2.0
            while time.time() < deadline:
                try:
                    chunk = s.recv(4096)
                except Exception:
                    break
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        msg = json.loads(line)
                        if msg.get("request_id") == rid:
                            s.close()
                            with self._lock:
                                self._pending.pop(rid, None)
                            if msg.get("error") == "success":
                                return msg.get("data")
                            return None
                    except Exception:
                        pass
            s.close()
        except Exception:
            pass
        with self._lock:
            self._pending.pop(rid, None)
        return None

    def _prop(self, name: str, value):
        self._cmd("set_property", name, value)

    # ── Persistent reader loop ────────────────────────────────────────────────

    def _reader_loop(self):
        """
        Opens ONE persistent socket connection that stays alive for the
        duration of the player.  Reads all events emitted by mpv and
        dispatches them.
        """
        for attempt in range(5):
            try:
                sock = self._connect()
                break
            except Exception:
                time.sleep(0.2 * (attempt + 1))
        else:
            return  # could not connect

        self._ready.set()  # signal that the player is up

        buf = ""
        while True:
            try:
                if self._proc and self._proc.poll() is not None:
                    break  # mpv exited
                chunk = sock.recv(4096)
                if not chunk:
                    break
                buf += chunk.decode(errors="replace")
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    self._dispatch(line)
            except socket.timeout:
                continue
            except Exception:
                break

        try:
            sock.close()
        except Exception:
            pass

    def _dispatch(self, line: str):
        """Parse one JSON line from mpv and handle events."""
        try:
            msg = json.loads(line)
        except Exception:
            return

        event = msg.get("event")
        if event == "end-file":
            # reason: "eof" = natural end; "stop"/"quit" = user action
            reason = msg.get("reason", "eof")
            if reason in ("eof", 0) and self.on_end_file:
                try:
                    self.on_end_file()
                except Exception:
                    pass

        # Resolve any pending synchronous _get() calls
        rid = msg.get("request_id")
        if rid is not None:
            with self._lock:
                q = self._pending.pop(rid, None)
            if q is not None:
                try:
                    q.put_nowait(msg)
                except Exception:
                    pass

    # ── Utility ───────────────────────────────────────────────────────────────

    def _drain_stderr(self):
        """Read and discard stderr so the pipe never fills and blocks mpv."""
        if not self._proc or not self._proc.stderr:
            return
        try:
            for _ in self._proc.stderr:
                pass  # discard
        except Exception:
            pass

    @staticmethod
    def _cleanup_sock():
        try:
            if os.path.exists(_SOCK):
                os.remove(_SOCK)
        except Exception:
            pass
