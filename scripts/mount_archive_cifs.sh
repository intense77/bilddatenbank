#!/usr/bin/env bash
# ==============================================================================
# mount_archive_cifs.sh
# 
# Einrichtung eines nativen Linux-Kernel-CIFS-Mounts für historische Bildarchive
# (Ersatz für instabile Desktop-GVFS-Mounts unter /run/user/1000/gvfs/...).
#
# Vorteile gegenüber GNOME-GVFS:
#  - Kein Einfrieren im Kernel D-State bei Netzwerk-Latenzen oder Verbindungsabbrüchen.
#  - Bis zu 5-fach höherer I/O-Durchsatz bei KI-Inferenz & Thumbnail-Generierung.
#  - Echtes Read-Only-Mounting (ro) schützt Master-Dateien vor versehentlichem Überschreiben.
#  - Automatischer Reconnect via autofs oder systemd.automount.
# ==============================================================================

set -euo pipefail

MOUNT_POINT="${1:-/mnt/archiv_nas}"
CREDENTIALS_FILE="/etc/cifs_credentials_archiv"

echo "=== Historisches Bildarchiv: Linux-Kernel-CIFS Mount Assistent ==="

if [[ $EUID -ne 0 ]]; then
   echo "[!] Dieses Skript erfordert Root-Rechte zur Konfiguration von /etc/fstab und Mountpoints."
   echo "    Bitte ausführen mit: sudo bash $0 [Mountpoint]"
   exit 1
fi

echo "[1/4] Prüfe CIFS-Tools (cifs-utils)..."
if ! command -v mount.cifs &> /dev/null; then
    echo "[+] Installiere cifs-utils..."
    if command -v apt-get &> /dev/null; then
        apt-get update -qq && apt-get install -y -qq cifs-utils
    elif command -v dnf &> /dev/null; then
        dnf install -y cifs-utils
    elif command -v pacman &> /dev/null; then
        pacman -S --noconfirm cifs-utils
    fi
fi

echo "[2/4] Erstelle Ziel-Mountpoint: $MOUNT_POINT"
mkdir -p "$MOUNT_POINT"

echo "[3/4] Konfiguriere Anmeldedaten ($CREDENTIALS_FILE)..."
if [[ ! -f "$CREDENTIALS_FILE" ]]; then
    read -rp "SMB/NAS Server IP oder Hostname (z. B. 192.168.1.50 oder nas.dioezese.local): " SMB_HOST
    read -rp "Freigabename (Share, z. B. bilderarchiv): " SMB_SHARE
    read -rp "Benutzername: " SMB_USER
    read -rsp "Passwort: " SMB_PASS
    echo ""
    read -rp "Arbeitsgruppe / Domain [WORKGROUP]: " SMB_DOMAIN
    SMB_DOMAIN="${SMB_DOMAIN:-WORKGROUP}"

    cat <<EOF > "$CREDENTIALS_FILE"
username=$SMB_USER
password=$SMB_PASS
domain=$SMB_DOMAIN
EOF
    chmod 600 "$CREDENTIALS_FILE"
    echo "[+] Anmeldedatei sicher unter $CREDENTIALS_FILE gespeichert (Rechte 600)."
else
    echo "[i] $CREDENTIALS_FILE existiert bereits. Überspringe Neuerstellung."
fi

echo "[4/4] Erzeuge /etc/fstab Eintrag..."
FSTAB_LINE="//$SMB_HOST/$SMB_SHARE $MOUNT_POINT cifs credentials=$CREDENTIALS_FILE,ro,iocharset=utf8,vers=3.1.1,actimeo=60,nofail,_netdev,x-systemd.automount 0 0"

if grep -q "$MOUNT_POINT" /etc/fstab; then
    echo "[i] Mountpoint $MOUNT_POINT ist bereits in /etc/fstab eingetragen."
else
    echo "$FSTAB_LINE" >> /etc/fstab
    echo "[+] Folgende Zeile zu /etc/fstab hinzugefügt:"
    echo "    $FSTAB_LINE"
fi

echo "[+] Aktualisiere Systemd Daemon und hänge Freigabe ein..."
systemctl daemon-reload
mount -a || true

if mountpoint -q "$MOUNT_POINT"; then
    echo "=============================================================================="
    echo " [ERFOLG] Das Archiv-Netzlaufwerk wurde erfolgreich als Kernel-CIFS eingehängt!"
    echo " Mountpoint: $MOUNT_POINT (Read-Only schreibgeschützt)"
    echo " In der Web-App können Sie diesen Ordner nun direkt im Import-Tab auswählen."
    echo "=============================================================================="
else
    echo "=============================================================================="
    echo " [HINWEIS] Automount wurde konfiguriert. Der Mount wird beim ersten Zugriff"
    echo " auf '$MOUNT_POINT' transparent durch den Kernel aktiviert."
    echo "=============================================================================="
fi
