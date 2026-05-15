"""Audio downloader"""
import yt_dlp, os
from pathlib import Path
from core import DL_DIR
from core.database import get_conn

QUALITY_MAP = {
    "128": {"preferredquality": "128"},
    "320": {"preferredquality": "320"},
    "flac": {"preferredcodec": "flac"},
}

class Downloader:
    def __init__(self, quality="320", out_dir=DL_DIR, on_progress=None, on_done=None, on_error=None):
        self.quality = quality
        self.out_dir = Path(out_dir)
        self.on_progress = on_progress
        self.on_done = on_done
        self.on_error = on_error
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def download(self, youtube_id: str, title="", artist=""):
        url = f"https://www.youtube.com/watch?v={youtube_id}"
        out_tmpl = str(self.out_dir / "%(artist)s - %(title)s.%(ext)s")
        postproc = [{
            "key": "FFmpegExtractAudio",
            "preferredcodec": "mp3" if self.quality != "flac" else "flac",
            **QUALITY_MAP.get(self.quality, {"preferredquality": "320"}),
        }, {"key": "EmbedThumbnail"}, {"key": "FFmpegMetadata"}]
        opts = {
            "format": "bestaudio/best", "outtmpl": out_tmpl,
            "postprocessors": postproc, "writethumbnail": True,
            "quiet": True, "no_warnings": True,
            "progress_hooks": [self._hook],
        }
        try:
            with yt_dlp.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=True)
                ext = "flac" if self.quality == "flac" else "mp3"
                name = ydl.prepare_filename(info).rsplit(".", 1)[0] + f".{ext}"
                size = os.path.getsize(name) / (1024*1024) if os.path.exists(name) else 0
                conn = get_conn()
                conn.execute("""
                    INSERT INTO downloads (youtube_id, title, local_path, quality, file_size_mb)
                    VALUES (?,?,?,?,?)
                """, (youtube_id, info.get("title", title), name, self.quality, round(size, 2)))
                conn.commit()
                conn.close()
                if self.on_done:
                    self.on_done(name)
        except Exception as e:
            if self.on_error:
                self.on_error(str(e))

    def _hook(self, d):
        if not self.on_progress:
            return
        status = d.get("status", "")
        if status == "downloading":
            self.on_progress(
                d.get("_percent_str", "0%").strip(),
                d.get("_speed_str", "").strip(),
                d.get("_eta_str", "").strip()
            )
        elif status == "finished":
            self.on_progress("100%", "", "00:00")
