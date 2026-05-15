# CYPHONIC v2.0 — HTML Frontend Music Player

> YouTube Music Player berbasis HTML/CSS frontend + FastAPI backend, dikemas sebagai AppImage Linux.

## Arsitektur

```
launcher.py          ← Entry point: start backend + buka pywebview window
├── core/server.py   ← FastAPI REST API + WebSocket (port 45678)
├── frontend.html    ← UI utama (Tailwind + vanilla JS)
└── core/
    ├── player.py    ← Audio backend (libmpv / subprocess mpv)
    ├── search.py    ← YouTube search via yt-dlp
    ├── downloader.py← Download audio
    ├── queue_manager.py
    ├── database.py  ← SQLite (history, downloads, playlists, EQ)
    ├── library.py   ← Scanner file lokal
    ├── equalizer.py ← 32-band EQ (EasyEffects integration)
    └── settings.py
```

## Instalasi & Menjalankan

### 1. Install dependensi
```bash
chmod +x install.sh
./install.sh
```

### 2. Jalankan dari source
```bash
python3 launcher.py
```

### 3. Build AppImage
```bash
chmod +x build_appimage.sh
./build_appimage.sh
# → CYPHONIC-x86_64.AppImage
```

### 4. Jalankan AppImage
```bash
./CYPHONIC-x86_64.AppImage
```

## Dependensi Sistem (Arch/CachyOS)
```
mpv              → audio playback
ffmpeg           → konversi audio
webkit2gtk-4.1   → pywebview rendering
python-gobject   → GTK bridge
```

## API Endpoints (FastAPI)

| Method | Path | Fungsi |
|--------|------|--------|
| GET | `/` | Serve frontend.html |
| WS | `/ws` | State broadcast real-time |
| GET | `/api/status` | State snapshot |
| POST | `/api/search` | Cari lagu YouTube |
| POST | `/api/play` | Putar / tambah antrian |
| POST | `/api/pause` | Toggle pause |
| POST | `/api/next` | Lagu berikutnya |
| POST | `/api/prev` | Lagu sebelumnya |
| POST | `/api/seek` | Seek posisi |
| POST | `/api/volume` | Set volume |
| GET/POST | `/api/queue` | Manajemen antrian |
| GET | `/api/library` | File audio lokal |
| GET | `/api/history` | Riwayat diputar |
| GET | `/api/downloads` | Daftar unduhan |
| POST | `/api/download` | Mulai download |
| GET/POST | `/api/eq/*` | Equalizer & preset |
| GET/POST | `/api/settings` | Konfigurasi |

## Keyboard Shortcuts

| Tombol | Fungsi |
|--------|--------|
| `Space` | Play/Pause |
| `→` | Lagu berikutnya |
| `←` | Lagu sebelumnya |
| `↑` | Volume +5 |
| `↓` | Volume -5 |

## Struktur File Project
```
cyphonic/
├── launcher.py         ← Main entry point
├── frontend.html       ← UI (single file)
├── cyphonic.spec       ← PyInstaller config
├── requirements.txt    ← Python deps
├── install.sh          ← Installer sistem
├── build_appimage.sh   ← Build script AppImage
├── config.json         ← Konfigurasi user
├── themes/             ← CSS themes (legacy)
└── core/
    ├── server.py       ← FastAPI backend ← BARU
    ├── player.py
    ├── search.py
    ├── downloader.py
    ├── queue_manager.py
    ├── database.py
    ├── library.py
    ├── equalizer.py
    ├── settings.py
    └── quick.py
```
