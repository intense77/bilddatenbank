# Lokales, datensparsames Bildarchiv-Suchsystem

Ein datensparsames, ressourcenschonendes und vollständig lokales Suchsystem für historische Bild- und Fotoarchive (GLAM-Bereich: Museen, Archive, Bibliotheken) basierend auf Vektor-Embeddings (OpenCLIP & ArcFace/InsightFace), archivischer Metadaten-Extraktion (EXIF/IPTC/XMP/JSON-Sidecars) und der Vektordatenbank Qdrant.

---

## 🏛️ Archivfachliche & Technische Kernmerkmale

* **100 % Lokaler Betrieb & Datenschutz by Design (Art. 5 / 9 DSGVO / KDG):**
  * Keine Cloud-Verbindungen, keine externen APIs, keine externen CDNs oder Tracking-Skripte.
  * Standardmäßig **deaktivierte biometrische Gesichtserkennung** (`ENABLE_FACE_RECOGNITION=false`) zur Schonung von Arbeitsspeicher (~1,5–2 GB RAM/VRAM-Einsparung) und zur strikten Einhaltung von Art. 9 DSGVO / § 11 KDG. Bei Bedarf granular aktivierbar.
* **Rollenbasiertes Zugriffskontrollmodell (RBAC) & Lesesaal-Schutz:**
  * Strikte Rollentrennung in **Lesesaal** (`viewer`), **Archivar/Kurator** (`curator`) und **IT-Leitung** (`admin`).
  * Schutz biometrischer Daten (§ 11 KDG): Lesesaal-Benutzer haben keinen Zugriff auf unbestätigte Gesichtscluster oder biometrische Rohdaten.
  * Gesalzene PBKDF2-HMAC-SHA256 Passwörter (600k Runden), HttpOnly- und SameSite-Cookies gegen XSS und Session-Hijacking.
* **Handschriften-KI & Kirchliches Latein (HTR / OCR):**
  * Integriertes lokales Tesseract 5 mit adaptiver **Sauvola-Lokalvarianz-Binarisierung** zur Entzifferung von verblichener Tinte und Bleistiftnotizen auf vergilbtem Papier (Unterdrückung von Bleed-Through).
  * Spezialmodelle für historische Fraktur (`frk`, `deu_latf`) und kirchliches Latein / Liturgica (`lat`).
  * Kuratierte Tesseract-5-Wörterbücher (`church_archival.user-words` & `.user-patterns`) mit über 300 kirchenhistorischen Fachbegriffen und Signaturmustern.
  * Automatische Korrektur historischer Ligaturen (`æ`, `œ`, `ſ`) und Fraktur-OCR-Artefakte (`Meffgewand` -> `Messgewand`).
* **Archivische Metadaten, Normdaten (GND/Iconclass) & Trägererkennung:**
  * Konsolidierte Extraktion aus EXIF/TIFF, IPTC Core, XMP (Dublin Core) und JSON-Sidecars (`datei.json`).
  * Offline-Normdatenbank der **Gemeinsamen Normdatei (GND)** und hierarchische **Iconclass-Klassifikation** für christliche Ikonographie.
  * Zero-Shot-Tagging mit OpenCLIP und physikalische Trägererkennung (Albuminabzug/Sepia, Silbergelatine/SW, Cyanotypie, Carte de Visite).
* **Standardisierte AIS- & Portalschnittstellen (EAD3 & LIDO 1.1):**
  * Standardkonformer **EAD3-XML-Export** nach ISAD(G) inklusive ISO-8601 Datumsnormalisierung (`normal="YYYY-MM-DD"`) in `<unitdate>` für das *Archivportal-D*, das *Bundesarchiv* und kommunale/kirchliche Archivsysteme (ACTApro, ScopeArchiv, Augias).
  * **LIDO 1.1 XML-Export** zur direkten Einlieferung von Kulturgütern an die *Deutsche Digitale Bibliothek (DDB)* und die europäische Plattform *Europeana* – mit validem `<lido:category>` (CIDOC-CRM Concept `lido00099`) und vollständigem `<lido:recordWrap>`.
