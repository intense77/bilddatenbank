# Freigabedokument für IT-Sicherheit & Datenschutz

**Dokument-ID:** FREIGABE-IT-DS-2026-01  
**Projekt:** Lokales Bildarchiv-Suchsystem & KI-Assistenz für historische Sammlungen  
**Version:** 2.0.0 (Stand: Dezember 2026)  
**Zielgruppe:** IT-Leitung, Informationssicherheitsbeauftragte (ISB / CISO), Datenschutzbeauftragte (DSB / DDSB nach KDG)  
**Status:** Zur Prüfung & formalen Freigabe  

---

## 📋 Inhaltsübersicht

1. [Teil A: Kurzbeschreibung des Projekts (Management Summary)](#teil-a-kurzbeschreibung-des-projekts-management-summary)
2. [Teil B: Systemarchitektur, Netzwerk & Datenflüsse](#teil-b-systemarchitektur-netzwerk--datenflüsse)
3. [Teil C: IT-Sicherheitskonzept & Härtung](#teil-c-it-sicherheitskonzept--härtung)
4. [Teil D: Datenschutzrechtliche Bewertung (KDG & DSGVO)](#teil-d-datenschutzrechtliche-bewertung-kdg--dsgvo)
5. [Teil E: Technische und organisatorische Maßnahmen (TOM)](#teil-e-technische-und-organisatorische-maßnahmen-tom)
6. [Teil F: Prüfprotokoll & Freigabeerklärung](#teil-f-prüfprotokoll--freigabeerklärung)

---

## Teil A: Kurzbeschreibung des Projekts (Management Summary)

### A.1 Ausgangslage & Problemstellung
Historische Bild- und Fotoarchive kirchlicher Einrichtungen, Museen und Stiftungen (GLAM-Bereich) umfassen oft Zehntausende bis Millionen von Digitalisaten (Glasplattennegative, Silbergelatine-Abzüge, Carte de Visite, Reprografien, Urkunden). Eine rein manuelle Erschließung (Verschlagwortung) jedes einzelnen Bildes übersteigt die personellen Ressourcen um ein Vielfaches. Fehlen Schlagworte, bleiben historische Zeugnisse, Kunstgüter und Personen unauffindbar.

Kommerzielle Cloud-Lösungen (wie Google Vision, AWS Rekognition, Azure AI oder OpenAI) scheiden für kirchliche und denkmalgeschützte Bestände aus: Sie erfordern die Übertragung sensibler Digitalisate und biometrischer Merkmale auf US-Cloud-Server, verursachen unkalkulierbare laufende Kosten (Abonnements/API-Token) und verletzen das **Gesetz über den Kirchlichen Datenschutz (KDG)** sowie das Verbot von Drittlandübermittlungen (§§ 37–41 KDG).

### A.2 Zielsetzung & Lösung
Das **Lokale Bildarchiv-Suchsystem** löst dieses Problem durch eine **100 % lokale, eigenbetriebene Softwareplattform (On-Premises / Air-Gapped)**. Es kombiniert moderne Vektor-KI, Texterkennung (OCR/HTR), Normdaten-Thesauri und Integritätswächter in einem datensparsamen Gesamtsystem:

1. **Multimodale Semantische Suche (OpenCLIP):**  
   Recherche in freier Alltagssprache (*„gotischer Flügelaltar mit Marienkrönung“*, *„Chorgestühl Schnitzerei“*, *„Fronleichnamsprozession 1930“*), ohne dass zuvor manuelle Schlagwörter vergeben werden mussten.
2. **Archivische Volltextsuche & Zweiblatt-Logik (Recto/Verso):**  
   Automatische Verknüpfung von Vorder- und Rückseiten historischer Fotografien. Handschriftliche Notizen (Kurrent, Sütterlin), Stempel und Inventarnummern auf der Rückseite werden per integrierter Offline-OCR/HTR (Tesseract 5, Sauvola-Binarisierung, Fraktur- und Latein-Modelle) entziffert und volltextlich mit dem Bildmotiv synchronisiert.
3. **Optionale Personen- & Gesichtskuratierung (ArcFace & DBSCAN):**  
   Automatische Erkennung und Gruppierung von Porträts zur Wiedererkennung historischer Persönlichkeiten (z. B. Bischöfe, Domkapitulare, Ordensgründer, Baumeister). Die Biometriefunktion ist **standardmäßig deaktiviert** und durch strenge Berechtigungsstufen geschützt.
4. **Standardisierte Portalschnittstellen (EAD3, LIDO 1.1, IIIF Presentation 3.0):**  
   Verlustfreier XML-Export für nationale Kulturportale (Archivportal-D, Deutsche Digitale Bibliothek, Europeana) und lokaler IIIF-3.0-Dienst mit dynamischen Presentation 3.0 Manifesten (inkl. 2-Canvas Recto/Verso Sequenzierung) für extern angebundene Viewer (Mirador, Universal Viewer).
5. **Bestandserhaltung & Bitrot-Monitoring (OAIS / PREMIS 3.0 / DIN 31644):**  
   Kontinuierlicher autonomer Hintergrund-Fixity-Scheduler zur Erkennung schleichender Datenkorruption (Bitrot) auf Archivspeichern mittels kryptografischer **Dual-Prüfsummen (SHA-256 + SHA-512)** und revisionssicherem Audit-Trail. Master-Dateien sind über WORM-Schutz (`ARCHIVE_READ_ONLY_MASTERS = True`) vor jedem Überschreiben geschützt.

---

## Teil B: Systemarchitektur, Netzwerk & Datenflüsse

### B.1 Netzwerk-Topologie & Air-Gap-Garantie
Das System ist architektonisch so konzipiert, dass es in einem **vollständig isolierten Netzwerksegment (Air-Gapped LAN / VLAN)** betrieben werden kann und muss.

```
+-----------------------------------------------------------------------------------------+
|                                    ISOLIERTES ARCHIVNETZ (LAN / VLAN)                  |
|                                                                                         |
|   +--------------------------+                      +-------------------------------+   |
|   |   Archivare / Kuratoren  |                      |   Lesesaal-Gäste / Recherche  |   |
|   |  (Desktop-Browser / LAN) |                      |    (Kioskrechner / Lesesaal)  |   |
|   +-------------+------------+                      +---------------+---------------+   |
|                 | (HTTPS / Port 443)                                | (HTTPS / Port 443)|
|                 +-----------------------+   +-----------------------+                   |
|                                         |   |                                           |
|                                         v   v                                           |
|                    +---------------------------------------------+                      |
|                    |      TLS REVERSE-PROXY (Nginx / Caddy)      |                      |
|                    |     (Port 443 HTTPS, HSTS, Secure Cookie)   |                      |
|                    +----------------------+----------------------+                      |
|                                           | (HTTP / 127.0.0.1:8000 Loopback)            |
|                                           v                                             |
|                    +---------------------------------------------+                      |
|                    |        FASTAPI APPLIKATION (systemd)        |                      |
|                    |     (Python 3.11, Non-Root, On-Premises)    |                      |
|                    |  - RBAC Authentifizierung (session_id)      |                      |
|                    |  - Pfadsicherheit & Sandboxing              |                      |
|                    |  - OpenCLIP / InsightFace / Tesseract 5     |                      |
|                    +----------------------+----------------------+                      |
|                                           |                                             |
|                     +---------------------+---------------------+                       |
|                     |                                           |                       |
|                     v (127.0.0.1:6333/6334 + API-Key)           v (Lokaler SQLite WAL)  |
|      +------------------------------+             +-------------------------------+     |
|      |      QDRANT VEKTOR-DB        |             |      SQLITE METADATENBANK     |     |
|      |    (Docker-Container lokal)  |             |  (data/archive_metadata.db)   |     |
|      |   - Vektoren (512-dim Float) |             |  - Metadaten & Zweiblatt-Paare|     |
|      |   - Strenges 16-GB-Hardlimit |             |  - Revisionssicheres audit_log|     |
|      +------------------------------+             +-------------------------------+     |
|                                                                                         |
|   +---------------------------------------------------------------------------------+   |
|   |   DATEISYSTEM DES ARCHIVSERVERS (Read-Only für Master-Digitalisate)            |   |
|   |   - /archiv_master/ (Unveränderliche Original-TIFFs/JPEGs – Nie modifiziert!)   |   |
|   |   - .cache/ (Temporäre Thumbnails, IIIF-Kacheln, Hash-Namen)                    |   |
|   +---------------------------------------------------------------------------------+   |
+-----------------------------------------------------------------------------------------+
                                      |
                     [ KEINE AUSGEHENDEN INTERNET-VERBINDUNGEN ]
                     [ KEINE CLOUD-APIs | KEINE TELEMETRIE / CDNs ]
```

### B.2 Port- & Kommunikationsübersicht
| Komponente | Port | Protokoll | Bindung | Erreichbarkeit | Zweck |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **TLS Reverse-Proxy (Nginx / Caddy)** | `443` | HTTPS / TLS 1.2–1.3 | Server-IP | Internes Archivnetz | Produktivzugriff (Vorlagen unter `deploy/nginx-bildersuche.conf` & `deploy/Caddyfile`) |
| **FastAPI Webserver (`systemd`)** | `8000` | HTTP / TCP | `127.0.0.1` (Loopback) | Nur Server-intern / über Reverse-Proxy | Non-Root-Betrieb ohne `--reload` (`deploy/bildersuche.service`), REST-API & IIIF |
| **Qdrant Vektor-DB (REST)** | `6333` | HTTP / TCP | `127.0.0.1` (Localhost) | Nur Server-intern (mit `QDRANT_API_KEY`) | Speicherung von Ähnlichkeitsvektoren (Image gepinnt via `QDRANT_IMAGE_TAG`) |
| **Qdrant Vektor-DB (gRPC)** | `6334` | gRPC / TCP | `127.0.0.1` (Localhost) | Nur Server-intern (mit `QDRANT_API_KEY`) | Performante Vektor-Übertragung |
| **Externe Ports** | *Keine* | – | – | **Gesperrt** | Strikter Air-Gap-Modus (`AIR_GAP_MODE=true`); keine ausgehenden Verbindungen, Demo-Schnell-Login deaktiviert (`AUTH_DEMO_MODE=false`) |

### B.3 Offline-Assets & CDN-Freiheit
Alle im Web-Frontend genutzten Bibliotheken (Tailwind-Styles, OpenSeadragon für IIIF, `vis-network` für Beziehungsnetzwerke, Icons) sind lokal als statische Dateien unter `static/` hinterlegt. Das System sendet zur Laufzeit **null Requests** an externe Server (weder Google Fonts, Cloudflare noch npm-CDNs).

---

## Teil C: IT-Sicherheitskonzept & Härtung

### C.1 Authentifizierung & Sitzungsverwaltung (Session Security)
* **Kryptografische Passwortspeicherung:** Passwörter werden mittels **PBKDF2-HMAC-SHA256** mit 600.000 Iterationen und individuellem Salt gehasht (`app/core/auth.py`). Es werden keine Klartext-Passwörter in Datenbanken oder Konfigurationen persistiert.
* **Sichere Session-Cookies:** Nach dem Login wird ein kryptografisches Session-Token in einem `HttpOnly`-Cookie gesetzt (`session_id`). JavaScript im Browser hat keinen Zugriff auf das Token (Schutz vor Cross-Site Scripting / XSS). Im HTTPS-Reverse-Proxy-Betrieb wird das `Secure`-Flag explizit über `AUTH_COOKIE_SECURE=true` aktiviert; `SameSite=Lax` verhindert Cross-Site Request Forgery (CSRF).
* **HTTP-Security-Header & API-Exposition:** Eine FastAPI-Middleware setzt `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy` sowie `HSTS` (bei HTTPS). Interaktive OpenAPI-Dokus (`/docs`, `/redoc`, `/openapi.json`) und `static/todo.html` sind nur bei `DEBUG=true` erreichbar.
* **XML- & Air-Gap-Härtung:** Sämtliches XML-Parsing (EAD, LIDO, XMP, Findbuch-Sync) nutzt `defusedxml` zum Schutz vor XXE- und Entity-Expansion-Angriffen. Mit `AIR_GAP_MODE=true` werden HuggingFace-/Transformers-Downloads strikt unterbunden (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`).
* **IIIF-Schutz & konfigurierbare Rechte:** `Access-Control-Allow-Origin` ist auf `CORS_ORIGINS` beschränkt, `X-Forwarded-*`-Header werden nur von `TRUSTED_PROXY_HOSTS` akzeptiert, Zielauflösungen sind über `IIIF_MAX_RENDER_DIM`/`IIIF_MAX_RENDER_PIXELS` gedeckelt und die Rechte-URI ist über `IIIF_RIGHTS_URI` konfigurierbar (Standard: `https://rightsstatements.org/vocab/CNE/1.0/`).
* **Rollenbasiertes Zugriffskontrollmodell (RBAC):**
  Strikte Trennung von 3 Benutzerrollen:
  1. `viewer` (Lesesaal-Gast / Wissenschaftler): Nur Lese- und Suchrechte. Kein Zugriff auf administrative Funktionen, kein Speichern von Metadaten, **keine Einsicht in biometrische Rohdaten/Cluster**.
  2. `curator` (Archivar / Fachabteilung): Erfassung und Korrektur von Metadaten, 1-Klick-OCR, manuelle Personenzuweisung, Thesaurus-Bearbeitung.
  3. `admin` (IT-Administration / Archivleitung): Benutzerverwaltung, Batch-Imports, System-Pruning, Hard-Resets, Fixity-Prüfungen.

### C.2 Schutz vor Path Traversal & Dateisystem-Sandbox
Um zu verhindern, dass Angreifer über manipulierte API-Anfragen Systemdateien des Servers (wie `/etc/passwd` oder private Schlüssel) auslesen können, durchlaufen sämtliche Pfadangaben die Funktion `validate_safe_image_path` (`app/core/security.py`):
* Auflösung aller Symlinks und relativen Pfade (`Path.resolve()`).
* Strikter Abgleich gegen eine Whitelist erlaubter Archivverzeichnisse (`ALLOWED_IMAGE_DIRS`). Dynamische System-Mounts (`/media`, `/mnt`, `/run/user/*/gvfs`) sind standardmäßig deaktiviert (`ALLOW_DYNAMIC_MOUNT_DIRS=false`).
* Versuche, aus dem Verzeichnisbaum auszubrechen (`../`), werden mit HTTP 403 Forbidden abgewiesen und im Log als Sicherheitswarnung protokolliert.

### C.3 Schreibschutz für historische Masterdateien & WORM-Prinzip (Bitstream Preservation)
Das System arbeitet strikt nach dem archivischen Grundsatz der **unveränderlichen Primärdaten (Write-Once-Read-Many / WORM)**:
* Die Master-Scans werden vom System **ausschließlich lesend** geöffnet. Die Konfigurationsoption `ARCHIVE_READ_ONLY_MASTERS = True` unterbindet jegliches Überschreiben oder In-Place-Modifizieren historischer Digitalisate im Produktivbetrieb.
* Sämtliche Bildverarbeitungen (Kontrastanpassungen, 90°-Drehungen, Bildausschnitte) erfolgen **vollständig non-destruktiv**:
  * Drehungen werden als verlustfreie Metadaten-Transformationen (`rotation_cw` in SQLite) hinterlegt und rein virtuell zur Anzeigezeit auf Kacheln und Thumbnails angewendet.
  * Es werden flüchtige Cache-Dateien erzeugt (`.cache/thumbnails/`, `.cache/iiif_tiles/`) oder Transformationen im Web-Canvas berechnet.
* Die Originaldateien auf dem Archivspeicher bleiben bit-genau und forensisch unberührt erhalten (Verhinderung jeglicher Rekomprimierungsverluste bei JPEG/TIFF).

### C.4 DoS-Schutz & Decompression-Bomb-Prävention
Historische Scans im TIFF- oder Großformat weisen oft unkomprimierte Dimensionen von mehreren hundert Megapixeln auf.
* Das System setzt hardware-adaptive Obergrenzen (`MAX_IMAGE_PIXELS = 400_000_000`, d. h. 400 MP), um bösartige oder beschädigte Bilddateien („Decompression Bombs“) sicher abzufangen.
* Batch-Indexierungen laufen in einem entkoppelten Hintergrund-Subprozess mit periodischem Garbage Collection Flush (`gc.collect()`), sodass der RAM-Bedarf der Hauptanwendung dauerhaft stabil bei ~180 MB bleibt.
* Der Docker-Container von Qdrant ist durch `mem_limit: 16g` und Swap-Limits vor Speichererschöpfung geschützt.

---

## Teil D: Datenschutzrechtliche Bewertung (KDG & DSGVO)

### D.1 Anwendbarkeit des Kirchlichen Datenschutzrechts (KDG)
Für kirchliche Einrichtungen (Diözesen, Pfarreien, Klöster, Caritas) gilt primär das **Gesetz über den Kirchlichen Datenschutz (KDG)** als anerkanntes partikulares Datenschutzrecht gemäß Art. 91 DSGVO. Die folgenden Ausführungen gelten analog auch für staatliche Archive unter der DSGVO.

### D.2 Verarbeitung biometrischer Daten (§ 11 KDG / Art. 9 DSGVO)
Gesichts-Embeddings (512-dimensionale Zahlenvektoren) ermöglichen unter bestimmten Voraussetzungen die Wiedererkennung von Personen und stellen somit biometrische Daten dar.

**Rechtliche Absicherung & Archivprivileg:**
1. **Kirchliches Archivprivileg (§ 29 KDG / Art. 89 DSGVO):**  
   Gemäß § 29 Abs. 1 KDG ist die Verarbeitung besonderer Kategorien personenbezogener Daten (einschließlich biometrischer Daten) **auch ohne Einwilligung der betroffenen Personen zulässig**, wenn dies für den kirchlichen Archivauftrag, für wissenschaftliche oder historische Forschungszwecke erforderlich ist.
2. **Verstorbene Personen:**  
   Das KDG und die DSGVO gelten ausdrücklich nur für lebende Personen (Erwägungsgrund 27 DSGVO). Bei historischen Beständen (bis ca. Mitte des 20. Jahrhunderts) sind die abgebildeten Personen verstorben. Hier greifen vorrangig die Schutzfristen der jeweiligen Diözesanarchivordnung (KAO / Kirchliche Archivordnung).
3. **Schutz lebender Personen durch selektive Aktivierung (Privacy by Design):**  
   * Das System startet standardmäßig mit `ENABLE_FACE_RECOGNITION=false`.
   * Bei der Indexierung jüngerer Bestände (z. B. Pfarrfeste, Schulklassen ab 1980) kann die Gesichtserkennung gezielt via `--skip-faces` ausgeschlossen werden.
   * Gesichter werden niemals automatisch öffentlich benannt; Klarnamen bedürfen der manuellen Kuratierung durch Fachpersonal.
   * **Lesesaal-Isolation:** Benutzer mit der Rolle `viewer` (externe Forscher im Lesesaal) haben keinen Zugriff auf unbestätigte Gesichtscluster oder biometrische Koordinaten (§ 11 KDG).
4. **Schutzfristen- & Embargo-Management (§ 29 Abs. 2 KDG / KAO):**
   * Metadaten- und Bildsätze sowie Personencluster können mit **Sperrvermerken und zeitlichen Embargo-Fristen** versehen werden (`is_blocked`, `embargo_until`, `protection_reason`, `access_status`).
   * Bei aktivem Embargo verweigert das System Lesesaal-Gästen (`viewer`) und der externen IIIF Presentation 3.0 API den Zugriff strikt per **HTTP 403 Forbidden**.
   * Kuratoren und Administratoren behalten zur archivischen Erschließung Zugriff mit transparenter Kennzeichnung des Schutzstatus.

### D.3 Wahrung der Betroffenenrechte (§§ 17–25 KDG / Art. 15–21 DSGVO)
Sollten auf Fotografien lebende Personen identifizierbar sein, stellt das System alle gesetzlich vorgeschriebenen Werkzeuge bereit:

| Betroffenenrecht | Gesetzliche Norm | Technische Umsetzung im Bildarchiv-System |
| :--- | :--- | :--- |
| **Auskunftsrecht** | § 17 KDG / Art. 15 DSGVO | Direkte Volltext- und Filtersuche nach dem Namen; Ausgabe aller verknüpften Bildstellen und Metadaten. |
| **Recht auf Berichtigung** | § 18 KDG / Art. 16 DSGVO | Manuelle Cluster-Korrektur (*„Nicht diese Person“*), Umbenennung oder Cluster-Merge über das Web-Frontend. |
| **Recht auf Löschung / Biometrie-Purge** | § 19 KDG / § 23 KDG / Art. 17 DSGVO | **Punktgenauer Biometrie-Purge:** `POST /api/faces/clusters/{id}/purge-biometrics` tilgt Gesichtsvektoren und Bounding-Boxes einer Person rückstandslos, während das historische Bildmaster als Kulturgut unangetastet bleibt.<br>**Vollständige Datensatzlöschung:** `DELETE /api/images/record` entfernt alle Vektor- und Datenbankeinträge. |
| **De-Accessioning-Protokoll** | § 19 KDG / OAIS | Vor jeder endgültigen Löschung protokolliert das System unveränderlich Signatur, Titel, SHA-256, SHA-512 und den Rechtsgrund als Ereignis `DEACCESSION` im revisionssicheren `audit_log` (via `record_deaccession_log`). |
| **Automatisches Bereinigen** | § 19 KDG (Pruning) | Wird ein Bild aus dem Quellverzeichnis gelöscht, entfernt `indexer.py --prune` oder `POST /api/system/prune` alle verwaisten Datenbankeinträge. |
| **Einschränkung / Schutzfristen** | § 20 KDG / § 29 KDG / Art. 18 DSGVO | Setzen von Sperrvermerken (`POST /api/images/protection` und `POST /api/faces/clusters/{id}/protection`) mit Embargodatum und Rechtsgrund. |
| **Rechenschaft & Audit-Export** | § 19 KDG / § 43 KDG | Vollständiger Revisions-Export aller Zugriffsprotokolle und Schutzänderungen via `GET /api/system/audit-log/export?format=json|csv`. |

---

## Teil E: Technische und organisatorische Maßnahmen (TOM)

Gemäß § 27 KDG und Art. 32 DSGVO wurden folgende Sicherheitsmaßnahmen verbindlich implementiert:

### E.1 Vertraulichkeit (Art. 32 Abs. 1 lit. b DSGVO / § 27 KDG)
* **Zutrittskontrolle:** Der Server steht in den physisch gesicherten Serverräumen der kirchlichen Einrichtung / des Rechenzentrums.
* **Zugangskontrolle:** Zugriff auf das Web-Frontend nur über das interne Archivnetzwerk; Pflicht-Authentifizierung über PBKDF2-verschlüsselte Benutzerkonten mit integriertem Login-Rate-Limiting (`HTTP 429` bei Brute-Force-Versuchen) und automatischem Lesesaal-Kiosk-Reset (`localStorage`-Bereinigung).
* **Zugriffskontrolle (RBAC):** Berechtigungsstufen (Lesesaal vs. Kurator vs. Administrator). Lesezugriff schützt biometrische Rohdaten vor unberechtigter Einsicht.
* **Pseudonymisierung:** In der Vektordatenbank werden keine Klartext-Namen erzwungen; Vektoren sind mathematische Repräsentationen ohne direkte Rückübersetzbarkeit in Bilddaten.

### E.2 Integrität (Art. 32 Abs. 1 lit. b DSGVO / § 27 KDG)
* **Weitergabekontrolle:** Keine Datenübertragung ins Internet, keine Cloud-Anbindung, strikte Sandbox-Pfadvalidierung.
* **Eingabekontrolle:** Revisionssicheres Audit-Logging in SQLite (`audit_log`) für alle administrativen Eingriffe (Schutzfristen, Biometrie-Purges, Löschungen, Fixity-Fehler). Exportierbar als JSON/CSV.
* **Dual-Fixity & Bitrot-Prävention (DIN 31644 / Nestor):** Parallele Berechnung von **SHA-256** und **SHA-512** Prüfsummen beim Ingest. Autonomer Fixity-Heartbeat-Hintergrundwächter (`FixityHeartbeatScheduler`) prüft kontinuierlich auf Bit-Rot. Standardkonformer **PREMIS 3.0 XML-Export** mit dualen Fixity-Signaturen.
* **WORM-Schutz (Master Preservation):** `ARCHIVE_READ_ONLY_MASTERS = True` verhindert physikalisches Überschreiben von Original-Digitalisaten.

### E.3 Verfügbarkeit & Belastbarkeit (Art. 32 Abs. 1 lit. b DSGVO / § 27 KDG)
* **Verfügbarkeitskontrolle:** Atomare SQLite-Online-Backups (`VACUUM INTO` inkl. `PRAGMA integrity_check`), lokaler Download & Rotation von Qdrant-`.snapshot`-Archiven, kontrollierte Restore-Endpunkte (`POST /api/system/backups/restore`) sowie Disk-Space- und Cache-LRU-Überwachung (Thumbnails & IIIF-Kacheln).
* **Ressourcenbegrenzung:** Qdrant-RAM-Hardlimit (16 GB), Streaming-Uploads mit Größenlimit (`MAX_UPLOAD_FILE_MB`) im isolierten Hintergrund-Worker und optionales ML-Idle-Unloading (`ML_IDLE_UNLOAD_SECONDS`).
* **Rasche Wiederherstellbarkeit:** Idempotente Indexierung: Die Vektordatenbank kann aus den Originaldateien jederzeit per CLI vollständig neu aufgebaut werden.

---

## Teil F: Prüfprotokoll & Freigabeerklärung

### F.0 Mitgeltende PSO-Einreichungsunterlagen

Dieses Freigabedokument bildet die Klammer des PSO-Einreichungspakets und wird durch folgende prüffertige Unterlagen ergänzt:

- **Verzeichnis von Verarbeitungstätigkeiten (§ 31 KDG / Art. 30 DSGVO):** [docs/pso/vvt_kdg31.md](docs/pso/vvt_kdg31.md)
- **DSFA-Schwellwertanalyse & Folgenabschätzung (§ 35 KDG / Art. 35 DSGVO):** [docs/pso/dsfa_kdg35.md](docs/pso/dsfa_kdg35.md)
- **Lösch- & Aufbewahrungskonzept:** [docs/pso/loesch_aufbewahrungskonzept.md](docs/pso/loesch_aufbewahrungskonzept.md)
- **Betriebs- & Incident-Runbook (SOPs 1–5):** [docs/pso/betriebs_incident_runbook.md](docs/pso/betriebs_incident_runbook.md)
- **Prüfbericht Sicherheit & RBAC-Tests:** [docs/pso/pruefbericht_sicherheit_rbac.md](docs/pso/pruefbericht_sicherheit_rbac.md)
- **Supply-Chain, SBOM & Scan-Protokoll:** [sbom/cyclonedx-sbom.json](sbom/cyclonedx-sbom.json) & [sbom/SECURITY_SCAN.md](sbom/SECURITY_SCAN.md)
- **Lizenzübersicht & Drittanbieter-Hinweise:** [lizenzen.md](lizenzen.md)
- **Datenschutzkonzept (Kurzfassung):** [datenschutz.md](datenschutz.md)

### F.1 Prüfmatrix für die Fachabteilungen

| Prüfbereich | Geprüftes Kriterium | Status | Bemerkung |
| :--- | :--- | :---: | :--- |
| **Netzwerk & Cloud** | Keine ausgehenden Verbindungen ins Internet? | `[ X ] Erfüllt` | 100 % lokal, alle Assets (CSS/JS) gebündelt, keine Telemetrie. |
| **Schutz der Bestände** | Master-Dateien vor Überschreiben/Löschen geschützt? | `[ X ] Erfüllt` | WORM-Schutz (`ARCHIVE_READ_ONLY_MASTERS`), non-destruktiver Cache/Drehungen. |
| **IT-Sicherheit** | Schutz vor Path Traversal (`../`) und Injection? | `[ X ] Erfüllt` | Getestet in Testsuite (`test_security_audit.py`). |
| **Authentifizierung** | Sichere Passwörter & Session-Handling? | `[ X ] Erfüllt` | PBKDF2-SHA256 (600k Runden), HttpOnly-Cookies, RBAC. |
| **Datenschutz (KDG)** | Rechtsgrundlage & Schutzfristen (§ 29 KDG)? | `[ X ] Erfüllt` | Kirchliches Archivprivileg, Embargo- & Sperrvermerke mit 403-Sperre. |
| **Biometrie-Schutz** | Standardmäßig deaktiviert / Lesesaal geschützt? | `[ X ] Erfüllt` | `ENABLE_FACE_RECOGNITION=false` default; Lesesaal isoliert; Biometrie-Purge (§ 23 KDG). |
| **Betroffenenrechte** | Lösch-, Sperr- und Korrekturfunktionen vorhanden? | `[ X ] Erfüllt` | Purge-Biometrics, Schutzfristen, De-Accessioning-Log & Audit-Export. |
| **Bestandserhaltung** | Integritätsprüfung nach OAIS & DIN 31644? | `[ X ] Erfüllt` | Dual-Fixity (SHA-256 + SHA-512), Fixity-Scheduler & PREMIS 3.0 Export. |

---

### F.2 Formale Freigabeerklärung

Mit den nachfolgenden Unterschriften wird der Betrieb des **Lokalen Bildarchiv-Suchsystems** im internen Netzwerk der Einrichtung unter Beachtung der dokumentierten technischen und organisatorischen Maßnahmen freigegeben:

<br>

**1. Freigabe durch die IT-Leitung / Informationssicherheit (ISB / CISO):**

Hiermit wird bestätigt, dass das System den internen IT-Sicherheitsanforderungen entspricht. Der lokale Betrieb ohne Cloud-Verbindungen sowie das Berechtigungs- und Absicherungskonzept wurden geprüft.

Name (Druckbuchstaben): ____________________________________________________  

Datum: ________________________  Unterschrift: ______________________________  

<br>

**2. Freigabe durch die/den Datenschutzbeauftragte(n) (DSB / DDSB):**

Hiermit wird bestätigt, dass der Einsatz des Systems zur Erschließung historischer Bestände mit den Vorgaben des Kirchlichen Datenschutzgesetzes (KDG) bzw. der DSGVO im Einklang steht. Die Vorgaben zum Schutz biometrischer Daten (§ 11, § 29 KDG) werden eingehalten.

Name (Druckbuchstaben): ____________________________________________________  

Datum: ________________________  Unterschrift: ______________________________  

<br>

**3. Freigabe durch die Archiv- / Museumsleitung (Fachbereich):**

Hiermit wird der Produktivbetrieb zur wissenschaftlichen und denkmalpflegerischen Bestandserfassung freigegeben.

Name (Druckbuchstaben): ____________________________________________________  

Datum: ________________________  Unterschrift: ______________________________  
