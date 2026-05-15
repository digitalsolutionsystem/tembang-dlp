"""
core/visualizer.py
──────────────────
Real-time audio spectrum analyser.

Audio source priority:
  1. parec   (PulseAudio / PipeWire-pulse)
  2. pw-record (PipeWire native)
  3. arecord  (ALSA)

Uses numpy FFT when available; falls back to a pure-Python DFT
for the first few hundred milliseconds if numpy is still loading.
"""
from __future__ import annotations

import math
import struct
import subprocess
import threading
import time
from typing import Callable

# ── Constants ────────────────────────────────────────────────────────────────

SAMPLE_RATE  = 44100
CHANNELS     = 1
CHUNK        = 1024          # samples per read  (~23 ms @ 44100)
FORMAT_BYTES = 2             # s16le → 2 bytes/sample
DEFAULT_BANDS = 64
SMOOTHING_RISE = 0.70        # EMA weight for rising edge (fast)
SMOOTHING_FALL = 0.88        # EMA weight for falling edge (slow — "gravity")
FREQ_LOW  = 30               # Hz, lowest band centre
FREQ_HIGH = 16000            # Hz, highest band centre


# ── Helper ───────────────────────────────────────────────────────────────────

def _log_bands(n: int, rate: int, chunk: int) -> list[tuple[int, int]]:
    """Return list of (bin_lo, bin_hi) in FFT space, log-spaced."""
    fft_bins = chunk // 2 + 1
    bin_hz   = rate / chunk
    bands: list[tuple[int, int]] = []
    for i in range(n):
        f_lo = FREQ_LOW  * (FREQ_HIGH / FREQ_LOW) ** (i       / n)
        f_hi = FREQ_LOW  * (FREQ_HIGH / FREQ_LOW) ** ((i + 1) / n)
        b_lo = max(1, int(f_lo / bin_hz))
        b_hi = min(fft_bins - 1, int(f_hi / bin_hz))
        if b_lo >= b_hi:
            b_hi = b_lo + 1
        bands.append((b_lo, b_hi))
    return bands


def _spectrum_numpy(pcm: bytes, bands: list[tuple[int, int]]) -> list[float]:
    import numpy as np
    n = len(pcm) // FORMAT_BYTES
    samples = np.frombuffer(pcm[: n * FORMAT_BYTES], dtype="<i2").astype(np.float32)
    samples /= 32768.0
    # Hann window to reduce spectral leakage
    window   = np.hanning(len(samples))
    spectrum = np.abs(np.fft.rfft(samples * window))
    out: list[float] = []
    for lo, hi in bands:
        hi = min(hi, len(spectrum))
        val = float(np.mean(spectrum[lo:hi])) if lo < hi else 0.0
        out.append(val)
    return out