* **Bestandserhaltung, Duale Prüfsummen & Bitrot-Monitoring (Nestor / DIN 31644 & PREMIS 3.0):**
  * **Redundante Dual-Checksummen (SHA-256 + SHA-512):** Automatische Berechnung beider kryptographischer Hashes in einem einzigen 64-KB-I/O-Streaming-Pass ohne doppelten Festplatten-Overhead.
  * **Autonomer Fixity-Heartbeat-Scheduler:** Periodischer Hintergrund-Wächter (`FixityHeartbeatScheduler`) im FastAPI-Lifespan zur kontinuierlichen Integritätsüberprüfung großer Bestände mit performantem SQLite-Transaktions-Batching (50er-Chunks).
  * **Revisionssicheres Audit-Logging & PREMIS 3.0 Export (ISO 14721 OAIS):** Standardkonformer XML-Export mit redundanten `<premis:fixity>`-Blöcken für SHA-256 und SHA-512.
* **WORM-Schutz für Master-Scans & DecompressionBomb-Sicherheit:**
  * **WORM-Richtlinie (`ARCHIVE_READ_ONLY_MASTERS = True`):** Physische Masterscans sind gegen Überschreiben gesperrt; Drehungen und Bildoptimierungen erfolgen rein virtuell ohne Bitstream-Modifikation.
  * **DecompressionBomb-Schutz:** Begrenzung auf maximal 400 Megapixel (`MAX_IMAGE_PIXELS = 400_000_000`) schützt den Server vor Denial-of-Service-Angriffen.
* **KDG § 29 / DSGVO Schutzfristen & Revisionssicheres De-Accessioning:**
  * **Personen- & Bild-Sperrvermerke:** Granulare Festlegung von Schutzfristen (z. B. 10 Jahre nach Tod) auf Personen- (`POST /faces/clusters/{id}/protection`) und Dokumentenebene (`POST /images/protection`). Gesperrte Personen und aktive Embargos werden für Lesesaal-Gäste (`viewer`) konsistent in Suche, Details, Geo, Netzwerk, OCR/Zweiblatt sowie Exporten ausgefiltert; direkte Zugriffe auf gesperrte Scans, biometrische Porträts, IIIF-Endpunkte und PREMIS liefern HTTP 403 Forbidden (Archivar/Admin behalten Lese- und Kuratierungszugriff).
  * **Biometrisches Löschbegehren (§ 23 KDG / Art. 21 DSGVO):** Endpunkt `POST /faces/clusters/{id}/purge-biometrics` entfernt alle Gesichtsvektoren aus Qdrant unter Erhalt des Originalarchivguts und protokolliert das Begehren.
  * **Revisionssicheres De-Accessioning-Protokoll:** Sichert vor jeder physischen Löschung unveränderlich die SHA-256 und SHA-512 Prüfsummen, Signatur, Titel und Rechtsgrundlage.
  * **Behördlicher Audit-Export (`GET /system/audit-log/export`):** Download des KDG-Audit-Logs wahlweise als JSON oder CSV für Datenschutzprüfungen.
* **Personen-Kuratierung & Hybride Freitextsuche:**
  * Automatisches DBSCAN-Personen-Clustering mit Klarnamenzuweisung (*„Bischof Ulrich“*).
  * Integrierte Kuratierungs-Werkzeuge: **Cluster-Merge** zum Zusammenführen getrennter Bestände und **Cluster-Split / Ausschluss** (*„Nicht diese Person“*) zum Entfernen falsch zugeordneter Porträts.
  * Hybride Relevanz-Verschmelzung: Benannte Personen werden in der normalen Freitextsuche automatisch erkannt und mit 100 % Relevanz und Personen-Badge ganz oben platziert.
* **Zweiblatt-Logik (Recto / Verso) & 3D-Karten-Flip:**
  * Automatische Paar-Erkennung zusammengehöriger Vorder- und Rückseiten (`_r`/`_v`, `_recto`/`_verso`, `_vorderseite`/`_rueckseite`, `_front`/`_back`, `_a`/`_b`, `_01`/`_02`).
  * Das Vorderseiten-Foto ist das visuelle Hauptobjekt; handschriftliche Notizen, Fotografenstempel und Datierungen der Rückseite werden als Primär-Metadaten verknüpft und in der Volltextsuche indexiert.
  * Interaktiver 3D-Karten-Flip im Bild-Modal (Button `🔁 Rückseite` bzw. Taste `V` / `U`) zum nahtlosen Wenden zwischen Bildmotiv und Belegträger.
* **IIIF Image & Presentation API 3.0 mit Recto/Verso Sequenzen:**
  * Standardkonformer lokaler IIIF 3.0 Kacheldienst (`/api/iiif/{id}/...`) mit SSD-Tile-Cache in `.cache/iiif_tiles/`.
  * **IIIF Presentation 3.0 Manifeste (`GET /api/iiif/{id}/manifest.json`):** Automatische 2-Canvas-Sequenzierung für zusammengehörige Vorder- und Rückseiten (Recto/Verso) mit integrierten ISAD(G)-Metadaten in der Manifest-Sidebar für Mirador, Universal Viewer und OpenSeadragon (100 % offline, KDG-schutzfristengeschützt).
