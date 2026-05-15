"""YTMusic Terminal  —  Professional Sidebar TUI  v4"""
from __future__ import annotations

import json, random, threading, time
from pathlib import Path
from typing import ClassVar

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Container, Horizontal, Vertical, ScrollableContainer
from textual.screen import ModalScreen
from textual.widgets import (
    Button, DataTable, Header, Input, Label,
    Static, ContentSwitcher,
)
from textual.reactive import reactive
from textual import events, on

from core.player import MPVPlayer
from core.queue_manager import QueueManager, Track
from core.settings import settings
from core import database as db
from core.search import search as yt_search, fmt_duration
from core.downloader import Downloader
from core.equalizer import (
    EQ_FREQS, save_eq_preset, delete_eq_preset,
    get_eq_presets, get_eq_preset, get_default_gains,
    apply_preset, get_default_preset,
)
player = MPVPlayer()
queue  = QueueManager()

# ─── Navigation map ──────────────────────────────────────────────────────────
#   (key, content-switcher-id, sidebar-label)
NAV_VIEWS: list = [
    ("search",    "view-search",    "  Search"),
    ("library",   "view-library",   "  Library"),
    ("playlist",  "view-playlist",  "  Playlists"),
    ("queue",     "view-queue",     "  Queue"),
    ("history",   "view-history",   "  History"),
    ("downloads", "view-downloads", "  Downloads"),
    None,                               # divider row
    ("settings",  "view-settings",  "  Settings"),
    ("eq",        "view-eq",        "≋  Equalizer"),
]
REPEAT_ICON = {"off": "  ", "one": "⟳¹", "all": "⟳∞"}

HINTS: dict[str, str] = {
    "search":
        " ↑↓ navigate   Enter play   [2] download   [3] queue   [4] playlist"
        "   Tab focus   / search   +/- vol   q quit",
    "library":
        " ↑↓ navigate   Enter play   [2] download   [3] queue   [4] playlist"
        "   Tab focus   q quit",
    "playlist":
        " ↑↓ navigate   Enter play   [3] queue   [4] add-to-playlist"
        "   Tab focus   q quit",
    "queue":
        " ↑↓ navigate   Enter play   [d] remove   [c] clear-all"
        "   Tab focus   q quit",
    "history":
        " ↑↓ navigate   Tab focus   q quit",
    "downloads":
        " ↑↓ navigate   Enter play-local   [2] delete-file   ⟳ refresh"
        "   quality set in Settings   q quit",
    "settings":
        " j/k navigate   +/- change value   Enter save"
        "   Tab focus   q quit",
    "eq":
        " j/k select band   +/- gain   [e] edit   Enter save"
        "   [a] apply   [p] preset   [n] new   [d] del   [x] bypass",
}

# ─── CSS ─────────────────────────────────────────────────────────────────────

CSS = r"""
/* ── Base ── */
Screen { background: #1a1b26; color: #a9b1d6; }
Header {
    background: #16161e; color: #7aa2f7;
    border-bottom: solid #3b4261; height: 2;
}

/* ── Main layout ── */
#main-layout { height: 1fr; }

/* ── Top navigation bar ── */
#top-nav {
    height: 3;
    background: #16161e;
    border-bottom: solid #3b4261;
    padding: 0 1;
    align: left middle;
}
#nav-logo {
    color: #7aa2f7;
    text-style: bold;
    width: 12;
    content-align: center middle;
    height: 1;
    border-right: solid #3b4261;
    margin-right: 1;
    padding-right: 1;
}
.nav-tab {
    background: transparent;
    border: none;
    color: #565f89;
    height: 1;
    min-width: 12;
    margin: 0;
    padding: 0 1;
}
.nav-tab:hover    { background: #1f2335; color: #c0caf5; }
.nav-tab.active   { background: #2a2d3e; color: #7aa2f7; text-style: bold; }
.nav-divider      { color: #3b4261; width: 3; content-align: center middle; height: 1; }
#np-strip {
    width: 1fr;
    content-align: right middle;
    height: 1;
    color: #565f89;
    padding-right: 2;
}

/* ── Content area ── */
ContentSwitcher { height: 1fr; background: #1a1b26; }
.view-root      { height: 1fr; background: #1a1b26; }

/* ── Panel header ── */
.panel-hdr {
    height: 2;
    background: #1f2335;
    border-bottom: solid #3b4261;
    color: #7aa2f7;
    text-style: bold;
    padding: 0 2;
    content-align: left middle;
}

/* ── Input ── */
Input {
    background: #24283b;
    border: solid #3b4261;
    color: #c0caf5;
    height: 3;
}
Input:focus { border: solid #7aa2f7; }

/* ── DataTable ── */
DataTable                         { background: #1a1b26; border: none; height: 1fr; }
DataTable > .datatable--header    { background: #1f2335; color: #7aa2f7; text-style: bold; }
DataTable > .datatable--cursor    { background: #3b4261; color: #c0caf5; }
DataTable > .datatable--hover     { background: #1f2335; }

/* ── Buttons ── */
Button {
    background: #3b4261; border: none;
    color: #a9b1d6; height: 1; min-width: 10; margin-right: 1;
}
Button:hover { background: #7aa2f7; color: #1a1b26; }

/* ── View-specific spacing ── */
#search-input-box { height: 5; padding: 1 2; }
#search-table-box { height: 1fr; padding: 0 2 1 2; }
#lib-bar          { height: 3; padding: 1 2 0 2; }
#lib-table        { height: 1fr; padding: 0 2 1 2; }
#pl-new           { height: 3; padding: 1 1 0 1; }
#pl-split         { height: 1fr; }
#pl-left          { width: 26; border-right: solid #3b4261; }
#pl-right         { width: 1fr; }
#queue-bar        { height: 3; padding: 1 2 0 2; }
#queue-table      { height: 1fr; padding: 0 2 1 2; }
#hist-bar         { height: 3; padding: 1 2 0 2; }
#hist-table       { height: 1fr; padding: 0 2 1 2; }
#dl-bar           { height: 3; padding: 1 2 0 2; }
#dl-quality-label { height: 1; padding: 0 0; color: #a9b1d6; }
#dl-progress-label{ height: 1; padding: 0 2; color: #e0af68; }
#dl-table         { height: 1fr; padding: 0 2 1 2; }
#settings-hint    { height: 1; padding: 0 2; color: #565f89; margin-top: 1; }
#settings-status  { height: 1; padding: 0 2; color: #9ece6a; }
#settings-scroll  { height: 1fr; overflow-y: auto; }
#settings-display { height: auto; padding: 0 1; }
#eq-hint          { height: 1; padding: 0 2; color: #565f89; margin-top: 1; }
#eq-status        { height: 1; padding: 0 2; color: #9ece6a; }
#eq-scroll        { height: 1fr; overflow-y: auto; }
#eq-display       { height: auto; padding: 0 1; }

/* ── Player bar (Android-style centered) ── */
#player-bar {
    dock: bottom;
    height: 8;
    background: #16161e;
    border-top: tall #3b4261;
    align: center middle;
}
#player-inner   { width: 1fr; height: 1fr; align: center middle; }
#player-track   { height: 1; color: #c0caf5; text-style: bold; content-align: center middle; width: 1fr; }
#player-artist  { height: 1; color: #565f89; content-align: center middle; width: 1fr; }
#player-prog    { height: 1; color: #7aa2f7; content-align: center middle; width: 1fr; }
#player-time    { height: 1; color: #565f89; content-align: center middle; width: 1fr; }
#player-buttons { height: 1; color: #e0af68; content-align: center middle; width: 1fr; }
#player-vol     { height: 1; color: #4a5080; content-align: center middle; width: 1fr; }
#player-dl      { height: 1; color: #565f89; content-align: center middle; width: 1fr; }
#player-keys    { height: 1; color: #3b4261; content-align: center middle; width: 1fr; }

/* ── Status bar ── */
#status-bar {
    dock: bottom;
    height: 1;
    background: #1f2335;
    color: #565f89;
    padding: 0 2;
    content-align: left middle;
    border-top: solid #3b4261;
}

/* ── Modal ── */
#modal-dialog {
    background: #1f2335;
    border: double #7aa2f7;
    padding: 1 2;
    width: 44;
    height: auto;
    align: center middle;
}
#modal-dialog Label { color: #c0caf5; margin-bottom: 1; }
.modal-btn { width: 1fr; height: 1; background: #3b4261; border: none; margin-bottom: 0; }
.modal-btn:hover { background: #7aa2f7; color: #1a1b26; }
"""