def _spectrum_pure(pcm: bytes, bands: list[tuple[int, int]]) -> list[float]:
    """Minimal pure-Python DFT — only used as numpy cold-start fallback."""
    n = len(pcm) // FORMAT_BYTES
    raw = struct.unpack(f"<{n}h", pcm[: n * FORMAT_BYTES])
    # Simple magnitude estimation via sliding sum (not real DFT, but fast)
    chunk_size = max(1, n // (len(bands) * 2))
    mags: list[float] = []
    for i in range(0, n - chunk_size, chunk_size):
        seg = raw[i : i + chunk_size]
        mags.append(math.sqrt(sum(s * s for s in seg) / len(seg)) / 32768.0)
    if not mags:
        return [0.0] * len(bands)
    out: list[float] = []
    step = max(1, len(mags) // len(bands))
    for k in range(len(bands)):
        sl = mags[k * step : (k + 1) * step]
        out.append(sum(sl) / len(sl) if sl else 0.0)
    return out


# ── Capture commands ─────────────────────────────────────────────────────────

_CAPTURE_CMDS = [
    # parec (PulseAudio / PipeWire-pulse) — monitor the default sink
    [
        "parec", "--raw",
        "--channels=1", f"--rate={SAMPLE_RATE}",
        "--format=s16le",
        "--latency-msec=20",
    ],
    # pw-record (PipeWire native)
    [
        "pw-record",
        "--target=default",
        f"--rate={SAMPLE_RATE}",
        "--channels=1",
        "--format=s16",
        "-",
    ],
    # arecord (ALSA, last resort — records mic, not playback)
    [
        "arecord",
        "-f", "S16_LE",
        "-r", str(SAMPLE_RATE),
        "-c", "1",
        "-t", "raw",
    ],
]


# ── Main class ────────────────────────────────────────────────────────────────

class AudioVisualizer:
    """
    Continuous background audio capture + FFT.

    Usage::

        vis = AudioVisualizer(bands=32)
        vis.start()
        vals = vis.values   # list[float] in [0, 1], len == bands
        vis.stop()
    """

    def __init__(
        self,
        bands: int = DEFAULT_BANDS,
        on_update: Callable[[list[float]], None] | None = None,
    ):
        self.bands    = bands
        self.on_update = on_update

        self._values:  list[float]   = [0.0] * bands
        self._lock     = threading.Lock()
        self._running  = False
        self._thread:  threading.Thread | None = None
        self._backend: str = "none"   # filled after start()

        self._smooth: list[float] = [0.0] * bands
        self._peak:   list[float] = [0.0] * bands
        self._peak_hold: list[int] = [0] * bands  # frames to hold peak dot

    # ── Public API ────────────────────────────────────────────────────────────

    @property
    def values(self) -> list[float]:
        """Smoothed spectrum, each band in [0, 1]."""
        with self._lock:
            return list(self._values)

    @property
    def peaks(self) -> list[float]:
        """Peak-hold dots for each band, in [0, 1]."""
        with self._lock:
            return list(self._peak)

    @property
    def backend(self) -> str:
        return self._backend

    def start(self) -> bool:
        """Launch capture thread. Returns True if a backend was found."""
        self._running = True
        self._thread  = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        # Give it 300 ms to attach to audio
        time.sleep(0.3)
        return self._backend != "none"

    def stop(self):
        self._running = False

    # ── Internal ──────────────────────────────────────────────────────────────

    def _run(self):
        proc = self._open_capture()
        if proc is None:
            self._backend = "none"
            return

        freq_bands = _log_bands(self.bands, SAMPLE_RATE, CHUNK)
        need_bytes  = CHUNK * FORMAT_BYTES
        buf         = b""
        use_numpy   = False

        try:
            import numpy  # noqa: F401
            use_numpy = True
        except ImportError:
            pass

        PEAK_HOLD_FRAMES = 18   # ~1.2 s @ 15 fps

        while self._running:
            try:
                chunk = proc.stdout.read(need_bytes)
            except Exception:
                break
            if not chunk:
                break
            buf += chunk
            if len(buf) < need_bytes:
                continue
            pcm, buf = buf[:need_bytes], buf[need_bytes:]

            # ── FFT
            try:
                if use_numpy:
                    raw_vals = _spectrum_numpy(pcm, freq_bands)
                else:
                    raw_vals = _spectrum_pure(pcm, freq_bands)
            except Exception:
                raw_vals = [0.0] * self.bands

            # ── Normalise to [0, 1]
            mx = max(raw_vals) if raw_vals else 1.0
            if mx < 1e-6:
                mx = 1.0
            raw_vals = [v / mx for v in raw_vals]

            # ── EMA smoothing (separate rise / fall speed)
            new_smooth: list[float] = []
            new_peak:   list[float] = []
            new_hold:   list[int]   = []
            for i, v in enumerate(raw_vals):
                prev = self._smooth[i]
                if v >= prev:
                    s = SMOOTHING_RISE * prev + (1 - SMOOTHING_RISE) * v
                else:
                    s = SMOOTHING_FALL * prev + (1 - SMOOTHING_FALL) * v
                new_smooth.append(max(0.0, min(1.0, s)))

                # Peak hold
                if s >= self._peak[i]:
                    new_peak.append(s)
                    new_hold.append(PEAK_HOLD_FRAMES)
                elif self._peak_hold[i] > 0:
                    new_peak.append(self._peak[i])
                    new_hold.append(self._peak_hold[i] - 1)
                else:
                    new_peak.append(max(0.0, self._peak[i] - 0.04))
                    new_hold.append(0)

            self._smooth     = new_smooth
            self._peak       = new_peak
            self._peak_hold  = new_hold

            with self._lock:
                self._values = list(new_smooth)

            if self.on_update:
                try:
                    self.on_update(list(new_smooth))
                except Exception:
                    pass

        proc.terminate()

    def _open_capture(self) -> subprocess.Popen | None:
        for cmd in _CAPTURE_CMDS:
            try:
                proc = subprocess.Popen(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                )
                # Check it's still alive after 200 ms
                time.sleep(0.2)
                if proc.poll() is None:
                    self._backend = cmd[0]
                    return proc
                proc.terminate()
            except FileNotFoundError:
                continue
        return None