* **Non-destruktive Bildoptimierung & Verlustfreies Drehen:**
  * Werkbank für non-destruktive Parameter (Helligkeit, Kontrast, Gamma, Schärfe, Negativ-Invertierung) mit interaktivem Vorher/Nachher Split-Slider.
  * Verlustfreie 90°-Drehung historischer JPEGs (JPEG DCT ohne Neukompression).
* **Hardware-Profiling & System-Tuning:**
  * Automatische Erkennung der System-Hardware (CPU-Kerne, RAM, GPU/VRAM) und dynamische Anpassung von Worker-Threads und Batch-Größen.
  * Vollautomatische EXIF-Orientierungs-Entzerrung (`PIL.ImageOps.exif_transpose`) und normalisierte Prozent-Bounding-Boxes für fehlerfreies Rendering in allen Browsern.
* **OOM-Schutz, Speichersicherheit & Prozess-Isolation für Massen-Imports:**
  * **Isolierter Hintergrund-Worker (`app.workers.indexing_worker`):** Batch-Imports laufen in einem eigenständigen OS-Subprozess. Nach Abschluss gibt das Betriebssystem 100 % des C-Heaps (PyTorch, ONNX, PIL) frei; der Webserver bleibt dauerhaft schlank bei ~180 MB RAM.
  * **Periodischer Memory-Flush:** Automatisches `gc.collect()` und `torch.cuda.empty_cache()` alle 50 Bilder im Import-Loop sowie sofortiges Schließen von PIL- und Byte-Puffern verhindern Heapfragmentierung bei tagelangen Dauerläufen (> 70.000 Bilder).
  * **Skalierbares Chunked-Clustering (> 200.000 Gesichter):** Streaming ohne Metadaten-Payload (445 MB statt 4 GB) und PyTorch FP16 Tensor-Cores / CPU Cosine-DBSCAN + Union-Find. Reduziert den Speicherbedarf von 50+ GB auf unter 1,5 GB RAM bei 15–20 Sekunden Laufzeit.
  * **Schwellenwert-geschütztes Auto-Clustering (`AUTO_CLUSTER_MAX_FACES = 5000`):** Verhindert unkontrollierte automatische Clustering-Jobs im Anschluss an Mammut-Imports und ermöglicht gezieltes Ausführen im Personen-Tab.
  * **Container-Limits:** Qdrant per Docker auf 16 GB RAM / 24 GB Swap limitiert zur Vermeidung von Speicherengpässen.
* **Ressourcen- & Speicheroptimierung:**
  * Automatischer Thumbnail- und Bildausschnitt-Cache (`.cache/thumbnails/`) mit MD5-Invalidierung zur schnellen Anzeige historischer Großformate und TIFF-Dateien.
  * Optimierte Vektorsuche und speicherschonendes Clustering.
* **Recht auf Vergessenwerden & Synchronisation (Art. 17 DSGVO):**
  * Integrierte Pruning-Funktion (`indexer.py --prune` bzw. `POST /api/system/prune`) zur Bereinigung gelöschter Bestände.
  * Endpunkt zur punktgenauen Löschung einzelner Bild- und Gesichtsvektoren (`DELETE /images/record`).
* **Kuratoren-Kollektionen & Virtuelle Ausstellungen:**
  * Zusammenstellung thematischer Sammlungen (z. B. *„Kirchenbauten vor 1945“*, *„Porträtsammlung Bischof Sailer“*) mit Kuratorenhinweisen und Titelbild.
  * Zuweisung per 1-Klick direkt über den Leuchttisch (`POST /api/archive/collections/{id}/items`) oder Freitextsuche.
  * Export ganzer Kollektionen nach EAD3, LIDO 1.1, CSV-Findbuch oder PDF-Kontaktabzug.
* **Stapel-Metadaten-Katalogisierung & Signatur-Sequenzierung:**
  * Gleichzeitige Erschließung mehrerer ausgewählter Archivbilder über den modalen Stapel-Editor (`#batch-metadata-modal`).
  * Automatische Zähler-Sequenzierung für Signaturen (`Archiv-2024-{seq:03d}` -> `Archiv-2024-001`, `Archiv-2024-002`, ...), gemeinsame Datierung, Fotograf, Urheberrechte und Schlagworte.
