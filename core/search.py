"""YouTube search via yt-dlp"""
import yt_dlp

YDL_OPTS = {"quiet": True, "no_warnings": True, "extract_flat": True}

def search(query: str, max_results: int = 10) -> list[dict]:
    results = []
    with yt_dlp.YoutubeDL(YDL_OPTS) as ydl:
        info = ydl.extract_info(f"ytsearch{max_results}:{query}", download=False)
        for entry in info.get("entries", []):
            if not entry:
                continue
            dur = entry.get("duration") or 0
            results.append({
                "youtube_id": entry.get("id", ""),
                "title": entry.get("title", "Unknown"),
                "artist": entry.get("uploader", ""),
                "duration": int(dur),
                "duration_fmt": fmt_duration(int(dur)),
                "view_count": entry.get("view_count") or 0,
                "view_fmt": fmt_views(entry.get("view_count") or 0),
                "url": f"https://www.youtube.com/watch?v={entry.get('id','')}",
            })
    return results

def fmt_duration(secs: int) -> str:
    m, s = divmod(secs, 60)
    h, m = divmod(m, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"

def fmt_views(n: int) -> str:
    if n >= 1_000_000_000: return f"{n/1e9:.1f}B"
    if n >= 1_000_000: return f"{n/1e6:.1f}M"
    if n >= 1_000: return f"{n/1e3:.0f}K"
    return str(n)
