# Verzeichnis von Verarbeitungstätigkeiten (VVT) gemäß § 31 KDG / Art. 30 DSGVO

**Dokument-ID:** PSO-VVT-2026-01  
**System:** Lokales Bildarchiv-Suchsystem (`Bildersuche`)  
**Version:** 2.0.0  
**Stand:** 22.12.2026  
**Status:** Entwurf zur Einreichung bei DSB / DDSB

---

## 1. Allgemeine Angaben zur verantwortlichen Stelle

| Feld | Angabe |
| :--- | :--- |
| **Verantwortliche Stelle** | `[Name der Diözese / Stiftung / des Museums eintragen]` |
| **Anschrift** | `[Straße, PLZ, Ort]` |
| **Fachverantwortliche Abteilung** | `[Diözesanarchiv / Bildarchiv / Sammlung]` |
| **Datenschutzbeauftragte(r) (DSB / DDSB)** | `[Name, E-Mail, Telefon]` |
| **Informationssicherheitsbeauftragte(r) (ISB)** | `[Name, E-Mail, Telefon]` |
| **Betriebsform** | 100 % lokal (On-Premises / Air-Gapped), kein Cloud-Einsatz, keine Auftragsverarbeitung |
| **Aufsichtsbehörde (kirchlich)** | `[Zuständiges Katholisches Datenschutzzentrum]` |

---

## 2. Übersicht der Verarbeitungstätigkeiten

| ID | Bezeichnung | Rechtsgrundlage (KDG / DSGVO) | Besondere Kategorien (§ 11 KDG) | Standardmäßig aktiv |
| :--- | :--- | :--- | :--- | :---: |
| **VVT-01** | Archivische Bilderschließung, Volltext-OCR & semantische Suche | § 6 Abs. 1 lit. g, § 29 KDG / Art. 6 Abs. 1 lit. f, Art. 89 DSGVO | Nein (außer Zufallsinhalte in Bild/Text) | Ja |
| **VVT-02** | Optionale biometrische Gesichtserkennung & Personenkuratierung | § 29 Abs. 1 KDG / Art. 9 Abs. 2 lit. j, Art. 89 DSGVO | **Ja** (biometrische Vektoren) | **Nein** (`ENABLE_FACE_RECOGNITION=false`) |
| **VVT-03** | Rollenbasierte Benutzer- & Sitzungsverwaltung (RBAC) | § 6 Abs. 1 lit. b / lit. g, § 27 KDG | Nein | Ja |
| **VVT-04** | Revisionssicheres Audit- & De-Accessioning-Protokoll | § 27, § 29, § 43 KDG / Art. 5 Abs. 2, Art. 32 DSGVO | Nein | Ja |
| **VVT-05** | OAIS/PREMIS-Integritätssicherung (Fixity) & Online-Backups | § 27 KDG, DIN 31644 / ISO 14721 | Nein | Ja (Scheduler opt-in) |
| **VVT-06** | Lesesaal-Bereitstellung & IIIF-3.0-Auslieferung | § 6 Abs. 1 lit. g, § 29 KDG / KAO | Nein (Sperrvermerke aktiv gefiltert) | Ja |

---

## 3. Detailblätter der Verarbeitungstätigkeiten

### VVT-01: Archivische Bilderschließung, Volltext-OCR & semantische Suche