* **Resilientes Ingest-Fehlerjournal (Reject Log) & Quarantäne:**
  * Automatische Erkennung und Isolierung fehlerhafter, beschädigter oder nicht lesbarer Scans (Header-Korruption, Dateigröße 0, unbekannte Bildträger).
  * Anzeige im Import-Tab (`#ingest-errors-card`) mit Fehlerkategorisierung, 1-Klick-Quarantäne-Verschiebung und Re-Scan nach Bereinigung.
* **Automatisierte Online-Backups (SQLite & Vektordatenbank):**
  * Unterbrechungsfreie Online-Sicherungen im laufenden Betrieb: Atomares `VACUUM INTO` für SQLite sowie Erstellung **und lokaler HTTP-Download** der Qdrant-Collection-Snapshots (`.snapshot` mit SHA-256 in `data/backups/qdrant/`).
  * Automatisierte Rotationsrichtlinie (7 Tages-Backups, 4 Wochen-Backups für SQLite und Qdrant-Snapshots), optionaler Hintergrund-Scheduler (`BACKUP_AUTO_ENABLED`, `BACKUP_AUTO_INTERVAL_HOURS`) und UI-Dashboard im Import-Tab (`#system-backups-card`).
* **Findbuch-CSV/Excel-Synchronisation:**
  * Nahtlose Übernahme bestehender Erschließungslisten aus Altsystemen (ACTApro, Faust, Augias, Excel).
  * Interaktive Vorschau (`/api/archive/findbuch/preview`) mit automatischer Spaltenerkennung (Signatur, Titel, Datierung, etc.) und In-situ-Verknüpfung der Metadaten mit Archivbildern.
* **Bistums-Gazetteer & Historische Georeferenzierung:**
  * Integrierte Offline-Geodatenbank für Pfarreien, Dekanate, Kirchenbauten und GPS-Koordinaten.
  * Automatische Orts- und Pfarreizuordnung mit interaktivem Filterbaum im Suchfrontend.
* **Konservatorische Zustandsdokumentation & ICOM-Schadenskartierung:**
  * Erfassung historischer Schadensmuster (*Silberspiegelung, Essigsäure-Syndrom / Azetatzerfall, Glasbruch, Stockflecken, Risse/Knicke, Vergilbung, Verschmutzung*).
  * Interaktive Bounding-Box-Schadenskartierung direkt auf dem Bild im Detailmodal (`#modal-damage-draw-btn`) mit farbigen Konturen.
  * DIN EN 16095 / ICOM-CC Erhaltungsstufen I (Stabil) bis IV (Akut gefährdet / Quarantäne) und standardkonformer Export in PREMIS 3.0 (`<premis:preservationLevel>`).
* **Biografisches Lebenszeit-Tracking & Altersinvariante Porträt-Vorschläge:**
  * Chronologischer Lebenszeitstrahl für historische Persönlichkeiten mit automatischer Lebensalters-Berechnung (`image_year - birth_year`) und klerikalen Lebensphasen (*Alumnus/Priesterseminar, Priesterjahre, Bischofsamt, Altersphase*).
  * Altersinvariante KI-Vorschläge (Cross-Decade Matching): Erkennt automatisch Porträts derselben Person über Jahrzehnte hinweg mit 1-Klick-Zusammenführung.
* **Revisionsdaten & Historie bei Personen-Clustern:**
  * Lückenloses Tracking von Bearbeiter (`labeled_by`), Zeitstempel (`labeled_at`) und Namenshistorie (`previous_labels`) bei Personenumbenennungen mit Anzeige im Detail-Header.
* **Nativer Linux-Kernel-CIFS-Mount statt Desktop-GVFS:**
  * Bereitstellung des Einrichtungsassistenten `scripts/mount_archive_cifs.sh` und der Administrationsanleitung `docs/cifs_nas_einbindung.md` zur Vermeidung von FUSE-D-State-Hängern bei Netzlaufwerken.
  * Leitfaden `docs/performance_tuning.md` für optimale Batch-Größen auf Standard-Büro-PCs ohne GPU.
* **Sicherheit:**
  * Strikte Pfad-Validierung gegen Path-Traversal-Angriffe (`app/core/security.py`: `validate_safe_image_path` und `validate_safe_findbuch_path`) bei allen Bild-, Metadaten- und Findbuch-Endpunkten.
  * Produktionssicheres Login-Modal (`AUTH_DEMO_MODE = False` ohne eingebettete Klartext-Passwörter im Frontend) sowie deterministische SQLite-Verbindungsschließung (`_ClosingConnection`) und sauberes Schließen von Subprozess-Loghandles.
  * Beschränkte CORS-Origins über Konfiguration (`CORS_ORIGINS`).

