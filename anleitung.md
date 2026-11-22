# Bedienungsanleitung: Lokales Bildarchiv-Suchsystem

Ein datensparsames, ressourcenschonendes und vollständig lokales Suchsystem für historische Bild- und Fotoarchive mit **semantischer Freitextsuche (OpenCLIP)**, **archivischer Metadaten-Extraktion (EXIF/IPTC/XMP/JSON-Sidecars)** und **automatischer Personen- und Gesichtserkennung (ArcFace & DBSCAN-Clustering)**.

---

## Inhaltsverzeichnis
1. [Überblick & Funktionsweise](#1-überblick--funktionsweise)
2. [System starten & beenden](#2-system-starten--beenden)
3. [Eigene Bildbestände einlesen (Indexierung)](#3-eigene-bildbestände-einlesen-indexierung)
4. [Archivische Metadaten & JSON-Sidecars](#4-archivische-metadaten--json-sidecars)
5. [Nutzung des Web-Frontends](#5-nutzung-des-web-frontends)
6. [Häufige Fragen & Besonderheiten](#6-häufige-fragen--besonderheiten)
7. [Wartung, Datensicherung & Fehlerbehebung](#7-wartung-datensicherung--fehlerbehebung)

---

## 1. Überblick & Funktionsweise

### Was macht dieses System?
Klassische Archivdatenbanken verlangen, dass jedes Foto händisch mit starren Schlagworten (Tags) verschlagwortet wird. Fehlt ein Schlagwort oder Schreibvarianten, bleibt das Bild unauffindbar. 

Dieses System kombiniert klassische Erschließungsdaten mit modernen **lokalen KI-Modellen**:
* **OpenCLIP (ViT-B-32):** Versteht visuelle Konzepte, Szenen, Architekturen und Gegenstände in Bildern. Sie können in natürlicher Sprache suchen (*„gotischer Altar“*, *„Soldaten im Schützengraben“*, *„Marktplatz mit Kutsche“*), ohne dass diese Begriffe vorher eingetippt wurden.
* **Archivische Metadaten-Fusion:** Liest automatisch vorhandene Bildheader (EXIF, TIFF-Tags, IPTC Core, XMP/Dublin Core) sowie kuratierte Begleitdateien (JSON-Sidecars) ein und stellt diese strukturiert dar.
* **InsightFace (ArcFace & RetinaFace):** Erkennt Gesichter auf historischen Fotos, selbst bei gealterten, kontrastarmen oder beschädigten Scans (optional aktivierbar).
* **DBSCAN-Clustering:** Gruppiert mehrfach auftretende Gesichter vollautomatisch zu Personen-Clustern. Sie können einer Person einmalig einen Namen zuweisen (*„Bischof Müller“*), und alle Fundstellen im Archiv werden synchronisiert.
* **100 % lokal & datensparsam:** Keine Cloud, keine externen APIs, keine CDNs. Alle Daten und Vektoren verbleiben ausschließlich auf Ihrem Rechner. Standardmäßig ist die biometrische Gesichtserkennung deaktiviert (DSGVO Art. 9).

---

## 2. System starten & beenden

Das System besteht aus zwei Komponenten:
1. **Qdrant (Vektordatenbank):** Speichert die mathematischen Merkmalsvektoren persistent im Ordner `./qdrant_storage`.
2. **FastAPI-Server:** Stellt die Suchlogik, die Metadaten-Dienste und die Weboberfläche bereit.

### Starten

Öffnen Sie ein Terminal im Projektverzeichnis:

```bash
cd /pfad/zum/Bildersuche

# 1. Vektordatenbank Qdrant starten
./start_qdrant.sh
# alternativ: docker compose up -d

# 2. Webserver starten
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Öffnen Sie nun Ihren Webbrowser (z. B. Firefox oder Chromium):
* **Web-Frontend:** [http://localhost:8000/](http://localhost:8000/)
* **API-Dokumentation (Swagger UI):** [http://localhost:8000/docs](http://localhost:8000/docs)
* **Qdrant-Datenbank-Dashboard:** [http://localhost:6333/dashboard](http://localhost:6333/dashboard)

### Beenden

* Den Webserver im Terminal mit `Strg + C` beenden.
* Die Datenbank stoppen:
  ```bash
  docker compose stop
  ```

---

## 3. Eigene Bildbestände einlesen (Indexierung)

### Methode A: Komfortables Einlesen über das Web-Frontend (Empfohlen)

Sie können Bildbestände direkt im Webbrowser einbinden, ohne die Konsole öffnen zu müssen:
1. Wechseln Sie im Web-Frontend in den Reiter **„Archiv / Ordner“** bzw. **„Bestand einbinden“**.
2. Nutzen Sie den interaktiven Ordner-Browser, um zu Ihrem Bildverzeichnis zu navigieren.
3. Klicken Sie auf **„Ordner prüfen“**: Das System analysiert blitzschnell die Dateianzahl, zeigt Stichproben an und gleicht ab, wie viele Bilder bereits in der Datenbank existieren.
4. Klicken Sie auf **„Ordner indexieren“**:
   * Der Import wird als **vollständig isolierter Betriebssystem-Prozess** im Hintergrund gestartet (`app.workers.indexing_worker`).
   * Der Webserver bleibt vollständig reaktionsschnell und kann normal weitergenutzt werden.
   * Ein Live-Fortschrittsbalken zeigt den aktuellen Verarbeitungsstand in Echtzeit an.
   * Sämtliche Ausgaben des Workers werden in `.cache/indexing_worker.log` protokolliert.
   * **100 % Speichersicherheit:** Nach Abschluss des Jobs gibt der Subprozess den gesamten Speicher (C-Heap, ONNX, PyTorch) restlos an das Betriebssystem zurück.

### Methode B: Einlesen über die Konsole (CLI `indexer.py`)

Für automatisierte Skripte oder Cron-Jobs steht das CLI-Tool `indexer.py` bereit:

```bash
# 1. Standard: Nur semantische Bild- & Metadatensuche (ressourcenschonend, DSGVO-konform)
.venv/bin/python indexer.py --source-dir /pfad/zu/den/archivbildern

# 2. Mit biometrischer Gesichtserkennung & automatischem Personen-Clustering
.venv/bin/python indexer.py --source-dir /pfad/zu/den/archivbildern --enable-faces --cluster-faces

# 3. Synchronisation: Gelöschte Dateien aus dem Index entfernen und neue aufnehmen
.venv/bin/python indexer.py --source-dir /pfad/zu/den/archivbildern --sync

# 4. PREMIS Fixity-Unversehrtheitsprüfung (Integritätsaudit gegen Bit-Rot / Datenkorruption)
.venv/bin/python indexer.py --verify-fixity
```

### Parameter-Übersicht (CLI)

| Parameter | Beschreibung |
| :--- | :--- |
| `--source-dir /pfad`, `-s` | Pfad zum Ordner mit Bilddateien. Durchsucht automatisch alle Unterordner rekursiv. (Optional bei `--verify-fixity`). |
| `--verify-fixity` | **PREMIS / Nestor Dual-Fixity-Audit**: Prüft kryptografische **SHA-256 und SHA-512** Prüfsummen aller archivierten Originaldateien auf Bit-Rot und Dateimanipulation (DIN 31644, 100 % offline, 0 MB GPU-Overhead). |
| `--no-calculate-missing` | Berechnet bei der Fixity-Prüfung fehlende Hashes für Altbestände nicht automatisch nach. |
| `--enable-faces` | Erzwingt die biometrische Gesichtserkennung (InsightFace/ArcFace) für diesen Lauf. |
| `--skip-faces` | Deaktiviert die Gesichtserkennung explizit (spart ~1,5–2 GB Arbeitsspeicher). |
| `--cluster-faces` | Führt nach dem Einlesen das DBSCAN-Clustering durch, um erkannte Personen zusammenzufassen. |
| `--batch-name "Name"` | Sprechender Bestandsname für das archivische Akzessionsjournal / Provenienz. |
| `--batch-notes "Text"` | Optionale Provenienz-Notizen zum importierten Bestand. |
| `--prune` | **Bereinigung (Art. 17 DSGVO)**: Löscht Vektoren aus Qdrant, deren Bilddateien im Quellordner nicht mehr existieren. |
| `--sync` | **Vollständige Synchronisation**: Führt erst `--prune` aus und liest anschließend neue Bilder ein. |
| `--batch-size 32` | Anzahl der Bilder pro Rechenschritt (Standard: 32). |
| `--dry-run` | Vorschau: Scannt den Ordner und zeigt neue/gelöschte Dateien an, ohne Änderungen in der DB vorzunehmen. |
| `--force`, `-f` | Erzwingt die Neuindexierung bereits eingelesener Dateien. |

### Unterstützte Dateiformate
* `.jpg`, `.jpeg`
* `.png`
* `.webp`
* `.tif`, `.tiff` (auch historische Drucke, Großformate und CMYK-Scans)

> [!NOTE]
> **Inkrementelle Speicherung & Idempotenz:** Das System erzeugt für jeden relativen Dateipfad eine feste UUIDv5. Wenn Sie später neue Bilder in denselben Ordner ablegen und den Import erneut starten, werden **nur neu hinzugekommene Bilder** berechnet. Bereits vorhandene Bilder werden übersprungen.

> [!TIP]
> **Automatisches vs. manuelles Clustering bei Großbeständen:**
> Bei Archiven mit mehr als 5.000 Gesichtern wird das automatische Clustering nach dem Import sicherheitshalber übersprungen, um lange Wartezeiten nach dem Import zu vermeiden. Sie können das Personen-Clustering jederzeit gezielt im Reiter **Personen** per Klick auf **„Personen jetzt gruppieren“** starten. Dank optimierter GPU-Tensor-Cores und speicherschonendem Streaming dauert das Clustering von 200.000 Gesichtern nur ca. 15–20 Sekunden und benötigt weniger als 1,5 GB RAM.

---

## 4. Archivische Metadaten & JSON-Sidecars

Für wissenschaftliche Archive ist die Erhaltung und Verknüpfung von Fachmetadaten unerlässlich. Das System liest Metadaten aus mehreren Quellen ein und führt sie zusammen:

### Automatisch extrahierte Quellen
1. **EXIF & TIFF-Header:** Erstellungsdatum (`DateTimeOriginal`), Urheber (`Artist`), Beschreibung (`ImageDescription`), Inventarnummer/Signatur (`DocumentName`, `ImageID`) und Copyright.
2. **IPTC Core:** Titel (`object_name`, `headline`), Urheber (`byline`), Nachweis (`credit`), Schlagwörter (`keywords`) und Erstellungsdatum (`date_created`).
3. **XMP / Dublin Core:** Aus eingebetteten XML-Blöcken (`dc:title`, `dc:creator`, `dc:date`, `dc:description`, `dc:rights`, `dc:subject`).

### Kuratierte JSON-Sidecars (Begleitdateien)
In der musealen Praxis enthalten TIFF-Scans oft veraltete oder scannergenerierte EXIF-Angaben. Über JSON-Begleitdateien können Archivare korrigierte und erweiterte Angaben hinterlegen, **ohne die Master-Bilddatei antasten zu müssen**.

Legen Sie im gleichen Verzeichnis wie das Bild eine Begleitdatei ab:
* Für `glasplatte_042.tif`: entweder `glasplatte_042.json` oder `glasplatte_042.tif.json`.

**Beispiel einer JSON-Sidecar-Datei:**
```json
{
  "title": "Historischer Marktplatz mit Wochenmarkt",
  "creator": "Atelier Heinrich Kramer",
  "date": "1912-09-18",
  "signature": "Hist-Archiv-1912-A42",
  "description": "Blick von der alten Rathausgalerie auf den belebten Wochenmarkt mit Ochsenkarren und Marktständen.",
  "keywords": ["Marktplatz", "Wochenmarkt", "Kutsche", "Rathaus", "Bürgertum"],
  "copyright": "Gemeinfrei (Public Domain Mark 1.0)"
}
```

> [!TIP]
> Angaben in der JSON-Sidecar-Datei haben Vorrang vor Kamera-Headerdaten und überschreiben fehlerhafte Scanner-Angaben.

---

## 5. Nutzung des Web-Frontends

Nach dem Start erreichen Sie die Oberfläche unter **[http://localhost:8000/](http://localhost:8000/)**.

### Benutzer-Anmeldung & Rollenmodell (RBAC)
Rechts oben in der Menüleiste befindet sich die Benutzeranmeldung (**„Anmelden“**):
* **Rolle „Lesesaal“ (`viewer`):**
  * Gedacht für Gastforscher, Wissenschaftler und Recherche im Lesesaal.
  * Kann alle Bilder suchen, filtern, vergrößern (Deep Zoom), Leuchttische anlegen und Kontaktabzüge/PDFs exportieren.
  * **Datenschutz (§ 11 KDG):** Kein Zugriff auf unbestätigte Gesichtscluster oder biometrische Rohdaten. Schreibfunktionen (Metadaten-Speicherung, OCR-Korrektur) sind gesperrt.
* **Rolle „Kurator / Archivar“ (`curator`):**
  * Fachkräfte des Archivs: Erfassen und Korrigieren von Metadaten, 1-Klick-Handschriften-KI (OCR/HTR), Freigabe von Personen-Clustern, Anreicherung mit GND/Iconclass-Normdaten.
* **Rolle „Administrator“ (`admin`):**
  * Vollzugriff: Bestände neu einbinden, Massen-Imports starten, Fixity-Unversehrtheitsprüfungen durchführen, System-Pruning und Benutzerkonten verwalten.

---

### Tab 1: Freitext-Suche & Historische Zeitleiste
1. **Suchleiste:** Geben Sie ein Motiv, ein Thema, eine Epoche oder einen Personennamen ein (z. B. *„gotischer Altar“*, *„Marktplatz 1910“*, *„Soldaten im Feld“* oder *„Bischof Ulrich“*).
2. **Historische Zeitleiste & Facettierung (Button *„⏱️ Zeitleiste & Filter“*):**
   * **Epochen-Schnellauswahl:** Filtern Sie die Treffer mit einem Klick nach geschichtlichen Zeiträumen (*„Vor 1900“*, *„1900–1918“*, *„1918–1933“*, *„1933–1945“*, *„1945–1970“*, *„Ab 1970“*).
   * **Stufenloser Dual-Range-Slider:** Grenzen Sie das Aufnahmejahr exakt von/bis ein.
   * **Fotografen- & Signatur-Facetten:** Dynamische Auswahllisten zeigen alle im Bestand vertretenen Urheber und Signaturen inklusive der Anzahl zugehöriger Digitalisate.
   * **Filter-Pills:** Aktive Filterkriterien werden als übersichtliche Badges über den Suchergebnissen angezeigt und können einzeln per `✕`-Button oder gesammelt zurückgesetzt werden.
3. **Hybride Personensuche:** Sobald Sie nach dem Namen einer erfassten Person suchen, erkennt das System dies automatisch. Treffer, auf denen diese Person zu sehen ist, werden mit **100 % Relevanz** ganz oben platziert und mit einem Personen-Badge (z. B. `👤 Bischof Ulrich`) optisch hervorgehoben.
4. **Relevanz-Filter (Schwellenwert):**
   * *Standard (ab 23 %)*: Filtert unpassende Zufallstreffer aus (empfohlen).
   * *Streng (ab 25 %)*: Zeigt nur sehr eindeutige Treffer.
   * *Locker (ab 20 %)*: Zeigt auch Bilder mit entfernter thematischer Ähnlichkeit.
   * *Alle Treffer*: Zeigt stets die nächsten mathematischen Nachbarn.
5. **Ergebnis-Karten:** Jedes Bild zeigt den berechneten Score (z. B. `78% Score`), den archivalischen Titel, den Dateinamen, Tags für Datierung/Signatur sowie erkannte Personen.

### Tab 2: Personen, Cluster & Kuratierung
*(Nur aktiv, wenn `ENABLE_FACE_RECOGNITION=true` bzw. der Gesichtserkennungs-Schalter aktiv ist)*
1. **Echtzeit-Suchfeld & Schnellfilter:**
   * **Suchleiste:** Filtern Sie die Personenliste in Echtzeit nach Namen oder Cluster-ID.
   * **Filterchips:** Wechseln Sie mit einem Klick zwischen *„Alle“*, *„Benannt“* (nur Personen mit vergebenem Klarnamen) und *„Unbenannt“* (offene Personen-Cluster zur Erschließung).
2. **Cluster-Übersicht:** Zeigt runde Porträtausschnitte aller Gesichter, die die KI als dieselbe Person identifiziert hat, inklusive Anzahl der Vorkommen im Archiv.
3. **Cluster ansehen:** Klick auf eine Person öffnet die Detailansicht mit allen Archivbildern, auf denen die Person vorkommt. Das Gesicht wird auf jedem Scan präzise mit einer goldenen Bounding Box umrahmt (inkl. automatischer EXIF-Entzerrung bei hochformatigen oder gedrehten Scans).
4. **Klarname zuweisen & Autovervollständigung:**
   * Tragen Sie den Personennamen ein (z. B. *„Bischof Ulrich“*). Eine archivweite Vorschlagsliste (`datalist`) schlägt bereits bekannte Namen vor.
   * Der Name wird allen Gesichtern dieser Person in der Datenbank zugewiesen und automatisch für die Freitextsuche in den Bildmetadaten synchronisiert.
5. **Klickbare Gesichts-Bounding-Boxes:**
   * Im Bild-Modal können Sie Gesichter direkt auf dem Canvas oder über den Stift-Button (`✏️`) in der rechten Seitenleiste anklicken, um Personen sofort zu benennen.
   * Auch einzelne Porträts ohne Cluster (*Noise Faces*) können direkt erschlossen und benannt werden.
6. **Leuchttisch-Stapelverarbeitung (*„Person zuweisen“*):**
   * Weisen Sie mehreren ausgewählten Bildern auf dem Leuchttisch gleichzeitig eine dargestellte Person zu (`metadata.persons`, Qdrant-Vektorpayload und XMP-Sidecar `Iptc4xmpExt:PersonInImage`).
7. **Cluster zusammenführen (Merge):**
   * Mit dem Button **„Zusammenführen…“** können Sie zwei getrennte Cluster vereinen (z. B. wenn eine Persönlichkeit in jungen Jahren und im Seniorenalter getrennt gruppiert wurde).
8. **Falsch zugeordnete Gesichter ausschließen (Split / „Nicht diese Person“):**
   * Auf jeder Bildkarte in der Cluster-Detailansicht befindet sich der Button **„Entfernen“** (*„Nicht diese Person“*).
   * Entfernt ein versehentlich zugeordnetes Porträt aus dem Cluster und aktualisiert das Elternbild, ohne die übrigen Gesichter zu verändern.
9. **Cluster neu berechnen:** Ein Klick auf *„Cluster neu berechnen“* führt das DBSCAN-Clustering über alle archivierten Gesichter erneut aus.
10. **Resiliente Netzlaufwerk-Einbindung (NAS / SMB / GVFS):**
    * Befinden sich Originalscans auf einem externen Netzlaufwerk (NAS) und dieses ist vorübergehend nicht eingehängt, zeigt das System stilvolle Ersatz-Silhouetten.
    * Sobald das NAS im Dateimanager eingehängt wird, erkennt das System die Freigabe vollautomatisch und liefert sofort die echten Gesichts-Crops und Archivbilder aus – selbst wenn sich der dynamische GNOME-GVFS-Mountpoint (z. B. durch IP- oder mDNS-Wechsel) geändert hat. Eine erneute Indexierung ist nicht erforderlich.
11. **Biografischer Lebenszeitstrahl & Altersberechnung (Button *„Lebenszeitstrahl“*):**
    * Öffnet ein dediziertes Biografie-Modal zur Erfassung von Lebensstationen (Geburtsjahr, Priesterweihe, Bischofsweihe, Sterbejahr, GND-Normdaten).
    * Ordnet alle Porträts der Person chronologisch an und berechnet automatisch das Lebensalter zum Aufnahmezeitpunkt (`Aufnahmejahr - Geburtsjahr`) inklusive Zuordnung zu klerikalen Lebensphasen (*Alumnus/Seminarist, Priesterjahre, Bischofsamt, Altersphase*).
12. **Altersinvariante Cluster-Vorschläge (Cross-Decade Tracking):**
    * Das System analysiert archivweit Gesichtsmerkmale über Zeitspannen von mehr als 15 Jahren und schlägt mögliche Übereinstimmungen vor (z. B. junger Kaplan 1920 vs. gealterter Dompropst 1965).
    * Bestätigung und Zusammenführung erfolgen mit einem einzigen Klick direkt aus dem Vorschlagsbanner.
13. **Revisionsdaten & Historie:**
    * Im Header jedes Personen-Clusters dokumentiert ein Info-Widget den aktuellen Prüfstatus (`VERIFIED` oder `KI_AUTO`), das Datum der letzten Bearbeitung, den bearbeitenden Archivar sowie die lückenlose Historie früherer Namen.

### Tab 3: Bestände & Upload
Ermöglicht das Hinzufügen von Bildern direkt über die Weboberfläche:
1. **Bestehende Ordner ohne Verschieben einbinden:**
   * **Grafische Verzeichnisauswahl (Button *„Auswählen…“*):** Öffnet einen interaktiven Dateisystem-Browser direkt im Webinterface mit Schnellzugriff auf Netzlaufwerke (GVFS/NAS), Persönlichen Ordner (`~`), Projekt-Daten oder Festplatten-Mounts (`/media`, `/mnt`). Sie können sich bequem durch Unterordner klicken und den gewünschten Bestand per Klick übernehmen – ganz ohne Pfad-Tippfehler.
   * **Manuelle Pfadeingabe:** Unterstützt absolute Pfade, Tilde-Auflösung (`~/Bilder`) sowie GVFS-Netzwerk-Mounts (`/run/user/1000/gvfs/...`).
   * **Vorschau-Button:** Prüft vorab die Erreichbarkeit, zählt die enthaltenen Bilddateien und Sidecars und zeigt Beispieldateien an.
   * **Ordner jetzt indexieren:** Bindet das Verzeichnis sicher in die Pfad-Sandbox ein (`ALLOWED_IMAGE_DIRS`) und indexiert alle Bilder inkrementell vor Ort.
2. **Neue Scans per Drag-and-Drop hochladen:**
   * Ziehen Sie Bilddateien (JPG, PNG, WEBP, TIF/TIFF) und optionale `.json`-Sidecars direkt in die gestrichelte Ablagezone.
   * Das System speichert die Dateien im Archiv und berechnet sofort alle Merkmals-Embeddings und Metadaten.
3. **Resilientes Ingest-Fehlerjournal (Reject Log) & Quarantäne:**
   * Unterhalb des Import-Bereichs dokumentiert das Fehlerjournal beschädigte, korrupte oder nicht lesbare Scans mit Zeitstempel und genauer Fehlerursache.
   * Archivare können betroffene Dateien per 1-Klick in den geschützten Ordner `data/quarantine/` verschieben oder nach Behebung erneut scannen.
4. **Automatisierte Online-Backups & Snapshots:**
   * Ermöglicht das sofortige Anlegen eines atomaren SQLite-Backups (`VACUUM INTO`) sowie das Erstellen und lokale Herunterladen von Qdrant-Vektor-Snapshots (`.snapshot`) direkt über das Webinterface (optional auch periodisch per `BACKUP_AUTO_ENABLED=true`).
   * Eine übersichtliche Snapshot-Tabelle listet alle Datensicherungen mit Zeitstempel und Dateigröße auf.
5. **Findbuch-CSV/Excel-Synchronisation:**
   * Laden Sie bestehende Erschließungstabellen (CSV) hoch, um Altdaten aus ACTApro, Faust oder Excel abzugleichen.
   * Automatische Erkennung relevanter Spalten (Signatur, Titel, Datierung, etc.) mit Vorschau und 1-Klick-Zusammenführung mit vorhandenen Scans.

### Tab 4: Digitaler Leuchttisch, Kollektionen & Stapel-Katalogisierung
Der digitale Leuchttisch dient als visuelle Arbeitsmappe für Kuration, Ausstellungen, Publikationen und den standardisierten Datenaustausch:
1. **Bilder sammeln:** Fügen Sie beliebige Suchergebnisse oder Gesichts-Cluster per Klick auf das Leuchttisch-Symbol (`📌`) zur Arbeitsmappe hinzu.
2. **Kuratoren-Kollektionen & Virtuelle Ausstellungen:**
   * Erstellen Sie eigene thematische Mappen (z. B. *„Bischofsporträts 19. Jh.“*, *„Altaraufsätze Barock“*) mit Titel, Kurator und Erläuterungen.
   * Weisen Sie die Bilder des Leuchttischs gesammelt einer Kollektion zu oder laden Sie bestehende Kollektionen zur Weiterarbeit.
3. **Stapel-Metadatenkatalogisierung & Signatur-Sequenzierung:**
   * Markieren Sie mehrere Bilder auf dem Leuchttisch und klicken Sie auf **„Stapel-Metadaten“**.
   * Vergeben Sie einheitliche Angaben (Datierung, Fotograf, Rechte) und nutzen Sie die intelligente Signatur-Sequenzierung mit Zählern (`Archiv-2024-{seq:03d}` erzeugt automatisch fortlaufende Nummern `001`, `002`, `003`...).
4. **Archivische Notizen:** Zu jedem Bild auf dem Leuchttisch können arbeitsmappen-spezifische Kurationsnotizen erfasst werden.
5. **Multi-Format-Export:**
   * **PDF-Kontaktabzug:** Druckfähiges DIN-A4-Dokument (wahlweise als 2x3 Raster-Kontaktabzug oder Einzeldossier).
   * **Findbuch (CSV):** Excel-kompatible Tabelle (UTF-8 mit BOM, Semikolon) nach ISAD(G) / Dublin Core für Archivinformationssysteme (AIS).
   * **EAD3 (XML):** Standardkonformes *Encoded Archival Description Version 3* Findbuch nach ISAD(G) für das *Archivportal-D*, das *Bundesarchiv* und kommunale/kirchliche Fachsoftware (*ScopeArchiv, ACTApro, Augias*).
   * **LIDO 1.1 (XML):** Standardisiertes *Lightweight Information Describing Objects* Metadatenpaket zur direkten Einlieferung von Bild- und Kunstbeständen an die *Deutsche Digitale Bibliothek (DDB)* und die europäische Kulturplattform *Europeana*.
   * **XMP-Sidecars (ZIP):** Paket aller Dublin Core & MWG-Regionen `.xmp`-Dateien zur Weitergabe an Fotografen und Bildagenturen.

### Bild-Detailansicht (Modal)
Klick auf ein beliebiges Bild öffnet die vergrößerte Detailansicht:
* **Bild & Bounding Boxes:** Anzeige des Bildes mit interaktiven Markierungen aller erkannten Gesichter. Gesichtsrahmen lassen sich über den Button oben rechts jederzeit ein- oder ausblenden.
* **Archiv-Metadaten & Bearbeitung (Rechte Seitenleiste):** 
  * *Bearbeiten-Tab (Non-destruktiv):* Feinjustierung von Helligkeit, Kontrast, Gamma, Schärfung, Begradigung, Sättigung und Negativ-Invertierung.
    * **↶ Rückgängig (Undo) & ↷ Wiederholen (Redo):** Jeder Bearbeitungsschritt (Schieberegler, Presets, Drehung, Spiegelung, Zuschnitt) wird in einem Verlaufspuffer gespeichert. Über die Buttons oder die Tastenkürzel **`Strg + Z`** (Rückgängig) und **`Strg + Y`** (Wiederholen) können Anpassungen schrittweise zurückgenommen oder wiederhergestellt werden.
    * **↺ Alles auf Null:** Setzt alle Regler, Transformationen und Zuschnitte mit einem Klick auf den neutralen Urzustand zurück (wird ebenfalls im Verlauf gesichert und kann bei versehentlichem Klick sofort per Rückgängig restauriert werden).
    * **Vorher/Nachher-Vergleich:** Mit dem Button **„Original“** (gedrückt halten) oder dem **Split-Slider** (Taste `S`) lässt sich das Ergebnis jederzeit stufenlos mit dem Original vergleichen.
* **Zweiblatt-Logik & 3D-Karten-Flip (Recto / Verso):**
  * Handelt es sich um ein Vorder-/Rückseiten-Paar (z. B. `foto_01_r.jpg` und `foto_01_v.jpg` oder `_recto`/`_verso`, `_vorderseite`/`_rueckseite`, `_a`/`_b`), erkennt das System die Partnerdatei automatisch.
  * In der Menüleiste erscheint der Button **`🔁 Rückseite / Vorderseite`**. Durch Klick oder die Schnelltaste **`V`** bzw. **`U`** dreht sich das Bild in einer flüssigen 3D-Karten-Animation um 180° um.
  * In der Seitenleiste unter **📄 Rückseite & Notizen** können handschriftliche Vermerke, Stempelabdrücke und Transkriptionen eingegeben und gespeichert werden. Diese Notizen werden direkt mit dem Bild verknüpft und in der Volltextsuche indexiert.
* **IIIF Image & Presentation API 3.0 (Deep Zoom & Externe Viewer):**
  * Der Button **`Deep Zoom`** schaltet auf den hochauflösenden, lokalen OpenSeadragon-Kachelbetrachter um.
  * Ermöglicht stufenloses Hineinzoomen bis auf die Pixelebene historischer Großformate und Glasplatten – völlig ohne RAM-Überlastung des Browsers.
  * **IIIF Presentation 3.0 Manifest:** Über `/api/iiif/{identifier}/manifest.json` steht ein vollwertiges Manifest nach W3C/IIIF-Spezifikation bereit. Bei Zweiblatt-Scans (Recto/Verso) werden automatisch 2 Canvases bereitgestellt – ideal für Mirador oder Universal Viewer.
* **WORM-Schutz & Non-destruktive Drehungen:**
  * Historische Archiv-Master sind über das WORM-Prinzip (`ARCHIVE_READ_ONLY_MASTERS = True`) vor jedem Überschreiben geschützt.
  * Über die Tasten `↺ 90° links` / `↻ 90° rechts` (bzw. Taste `R`) rotierte Bilder werden non-destruktiv in der SQLite-Datenbank (`rotation_cw`) hinterlegt. Kacheln und Thumbnails werden im Cache bedarfsgerecht orientiert, während das Bildoriginal bitgenau erhalten bleibt.
* **Schutzfristen, Sperrvermerke & Embargo (KDG § 29 / KAO):**
  * Bilder und Gesichts-Cluster können mit Sperrvermerken und Embargodaten versehen werden (`POST /images/protection` bzw. `POST /faces/clusters/{id}/protection`).
  * Für Lesesaal-Gäste (`viewer`) werden gesperrte oder noch unter Schutzfrist stehende Bestände in Suche, Details, Geo, Netzwerk, OCR/Zweiblatt sowie Exporten ausgefiltert; direkte Zugriffe über Bildabruf, IIIF oder PREMIS werden mit **HTTP 403 Forbidden** blockiert. Archivare und Administratoren behalten Lese- und Kuratierungszugriff.
  * **KDG-Schutzfristen-Ampel (`GET /api/archive/kdg/protection-traffic-light`):** Listet bereits abgelaufene sowie in Kürze endende Sperrfristen (inklusive gesetzlicher Fristen aus Geburts-/Sterbejahr) übersichtlich für Kuratoren auf.
* **Erweiterte Archiv-Intelligenz & Restaurierungs-Dossier:**
  * **Volltext-Snippets & Stapel-OCR:** Treffer in OCR-Texten oder Rückseiten-Notizen werden direkt als Textausschnitt auf den Ergebniskarten angezeigt; fehlende Rückseiten-OCR kann asynchron per `POST /api/archive/ocr/batch` nachgeholt werden.
  * **Fotoatelier-Lexikon & Plausibilitätsprüfung (`GET /api/archive/intelligence/analyze`):** Gleicht Atelierstempel gegen historische Wirkungszeiträume ab und prüft Bilddatierungen gegen Lebensdaten, Priester-/Bischofsweihe sowie Kirchenjahr-Ereignisse.
  * **DIN-EN-16095-Restaurierungs-Dossier (`GET /api/archive/conservation/dossier/pdf`):** Exportiert druckfähige PDF-Zustandsberichte inklusive eingezeichneter Schadensmarkierungen und Fixity-Nachweis.
* **Biometrie-Löschung (Purge nach KDG § 23):**
  * Über `POST /faces/clusters/{id}/purge-biometrics` können alle biometrischen Vektoren und Bounding-Boxes einer Person unwiderruflich gelöscht werden, während die historischen Bildmaster als denkmalpflegerisches Kulturgut erhalten bleiben.
* **Revisionssicheres De-Accessioning & Audit-Export:**
  * Vor endgültigen Löschungen erfasst das De-Accessioning-Protokoll unveränderlich Signatur, Titel, SHA-256, SHA-512 und den Rechtsgrund.
  * Über `GET /system/audit-log/export` können Audit-Trails als JSON oder CSV für Datenschutzprüfungen heruntergeladen werden.
* **Bildausschnitt-Suche (Crop-to-Search):**
  * Klicken Sie auf **„Ausschnitt suchen“** und ziehen Sie mit der Maus einen Rahmen um ein Motivdetail (z. B. ein Altaraufsatz, Wappen, liturgisches Gerät oder Inschrift).
  * Das Backend schneidet das Detail zu, berechnet das Embedding und findet alle Scans mit diesem oder ähnlichen Motiven.
* **Handschriften-KI & Texterkennung (OCR / HTR):**
  * Im Tab **„Texterkennung (OCR/HTR)“** in der rechten Seitenleiste können handschriftliche Vermerke, Stempel und Drucktexte mit einem Klick entziffert werden.
  * **Profil-Auswahl:**
    * *✨ Auto-Erkennung*: Erkennt automatisch gemischte Druck- und Handschriften.
    * *✍️ Handschrift / Notizen (HTR Sauvola)*: Spezialisierte lokale Sauvola-Binarisierung zur Isolierung feiner Tinten- und Bleistiftstriche auf vergilbtem Papier (unterdrückt Durchscheinen von Rückseiten).
    * *🔤 Druck / Typoskripte*: Klassisches OCR-Profil für Typoskripte, Karteikarten und moderne Bücher.
    * *📜 Frakturschrift (Altdeutsch)*: Verwendet historische Sprachmodelle (`frk`, `deu_latf`) für alte Druckschriften.
    * *⛪ Kirchliches Latein & Liturgica*: Spezialprofil für kirchliches Latein (`lat`) mit kuratierten Fachwörterbüchern (z. B. *Tabernaculum, Ciborium, Consecratio, Casula*).
    * *🔍 Stempel & Randvermerke*: Sparse-Text-Modus für Datumsstempel und Signaturen am Bildrand.
  * **Text korrigieren & speichern:** Der erkannte Text kann direkt im Textfeld redigiert und mit dem Button **„Text speichern“** dauerhaft in SQLite und Qdrant hinterlegt werden. Bei der nächsten Suche ist das Bild sofort über diese Worte auffindbar.
* **Normdaten-Anreicherung (GND & Iconclass) & Trägererkennung:**
  * **Thesaurus-Vorschläge:** Über die integrierte Offline-Normdatenbank schlägt das System passende GND-Begriffe (Personen, Sakralbauten, liturgische Gefäße, Paramente) und Iconclass-Notationen vor.
  * **Physikalische Trägeranalyse:** Erkennt automatisch historische Foto-Verfahren (Albuminabzüge im Sepiaton, Silbergelatine-SW-Abzüge, Cyanotypien / Eisenblaudrucke) und schätzt historische Formate (z. B. Carte de Visite).
* **Konservatorische Zustandsdokumentation & Schadenskartierung:**
  * Im Tab **„Zustand & Schäden“** können Restauratoren und Archivare Erhaltungsstufen nach DIN EN 16095 / ICOM-CC vergeben (Stufe I *Stabil*, Stufe II *Gut*, Stufe III *Gefährdet*, Stufe IV *Akut gefährdet / Quarantäne*).
  * **Interaktive Schadenskartierung:** Zeichnen Sie mit der Maus Bounding-Boxen um Schäden direkt auf dem Bildscan (unterstützt *Silberspiegelung, Essigsäure-Syndrom / Azetatzerfall, Glasbruch, Stockflecken, Risse/Knicke, Fehlstellen, Vergilbung, Verschmutzung*).
  * Das System schlägt automatisch Erhaltungsstufen vor (`suggest_preservation_level`) und bettet diese normkonform in das PREMIS-3.0-XML (`<premis:preservationLevel>`) ein.
* **Bistums-Gazetteer & Historische Georeferenzierung:**
  * Wählen Sie in der Seitenleiste Pfarreien, Dekanate und historische Kirchengebäude aus der integrierten Geodatenbank aus.
  * GPS-Koordinaten werden automatisch verknüpft und können im Suchfrontend zur regionalen Eingrenzung genutzt werden.
* **Langzeit-Bestandserhaltung & PREMIS 3.0 Export (Dual-Fixity & Preservation Level):**
  * Über das Aktionsmenü kann ein standardkonformer **PREMIS 3.0 XML-Datensatz** nach ISO 14721 heruntergeladen werden. Er belegt die kryptografische Unversehrtheit über **Dual-Checksummen (SHA-256 und SHA-512)**, den ICOM-Erhaltungszustand und den vollständigen Lebenszyklus des Digitalisats für übergeordnete Archive.
* **Adobe XMP Sidecars:**
  * Über das Dropdown-Menü **„XMP“** lassen sich Dublin-Core-konforme `.xmp`-Metadaten-Dateien herunterladen oder direkt neben dem Original-Masterbild auf der Festplatte sichern.
* **Navigation & Schließen:**
  * **✕ Schließen:** Oben rechts befindet sich ein prominenter, fest verankerter Schließen-Button (auch per Taste `Esc`).
  * **Aus Personen-Clustern:** Wurde das Bild aus einem Personen-Cluster geöffnet, erscheint sowohl oben links (`← Zur Übersicht`) als auch im Personen-Kontrollbanner ein gut sichtbarer Button **`← Zurück zur Übersicht`**, der direkt zur Kachelansicht dieser Person zurückführt.

---

### Tastaturkürzel (Schnellübersicht)

Drücken Sie jederzeit die Taste **`?`** in der Web-Oberfläche, um die Tastaturhilfe einzublenden:

| Taste | Funktion |
| :--- | :--- |
| **`Esc`** | Modal, Detailansicht oder Vollbild schließen / Zurück zur Übersicht |
| **`V`** oder **`U`** | Zweiblatt 3D-Karten-Flip (Wenden zwischen Vorder- und Rückseite) |
| **`F`** | Vollbild-Leinwand ein- und ausschalten |
| **`S`** | Vorher/Nachher Split-Slider im Bild-Modal umschalten |
| **`L`** | Archiv-Lupe (250 % Detailvergrößerung) ein- und ausschalten |
| **`R`** | Bild um 90° im Uhrzeigersinn drehen |
| **`I`** | Negativ/Positiv-Invertierung umschalten |
| **`+`** / **`-`** | Zoom im Bild-Modal vergrößern / verkleinern |
| **`0`** | Zoom-Stufe auf 100 % zurücksetzen |
| **`→`** / **`←`** | Nächstes bzw. vorheriges Bild der Suchergebnisse öffnen |
| **`/`** | Suchfeld sofort fokussieren und Eingabe beginnen |
| **`Strg` + `Z`** | Letzte Bildbearbeitung rückgängig machen (Undo) |
| **`Strg` + `Y`** | Rückgängig gemachte Bildbearbeitung wiederherstellen (Redo) |
| **`?`** | Tastaturkürzel-Übersicht anzeigen |

---

## 6. Häufige Fragen & Besonderheiten

### Warum erhalte ich Treffer für Wörter, die im Bild gar nicht vorkommen?
Im Gegensatz zu einer reinen Textsuche in einer Datenbank arbeitet eine Vektorsuche nach dem Prinzip der **„Nächsten Nachbarn“ (k-NN)**:
* Jedes Bild und jede Suchanfrage ist ein Punkt im 512-dimensionalen Vektorraum.
* Wenn Sie nach *„Dampflokomotive“* suchen, aber kein Bild eine Lokomotive zeigt, ermittelt die Datenbank diejenigen Bilder, die dieser Anfrage noch am wenigsten unähnlich sind.
* **Lösung:** Nutzen Sie den Relevanz-Filter in der Suchleiste (*„Standard (ab 23%)“*). Dann erhalten Sie bei fehlenden Motiven korrekterweise **0 Treffer**.

### Funktionieren auch TIFF-Dateien im Browser?
Ja. Webbrowser wie Firefox oder Chrome können TIFF-Dateien gewöhnlich nicht direkt anzeigen. Das Backend wandelt TIFF- und CMYK-Bilder für das Web-Frontend **automatisch und verlustfrei über einen Thumbnail-Cache nach JPEG um**. Ihre Originaldateien auf der Festplatte bleiben unverändert.

### Werden GPU / CUDA unterstützt?
Ja. Das System prüft beim Start via PyTorch, ob eine kompatible NVIDIA-Grafikkarte verfügbar ist. Ist keine GPU vorhanden oder reicht der Videospeicher nicht aus, schaltet das System automatisch auf optimierte CPU-Inferenz um.

### Wie verhält sich das System bei extrem großen Archiven (> 50.000 Bilder, > 200.000 Gesichter)?
Das System ist speziell für wissenschaftliche Großbestände gehärtet und verfügt über einen mehrstufigen OOM- und Speicherschutz:
* **Prozess-Isolation:** Der Import läuft als eigenständiger Hintergrund-Subprozess. Nach Abschluss gibt der Linux-Kernel den gesamten C-Heap (ONNX, PyTorch, PIL) frei; der Webserver bleibt dauerhaft schlank bei ~180 MB RAM.
* **Periodischer Memory-Flush:** Alle 50 Bilder werden ungenutzte Bildpuffer und CUDA-Speicherbereiche zwangsweise geleert (`gc.collect()`, `empty_cache()`).
* **Chunked-Clustering:** Das Personen-Clustering berechnet Distanzmatrizen blockweise in PyTorch FP16 und gruppiert Gesichter via Union-Find. Dadurch sinkt der Speicherbedarf von ehemals über 50 GB auf unter 1,5 GB RAM bei blitzschneller Ausführung.
* **Docker-Container-Absicherung:** Der Qdrant-Container ist fest auf 16 GB RAM limitiert.

---

## 7. Wartung, Datensicherung & Fehlerbehebung

### Wo liegen die Daten?
* **Die Vektordatenbank:** Liegt im Ordner `./qdrant_storage` (Embeddings von Bildern und Gesichtern).
* **Die Metadaten- & Personendatenbank:** Liegt in `data/archive_metadata.db` (SQLite im WAL-Modus: Klarnamen, Notizen, Recto/Verso-Verknüpfungen und System-Zustände).
* **Der Thumbnail- & Kachel-Cache:** Liegt im Ordner `.cache/thumbnails/` bzw. `.cache/iiif_tiles/` und kann bei Bedarf jederzeit gefahrlos gelöscht werden (wird automatisch neu generiert).
* **Ihre Originalbilder:** Verbleiben immer an ihrem ursprünglichen Speicherort (z. B. auf dem Archiv-Server oder NAS). Das System speichert lediglich Pfade und Merkmale.

### Backup erstellen
Um alle indizierten Merkmale, erkannten Gesichter, Klarnamen und Metadaten-Ergänzungen vollständig zu sichern:
1. Qdrant stoppen: `docker compose stop`
2. Die Datenbank-Verzeichnisse sichern:
   ```bash
   # Vektordatenbank (Embeddings)
   cp -r ./qdrant_storage /pfad/zum/backup/
   # SQLite-Metadaten & Personenzuweisungen
   cp data/archive_metadata.db /pfad/zum/backup/
   ```
3. Qdrant wieder starten: `docker compose start`

### Bitstream Preservation & Fixity-Prüfung (PREMIS / OAIS / DIN 31644)
Zum Schutz vor unbemerktem Datenverlust durch Bit-Rot (schleichende Zersetzung magnetischer oder optischer Datenträger) oder versehentliche Dateimodifikationen:
* Das System berechnet bei jedem Ingest automatisch kryptografische **Dual-Prüfsummen (SHA-256 und SHA-512)** und speichert diese manipulationsgeschützt in SQLite (`metadata.sha256`, `metadata.sha512`) und Qdrant.
* **Autonomer Fixity-Heartbeat-Scheduler:** Der FastAPI-Server startet beim Hochfahren automatisch einen ressourcenschonenden Hintergrundwächter (`FixityHeartbeatScheduler`), der die Bestände in periodischen Zyklen kontinuierlich auf Bit-Rot auditiert, ohne dass manuelle Cronjobs eingerichtet werden müssen.
* **Regelmäßiges Unversehrtheits-Audit via CLI:** Sie können das Unversehrtheits-Audit jederzeit auch manuell über die Konsole ausführen:
  ```bash
  .venv/bin/python indexer.py --verify-fixity
  ```
* Das Tool vergleicht die aktuellen Byte-Streams aller archivierten Master-Dateien mit den archivierten Hashes und gibt einen strukturierten Audit-Bericht aus:
  * `Intakt`: Die Datei ist auf Bit-Ebene anhand beider kryptografischer Hashes (SHA-256 + SHA-512) zu 100 % unverändert erhalten.
  * `Neu initialisiert`: Für Altbestände wurde die initiale Fixity-Baseline gesetzt.
  * `Beschädigt / Bit-Rot`: Alarm! Die Prüfsumme weicht ab (z. B. Hardwaredefekt oder Dateimanipulation).
  * `Fehlend`: Die Master-Datei existiert nicht mehr am gespeicherten Pfad (z. B. versehentlich verschoben oder Netzlaufwerk getrennt).
* **Rückgabewerte für Monitoring-Skripte:**
  * `0`: Alle Dateien intakt.
  * `1`: Fehlende Dateien entdeckt.
  * `2`: Korrupte Dateien (Bit-Rot) entdeckt.

### Nativer Kernel-CIFS-Mount für Netzlaufwerke (NAS / SMB)
Liegen Bildmaster auf einem NAS, wird dringend empfohlen, dieses nicht über den GNOME-Desktop (GVFS) unter `/run/user/1000/gvfs/...` anzubinden, sondern als nativen Linux-Kernel-Mount:
* Verhindert Einfrieren bei Netzwerklatenzen im Kernel `D-State`.
* Bis zu 5-mal höherer Datendurchsatz bei der Indexierung.
* Einrichtungsassistent: `sudo bash scripts/mount_archive_cifs.sh /mnt/archiv_nas`
* Detaillierte Anleitung: [docs/cifs_nas_einbindung.md](docs/cifs_nas_einbindung.md).

### Performance-Tuning für Standard-Büro-PCs
Hinweise und optimale Batch-Größen für Standard-Bürorechner ohne dedizierte GPU (Intel Core i5/i7, 16 GB RAM, reine CPU-Berechnung) finden Sie im Leitfaden [docs/performance_tuning.md](docs/performance_tuning.md).

### Fehlerbehebung

#### „Verbindung zum Server unter localhost:8000 fehlgeschlagen“
* Der FastAPI-Server läuft noch nicht. Starten Sie ihn im Terminal:
  ```bash
  .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
  ```

#### „Verbindung zu Qdrant fehlgeschlagen“
* Der Docker-Container von Qdrant ist gestoppt. Starten Sie ihn mit:
  ```bash
  ./start_qdrant.sh
  ```
  Prüfen Sie den Status im Browser unter [http://localhost:6333/dashboard](http://localhost:6333/dashboard).