# ─── Helpers ─────────────────────────────────────────────────────────────────

def _flash_clear(fn, delay: float = 2.5):
    def _run():
        time.sleep(delay)
        try:
            fn()
        except Exception:
            pass
    threading.Thread(target=_run, daemon=True).start()


def _queue_snapshot() -> tuple[list[Track], int]:
    """Thread-safe snapshot of the current queue."""
    with queue._lock:
        return list(queue._queue), queue._idx


# ─── Modal ───────────────────────────────────────────────────────────────────

class AddToPlaylistModal(ModalScreen):
    BINDINGS = [Binding("escape", "dismiss")]

    def __init__(self, track: dict):
        super().__init__()
        self.track = track

    def compose(self) -> ComposeResult:
        playlists = db.get_playlists()
        with Container(id="modal-dialog"):
            yield Label(
                f"[bold]Add to Playlist[/bold]\n"
                f"[dim]{self.track.get('title', '')[:38]}[/dim]"
            )
            if not playlists:
                yield Label("[dim]No playlists yet — create one in Playlists view[/dim]")
            else:
                for pl in playlists:
                    yield Button(pl["name"], id=f"pl-{pl['id']}", classes="modal-btn")
            yield Button("✕  Cancel", id="btn-cancel", classes="modal-btn")

    @on(Button.Pressed)
    def pick(self, event: Button.Pressed):
        bid = str(event.button.id)
        if bid.startswith("pl-"):
            self.app.notify("Added to playlist")
        self.dismiss()


# ─── Player Bar (Android-style centered) ─────────────────────────────────────