* **Zweck der Verarbeitung:** Wissenschaftliche und archivfachliche Erschließung, Indexierung, Verschlagwortung, Volltextsuche (inkl. Rückseiten-/Recto-Verso-OCR mit Tesseract 5) und semantische Bildsuche (OpenCLIP) historischer Digitalisate.
* **Rechtsgrundlage:** § 6 Abs. 1 lit. g KDG (berechtigtes Interesse) i. V. m. § 29 KDG (kirchliches Archivprivileg) bzw. Art. 6 Abs. 1 lit. f, Art. 89 DSGVO und geltende Kirchliche Archivordnung (KAO).
* **Kategorien betroffener Personen:** Urheber/Fotografen, auf historischen Fotografien oder Urkunden abgebildete bzw. in OCR-Texten erwähnte Personen (überwiegend verstorben).
* **Kategorien personenbezogener Daten:** Metadaten (Titel, Beschreibung, Datierung, Ort, Signatur, Schlagwörter, Personen-/Fotografenangaben), OCR-Volltext, 512-dim semantische CLIP-Bildvektoren, technische Dateipfade.
* **Speicherorte / Systeme:**
  * SQLite (`data/archive_metadata.db`, Tabelle `metadata`, `gnd_authorities`, `parish_gazetteer`, `photo_studios`)
  * Qdrant (`archive_images`, 512-dim Float-Vektoren, lokal `127.0.0.1:6333/6334` mit `QDRANT_API_KEY`)
  * Unveränderliche Originaldateien im Archivverzeichnis (`ARCHIVE_READ_ONLY_MASTERS=true`)
* **Empfänger:** Interne Archivare/Kuratoren (`curator`), Administratoren (`admin`); freigegebene Bestände im Lesesaal (`viewer`). Keine externen Empfänger.
* **Drittlandübermittlung:** **Keine** (Air-Gap-Betrieb `AIR_GAP_MODE=true`, keine Cloud-APIs).
* **Löschfristen:** Dauerhafte Aufbewahrung als Kulturgut; sofortige Entfernung bei § 19 KDG-Löschung (`DELETE /api/images/record`) oder verwaisten Quelldateien (`indexer.py --prune` / `POST /api/system/prune`). Details siehe [loesch_aufbewahrungskonzept.md](loesch_aufbewahrungskonzept.md).
* **TOM-Verweis:** Teil E von [freigabe_it_datenschutz.md](../../freigabe_it_datenschutz.md).

---

### VVT-02: Optionale biometrische Gesichtserkennung & Personenkuratierung

* **Zweck der Verarbeitung:** Optionale Erkennung, Clusterung und manuell kuratierte Wiedererkennung historischer Persönlichkeiten auf Porträt- und Gruppenaufnahmen.
* **Rechtsgrundlage:** § 29 Abs. 1 KDG (Verarbeitung besonderer Kategorien zu Archivzwecken ohne Einwilligung) i. V. m. § 11 KDG bzw. Art. 9 Abs. 2 lit. j, Art. 89 DSGVO. Für lebende Personen gelten strenge Schutzfristen (§ 29 Abs. 2 KDG) sowie das Widerspruchsrecht (§ 23 KDG).
* **Kategorien betroffener Personen:** Auf historischen Beständen abgebildete Personen (bei Aktivierung für Altbestände vorwiegend verstorben; jüngere Bestände per `--skip-faces` ausschließen).
* **Kategorien personenbezogener Daten:** **Biometrische Daten** (512-dim ArcFace-Gesichtsvektoren), Bounding-Box-Koordinaten, optionale kuratierte Klarnamen, Cluster-Zuordnungen und Sperrvermerke (`is_blocked`, `embargo_until`, `protection_reason`). *Keine* demografischen Merkmale (Alter, Geschlecht, Ethnie).
* **Speicherorte / Systeme:**
  * Qdrant (`archive_faces`, 512-dim Float-Vektoren)
  * SQLite (`clusters`, `person_biographies`)
  * Flüchtige Gesichts-Vorschauen in `.cache/thumbnails/`
* **Aktivierung / Voreinstellung:** **Standardmäßig deaktiviert** (`ENABLE_FACE_RECOGNITION=false`). Aktivierung nur nach positiver DSFA-Prüfung ([dsfa_kdg35.md](dsfa_kdg35.md)).
* **Empfänger:** Ausschließlich berechtigte Kuratoren (`curator`) und Administratoren (`admin`). **Lesesaal-Konten (`viewer`) erhalten keinen Zugriff auf unbestätigte Cluster, biometrische Rohdaten oder gesperrte Personen.**
* **Drittlandübermittlung:** **Keine** (lokale Inferenz, kein Cloud-Dienst).
* **Löschfristen:** Bei Widerspruch (§ 23 KDG) sofortiger, rückstandsloser Biometrie-Purge via `POST /api/faces/clusters/{cluster_id}/purge-biometrics` (Originalbild bleibt erhalten).
* **TOM-Verweis:** Teil D.2 & E von [freigabe_it_datenschutz.md](../../freigabe_it_datenschutz.md) sowie [dsfa_kdg35.md](dsfa_kdg35.md).

