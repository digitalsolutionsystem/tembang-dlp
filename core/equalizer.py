"""Easy Effects 32-band EQ integration"""
import json, subprocess
from pathlib import Path
from core.database import get_conn

EQ_FREQS = [
    16.0, 20.0, 25.0, 31.5, 40.0, 50.0, 63.0, 80.0,
    100.0, 125.0, 160.0, 200.0, 250.0, 315.0, 400.0, 500.0,
    630.0, 800.0, 1000.0, 1250.0, 1600.0, 2000.0, 2500.0, 3150.0,
    4000.0, 5000.0, 6300.0, 8000.0, 10000.0, 12500.0, 16000.0, 20000.0,
]

EQ_PRESETS_DIR = Path.home() / ".config" / "easyeffects" / "output"

def _band(freq, gain):
    return {"frequency": freq, "gain": round(gain, 1), "q": 2.0, "type": "Bell",
            "mode": "RLC (BT)", "slope": "x1", "solo": False, "mute": False}

def generate_preset(name, gains):
    left = {f"band{i}": _band(EQ_FREQS[i], gains[i]) for i in range(32)}
    right = {f"band{i}": _band(EQ_FREQS[i], gains[i]) for i in range(32)}
    return {"input": {"equalizer": {
        "bypass": False, "input-gain": 0.0, "output-gain": 0.0,
        "mode": "IIR", "num-bands": 32, "split-channels": False,
        "left": left, "right": right}}}

def save_preset_file(name, gains):
    EQ_PRESETS_DIR.mkdir(parents=True, exist_ok=True)
    preset = generate_preset(name, gains)
    path = EQ_PRESETS_DIR / f"{name}.json"
    with open(path, "w") as f:
        json.dump(preset, f, indent=2)
    return path

def apply_preset(name):
    try:
        result = subprocess.run(["pgrep", "-x", "easyeffects"], capture_output=True, text=True)
        if result.returncode != 0:
            subprocess.Popen(["easyeffects", "--gapplication-service"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            import time
            time.sleep(1.5)
        result = subprocess.run(["easyeffects", "-l", name], capture_output=True, text=True, timeout=5)
        return result.returncode == 0
    except FileNotFoundError:
        return False
    except Exception:
        return False

def get_eq_presets():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM eq_presets ORDER BY name").fetchall()
    conn.close()
    return [dict(r) for r in rows]

def get_eq_preset(name):
    conn = get_conn()
    row = conn.execute("SELECT * FROM eq_presets WHERE name=?", (name,)).fetchone()
    conn.close()
    return dict(row) if row else None

def get_default_preset():
    conn = get_conn()
    row = conn.execute("SELECT * FROM eq_presets WHERE is_default=1 LIMIT 1").fetchone()
    conn.close()
    return dict(row) if row else None

def save_eq_preset(name, gains, is_default=False):
    import json as _json
    gains_json = _json.dumps([round(g, 1) for g in gains])
    conn = get_conn()
    try:
        conn.execute("""
            INSERT INTO eq_presets (name, gains, is_default) VALUES (?,?,?)
            ON CONFLICT(name) DO UPDATE SET gains=excluded.gains, is_default=excluded.is_default
        """, (name, gains_json, int(is_default)))
        if is_default:
            conn.execute("UPDATE eq_presets SET is_default=0 WHERE name!=?", (name,))
        conn.commit()
        save_preset_file(name, gains)
        return True
    except Exception:
        return False
    finally:
        conn.close()

def delete_eq_preset(name):
    conn = get_conn()
    try:
        conn.execute("DELETE FROM eq_presets WHERE name=?", (name,))
        conn.commit()
        path = EQ_PRESETS_DIR / f"{name}.json"
        if path.exists():
            path.unlink()
        return True
    except Exception:
        return False
    finally:
        conn.close()

def get_default_gains():
    return [0.0] * 32
