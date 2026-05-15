"""Thread-safe playback queue"""
import threading
from dataclasses import dataclass

@dataclass
class Track:
    youtube_id: str
    title: str
    artist: str = ""
    duration: int = 0
    duration_fmt: str = ""
    local_path: str = ""
    url: str = ""

class QueueManager:
    def __init__(self):
        self._queue = []
        self._idx = -1
        self._lock = threading.Lock()
        self.on_track_change = None

    def add(self, track: Track):
        with self._lock:
            self._queue.append(track)

    def add_next(self, track: Track):
        with self._lock:
            self._queue.insert(self._idx + 1, track)

    def clear(self):
        with self._lock:
            self._queue.clear()
            self._idx = -1

    def next(self):
        with self._lock:
            if self._idx + 1 < len(self._queue):
                self._idx += 1
                return self._queue[self._idx]
            return None

    def previous(self):
        with self._lock:
            if self._idx - 1 >= 0:
                self._idx -= 1
                return self._queue[self._idx]
            return None

    @property
    def current(self):
        with self._lock:
            if 0 <= self._idx < len(self._queue):
                return self._queue[self._idx]
        return None