---

### VVT-03: Rollenbasierte Benutzer- & Sitzungsverwaltung (RBAC)

* **Zweck der Verarbeitung:** Authentifizierung, Autorisierung (Rollen `viewer`, `curator`, `admin`), Sitzungsverwaltung und Brute-Force-Schutz (`HTTP 429`).
* **Rechtsgrundlage:** § 6 Abs. 1 lit. b / lit. g KDG i. V. m. § 27 KDG (technische Zugangskontrolle).
* **Kategorien betroffener Personen:** Mitarbeitende (Kuratoren, Administratoren) sowie registrierte Lesesaal-Nutzende.
* **Kategorien personenbezogener Daten:** Benutzername, Anzeigename, Rolle, PBKDF2-HMAC-SHA256-Passworthash (600.000 Iterationen + Salt), Aktiv-Status, Erstellungs- und letzter Login-Zeitpunkt, kryptografisches Session-Token (Cookie `session_id`), Ablaufzeitpunkt.
* **Speicherorte / Systeme:** SQLite (`users`, `sessions`).
* **Empfänger:** Keine Weitergabe; Verwaltung ausschließlich durch `admin`.
* **Drittlandübermittlung:** **Keine**.
* **Löschfristen:**
  * `sessions`: TTL 24 h (`AUTH_SESSION_EXPIRE_HOURS`), automatische Bereinigung via `cleanup_expired_sessions()`, sofortige Invalidierung bei Logout, Passwortwechsel, Sperrung oder Löschung (`delete_user_sessions()`).
  * `users`: Deaktivierung/Löschung unverzüglich nach Ende der Berechtigung (`DELETE /api/auth/users/{username}`).
* **TOM-Verweis:** Teil C.1 & E.1 von [freigabe_it_datenschutz.md](../../freigabe_it_datenschutz.md).

---

### VVT-04: Revisionssicheres Audit- & De-Accessioning-Protokoll

* **Zweck der Verarbeitung:** Nachvollziehbarkeit sicherheits- und datenschutzrelevanter Eingriffe (Logins, Rollenänderungen, Schutzfristen, Biometrie-Purges, Löschungen/`DEACCESSION`, Fixity-Audits, Cache-Prunes, Rollbacks) zur Erfüllung von Rechenschaftspflichten.
* **Rechtsgrundlage:** § 27, § 29, § 43 KDG / Art. 5 Abs. 2, Art. 32 DSGVO.
* **Kategorien betroffener Personen:** Handelnde Benutzer (`operator`), mittelbar betroffene Personen (z. B. Cluster-/Objekt-ID bei Sperrvermerken oder `DEACCESSION`).
* **Kategorien personenbezogener Daten:** Zeitstempel, Aktionstyp, Zieltyp/-ID, `operator`, strukturierte Ereignisdetails (bei `DEACCESSION`: Signatur, Titel, SHA-256, SHA-512, Rechtsgrund).
* **Speicherorte / Systeme:** SQLite (`audit_log`); Export als JSON/CSV über `GET /api/system/audit-log/export?format=json|csv` (CSV mit Formel-Escaping).
* **Empfänger:** Administratoren (`admin`), bei Prüfungen ISB / DDSB / Aufsichtsbehörde.
* **Drittlandübermittlung:** **Keine**.
* **Löschfristen:** Betriebs-/Zugriffsereignisse: 24 Monate (bzw. nach diözesaner Aufbewahrungsordnung); `DEACCESSION`-Einträge dauerhaft als archivischer Nachweis.
* **TOM-Verweis:** Teil E.2 von [freigabe_it_datenschutz.md](../../freigabe_it_datenschutz.md).

