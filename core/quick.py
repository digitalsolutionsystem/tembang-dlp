"""Quick CLI mode"""
from rich.console import Console
from rich.table import Table
from rich.progress import Progress, TextColumn, BarColumn, TaskProgressColumn, TimeRemainingColumn, TransferSpeedColumn

console = Console()

def quick_search(query: str):
    from core.search import search
    console.print(f"[cyan]Searching:[/cyan] {query}\n")
    with console.status("Searching..."):
        results = search(query, 10)
    table = Table(title=f"Results: {query}")
    table.add_column("#", style="dim", width=3)
    table.add_column("Title", style="white", max_width=40)
    table.add_column("Artist", style="cyan", max_width=25)
    table.add_column("Duration", style="green", width=8)
    table.add_column("Views", style="yellow", width=10)
    for i, r in enumerate(results, 1):
        table.add_row(str(i), r["title"], r["artist"], r["duration_fmt"], r["view_fmt"])
    console.print(table)

def quick_play(query: str):
    from core.search import search
    from core.player import MPVPlayer
    import time
    console.print(f"[cyan]Playing:[/cyan] {query}\n")
    with console.status("Searching..."):
        results = search(query, 1)
    if not results:
        console.print("[red]No results[/red]")
        return
    r = results[0]
    console.print(f"[green]> Now Playing:[/green] {r['title']} [{r['duration_fmt']}]")
    p = MPVPlayer()
    p.start()
    p.play(r["url"])
    try:
        while True:
            time.sleep(1)
            if p.is_idle():
                break
    except KeyboardInterrupt:
        pass
    finally:
        p.quit()

def quick_download(url: str, quality: str = "320"):
    from core.downloader import Downloader
    from core.database import init_db
    init_db()
    console.print(f"[cyan]Downloading:[/cyan] {url} [dim]({quality})[/dim]\n")
    with Progress(
        TextColumn("[bold blue]{task.description}"),
        BarColumn(bar_width=None), TaskProgressColumn(),
        "•", TransferSpeedColumn(), "•", TimeRemainingColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Downloading", total=100)
        def prog(pct, spd, eta):
            try:
                p = float(pct.replace("%", "").strip())
                progress.update(task, completed=p)
            except Exception:
                pass
        def done(path):
            console.print(f"\n[green]> Saved:[/green] {path}")
        def err(msg):
            console.print(f"\n[red]> Error:[/red] {msg}")
        dl = Downloader(quality=quality, on_progress=prog, on_done=done, on_error=err)
        yt_id = url.split("v=")[-1].split("&")[0] if "v=" in url else url
        dl.download(yt_id)