---

## 🏗️ Architektur & Komponenten

* **Backend:** FastAPI (Python 3.11, asynchron)
* **Hintergrund-Worker:** Entkoppelter Betriebssystem-Subprozess (`app.workers.indexing_worker`) mit atomarer SQLite-Zustandssynchronisation (`system_state`)
* **Vektordatenbank:** Qdrant (lokale Docker-Instanz, Port 6333) mit persistentem Volume (`./qdrant_storage`) und 16-GB-Hardlimit
* **Metadaten- & Zweiblatt-Datenbank:** SQLite (`data/archive_metadata.db` im WAL-Modus)
* **IIIF Image Service:** IIIF Image API 3.0 konformer Dienst mit OpenSeadragon Deep Zoom
* **Modelle & Merkmalsextraktion:**
  * **OpenCLIP ViT-B-32** (512 Dimensionen, Cosine Distance) für multimodale Bild- und Freitextsuche in `archive_images`.
  * **InsightFace / ArcFace** (512 Dimensionen, Cosine Distance) für Porträterkennung und DBSCAN-Gruppierung in `archive_faces`.
  * **Pillow & Defused XML:** Extraktion von EXIF, IPTC Core, XMP (Dublin Core) und JSON-Sidecars.
* **Frontend:** 100 % lokales, responsives Single-Page-Interface (HTML5, Vanilla JS, Offline-CSS ohne externe CDN-Abhängigkeiten).
* **Hardware-Beschleunigung:** Automatischer CUDA-Support für Nvidia-GPUs mit transparentem Fallback auf CPU.

---

## 📁 Projektstruktur

```text
.
├── docker-compose.yml       # Lokale Qdrant-Vektordatenbank mit persistentem Speicher & 16 GB Limit
├── start_qdrant.sh          # Hilfsskript zum Starten des Qdrant-Containers
├── requirements.txt         # Python-Abhängigkeiten
├── .env.example             # Konfigurationsvorlage (DSGVO-Schalter, Pfade, Ports)
├── indexer.py               # Leistungsfähige CLI zur Archiv-Indexierung & Bereinigung
├── benchmark.py             # System-Hardware-Benchmarking & Performance-Profiling
├── todo.md                  # Roadmap & wissenschaftliches Backlog
├── app/
│   ├── main.py              # FastAPI-Applikation & Lifespan-Handler
│   ├── core/
│   │   ├── config.py        # Pydantic-Settings & Umgebungsvariablen
│   │   ├── security.py      # Pfadvalidierung (Sandbox gegen Path Traversal)
│   │   ├── auth.py          # PBKDF2-Hashing, RBAC-Rollen & Session-Tokens
│   │   └── system_profiler.py # Automatische Hardware-Erkennung & Performance-Tuning
│   ├── workers/
│   │   └── indexing_worker.py # Isolierter OS-Worker für ressourcenschonende Batch-Imports
│   ├── services/
│   │   ├── qdrant_service.py   # Qdrant Client, Collections & Art. 17 Pruning
│   │   ├── metadata_db.py      # SQLite Archiv-Metadatenbank (WAL-Modus) & Job-State
│   │   ├── recto_verso_service.py # Zweiblatt-Logik (Recto/Verso) & Paar-Erkennung
│   │   ├── ocr_service.py      # Tesseract 5 HTR, Sauvola-Binarisierung, Fraktur & Latein
│   │   ├── fixity_service.py   # OAIS Bitrot-Wächter & SHA-256 Integritätsprüfung
│   │   ├── premis_service.py   # PREMIS 3.0 XML-Export nach ISO 14721
│   │   ├── iiif_service.py     # IIIF Image API 3.0 & Pyramidales Kacheln
│   │   ├── thesaurus_service.py # Kirchlicher Fachthesaurus, GND & Iconclass
│   │   ├── clip_service.py     # OpenCLIP Text- & Bild-Embeddings
│   │   ├── face_service.py     # InsightFace Gesichtserkennung & ArcFace
│   │   ├── clustering_service.py # Skalierbares Chunked Cosine-DBSCAN (< 1,5 GB RAM)
│   │   ├── metadata_service.py # EXIF-, IPTC-, XMP- & Sidecar-Extraktion
│   │   ├── indexing_service.py # Idempotente Indexierung via UUIDv5 & Progress-Sync
│   │   └── thumbnail_service.py# Performanter Thumbnail-Cache für TIFF/JPEG
│   └── api/
│       ├── deps.py          # Dependency Injection & Lazy Service Loading
│       ├── search.py        # Such-, Cluster-, Detail- & Bildauslieferungs-Routen
│       ├── thesaurus.py     # Thesaurus-, GND- und Schlagwort-Routen
│       ├── network.py       # Beziehungs- und Netzwerkgraphen
│       └── routes/
│           ├── archive.py   # Ordner-Scan, Inkrementelle Indexierung, Zweiblatt-API, OCR, EAD3/LIDO
│           ├── auth.py      # Session-Login, Rollenprüfung, Benutzerverwaltung
│           ├── fixity.py    # Bitrot-Wächter, Integritätsstatus, PREMIS 3.0 Export
│           ├── iiif.py      # IIIF Image API 3.0 Endpunkte & Kachelauslieferung
│           └── system.py    # Health-Check, DB-Info, System-Profil & Pruning
├── data/
│   ├── tessdata/            # Offline-OCR-Modelle (deu, deu_latf, frk, lat) & Fachwörterbücher
│   └── gnd_iconclass_authorities.json # Lokale GND- & Iconclass-Normdaten
└── static/
    ├── index.html           # Web-Frontend mit 3D-Karten-Flip, OpenSeadragon & OCR-Panel
    ├── app.js               # Anwendungslogik & Bounding-Box-Visualisierung
    ├── style.css            # Minifiziertes, 100 % lokales Stylesheet mit 3D-CSS
    ├── anleitung.html       # Interaktive Bedienungsanleitung
    ├── datenschutz.html     # DSGVO-/KDG-Dokumentation & Leitfaden
    ├── freigabe_it_datenschutz.html # IT- & Datenschutz-Freigabedokument
    └── lizenzen.html        # Lizenzübersicht für Software & Modelle
```

