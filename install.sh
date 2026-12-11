#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

APT_PKGS=(python3-tk python3-pil python3-pil.imagetk python3-requests python3-send2trash python3-venv)

if command -v apt-get >/dev/null 2>&1; then
    if [ "$(id -u)" -eq 0 ]; then
        SUDO=""
    elif command -v sudo >/dev/null 2>&1; then
        SUDO="sudo"
    else
        SUDO=""
    fi
    echo "==> Installiere Systempakete (Tkinter, Pillow, requests, send2trash) ..."
    $SUDO apt-get update -qq || true
    $SUDO apt-get install -y "${APT_PKGS[@]}" || true
fi

if python3 -c "import tkinter, PIL, requests, send2trash" 2>/dev/null; then
    echo "==> Alle Pakete sind über das System installiert."
    APP_PY="/usr/bin/python3"
else
    echo "==> Systempakete unvollständig - versuche pip in einer venv ..."
    python3 -m venv venv
    source venv/bin/activate
    pip install --upgrade pip
    pip install -r requirements.txt
    APP_PY="$PWD/venv/bin/python"
    echo "==> Start der App:  source venv/bin/activate && python -m dubletten"
fi

DESKTOP_DIR="$HOME/.local/share/applications"
mkdir -p "$DESKTOP_DIR"
cat > "$DESKTOP_DIR/dubletten.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Dubletten-Finder
Comment=Doppelte Dateien finden und bereinigen
Exec="$APP_PY" -m dubletten
Path=$PWD
Icon=$PWD/dubletten.png
Terminal=false
Categories=Utility;FileTools;Graphics;
StartupWMClass=Dubletten-Finder
EOF

if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true
fi

echo "==> Menü-Eintrag erstellt: $DESKTOP_DIR/dubletten.desktop"
echo "    Die App erscheint als 'Dubletten-Finder' im Anwendungsmenü"
echo "    (ggf. erst nach Ab- und Wiederanmelden)."
echo "==> Wichtig: Dieses Verzeichnis nicht verschieben oder löschen,"
echo "    der Menü-Eintrag zeigt hierher: $PWD"
