#!/usr/bin/env bash
# ══════════════════════════════════════════════════════════════════════
#  install.sh  —  Setup dependensi sistem untuk CYPHONIC di CachyOS/Arch
# ══════════════════════════════════════════════════════════════════════

set -euo pipefail

RED='\033[0;31m'; GRN='\033[0;32m'; YLW='\033[0;33m'
CYN='\033[0;36m'; RST='\033[0m'; BLD='\033[1m'

ok()   { echo -e "${GRN}✓${RST} $1"; }
warn() { echo -e "${YLW}⚠${RST}  $1"; }
info() { echo -e "${CYN}→${RST} $1"; }

echo -e "${CYN}${BLD}"
echo "  ╔═══════════════════════════════════╗"
echo "  ║   CYPHONIC — Installer v2.0       ║"
echo "  ║   CachyOS / Arch Linux            ║"
echo "  ╚═══════════════════════════════════╝"
echo -e "${RST}"

if command -v pacman &>/dev/null; then
    PKG_MGR="pacman"; INSTALL="sudo pacman -S --noconfirm --needed"
elif command -v apt &>/dev/null; then
    PKG_MGR="apt"; INSTALL="sudo apt install -y"
else
    warn "Package manager tidak dikenal."; PKG_MGR="unknown"
fi
ok "Package manager: $PKG_MGR"

info "Menginstall paket sistem..."

if [[ "$PKG_MGR" == "pacman" ]]; then
    $INSTALL python python-pip mpv ffmpeg \
        webkit2gtk-4.1 python-gobject gobject-introspection \
        gtk3 libappindicator-gtk3 xdg-utils wget curl

    if ! pacman -Qi python-mpv &>/dev/null; then
        if command -v yay &>/dev/null; then
            yay -S --noconfirm python-mpv || warn "python-mpv gagal, pakai subprocess backend"
        elif command -v paru &>/dev/null; then
            paru -S --noconfirm python-mpv || warn "python-mpv gagal, pakai subprocess backend"
        else
            pip install python-mpv --break-system-packages 2>/dev/null || warn "python-mpv gagal"
        fi
    fi

elif [[ "$PKG_MGR" == "apt" ]]; then
    sudo apt update -q
    $INSTALL python3 python3-pip mpv ffmpeg \
        libwebkit2gtk-4.1-0 python3-gi gir1.2-webkit2-4.1 wget curl
    pip3 install python-mpv 2>/dev/null || warn "python-mpv gagal"
fi

ok "Paket sistem terinstall"

info "Menginstall dependensi Python..."
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
pip install --break-system-packages --quiet -r "$SCRIPT_DIR/requirements.txt" 2>&1 | grep -v "^$" || true
ok "Python packages terinstall"

info "Verifikasi instalasi..."
check_py() { python3 -c "import $1" 2>/dev/null && ok "Python: $1" || warn "Python: $1 — tidak ditemukan"; }
check_cmd() { command -v "$1" &>/dev/null && ok "Cmd: $1" || warn "Cmd: $1 — tidak ditemukan"; }

check_cmd mpv; check_cmd ffmpeg
check_py fastapi; check_py uvicorn; check_py webview; check_py yt_dlp; check_py mutagen

echo ""
info "Siap! Cara menjalankan:"
echo ""
echo -e "  ${YLW}python3 launcher.py${RST}                    # Langsung dari source"
echo -e "  ${YLW}./build_appimage.sh${RST}                    # Build AppImage"
echo -e "  ${YLW}./CYPHONIC-x86_64.AppImage${RST}             # Jalankan AppImage"
echo ""