---

## 🚀 Schnellstart

### 1. Vektordatenbank starten
```bash
./start_qdrant.sh
# oder alternativ: docker compose up -d
```
Die Datenbank-Weboberfläche ist unter [http://localhost:6333/dashboard](http://localhost:6333/dashboard) erreichbar.

### 2. Python-Umgebung aktivieren
```bash
source .venv/bin/activate
# Sollten Abhängigkeiten fehlen: pip install -r requirements.txt
```

### 3. Konfiguration anpassen
```bash
cp .env.example .env
# In der .env können Archivpfade und der DSGVO-Gesichtserkennungs-Schalter gesetzt werden:
# ENABLE_FACE_RECOGNITION=false   (Standard: aus)
# ARCHIVE_DATA_DIR=./data
```

### 4. Archivbestände indizieren (CLI)
```bash
# Standard: Reine semantische Bild- & Metadaten-Suche (datensparsam):
python indexer.py --source-dir /pfad/zu/den/bildern

# Mit biometrischer Gesichtserkennung & automatischem Personen-Clustering:
python indexer.py --source-dir /pfad/zu/den/bildern --enable-faces --cluster-faces

# Synchronisation (gelöschte Bilder aus Index entfernen, neue hinzufügen):
python indexer.py --source-dir /pfad/zu/den/bildern --sync

# Vorschau ohne Datenbank-Schreibzugriffe (Dry-Run):
python indexer.py --source-dir /pfad/zu/den/bildern --dry-run
```

### 5. Web-Server starten
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
* **Web-Frontend:** [http://localhost:8000/](http://localhost:8000/)
* **Interaktive API-Dokumentation (Swagger UI):** [http://localhost:8000/docs](http://localhost:8000/docs)
* **System-Health-Check:** [http://localhost:8000/api/system/health](http://localhost:8000/api/system/health)

---

## 🔍 Wichtigste API-Endpunkte

| Methode | Pfad | Beschreibung |
| :--- | :--- | :--- |
| `GET` | `/search/semantic` | Freitextsuche in natürlicher Sprache via OpenCLIP inkl. Metadaten-Treffern. |
| `GET` | `/search/similar` | Optische Ähnlichkeitssuche zu einem vorhandenen Archivbild. |
| `GET` / `POST` | `/search/faces/by-image` | Porträt- und Gesichtssuche anhand eines Bild-Uploads oder Bildpfads. |
| `GET` | `/faces/clusters` | Abruf aller erkannten Personen-Cluster inkl. Vorschaubildern. |
| `POST` | `/faces/clusters/{id}/label` | Zuweisung eines Klarnamens zu einem Personen-Cluster. |
| `POST` | `/faces/clusters/merge` | Führt zwei Personen-Cluster zusammen (mit Namens-Konsolidierung). |
| `POST` | `/faces/{face_id}/remove-from-cluster` | Entfernt ein Gesicht aus einem Cluster („Nicht diese Person“). |
| `POST` | `/faces/clusters/run` | Ausführung des DBSCAN-Clusterings über alle erkannten Gesichter. |
| `GET` | `/images/details` | Abruf von Metadaten, Abmessungen und Gesichts-Bounding-Boxes zu einem Bild. |
| `GET` | `/images/serve` | Sichere Auslieferung von Archivbildern mit Konvertierung und Thumbnail-Cache. |
| `DELETE` | `/images/record` | DSGVO-Löschung einzelner Bilder und deren Gesichtsvektoren aus Qdrant. |
| `POST` | `/api/system/prune` | Automatische Bereinigung verwaister Qdrant-Vektoren für nicht mehr existierende Dateien. |
| `POST` | `/api/archive/upload` | Drag-and-Drop Web-Upload neuer Bilddateien und .json-Sidecars mit Sofort-Indexierung. |
| `POST` | `/api/archive/scan-folder` | Schnelle Ordner-Vorschau (Dateizählung & Beispieldateien vor dem Einlesen). |
| `POST` | `/api/archive/index-folder` | Inkrementelle Einbindung eines bestehenden Ordners ohne Verschieben (inkl. Sandbox-Registrierung). |
| `GET` | `/api/archive/registered-folders` | Liste aller autorisierten Archiv-Verzeichnisse auf dem System. |
| `GET` | `/api/archive/two-sided` | Zweiblatt-Prüfung: Liefert Verknüpfungsstatus, Partner-URL & Verso-Notizen. |
| `POST` | `/api/archive/two-sided/notes` | Speichert/aktualisiert Notizen und Transkriptionen der Rückseite. |
| `GET` | `/api/iiif/{id}/info.json` | IIIF Image API 3.0 Manifest & Bildabmessungen für OpenSeadragon. |
| `GET` | `/api/iiif/{id}/{region}/{size}/{rot}/{qual}.{fmt}` | IIIF 3.0 Dynamische Kachelauslieferung (JPEG/WebP) mit SSD-Cache. |
| `GET` | `/api/system/profile` | Hardware-Profil des Host-Systems (RAM, CPU-Kerne, GPU/VRAM, Tuning). |
| `GET` | `/api/thesaurus/suggest` | Autocomplete & Vorschläge aus dem kirchlichen Fachthesaurus. |
| `POST` | `/api/archive/ocr/extract` | On-Demand HTR/OCR-Texterkennung (Sauvola, Kurrent, Fraktur, Latein). |
| `POST` | `/api/archive/ocr/save` | Manuelle Kuration und revisionssichere Speicherung des OCR-Texts. |
| `POST` / `GET` | `/api/archive/ocr/batch` (`/status`) | Asynchrone Hintergrund-Stapel-OCR für Rückseiten ohne `ocr_text`. |
| `POST` | `/export/ead-xml` | EAD3 XML Findbuch-Export für Archivportal-D / Bundesarchiv / AIS. |
| `POST` | `/export/lido-xml` | LIDO 1.1 XML Export für Deutsche Digitale Bibliothek (DDB) & Europeana. |
| `GET` | `/api/fixity/status` | Integritätsstatus aller Masterdateien (Bitrot-Monitoring nach OAIS). |
| `POST` | `/api/fixity/verify` | Manuelle oder automatische SHA-256 Integritätsprüfung im Hintergrund. |
| `GET` / `POST` | `/api/fixity/premis` | PREMIS 3.0 XML-Export für Einzelbilder oder Sammelmappen. |
| `POST` | `/api/auth/login` | Session-Login mit rollenbasierter Zugriffskontrolle (RBAC). |
| `GET` | `/api/auth/me` | Abruf der aktuellen Benutzerrolle (`viewer`, `curator`, `admin`). |
| `GET` / `POST` | `/api/archive/collections` | Kuratoren-Kollektionen: Anlegen und Auflisten thematischer Sammlungen. |
| `POST` | `/api/archive/collections/{id}/items` | Hinzufügen von Bildern zu einer Sammlung (auch im Stapel). |
| `POST` | `/api/archive/metadata/batch` | Stapel-Metadatenkatalogisierung & Signatur-Sequenzierung. |
| `GET` | `/api/system/ingest-errors` | Reject Log: Fehlerjournal beschädigter oder nicht lesbarer Scans. |
| `POST` | `/api/system/ingest-errors/{id}/quarantine` | Verschieben einer fehlerhaften Datei in den Quarantäne-Ordner. |
| `POST` | `/api/system/backup` | Manuelle Auslösung eines atomaren Online-Backups (SQLite + Qdrant). |
| `GET` | `/api/system/backups` | Übersicht aller vorhandenen SQLite- und Qdrant-Snapshots. |
| `POST` | `/api/system/backups/restore` | Kontrollierte Wiederherstellung aus SQLite-Backups oder Qdrant-Snapshots. |
| `GET` / `POST` | `/api/system/iiif-cache/stats` (`/prune`) | Speicherstatistik & LRU-Bereinigung des IIIF-Tile-Caches. |
| `POST` | `/api/system/ml/unload` | Sofortiges Entladen gecachter ML-Modelle (RAM/VRAM-Freigabe). |
| `POST` | `/api/archive/findbuch/preview` | Vorschau & Spaltenerkennung beim CSV/Excel-Findbuch-Import. |
| `POST` | `/api/archive/findbuch/sync` | In-situ Synchronisation von Erschließungsdaten aus Findbüchern. |
| `GET` | `/api/archive/gazetteer/parishes` | Abruf historischer Bistums-Pfarreien, Dekanate und GPS-Koordinaten. |
| `GET` | `/api/archive/conservation/damages` | Abruf aller kartierten Schadensmuster für ein Archivbild. |
| `POST` | `/api/archive/conservation/damages` | Neue Bounding-Box Schadensannotation (Silberspiegelung, Essigsäure, etc.). |
| `POST` | `/api/archive/conservation/status` | Festlegen von DIN EN 16095 / ICOM-CC Erhaltungsstufe (I bis IV). |
| `GET` | `/api/archive/conservation/summary` | Archivweite Schadens- und Erhaltungsstufen-Statistik. |
| `GET` | `/api/archive/conservation/dossier/pdf` | Druckfähiges DIN-EN-16095-Restaurierungs-Dossier (PDF) mit Schadensboxen. |
| `GET` | `/api/archive/kdg/protection-traffic-light` | KDG-Schutzfristen-Ampel (abgelaufen, bald ablaufend, aktiv). |
| `GET` / `POST` | `/api/archive/intelligence/studios` | Historisches Fotoatelier- & Stempel-Lexikon zur Auto-Datierung. |
| `GET` | `/api/archive/intelligence/analyze` | Studio-Datierung, klerikale Amtszeiten- & Kirchenjahr-Plausibilitätsprüfung. |
| `GET` / `POST` | `/api/archive/persons/{id}/biography` | Biografische Lebensdaten (Geburt, Weihe, Tod, GND) eines Personen-Clusters. |
| `GET` | `/api/archive/persons/{id}/timeline` | Chronologischer Porträt-Zeitstrahl mit berechnetem Lebensalter. |
| `GET` | `/api/archive/persons/lifeline-suggestions` | Altersinvariante Porträt-Vorschläge über Dekaden hinweg. |

---

## 📄 Dokumentation & Weitergabe

Zusätzlich zu dieser Datei stehen für die Weitergabe an Archivpersonal, Museumsleitung, IT-Abteilung und Datenschutzbeauftragte eigenständige Dokumente bereit:
* **[freigabe_it_datenschutz.html](freigabe_it_datenschutz.html)** / **[freigabe_it_datenschutz.md](freigabe_it_datenschutz.md)**: **Offizielles Freigabedokument für IT & Datenschutz** (Kurzbeschreibung, Netzwerkarchitektur, Sicherheitskonzept, KDG/DSGVO, TOMs & Freigabematrix).
* **[anleitung.html](anleitung.html)** / **[anleitung.md](anleitung.md)**: Ausführliche Bedienungsanleitung für Archivare, Kuratoren und Lesesaal-Gäste.
* **[datenschutz.html](datenschutz.html)** / **[datenschutz.md](datenschutz.md)**: Datenschutzkonzept, TOMs und Rechtsgrundlagen (Art. 6, 9, 17, 89 DSGVO / §§ 11, 27, 29 KDG).
* **[lizenzen.html](lizenzen.html)** / **[lizenzen.md](lizenzen.md)**: Lizenzübersicht für Software, Modelle und Schriftarten (100 % Open Source).
* **[todo.html](todo.html)** / **[todo.md](todo.md)**: Roadmap & wissenschaftlicher Status aller Entwicklungsziele.
