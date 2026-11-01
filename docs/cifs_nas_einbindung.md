# Einbindung von Netzlaufwerken (NAS / SMB) via Linux-Kernel-CIFS

Dieses Dokument beschreibt die Einrichtung und den Betrieb von Netzlaufwerken für das historische Bildarchiv-System über den nativen Linux-Kernel-CIFS-Treiber (`mount.cifs`) anstelle der GNOME-Desktop-Emulation (`/run/user/1000/gvfs/...`).

---

## 1. Warum Kernel-CIFS statt GNOME-GVFS?

| Kriterium | GNOME-GVFS (`/run/user/.../gvfs/`) | Nativer Kernel-CIFS (`/etc/fstab` / `/mnt/...`) |
| :--- | :--- | :--- |
| **Architektur** | FUSE Userspace Daemon (Desktop-Session) | Nativer Linux-Kernel-VFS-Treiber |
| **Stabilität bei Netzlatenzen** | Friert häufig im Kernel `D-State` (Uninterruptible Sleep) ein | Robuste Timeouts, automatischer Reconnect |
| **I/O-Durchsatz** | Single-threaded, hohe Kontextwechsel-Latenz | Multi-threaded, DMA-optimiert, bis zu 5x schneller |
| **Master-Schutz** | Standardmäßig schreibbar oder inkonsistent | Echtes `ro` (Read-Only) Flag auf Kernel-Ebene |
| **Verfügbarkeit** | Nur solange Desktop-Benutzer angemeldet ist | Systemdienst (systemd/automount), serverweit aktiv |

---

## 2. Schnell-Installation via Skript

Ein vollautomatischer Einrichtungs-Assistent steht im Repository bereit:

```bash
sudo bash scripts/mount_archive_cifs.sh /mnt/archiv_nas
```

Das Skript:
1. Installiert fehlende Abhängigkeiten (`cifs-utils`).
2. Erstellt das Mount-Verzeichnis `/mnt/archiv_nas`.
3. Speichert die SMB-Zugangsdaten sicher in `/etc/cifs_credentials_archiv` mit Dateirechten `600` (nur Root lesbar).
4. Richtet den Eintrag in `/etc/fstab` mit `systemd.automount` und `ro` (Read-Only) ein.
5. Führt den Mount sofort aus.

---

## 3. Manuelle Konfiguration in `/etc/fstab`

Falls Sie die Konfiguration manuell vornehmen möchten:

### 3.1. Credentials-Datei anlegen
Erstellen Sie `/etc/cifs_credentials_archiv`:
```ini
username=archiv_leser
password=SicheresArchivPasswort!
domain=DIOEZESE
```

Dateirechte einschränken:
```bash
sudo chmod 600 /etc/cifs_credentials_archiv
sudo chown root:root /etc/cifs_credentials_archiv
```

### 3.2. Eintrag in `/etc/fstab`
Fügen Sie folgende Zeile zu `/etc/fstab` hinzu:

```fstab
//192.168.1.50/bilderarchiv /mnt/archiv_nas cifs credentials=/etc/cifs_credentials_archiv,ro,iocharset=utf8,vers=3.1.1,actimeo=60,nofail,_netdev,x-systemd.automount 0 0
```

### 3.3. Bedeutung der Mount-Optionen:
* `ro`: **Read-Only.** Verhindert absolut jedes Modifizieren, Löschen oder Umbenennen historischer Master-Digitalisate auf dem Speicher.
* `iocharset=utf8`: Korrekte Darstellung deutscher Umlaute (*ä, ö, ü, ß*) in Dateinamen alter Bestände.
* `vers=3.1.1`: Modernes, hochgradig verschlüsseltes SMB3-Protokoll mit Integritätsschutz.
* `actimeo=60`: Cacht Datei- und Verzeichnisattribute 60 Sekunden lang im Kernel-RAM (beschleunigt Directory-Scans um ein Vielfaches).
* `nofail`: Verhindert, dass der Server beim Booten anhält, falls das NAS vorübergehend offline ist.
* `_netdev`: Teilt dem Init-System mit, dass der Mount erst nach Initialisierung des Netzwerks erfolgen darf.
* `x-systemd.automount`: Hängt das Verzeichnis transparent und verzögerungsfrei beim ersten Dateizugriff ein.

### 3.4. Aktivierung
```bash
sudo systemctl daemon-reload
sudo mount -a
```

---

## 4. Auswahl in der Benutzeroberfläche

Im Web-Frontend unter dem Reiter **Import**:
1. Klicken Sie auf **„Auswählen…“** beim Verzeichnis-Browser.
2. Navigieren Sie zu `/mnt/archiv_nas` (oder geben Sie `/mnt/archiv_nas` manuell in das Textfeld ein).
3. Starten Sie die Indexierung. Das System liest die Master-Digitalisate mit maximaler Bandbreite aus.