---

### VVT-05: OAIS/PREMIS-Integritätssicherung (Fixity) & Online-Backups

* **Zweck der Verarbeitung:** Langzeit-Bestandserhaltung, Bitrot-Erkennung durch duale Prüfsummen (SHA-256 + SHA-512), Erstellung atomarer SQLite-Online-Backups (`VACUUM INTO` inkl. `PRAGMA integrity_check`) und lokaler Qdrant-`.snapshot`-Sicherungen zur Wiederherstellbarkeit.
* **Rechtsgrundlage:** § 27 KDG (Integrität & Verfügbarkeit), DIN 31644 / ISO 14721 (OAIS).
* **Kategorien betroffener Personen:** Indirekt alle in `metadata`, `clusters`, `users`, `audit_log` sowie in Qdrant referenzierten Personen.
* **Kategorien personenbezogener Daten:** Vollständige Kopien der Produktivdatenbanken (SQLite/Qdrant) sowie kryptografische Prüfsummen und PREMIS-3.0-XML-Nachweise.
* **Speicherorte / Systeme:** `data/backups/sqlite/`, `data/backups/qdrant/`.
* **Empfänger:** Ausschließlich `admin` / IT-Betrieb.
* **Drittlandübermittlung:** **Keine**.
* **Löschfristen:** Automatische Rotation (`rotate_backups(keep_days=7, keep_weeks=4)` — 7 Tages- + 4 Wochen-Backups, max. 35 Tage).
* **TOM-Verweis:** Teil E.2 & E.3 von [freigabe_it_datenschutz.md](../../freigabe_it_datenschutz.md).

---

### VVT-06: Lesesaal-Bereitstellung & IIIF-3.0-Auslieferung

* **Zweck der Verarbeitung:** Recherche, Anzeige und wissenschaftliche Nutzung freigegebener Digitalisate im internen Lesesaal und über kompatible IIIF-3.0-Viewer (Mirador, Universal Viewer).
* **Rechtsgrundlage:** § 6 Abs. 1 lit. g, § 29 KDG / KAO.
* **Kategorien betroffener Personen:** Auf freigegebenen Bildern abgebildete Personen; Lesesaal-Besucher (authentifiziert oder Kiosk bei bewusstem `AUTH_LESESAAL_ANONYMOUS=true`).
* **Kategorien personenbezogener Daten:** Freigegebene Metadaten und Bildderivate (Kacheln, Thumbnails), optional mit virtuellem Archiv-Wasserzeichen (`VIEWER_WATERMARK_ENABLED`). Gesperrte Objekte und Biometriedaten werden strikt mit HTTP `403` blockiert.
* **Speicherorte / Systeme:** Flüchtige Cache-Derivate unter `.cache/thumbnails/` und `.cache/iiif_tiles/` (Hash-Dateinamen), Browser-`localStorage` (mit automatischem Kiosk-Reset).
* **Empfänger:** Autorisierte Lesesaal-Gäste (`viewer`).
* **Drittlandübermittlung:** **Keine** (alle Frontend-Assets inkl. OpenSeadragon & `vis-network` lokal gebündelt).
* **Löschfristen:** Caches auf je `5000 MB` gedeckelt (LRU-Pruning); Browser-`localStorage` wird bei Abmeldung/Inaktivität geleert.
* **TOM-Verweis:** Teil B.3, C.1, D.2 & E.1 von [freigabe_it_datenschutz.md](../../freigabe_it_datenschutz.md).

---

## 4. Freigabe & Bestätigung

| Rolle | Name | Datum | Unterschrift |
| :--- | :--- | :--- | :--- |
| **Fachverantwortung (Archivleitung)** | ___________________________ | ____________ | ___________________________ |
| **Datenschutzbeauftragte(r) (DSB / DDSB)** | ___________________________ | ____________ | ___________________________ |
