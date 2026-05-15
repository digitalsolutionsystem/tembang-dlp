# Folder Fonts (Fix #1 — Rajdhani & Orbitron)

Letakkan file .ttf berikut di folder ini agar font ter-load otomatis oleh PyQt6:

## Rajdhani (dari Google Fonts)
- Rajdhani-Light.ttf
- Rajdhani-Regular.ttf
- Rajdhani-Medium.ttf
- Rajdhani-SemiBold.ttf
- Rajdhani-Bold.ttf

## Orbitron (dari Google Fonts)
- Orbitron-Regular.ttf
- Orbitron-Bold.ttf
- Orbitron-Black.ttf

## Alternatif: Install sistem (CachyOS/Arch)
```bash
yay -S ttf-rajdhani ttf-orbitron
# Atau download manual ke ~/.local/share/fonts/ dan:
fc-cache -fv
```

Tanpa file ini, Qt akan fallback ke font sistem yang terinstal (DejaVu Sans).
