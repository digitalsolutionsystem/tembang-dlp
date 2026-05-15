"""Local library scanner"""
import os, threading
from pathlib import Path
from mutagen import File as MutagenFile
from core.settings import settings
from core.search import fmt_duration

def scan_library(on_done=None):
    dl_dir = settings.download_dir
    tracks = []
    if not dl_dir.exists():
        if on_done: on_done(tracks)
        return tracks
    EXTS = {".mp3", ".flac", ".ogg", ".m4a", ".opus", ".wav"}
    for root, _, files in os.walk(dl_dir):
        for fname in files:
            p = Path(root) / fname
            if p.suffix.lower() not in EXTS:
                continue
            tracks.append(_read_tags(p))
    tracks.sort(key=lambda t: t["title"].lower())
    if on_done: on_done(tracks)
    return tracks

def scan_async(on_done=None):
    threading.Thread(target=scan_library, kwargs={"on_done": on_done}, daemon=True).start()

def _read_tags(path: Path) -> dict:
    try:
        audio = MutagenFile(path, easy=True)
        title = audio.get("title", [path.stem])[0] if audio else path.stem
        artist = audio.get("artist", ["Unknown"])[0] if audio else "Unknown"
        dur = int(audio.info.length) if audio else 0
    except Exception:
        title, artist, dur = path.stem, "Unknown", 0
    return {
        "title": title, "artist": artist, "duration": dur,
        "duration_fmt": fmt_duration(dur), "local_path": str(path), "youtube_id": "",
    }
