#!/usr/bin/env bash
set -e
cd "$(dirname "$0")"

APT_PKGS=(python3-tk python3-pil python3-requests python3-send2trash python3-venv)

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
    echo "==> Start der App:  python3 -m dubletten"
    exit 0
fi

echo "==> Systempakete unvollständig - versuche pip in einer venv ..."
python3 -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
echo "==> Start der App:  source venv/bin/activate && python -m dubletten"
