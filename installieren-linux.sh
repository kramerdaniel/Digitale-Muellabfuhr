#!/bin/sh
# Digitale Müllabfuhr (früher Mailsammler) unter Linux einrichten: Eintrag im Anwendungsmenü (und auf dem Desktop).
# Keine Root-Rechte nötig. Das Programm bleibt in diesem Ordner.
# Entfernen:  ./installieren-linux.sh --entfernen
set -e
DIR=$(cd "$(dirname "$0")" && pwd)
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ENTRY="$APPS/digitale-muellabfuhr.desktop"
DESK=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
AUTO="${XDG_CONFIG_HOME:-$HOME/.config}/autostart"

if [ "$1" = "--entfernen" ]; then
    rm -f "$ENTRY" "$DESK/digitale-muellabfuhr.desktop" "$AUTO/digitale-muellabfuhr.desktop" \
          "$APPS/mailsammler.desktop" "$DESK/mailsammler.desktop" "$AUTO/mailsammler.desktop"
    echo "Menüeintrag, Desktop-Symbol und Autostart entfernt. Daten und Ablage bleiben in $DIR."
    exit 0
fi

PY=$(command -v python3 || true)
if [ -z "$PY" ] || ! "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 10))'; then
    echo "Python 3.10 oder neuer fehlt. Installieren, z. B.:"
    echo "  Debian/Ubuntu/Mint:  sudo apt install python3"
    echo "  Fedora:              sudo dnf install python3"
    echo "  Arch/Manjaro:        sudo pacman -S python"
    exit 1
fi

chmod +x "$DIR/Mailsammler starten.pyw" "$DIR/installieren-linux.sh" 2>/dev/null || true
mkdir -p "$APPS"
cat > "$ENTRY" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Digitale Müllabfuhr
Comment=Mehrere E-Mail-Postfächer in einem Posteingang
Exec="$PY" "$DIR/Mailsammler starten.pyw"
Path=$DIR
Icon=$DIR/symbol/mailsammler.svg
Terminal=false
Categories=Network;Email;
StartupWMClass=Mailsammler
DESKTOP
chmod +x "$ENTRY"
if [ -d "$DESK" ]; then
    cp "$ENTRY" "$DESK/digitale-muellabfuhr.desktop"
    chmod +x "$DESK/digitale-muellabfuhr.desktop"
    gio set "$DESK/digitale-muellabfuhr.desktop" metadata::trusted true 2>/dev/null || true
fi
# Alte Einträge aus der Zeit als „Mailsammler“ entfernen, Autostart umbenennen
rm -f "$APPS/mailsammler.desktop" "$DESK/mailsammler.desktop"
if [ -f "$AUTO/mailsammler.desktop" ]; then
    sed 's/^Name=Mailsammler$/Name=Digitale Müllabfuhr/' "$AUTO/mailsammler.desktop" > "$AUTO/digitale-muellabfuhr.desktop"
    rm -f "$AUTO/mailsammler.desktop"
fi
update-desktop-database "$APPS" 2>/dev/null || true
echo "Menüeintrag angelegt: $ENTRY"

if ! command -v secret-tool >/dev/null 2>&1; then
    echo
    echo "Hinweis: 'secret-tool' fehlt. Ohne Schlüsselbund werden Passwörter nur durch"
    echo "Dateirechte geschützt in daten/konten.json abgelegt. Besser vorher installieren:"
    echo "  Debian/Ubuntu/Mint:  sudo apt install libsecret-tools"
    echo "  Fedora:              sudo dnf install libsecret"
    echo "  Arch/Manjaro:        sudo pacman -S libsecret"
fi
found=""
for b in chromium chromium-browser google-chrome google-chrome-stable brave-browser brave microsoft-edge microsoft-edge-stable vivaldi vivaldi-stable; do
    command -v "$b" >/dev/null 2>&1 && found=1 && break
done
if [ -z "$found" ]; then
    echo
    echo "Hinweis: Kein Chromium-Browser gefunden. Die Digitale Müllabfuhr öffnet sich dann als Tab im Standardbrowser."
    echo "Für ein eigenes App-Fenster z. B. Chromium installieren."
fi
echo
echo "Fertig. Digitale Müllabfuhr über das Anwendungsmenü starten."
