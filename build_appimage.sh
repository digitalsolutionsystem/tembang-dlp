#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════
#  build_appimage.sh  —  Build CYPHONIC sebagai AppImage
#
#  Alur:
#  1. Cek dependensi sistem (python, pip, appimagetool)
#  2. Install python deps ke venv
#  3. Build binary dengan PyInstaller
#  4. Buat struktur AppDir
#  5. Bungkus jadi .AppImage dengan appimagetool
#
#  Usage:
#    chmod +x build_appimage.sh
#    ./build_appimage.sh
#
#  Output: CYPHONIC-x86_64.AppImage
# ══════════════════════════════════════════════════════════════════════

set -euo pipefail

APP_NAME="CYPHONIC"
APP_VERSION="2.0"
ARCH="x86_64"
OUTPUT="${APP_NAME}-${ARCH}.AppImage"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="$SCRIPT_DIR/build_appimage"
APPDIR="$BUILD_DIR/AppDir"
VENV="$BUILD_DIR/venv"

RED='\033[0;31m'; GRN='\033[0;32m'; YLW='\033[0;33m'
CYN='\033[0;36m'; RST='\033[0m'; BLD='\033[1m'

banner() { echo -e "\n${CYN}${BLD}══ $1 ══${RST}"; }
ok()     { echo -e "${GRN}✓${RST} $1"; }
warn()   { echo -e "${YLW}⚠${RST}  $1"; }
die()    { echo -e "${RED}✗${RST} $1" >&2; exit 1; }

# ── 1. Cek dependensi sistem ──────────────────────────────────────────
banner "Cek dependensi sistem"

command -v python3 >/dev/null || die "python3 tidak ditemukan. Install: sudo pacman -S python"
command -v pip     >/dev/null || command -v pip3 >/dev/null || die "pip tidak ditemukan"
command -v mpv     >/dev/null || warn "mpv tidak ditemukan di PATH (dibutuhkan runtime)"

