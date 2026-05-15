"""SQLite database layer"""
import sqlite3
from pathlib import Path
from core.paths import DATABASE, ensure_dirs

ensure_dirs()          # pastikan ~/.local/share/cyphonic/ ada sebelum connect
DB_PATH = DATABASE     # → ~/.local/share/cyphonic/cyphonic.db

def get_conn():
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

def init_db():
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS tracks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            youtube_id TEXT UNIQUE NOT NULL,
            title TEXT, artist TEXT, duration INTEGER DEFAULT 0,
            thumbnail_url TEXT, view_count INTEGER DEFAULT 0,
            local_path TEXT, play_count INTEGER DEFAULT 0,
            downloaded_at TIMESTAMP, last_played TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS playlists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            description TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS playlist_tracks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            playlist_id INTEGER REFERENCES playlists(id) ON DELETE CASCADE,
            track_id INTEGER REFERENCES tracks(id) ON DELETE CASCADE,
            position INTEGER DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            youtube_id TEXT, title TEXT,
            played_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS downloads (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            youtube_id TEXT, title TEXT, local_path TEXT,
            quality TEXT, file_size_mb REAL,
            downloaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS eq_presets (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT UNIQUE NOT NULL,
            gains TEXT NOT NULL DEFAULT '[0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0]',
            is_default INTEGER DEFAULT 0,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
    """)
    conn.commit()
    conn.close()

def migrate_db():
    conn = get_conn()
    row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='eq_presets'").fetchone()
    if not row:
        conn.execute("""
            CREATE TABLE eq_presets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                gains TEXT NOT NULL DEFAULT '[0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0]',
                is_default INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        conn.commit()
    conn.close()

def get_playlists() -> list:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM playlists ORDER BY name").fetchall()
    conn.close()
    return [dict(r) for r in rows]

def create_playlist(name: str) -> int | None:
    conn = get_conn()
    try:
        c = conn.execute("INSERT INTO playlists (name) VALUES (?)", (name,))
        conn.commit()
        return c.lastrowid
    except sqlite3.IntegrityError:
        return None
    finally:
        conn.close()

def get_history(limit=50) -> list:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM history ORDER BY played_at DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_downloads(limit=50) -> list:
    conn = get_conn()
    rows = conn.execute("SELECT * FROM downloads ORDER BY downloaded_at DESC LIMIT ?", (limit,)).fetchall()
    conn.close()
    return [dict(r) for r in rows]