class PlayerBar(Vertical):
    download_msg = reactive("")
    vol_flash    = reactive("")

    def compose(self) -> ComposeResult:
        with Vertical(id="player-inner"):
            yield Label("", id="player-track")
            yield Label("", id="player-artist")
            yield Label("", id="player-prog")
            yield Label("", id="player-time")
            yield Label("", id="player-buttons")
            yield Label("", id="player-vol")
            yield Label("", id="player-dl")
            yield Label("", id="player-keys")

    def on_mount(self):
        self.set_interval(1, self._refresh)

    def _refresh(self):
        app: YTMusicApp = self.app  # type: ignore
        pos    = player.get_time_pos()
        dur    = player.get_duration()
        paused = player.is_paused()
        vol    = player.get_volume()
        cur    = queue.current

        # ── Track title (centered)
        if cur:
            title  = cur.title[:50] + "…" if len(cur.title) > 50 else cur.title
            artist = cur.artist[:40] + "…" if len(cur.artist) > 40 else cur.artist
        else:
            title  = "♪   Nothing playing"
            artist = ""
        self.query_one("#player-track",  Label).update(f"[bold #c0caf5]{title}[/]")
        self.query_one("#player-artist", Label).update(f"[dim]{artist}[/]" if artist else "")

        # ── Progress bar (centered, wide)
        BAR_W = 52
        if dur > 0:
            filled = int((pos / dur) * BAR_W)
            bar    = "[#7aa2f7]" + "━" * filled + "[/][#3b4261]" + "─" * (BAR_W - filled) + "[/]"
        else:
            bar    = "[#3b4261]" + "─" * BAR_W + "[/]"
        self.query_one("#player-prog",  Label).update(bar)
        self.query_one("#player-time",  Label).update(
            f"[dim]{fmt_duration(int(pos))}[/]  [dim]/[/]  [dim]{fmt_duration(int(dur))}[/]"
        )

        # ── Playback buttons (centered, Android-style)
        repeat_ic = REPEAT_ICON.get(app._repeat, "  ")
        shuf_ic   = "[bold #7aa2f7]⇄[/]" if app._shuffle else "[dim]⇄[/]"
        if paused:
            play_btn = "[bold #7aa2f7]  ▶  [/]"
        else:
            play_btn = "[bold #e0af68]  ⏸  [/]"
        self.query_one("#player-buttons", Label).update(
            f"[dim]⏮[/]   {play_btn}   [dim]⏭[/]      {repeat_ic}  {shuf_ic}"
        )

        # ── Volume bar
        if self.vol_flash:
            vol_txt = self.vol_flash
        else:
            vbar    = "[#7aa2f7]" + "█" * (vol // 10) + "[/][#3b4261]" + "░" * (10 - vol // 10) + "[/]"
            vol_txt = f"[dim]vol[/] {vbar} [dim]{vol}%[/]"
        self.query_one("#player-vol", Label).update(vol_txt)

        # ── Download progress
        dm = self.download_msg
        self.query_one("#player-dl", Label).update(f"[dim]↓ {dm}[/]" if dm else "")

        # ── Key hints
        self.query_one("#player-keys", Label).update(
            "[dim][1] play  [2] dl  [3] queue  [4] playlist"
            "  [spc] pause  [n] next  [b] prev  [r] repeat  [z] shuffle[/]"
        )

    def update_thumbnail(self, track: Track):
        pass  # album art removed


# ─── Status Bar ──────────────────────────────────────────────────────────────

class StatusBar(Static):
    active_view = reactive("search")

    def render(self) -> str:
        return HINTS.get(self.active_view, "")


# ─── Views ───────────────────────────────────────────────────────────────────

class SearchView(Container):
    DEFAULT_CSS = "SearchView { height: 1fr; }"
    _results: list[dict] = []

    def compose(self) -> ComposeResult:
        yield Static("  Search YouTube Music", classes="panel-hdr")
        with Container(id="search-input-box"):
            yield Input(placeholder="  Type a query and press Enter…", id="search-input")
        with Container(id="search-table-box"):
            yield DataTable(id="search-dt", cursor_type="row", show_header=True)

    def on_mount(self):
        self.query_one("#search-dt", DataTable).add_columns(
            " #", "Title", "Artist", "Dur", "Views"
        )

    def on_key(self, event: events.Key):
        # Esc in search box → jump to results
        if event.key == "escape":
            inp = self.query_one("#search-input", Input)
            if inp.has_focus:
                self.query_one("#search-dt", DataTable).focus()
                event.stop()

    @on(Input.Submitted, "#search-input")
    def do_search(self, event: Input.Submitted):
        q = event.value.strip()
        if not q:
            return
        t = self.query_one("#search-dt", DataTable)
        t.clear()
        t.add_row("", "[dim]Searching…[/dim]", "", "", "")
        threading.Thread(target=self._bg, args=(q,), daemon=True).start()

    def _bg(self, query: str):
        try:
            results = yt_search(query, settings.get("max_search_results", 10))
        except Exception as e:
            results = []
            self.app.call_from_thread(
                self.app.notify, f"Search error: {e}", severity="error"
            )
        self.app.call_from_thread(self._show, results)

    def _show(self, results: list[dict]):
        self._results = results
        t = self.query_one("#search-dt", DataTable)
        t.clear()
        for i, r in enumerate(results, 1):
            t.add_row(f" {i}", r["title"], r["artist"], r["duration_fmt"], r["view_fmt"])
        if results:
            t.focus()

    @on(DataTable.RowHighlighted, "#search-dt")
    def on_highlighted(self, event: DataTable.RowHighlighted):
        idx = event.cursor_row
        if 0 <= idx < len(self._results):
            self.app.set_selected(self._results[idx], "search")

    @on(DataTable.RowSelected, "#search-dt")
    def on_row_enter(self, event: DataTable.RowSelected):
        idx = event.cursor_row
        if 0 <= idx < len(self._results):
            self.app.set_selected(self._results[idx], "search")
            self.app.action_act1()   # Enter = play


class LibraryView(Container):
    DEFAULT_CSS = "LibraryView { height: 1fr; }"
    _tracks: list[dict] = []

    def compose(self) -> ComposeResult:
        yield Static("  Local Library", classes="panel-hdr")
        with Container(id="lib-bar"):
            yield Button("⟳  Refresh", id="btn-refresh-lib")
        with Container(id="lib-table"):
            yield DataTable(id="lib-dt", cursor_type="row", show_header=True)

    def on_mount(self):
        self.query_one("#lib-dt", DataTable).add_columns("Title", "Artist", "Duration")
        self._load()

    def _load(self):
        from core.library import scan_async
        scan_async(on_done=lambda t: self.app.call_from_thread(self._show, t))

    def _show(self, tracks: list[dict]):
        self._tracks = tracks
        t = self.query_one("#lib-dt", DataTable)
        t.clear()
        for r in tracks:
            t.add_row(r["title"], r["artist"], r["duration_fmt"])

    @on(Button.Pressed, "#btn-refresh-lib")
    def do_refresh(self): self._load()

    @on(DataTable.RowHighlighted, "#lib-dt")
    def on_highlighted(self, event: DataTable.RowHighlighted):
        idx = event.cursor_row
        if 0 <= idx < len(self._tracks):
            self.app.set_selected(self._tracks[idx], "library")

    @on(DataTable.RowSelected, "#lib-dt")
    def on_row_enter(self, event: DataTable.RowSelected):
        idx = event.cursor_row
        if 0 <= idx < len(self._tracks):
            self.app.set_selected(self._tracks[idx], "library")
            self.app.action_act1()


class PlaylistView(Container):
    DEFAULT_CSS = "PlaylistView { height: 1fr; }"
    _playlists: list[dict] = []
    _pl_tracks: list[dict] = []

    def compose(self) -> ComposeResult:
        yield Static("  Playlists", classes="panel-hdr")
        with Horizontal(id="pl-new"):
            yield Input(placeholder="  New playlist name…", id="pl-name-input")
            yield Button("＋  Create", id="btn-create-pl")
        with Horizontal(id="pl-split"):
            with Vertical(id="pl-left"):
                yield DataTable(id="pl-list-dt", cursor_type="row", show_header=True)
            with Vertical(id="pl-right"):
                yield DataTable(id="pl-tracks-dt", cursor_type="row", show_header=True)

    def on_mount(self):
        self.query_one("#pl-list-dt", DataTable).add_columns("Playlist", "Tracks")
        self.query_one("#pl-tracks-dt", DataTable).add_columns("Title", "Artist")
        self._load()

    def _load(self):
        self._playlists = db.get_playlists()
        t = self.query_one("#pl-list-dt", DataTable)
        t.clear()
        for pl in self._playlists:
            t.add_row(pl["name"], "—")

    @on(Button.Pressed, "#btn-create-pl")
    def create(self):
        name = self.query_one("#pl-name-input", Input).value.strip()
        if not name:
            return
        db.create_playlist(name)
        self.query_one("#pl-name-input", Input).clear()
        self._load()

    @on(DataTable.RowHighlighted, "#pl-tracks-dt")
    def on_highlighted(self, event: DataTable.RowHighlighted):
        idx = event.cursor_row
        if 0 <= idx < len(self._pl_tracks):
            self.app.set_selected(self._pl_tracks[idx], "playlist")

    @on(DataTable.RowSelected, "#pl-tracks-dt")
    def on_row_enter(self, event: DataTable.RowSelected):
        idx = event.cursor_row
        if 0 <= idx < len(self._pl_tracks):
            self.app.set_selected(self._pl_tracks[idx], "playlist")
            self.app.action_act1()


class QueueView(Container):
    """Live view of the current playback queue."""
    DEFAULT_CSS = "QueueView { height: 1fr; }"
    _snapshot: list[Track] = []
    _snap_idx: int = -1

    def compose(self) -> ComposeResult:
        yield Static("  Playback Queue", classes="panel-hdr")
        with Container(id="queue-bar"):
            yield Button("⟳  Refresh", id="btn-refresh-queue")
            yield Button("✕  Clear All", id="btn-clear-queue")
        with Container(id="queue-table"):
            yield DataTable(id="queue-dt", cursor_type="row", show_header=True)

    def on_mount(self):
        self.query_one("#queue-dt", DataTable).add_columns(
            " ", "Title", "Artist", "Duration"
        )
        self._draw()
        self.set_interval(3, self._draw)

    def _draw(self):
        tracks, idx = _queue_snapshot()
        self._snapshot = tracks
        self._snap_idx = idx
        t = self.query_one("#queue-dt", DataTable)
        t.clear()
        for i, tr in enumerate(tracks):
            icon = "[bold #7aa2f7]▶[/]" if i == idx else " "
            title = (
                f"[bold #9ece6a]{tr.title}[/]" if i == idx else tr.title
            )
            t.add_row(icon, title, tr.artist, tr.duration_fmt or "—")
        # Keep cursor on current track
        if 0 <= idx < len(tracks):
            t.move_cursor(row=idx)

    def on_key(self, event: events.Key):
        if event.key == "d":
            t = self.query_one("#queue-dt", DataTable)
            row = t.cursor_row
            with queue._lock:
                if 0 <= row < len(queue._queue):
                    queue._queue.pop(row)
                    if queue._idx >= row and queue._idx > 0:
                        queue._idx -= 1
            self._draw()
            self.app.notify("Removed from queue")
            event.stop()
        elif event.key == "c":
            queue.clear()
            self._draw()
            self.app.notify("Queue cleared")
            event.stop()

    @on(Button.Pressed, "#btn-refresh-queue")
    def do_refresh(self): self._draw()

    @on(Button.Pressed, "#btn-clear-queue")
    def do_clear(self):
        queue.clear()
        self._draw()
        self.app.notify("Queue cleared")

    @on(DataTable.RowHighlighted, "#queue-dt")
    def on_highlighted(self, event: DataTable.RowHighlighted):
        idx = event.cursor_row
        if 0 <= idx < len(self._snapshot):
            tr = self._snapshot[idx]
            self.app.set_selected({
                "youtube_id": tr.youtube_id,
                "title": tr.title,
                "artist": tr.artist,
                "duration": tr.duration,
                "duration_fmt": tr.duration_fmt,
                "local_path": tr.local_path,
                "url": tr.url,
            }, "queue")

    @on(DataTable.RowSelected, "#queue-dt")
    def on_row_enter(self, event: DataTable.RowSelected):
        """Enter on a queue item — jump playback to that track."""
        row = event.cursor_row
        if 0 <= row < len(self._snapshot):
            tr = self._snapshot[row]
            with queue._lock:
                queue._idx = row
            url = tr.local_path if tr.local_path else tr.url
            if url:
                player.play(url)
                self.app.notify(f"▶  {tr.title}")
                try:
                    self.app.query_one("#player-bar", PlayerBar).update_thumbnail(tr)
                except Exception:
                    pass
            self._draw()


class HistoryView(Container):
    DEFAULT_CSS = "HistoryView { height: 1fr; }"

    def compose(self) -> ComposeResult:
        yield Static("  Play History", classes="panel-hdr")
        with Container(id="hist-bar"):
            yield Button("✕  Clear", id="btn-clear-hist")
        with Container(id="hist-table"):
            yield DataTable(id="hist-dt", cursor_type="row", show_header=True)

    def on_mount(self):
        self.query_one("#hist-dt", DataTable).add_columns("Title", "Played At")
        self._load()

    def _load(self):
        rows = db.get_history(50)
        t = self.query_one("#hist-dt", DataTable)
        t.clear()
        for r in rows:
            t.add_row(r["title"], str(r["played_at"])[:16])

    @on(Button.Pressed, "#btn-clear-hist")
    def do_clear(self):
        conn = db.get_conn()
        conn.execute("DELETE FROM history")
        conn.commit()
        conn.close()
        self._load()
        self.app.notify("History cleared")


class DownloadView(Container):
    DEFAULT_CSS = "DownloadView { height: 1fr; }"
    _downloads: list[dict] = []
    dl_progress = reactive("")

    def compose(self) -> ComposeResult:
        yield Static("  Downloads", classes="panel-hdr")
        with Container(id="dl-bar"):
            yield Button("⟳  Refresh", id="btn-refresh-dl")
            yield Label("", id="dl-quality-label")
        yield Label("", id="dl-progress-label")
        with Container(id="dl-table"):
            yield DataTable(id="dl-dt", cursor_type="row", show_header=True)

    def on_mount(self):
        self.query_one("#dl-dt", DataTable).add_columns(
            "Title", "Quality", "Size (MB)", "Downloaded At"
        )
        self._update_quality_label()
        self._load()

    def _update_quality_label(self):
        q = settings.quality
        col = {"128": "#565f89", "320": "#7aa2f7", "flac": "#9ece6a"}.get(q, "#a9b1d6")
        try:
            self.query_one("#dl-quality-label", Label).update(
                f"  [dim]Quality:[/]  [bold {col}]{q.upper()}[/]"
                f"  [dim]─[/]  [dim][2] download selected  [Del/2] delete  [Enter] play[/]"
            )
        except Exception:
            pass

    def watch_dl_progress(self, val: str):
        try:
            lbl = self.query_one("#dl-progress-label", Label)
            if val:
                lbl.update(f"  [bold #e0af68]↓[/] {val}")
            else:
                lbl.update("")
        except Exception:
            pass

    def _load(self):
        rows = db.get_downloads(50)
        self._downloads = list(rows)
        t = self.query_one("#dl-dt", DataTable)
        t.clear()
        for r in rows:
            t.add_row(
                r["title"], r["quality"],
                str(r.get("file_size_mb", "—")),
                str(r["downloaded_at"])[:16],
            )

    @on(Button.Pressed, "#btn-refresh-dl")
    def do_refresh(self):
        self._update_quality_label()
        self._load()

    @on(DataTable.RowHighlighted, "#dl-dt")
    def on_highlighted(self, event: DataTable.RowHighlighted):
        idx = event.cursor_row
        if 0 <= idx < len(self._downloads):
            self.app.set_selected(self._downloads[idx], "downloads")

    @on(DataTable.RowSelected, "#dl-dt")
    def on_row_enter(self, event: DataTable.RowSelected):
        idx = event.cursor_row
        if 0 <= idx < len(self._downloads):
            self.app.set_selected(self._downloads[idx], "downloads")
            self.app.action_act1()


class SettingsView(Container):
    can_focus = True
    DEFAULT_CSS = "SettingsView { height: 1fr; }"
    _opts = [
        ("Quality",       ["128", "320", "flac"],                            "default_quality"),
        ("Theme",         ["tokyo-night", "dracula", "nord", "catppuccin"],  "theme"),
        ("Auto Lyrics",   ["off", "on"],                                     "auto_lyrics"),
        ("SponsorBlock",  ["off", "on"],                                     "sponsorblock"),
        ("EQ Auto-Apply", ["off", "on"],                                     "eq_auto_apply"),
    ]

    def compose(self) -> ComposeResult:
        yield Static("  Settings", classes="panel-hdr")
        yield Label("[j/k] navigate   [+/-] change   [Enter] save", id="settings-hint")
        yield Label("", id="settings-status")
        with ScrollableContainer(id="settings-scroll"):
            yield Static("", id="settings-display")

    def on_mount(self):
        self._sel = 0
        self._draw()
        self.focus()

    def _norm(self, key: str) -> str:
        v = settings.get(key)
        if key in ("auto_lyrics", "sponsorblock", "eq_auto_apply"):
            if isinstance(v, bool): return "on" if v else "off"
            if isinstance(v, int):  return "on" if v else "off"
            if isinstance(v, str):  return "on" if v.lower() in ("true","1","on","yes") else "off"
            return "off"
        return str(v) if v is not None else ""

    def _draw(self):
        W = 54
        lines = [f"\n  ╔{'═' * W}╗"]
        for i, (label, choices, key) in enumerate(self._opts):
            cur  = self._norm(key)
            sel  = i == self._sel
            mark = "  ║  [bold #7aa2f7]▶[/]  " if sel else "  ║     "
            lc   = "[bold #7aa2f7]" if sel else "[#565f89]"
            opts = "  /  ".join(
                f"[bold #9ece6a]{c}[/]" if c == cur else f"[dim]{c}[/dim]"
                for c in choices
            )
            lines.append(f"{mark}{lc}{label:<18}[/]  {opts}")
        lines.append(f"  ╚{'═' * W}╝")
        self.query_one("#settings-display", Static).update("\n".join(lines))

    def _flash(self, msg: str):
        lbl = self.query_one("#settings-status", Label)
        lbl.update(f"  [bold #9ece6a]✓[/]  {msg}")
        _flash_clear(lambda: lbl.update(""))

    def on_key(self, event: events.Key):
        k = event.key
        if k == "j":
            self._sel = (self._sel + 1) % len(self._opts); self._draw(); event.stop()
        elif k == "k":
            self._sel = (self._sel - 1) % len(self._opts); self._draw(); event.stop()
        elif k in ("plus", "equal", "+"):
            _, choices, key = self._opts[self._sel]
            cur = self._norm(key); idx = choices.index(cur) if cur in choices else 0
            nv  = choices[(idx + 1) % len(choices)]
            settings.set(key, (nv == "on") if key in ("auto_lyrics","sponsorblock","eq_auto_apply") else nv)
            self._draw(); event.stop()
        elif k in ("minus", "-"):
            _, choices, key = self._opts[self._sel]
            cur = self._norm(key); idx = choices.index(cur) if cur in choices else 0
            nv  = choices[(idx - 1) % len(choices)]
            settings.set(key, (nv == "on") if key in ("auto_lyrics","sponsorblock","eq_auto_apply") else nv)
            self._draw(); event.stop()
        elif k == "enter":
            self._flash("Settings saved"); event.stop()
        elif k == "tab":
            pass  # let Tab bubble up to app for focus toggling


class EQView(Container):
    can_focus = True
    DEFAULT_CSS = "EQView { height: 1fr; }"

    def compose(self) -> ComposeResult:
        yield Static("  32-Band Equalizer", classes="panel-hdr")
        yield Label(
            "[j/k] select   [+/-] gain   [e] edit   [Enter] save"
            "   [a] apply   [p] preset   [n] new   [d] del   [x] bypass",
            id="eq-hint",
        )
        yield Label("", id="eq-status")
        with ScrollableContainer(id="eq-scroll"):
            yield Static("", id="eq-display")

    def on_mount(self):
        self._gains: list[float] = get_default_gains()
        self._sel = 0
        self._edit = False
        self._eval = ""
        self._preset = ""
        self._presets: list[str] = []
        self._load_presets()
        default = get_default_preset()
        if default:
            self._apply_preset(default)
        else:
            save_eq_preset("flat", list(self._gains), is_default=True)
            self._load_presets()
        self._draw()
        self.focus()

    def _load_presets(self):
        self._presets = [p["name"] for p in get_eq_presets()]

    def _apply_preset(self, preset: dict):
        raw = json.loads(preset["gains"]) if isinstance(preset["gains"], str) else preset["gains"]
        self._gains  = [round(float(g), 1) for g in raw]
        self._preset = preset["name"]

    def _fmt_freq(self, f: float) -> str:
        return f"{f/1000:.0f}k" if f >= 1000 else f"{f:.0f}"

    def _cell(self, gain: float, row: int, rows: int) -> str:
        mid = rows // 2
        if row == mid: return "┃"
        if gain > 0:
            h = max(1, int((gain / 20.0) * mid))
            if mid - h <= row < mid: return "█"
        elif gain < 0:
            h = max(1, int((abs(gain) / 20.0) * mid))
            if mid < row <= mid + h: return "█"
        return "·"

    def _draw(self):
        BROW, CW, BH = 16, 7, 7
        DIV = "  " + "─" * (2 + BROW * CW)
        lines = [
            DIV,
            f"  preset: [bold #7aa2f7]{self._preset or 'unsaved'}[/]",
            DIV,
        ]
        for rs in (0, 16):
            for br in range(BH):
                parts = ["  "]
                for i in range(rs, min(rs + BROW, 32)):
                    ch = self._cell(self._gains[i], br, BH)
                    if i == self._sel and ch == "·": ch = "░"
                    col = ("#7aa2f7" if i == self._sel
                           else "#9ece6a" if self._gains[i] > 0
                           else "#f7768e" if self._gains[i] < 0
                           else "#3b4261")
                    parts.append(f"[{col}]{ch:^{CW}}[/]")
                lines.append("".join(parts))
            parts = ["  "]
            for i in range(rs, min(rs + BROW, 32)):
                freq   = self._fmt_freq(EQ_FREQS[i])
                marker = "[bold #7aa2f7]▶[/]" if i == self._sel else " "
                parts.append(f"{marker}{freq:^{CW - 1}}")
            lines.append("".join(parts))
            parts = ["  "]
            for i in range(rs, min(rs + BROW, 32)):
                val = f"[{self._eval}]" if (i == self._sel and self._edit) else f"{self._gains[i]:+.0f}"
                col = "#7aa2f7" if i == self._sel else "#565f89"
                parts.append(f"[{col}]{val:^{CW}}[/]")
            lines.append("".join(parts))
            lines.append("")
        lines.append(DIV)
        if self._presets:
            lines.append("  [dim]presets:[/]  " + " [dim]|[/] ".join(self._presets[:8]))
        self.query_one("#eq-display", Static).update("\n".join(lines))

    def _status(self, msg: str):
        lbl = self.query_one("#eq-status", Label)
        lbl.update(f"  {msg}")
        _flash_clear(lambda: lbl.update(""), delay=3)

    def on_key(self, event: events.Key):
        k = event.key
        if self._edit:
            if k == "enter":
                try:
                    self._gains[self._sel] = round(max(-20.0, min(20.0, float(self._eval))), 1)
                    self._status(f"[#9ece6a]✓[/] {self._gains[self._sel]:+.1f} dB")
                except ValueError:
                    self._status("cancelled")
                self._edit = False; self._eval = ""
            elif k == "escape": self._edit = False; self._eval = ""
            elif k == "backspace": self._eval = self._eval[:-1]
            elif len(k) == 1 and (k.isdigit() or k in "-.+"): self._eval += k
            self._draw(); event.stop(); return

        handled = True
        if k == "j":
            self._sel = (self._sel + 1) % 32
        elif k == "k":
            self._sel = (self._sel - 1) % 32
        elif k in ("plus", "equal", "+"):
            self._gains[self._sel] = round(min(20.0, self._gains[self._sel] + 1.0), 1)
        elif k in ("minus", "-"):
            self._gains[self._sel] = round(max(-20.0, self._gains[self._sel] - 1.0), 1)
        elif k == "e":
            self._edit = True; self._eval = str(self._gains[self._sel])
        elif k == "enter":
            name = self._preset or "custom"
            if save_eq_preset(name, list(self._gains)):
                self._load_presets(); self._status(f"[#9ece6a]✓[/] saved: {name}")
        elif k == "a":
            name = self._preset or "temp"
            save_eq_preset(name, list(self._gains))
            ok = apply_preset(name)
            self._status(f"[#9ece6a]✓[/] applied" if ok else "[#f7768e]✗[/] easyeffects not found")
        elif k == "p":
            if not self._presets:
                self._status("no presets saved")
            else:
                i    = self._presets.index(self._preset) if self._preset in self._presets else -1
                name = self._presets[(i + 1) % len(self._presets)]
                p    = get_eq_preset(name)
                if p: self._apply_preset(p); self._status(f"loaded: {name}")
        elif k == "n":
            self._gains = get_default_gains(); self._preset = ""; self._sel = 0
            self._status("new flat preset")
        elif k == "d":
            if not self._preset: self._status("no preset selected")
            elif delete_eq_preset(self._preset):
                self._load_presets(); self._status(f"deleted: {self._preset}"); self._preset = ""
            else: self._status("[#f7768e]✗[/] delete failed")
        elif k == "x":
            ok = apply_preset("flat")
            self._status("[#9ece6a]✓[/] bypassed" if ok else "[#f7768e]✗[/] easyeffects not found")
        elif k == "tab":
            handled = False  # let Tab bubble for focus toggle
        else:
            handled = False

        if handled:
            self._draw(); event.stop()


# ─── Main App ────────────────────────────────────────────────────────────────

class YTMusicApp(App):
    CSS       = CSS
    TITLE     = "YTMusic Terminal"
    SUB_TITLE = "v4"

    BINDINGS: ClassVar[list[Binding]] = [
        Binding("q",     "quit",           "Quit"),
        Binding("space", "toggle_pause",   "Pause/Resume"),
        Binding("n",     "next_track",     "Next"),
        Binding("b",     "prev_track",     "Prev"),
        Binding("s",     "stop_player",    "Stop",      show=False),
        Binding("r",     "toggle_repeat",  "Repeat",    show=False),
        Binding("z",     "toggle_shuffle", "Shuffle",   show=False),
        Binding("/",     "goto_search",    "Search",    show=False),
        Binding("1",     "act1",           "Play",      show=False),
        Binding("2",     "act2",           "Download",  show=False),
        Binding("3",     "act3",           "Queue",     show=False),
        Binding("4",     "act4",           "Playlist",  show=False),
    ]

    _repeat  = reactive("off")    # "off" | "one" | "all"
    _shuffle = reactive(False)

    def __init__(self):
        super().__init__()
        self._selected: dict | None = None
        self._active_view = "search"

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def on_mount(self):
        db.init_db()
        db.migrate_db()
        player.start()
        if not player._started:
            self.notify(
                "mpv not found — sudo apt/pacman/dnf install mpv",
                severity="error",
            )
        player.set_volume(settings.volume)
        player.on_end_file = self._on_track_end
        if settings.get("eq_auto_apply", True):
            self._auto_apply_eq()
        # Sidebar now-playing updater
        self.set_interval(2, self._update_np)

    def _auto_apply_eq(self):
        default = get_default_preset()
        if default:
            gains = (
                json.loads(default["gains"])
                if isinstance(default["gains"], str)
                else default["gains"]
            )
            save_eq_preset(default["name"], gains)
            apply_preset(default["name"])

    # ── Layout ────────────────────────────────────────────────────────────────

    def compose(self) -> ComposeResult:
        yield Header(show_clock=True)

        with Vertical(id="main-layout"):
            # ── Top nav bar
            with Horizontal(id="top-nav"):
                yield Static("♪ YTMusic", id="nav-logo")
                for item in NAV_VIEWS:
                    if item is None:
                        yield Static("│", classes="nav-divider")
                    else:
                        key, _, label = item
                        cls = "nav-tab active" if key == "search" else "nav-tab"
                        yield Button(label, id=f"nav-btn-{key}", classes=cls)
                yield Static("", id="np-strip")

            # ── Content
            with ContentSwitcher(initial="view-search"):
                yield SearchView(id="view-search",      classes="view-root")
                yield LibraryView(id="view-library",    classes="view-root")
                yield PlaylistView(id="view-playlist",  classes="view-root")
                yield QueueView(id="view-queue",        classes="view-root")
                yield HistoryView(id="view-history",    classes="view-root")
                yield DownloadView(id="view-downloads", classes="view-root")
                yield SettingsView(id="view-settings",  classes="view-root")
                yield EQView(id="view-eq",              classes="view-root")

        yield PlayerBar(id="player-bar")
        yield StatusBar("", id="status-bar")

    # ── Sidebar now-playing ───────────────────────────────────────────────────

    def _update_np(self):
        cur    = queue.current
        paused = player.is_paused()
        try:
            if cur:
                icon   = "‖" if not paused else "▶"
                title  = cur.title[:28] + "…" if len(cur.title) > 28 else cur.title
                artist = cur.artist[:20] + "…" if len(cur.artist) > 20 else cur.artist
                sep    = f"  [dim]·[/]  {artist}" if artist else ""
                self.query_one("#np-strip", Static).update(
                    f"[bold #7aa2f7]{icon}[/]  [bold #c0caf5]{title}[/]{sep}"
                )
            else:
                self.query_one("#np-strip", Static).update("[dim]♪  idle[/]")
        except Exception:
            pass

    # ── Sidebar navigation ────────────────────────────────────────────────────

    @on(Button.Pressed)
    def nav_button_pressed(self, event: Button.Pressed):
        btn_id = str(event.button.id or "")
        if not btn_id.startswith("nav-btn-"):
            return
        key = btn_id[len("nav-btn-"):]
        for item in NAV_VIEWS:
            if item and item[0] == key:
                self._switch_view(key, item[1])
                break

    def _switch_view(self, key: str, view_id: str | None = None):
        if view_id is None:
            for item in NAV_VIEWS:
                if item and item[0] == key:
                    view_id = item[1]
                    break
        if view_id is None:
            return
        self._active_view = key
        self.query_one(ContentSwitcher).current = view_id
        self.query_one("#status-bar", StatusBar).active_view = key
        # Highlight active nav button
        for item in NAV_VIEWS:
            if item is None:
                continue
            k, _, _ = item
            try:
                btn = self.query_one(f"#nav-btn-{k}")
                if k == key:
                    btn.add_class("active")
                else:
                    btn.remove_class("active")
            except Exception:
                pass
        self._focus_content(key)

    def _focus_content(self, key: str):
        focus_ids = {
            "search":    "#search-input",
            "library":   "#lib-dt",
            "playlist":  "#pl-list-dt",
            "queue":     "#queue-dt",
            "history":   "#hist-dt",
            "downloads": "#dl-dt",
            "settings":  "#view-settings",
            "eq":        "#view-eq",
        }
        target = focus_ids.get(key)
        if target:
            try:
                self.query_one(target).focus()
            except Exception:
                pass

    # ── Key routing ───────────────────────────────────────────────────────────

    def on_key(self, event: events.Key) -> None:
        if self._active_view in ("eq", "settings"):
            return

        if event.key in ("plus", "equal", "+"):
            self.action_vol_up(); event.stop()
        elif event.key in ("minus", "-"):
            self.action_vol_down(); event.stop()

    # ── Global actions ────────────────────────────────────────────────────────

    def action_goto_search(self):
        self._switch_view("search")

    def action_toggle_repeat(self):
        cycle = {"off": "one", "one": "all", "all": "off"}
        self._repeat = cycle.get(self._repeat, "off")
        self.notify(f"Repeat: {self._repeat}")

    def action_toggle_shuffle(self):
        self._shuffle = not self._shuffle
        self.notify(f"Shuffle: {'on' if self._shuffle else 'off'}")

    # ── Selection state ───────────────────────────────────────────────────────

    def set_selected(self, track: dict, view: str):
        self._selected    = track
        self._active_view = view

    # ── Playback ──────────────────────────────────────────────────────────────

    def play_track(self, track: dict):
        if not player._started:
            player.start()
            if not player._started:
                self.notify("mpv not running", severity="error")
                return
        t = Track(
            youtube_id=track["youtube_id"],
            title=track["title"],
            artist=track.get("artist", ""),
            duration=track.get("duration", 0),
            duration_fmt=track.get("duration_fmt", ""),
            url=track.get("url", f"https://www.youtube.com/watch?v={track['youtube_id']}"),
        )
        queue.add_next(t)
        queue.next()
        player.play(t.local_path if t.local_path else t.url)
        self.notify(f"▶  {t.title}")
        try:
            self.query_one("#player-bar", PlayerBar).update_thumbnail(t)
        except Exception:
            pass

    def play_local(self, track: dict):
        t = Track(
            youtube_id=track.get("youtube_id", ""),
            title=track["title"],
            artist=track.get("artist", ""),
            duration=track.get("duration", 0),
            local_path=track["local_path"],
        )
        queue.add_next(t)
        queue.next()
        player.play(t.local_path)
        self.notify(f"▶  {t.title}")

    def start_download(self, track: dict):
        try:
            bar = self.query_one("#player-bar", PlayerBar)
        except Exception:
            bar = None

        def _get_dl_view():
            try:
                return self.query_one("#view-downloads", DownloadView)
            except Exception:
                return None

        def _run():
            def done(path):
                self.call_from_thread(self.notify, f"✓ Downloaded: {Path(path).name}")
                if bar: self.call_from_thread(setattr, bar, "download_msg", "")
                # clear progress + auto-refresh DownloadView
                dv = _get_dl_view()
                if dv:
                    self.call_from_thread(setattr, dv, "dl_progress", "")
                    self.call_from_thread(dv._load)

            def err(msg):
                self.call_from_thread(
                    self.notify, f"Download failed: {msg}", severity="error"
                )
                if bar: self.call_from_thread(setattr, bar, "download_msg", "")
                dv = _get_dl_view()
                if dv: self.call_from_thread(setattr, dv, "dl_progress", "")

            def prog(pct, spd, eta):
                q   = settings.quality.upper()
                msg = f"[{q}]  {track['title'][:30]}  {pct}  {spd}  ETA {eta}"
                if bar: self.call_from_thread(setattr, bar, "download_msg", msg)
                dv = _get_dl_view()
                if dv: self.call_from_thread(setattr, dv, "dl_progress", msg)

            Downloader(
                quality=settings.quality,
                on_done=done, on_error=err, on_progress=prog,
            ).download(track["youtube_id"], track["title"], track.get("artist", ""))

        self.notify(f"↓ Starting download [{settings.quality.upper()}]: {track['title'][:40]}")
        threading.Thread(target=_run, daemon=True).start()

    def _on_track_end(self):
        if self._repeat == "one":
            cur = queue.current
            if cur:
                player.play(cur.local_path or cur.url)
            return
        if self._shuffle:
            with queue._lock:
                if len(queue._queue) > 1:
                    idx = random.choice(
                        [i for i in range(len(queue._queue)) if i != queue._idx]
                    )
                    queue._idx = idx
                    nxt = queue._queue[idx]
                else:
                    nxt = None
        else:
            nxt = queue.next()

        if nxt:
            player.play(nxt.local_path or nxt.url)
            try:
                self.query_one("#player-bar", PlayerBar).update_thumbnail(nxt)
            except Exception:
                pass
        elif self._repeat == "all":
            with queue._lock:
                if queue._queue:
                    queue._idx = 0
                    nxt = queue._queue[0]
            if nxt:
                player.play(nxt.local_path or nxt.url)

    # ── Player actions ────────────────────────────────────────────────────────

    def action_toggle_pause(self): player.pause()

    def action_next_track(self):
        nxt = queue.next()
        if nxt:
            player.play(nxt.local_path or nxt.url)
            try: self.query_one("#player-bar", PlayerBar).update_thumbnail(nxt)
            except: pass

    def action_prev_track(self):
        prv = queue.previous()
        if prv:
            player.play(prv.local_path or prv.url)
            try: self.query_one("#player-bar", PlayerBar).update_thumbnail(prv)
            except: pass

    def action_stop_player(self): player.stop()

    def action_vol_up(self):
        v = min(100, player.get_volume() + 5)
        player.set_volume(v)
        self._vol_flash(v, "↑")

    def action_vol_down(self):
        v = max(0, player.get_volume() - 5)
        player.set_volume(v)
        self._vol_flash(v, "↓")

    def _vol_flash(self, vol: int, arrow: str):
        try:
            bar    = self.query_one("#player-bar", PlayerBar)
            vbar   = "█" * (vol // 5) + "░" * (20 - vol // 5)
            bar.vol_flash = f"vol {arrow}  [{vbar}]  {vol}%"
            _flash_clear(lambda: setattr(bar, "vol_flash", ""))
        except Exception:
            pass

    # ── Track actions [1-4] ───────────────────────────────────────────────────

    def action_act1(self):
        if not self._selected: return
        view = self._active_view
        if view in ("search", "library", "playlist"):
            self.play_track(self._selected)
        elif view == "queue":
            pass  # handled inside QueueView.on_row_enter
        elif view == "downloads":
            lp = self._selected.get("local_path", "")
            if Path(lp).exists():
                self.play_local(self._selected | {"local_path": lp})
            else:
                self.notify("File not found on disk", severity="warning")

    def action_act2(self):
        if not self._selected: return
        view = self._active_view
        if view in ("search", "library", "playlist"):
            self.start_download(self._selected)
        elif view == "downloads":
            lp = self._selected.get("local_path", "")
            if Path(lp).exists():
                try:
                    Path(lp).unlink()
                    self.notify("File deleted")
                    self._selected = None
                except Exception as e:
                    self.notify(f"Delete error: {e}", severity="error")
            else:
                self.notify("File already missing", severity="warning")

    def action_act3(self):
        if not self._selected: return
        if self._active_view in ("search", "library", "playlist"):
            t = self._selected
            queue.add(Track(
                youtube_id=t["youtube_id"], title=t["title"],
                artist=t.get("artist", ""), duration=t.get("duration", 0),
                duration_fmt=t.get("duration_fmt", ""), url=t.get("url", ""),
            ))
            self.notify(f"Queued: {t['title']}")

    def action_act4(self):
        if not self._selected: return
        if self._active_view in ("search", "library", "playlist"):
            self.push_screen(AddToPlaylistModal(self._selected))

    def on_unmount(self):
        player.quit()
