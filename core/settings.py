"""Settings manager"""
import json
from pathlib import Path
from core.paths import CONFIG_FILE, DOWNLOAD_DIR, DATA_DIR, CACHE_DIR, ensure_dirs

# CONFIG_FILE → ~/.local/share/cyphonic/config.json  (AppImage-safe)
CONFIG_PATH = CONFIG_FILE

_DEFAULTS = {
    "download_dir" : str(DOWNLOAD_DIR),
    "cache_dir"    : str(CACHE_DIR),
    "data_dir"     : str(DATA_DIR),
    "mpv_socket"   : "/tmp/cyphonic-mpv.sock",
    "default_quality"   : "320",
    "volume"            : 70,
    "max_search_results": 10,
    "auto_lyrics"       : True,
    "sponsorblock"      : True,
    "theme"             : "tokyo-night",
    "visualizer"        : False,
    "cache_max_size_mb" : 512,
    "eq_auto_apply"     : True,
    "eq_default_preset" : "flat",
    "mpv_extra_args"    : ["--ytdl-format=bestaudio/best"],
}

class Settings:
    def __init__(self):
        ensure_dirs()
        self._data = dict(_DEFAULTS)
        self.load()

    def load(self):
        if CONFIG_PATH.exists():
            try:
                with open(CONFIG_PATH) as f:
                    self._data.update(json.load(f))
            except Exception:
                pass

    def save(self):
        ensure_dirs()
        with open(CONFIG_PATH, "w") as f:
            json.dump(self._data, f, indent=2)

    def get(self, key, default=None):
        return self._data.get(key, default if default is not None else _DEFAULTS.get(key))

    def set(self, key, value):
        self._data[key] = value
        self.save()

    @property
    def volume(self) -> int:
        return int(self._data.get("volume", 70))

    @property
    def quality(self) -> str:
        return self._data.get("default_quality", "320")

    @property
    def theme(self) -> str:
        return self._data.get("theme", "tokyo-night")

    @property
    def download_dir(self) -> Path:
        return Path(self._data.get("download_dir", str(DOWNLOAD_DIR))).expanduser()

settings = Settings()