PY_VER=$(python3 -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')")
ok "Python $PY_VER"

# Download appimagetool kalau belum ada
APPIMAGETOOL="$BUILD_DIR/appimagetool"
if [[ ! -x "$APPIMAGETOOL" ]]; then
    banner "Download appimagetool"
    mkdir -p "$BUILD_DIR"
    TOOL_URL="https://github.com/AppImage/AppImageKit/releases/download/continuous/appimagetool-x86_64.AppImage"
    wget -q --show-progress -O "$APPIMAGETOOL" "$TOOL_URL" || \
        curl -L --progress-bar -o "$APPIMAGETOOL" "$TOOL_URL" || \
        die "Gagal download appimagetool. Download manual dari: $TOOL_URL"
    chmod +x "$APPIMAGETOOL"
    ok "appimagetool didownload"
else
    ok "appimagetool sudah ada"
fi

# ── 2. Virtual environment + install deps ─────────────────────────────
banner "Setup virtual environment"

if [[ ! -d "$VENV" ]]; then
    python3 -m venv "$VENV"
    ok "venv dibuat: $VENV"
fi

source "$VENV/bin/activate"

pip install --upgrade pip --quiet
pip install --quiet -r "$SCRIPT_DIR/requirements.txt"

# python-mpv: install kalau libmpv tersedia
if ldconfig -p 2>/dev/null | grep -q libmpv || [[ -f "/usr/lib/libmpv.so" ]]; then
    pip install --quiet python-mpv || warn "python-mpv gagal install (lanjut dengan subprocess backend)"
    ok "python-mpv terinstall"
else
    warn "libmpv tidak ditemukan, pakai subprocess MPV backend"
fi

ok "Semua dependensi Python terinstall"

# ── 3. Build dengan PyInstaller ───────────────────────────────────────
banner "Build dengan PyInstaller"

cd "$SCRIPT_DIR"

# Hapus build lama
rm -rf dist build __pycache__

pyinstaller cyphonic.spec \
    --noconfirm \
    --clean \
    --distpath "$BUILD_DIR/dist" \
    --workpath "$BUILD_DIR/pyinst_work"

ok "PyInstaller selesai: $BUILD_DIR/dist/cyphonic"

# ── 4. Buat AppDir structure ──────────────────────────────────────────
banner "Buat AppDir"

rm -rf "$APPDIR"
mkdir -p \
    "$APPDIR/usr/bin" \
    "$APPDIR/usr/lib" \
    "$APPDIR/usr/share/applications" \
    "$APPDIR/usr/share/icons/hicolor/256x256/apps"

# Copy binary PyInstaller
cp -r "$BUILD_DIR/dist/cyphonic/"* "$APPDIR/usr/bin/"

# AppRun script
cat > "$APPDIR/AppRun" << 'APPRUN'
#!/bin/bash
set -e

# Lokasi AppImage saat runtime
SELF="$(readlink -f "$0")"
HERE="$(dirname "$SELF")"

# Set library paths
export LD_LIBRARY_PATH="$HERE/usr/lib:${LD_LIBRARY_PATH:-}"
export PATH="$HERE/usr/bin:${PATH:-}"

# Set GI_TYPELIB_PATH untuk GTK/GObject (pywebview)
export GI_TYPELIB_PATH="/usr/lib/girepository-1.0:${GI_TYPELIB_PATH:-}"

# XDG dirs
export XDG_DATA_DIRS="$HERE/usr/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"

# Jalankan aplikasi
exec "$HERE/usr/bin/cyphonic" "$@"
APPRUN

chmod +x "$APPDIR/AppRun"
ok "AppRun dibuat"

# .desktop file
cat > "$APPDIR/${APP_NAME}.desktop" << DESKTOP
[Desktop Entry]
Type=Application
Name=Cyphonic
GenericName=Music Player
Comment=YouTube Music Terminal Player
Exec=cyphonic %u
Icon=cyphonic
Categories=AudioVideo;Audio;Player;
Keywords=music;youtube;player;
MimeType=audio/mpeg;audio/flac;audio/ogg;audio/x-m4a;
StartupWMClass=cyphonic
DESKTOP

cp "$APPDIR/${APP_NAME}.desktop" "$APPDIR/usr/share/applications/"
ok ".desktop file dibuat"

# Icon: buat placeholder SVG kalau tidak ada
ICON_PATH="$APPDIR/usr/share/icons/hicolor/256x256/apps/cyphonic.png"
if [[ ! -f "cyphonic.png" ]]; then
    # Buat icon sederhana dengan Python PIL
    python3 - << 'PYICON'
try:
    from PIL import Image, ImageDraw, ImageFont
    size = 256
    img = Image.new("RGBA", (size, size), (6, 6, 9, 255))
    draw = ImageDraw.Draw(img)
    # Outer ring
    draw.ellipse([8, 8, 248, 248], outline=(0, 242, 255, 180), width=4)
    # Inner ring
    draw.ellipse([30, 30, 226, 226], outline=(255, 0, 255, 80), width=2)
    # Play triangle
    pts = [(90, 72), (90, 184), (188, 128)]
    draw.polygon(pts, fill=(0, 242, 255, 255))
    img.save("/tmp/cyphonic_icon.png")
    print("Icon dibuat: /tmp/cyphonic_icon.png")
except Exception as e:
    print(f"PIL tidak tersedia untuk icon: {e}")
PYICON
    if [[ -f "/tmp/cyphonic_icon.png" ]]; then
        cp /tmp/cyphonic_icon.png "$ICON_PATH"
        cp /tmp/cyphonic_icon.png "$APPDIR/cyphonic.png"
        ok "Icon dibuat"
    else
        # Gunakan blank 1px PNG sebagai fallback
        python3 -c "
import base64, pathlib
data = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=='
pathlib.Path('$ICON_PATH').write_bytes(base64.b64decode(data))
pathlib.Path('$APPDIR/cyphonic.png').write_bytes(base64.b64decode(data))
"
        warn "Icon placeholder dibuat (ganti dengan cyphonic.png 256x256)"
    fi
else
    cp "cyphonic.png" "$ICON_PATH"
    cp "cyphonic.png" "$APPDIR/cyphonic.png"
    ok "Icon disalin dari project"
fi

# ── 5. Copy shared libraries yang dibutuhkan pywebview/GTK ───────────
banner "Resolving shared libraries"

# Fungsi untuk copy lib kalau belum ada di AppDir
copy_lib_if_needed() {
    local libname="$1"
    local libpath
    libpath=$(ldconfig -p 2>/dev/null | grep -m1 " $libname" | awk '{print $NF}' || true)
    if [[ -n "$libpath" && -f "$libpath" ]]; then
        local dest="$APPDIR/usr/lib/$(basename "$libpath")"
        if [[ ! -f "$dest" ]]; then
            cp "$libpath" "$dest"
        fi
    fi
}

# Tidak semua lib perlu dibundle (GTK usually sudah di sistem)
# Hanya bundle yang sering hilang di distro lain
for lib in "libmpv.so" "libwebkit2gtk" "libjavascriptcoregtk"; do
    copy_lib_if_needed "$lib" || true
done

ok "Library check selesai"

# ── 6. Build AppImage ─────────────────────────────────────────────────
banner "Build AppImage"

cd "$SCRIPT_DIR"
ARCH="x86_64" "$APPIMAGETOOL" "$APPDIR" "$OUTPUT" 2>&1 || \
    die "appimagetool gagal. Coba: export APPIMAGE_EXTRACT_AND_RUN=1 sebelum menjalankan script"

chmod +x "$OUTPUT"
SIZE=$(du -sh "$OUTPUT" | cut -f1)

# ── Summary ───────────────────────────────────────────────────────────
echo ""
echo -e "${CYN}${BLD}══════════════════════════════════════════════${RST}"
echo -e "${GRN}${BLD}  ✓  BUILD SUKSES${RST}"
echo -e "${CYN}${BLD}══════════════════════════════════════════════${RST}"
echo ""
echo -e "  Output  : ${BLD}$SCRIPT_DIR/$OUTPUT${RST}"
echo -e "  Size    : ${BLD}$SIZE${RST}"
echo ""
echo -e "  Cara pakai:"
echo -e "    ${YLW}./$OUTPUT${RST}"
echo ""
echo -e "  Install ke sistem:"
echo -e "    ${YLW}cp $OUTPUT ~/.local/bin/cyphonic${RST}"
echo -e "    ${YLW}chmod +x ~/.local/bin/cyphonic${RST}"
echo ""
echo -e "  ${GRN}Dependensi sistem yang tetap dibutuhkan:${RST}"
echo -e "    ${YLW}mpv${RST}          → audio playback"
echo -e "    ${YLW}ffmpeg${RST}       → download conversion"
echo -e "    ${YLW}yt-dlp${RST}       → sudah di dalam AppImage"
echo -e "    ${YLW}libmpv.so${RST}    → sudo pacman -S mpv"
echo ""

deactivate
