# Datenschutzkonzept & KDG-/DSGVO-Hinweise

**Projekt:** Lokales Bildarchiv-Suchsystem für historische Bestände (GLAM / Diözesanarchive)  
**Betreiber / Verantwortliche Stelle:** Diözesanarchiv / Kirchliches Archiv / Museum  
**Stand:** Dezember 2026

---

## 1. Grundprinzipien: Privacy by Design, Datensparsamkeit & Datenhoheit

Dieses Bildarchiv-Suchsystem wurde nach den Grundsätzen des **Gesetzes über den Kirchlichen Datenschutz (KDG)** (bzw. Art. 5 DSGVO) konzipiert: *Rechtmäßigkeit, Zweckbindung, Datenminimierung, Speicherbegrenzung, Integrität und Vertraulichkeit* (§ 7 KDG) sowie *Datenschutz durch Technikgestaltung und datenschutzfreundliche Voreinstellungen* (§ 26 KDG / Art. 25 DSGVO).

### Technische Kernmerkmale
1. **100 % Lokale Datenverarbeitung (Vollständige Datenhoheit):**
   * Weder Bilddateien noch Berechnungen (Embeddings, Vektoren) verlassen das lokale Netzwerk der kirchlichen Einrichtung.
   * **Keine Drittlandübermittlung (§§ 37–41 KDG):** Keine Anbindung an US-amerikanische oder kommerzielle Cloud-Dienste (wie Microsoft Azure AI, OpenAI oder AWS) – damit entfallen komplexe AV-Verträge, Standardvertragsklauseln und CLOUD-Act-Konflikte.
   * **Vollständiger Offline-Betrieb des Web-Frontends:** Sämtliche Stylesheets (CSS) und Schriften sind lokal gebündelt. Es werden keine Verbindungen zu externen Content Delivery Networks (wie Google Fonts oder Tailwind CDN) aufgebaut.
2. **Keine Speicherung von Bilddaten in der Datenbank:**
   * Die Vektordatenbank Qdrant speichert ausschließlich mathematische Vektoren (512 Gleitkommazahlen) und technische Referenzpfade.
   * Die Originalbilder verbleiben unverändert in ihren geschützten Dateisystem-Archivverzeichnissen.
3. **Keine demografischen Personenprofile:**
   * Es werden keine demografischen Merkmale wie Ethnie, Geschlecht oder Alter geschätzt oder persistiert.
   * Es werden ausschließlich geometrische Koordinaten (Bounding Boxes) und mathematische Ähnlichkeitsvektoren verarbeitet.

---

## 2. Verarbeitung biometrischer Daten & das Kirchliche Archivprivileg (§ 29 KDG)

Gesichts-Embeddings (ArcFace 512-dim) stellen nach § 4 Nr. 14 KDG (bzw. Art. 4 Nr. 14 DSGVO) **biometrische Daten** dar, da sie durch ein spezielles technisches Verfahren gewonnen werden und die Identifizierung oder Wiedererkennung einer natürlichen Person ermöglichen.

### Rechtsgrundlagen der Verarbeitung im kirchlichen Archiv
1. **Kirchliches Archivprivileg (§ 29 KDG / Art. 89 DSGVO):**
   * § 29 Abs. 1 KDG regelt die *Verarbeitung zu Archivzwecken im kirchlichen Interesse*. Er erlaubt die Verarbeitung besonderer Kategorien personenbezogener Daten (§ 11 Abs. 1 KDG – inklusive biometrischer Merkmale) **ausdrücklich ohne gesonderte Einwilligung der betroffenen Personen**, sofern dies für den kirchlichen Archivauftrag erforderlich ist.
2. **Verstorbene Personen & Kirchliche Archivordnung (KAO):**
   * Das KDG findet auf Verstorbene grundsätzlich keine direkte Anwendung (allgemeine Rechtsauffassung entsprechend Erwägungsgrund 27 DSGVO). Für historische Fotografien verstorbener Persönlichkeiten der Zeitgeschichte (Bischöfe, Pfarrer, Ordensleute, Gemeindevertreter) greift das postmortale Persönlichkeitsrecht sowie die Schutzfristen der jeweiligen Diözesanarchivordnung (KAO).
3. **Wahrung berechtigter Interessen (§ 6 Abs. 1 lit. g KDG / Art. 6 Abs. 1 lit. f DSGVO):**
   * Wissenschaftliche Erschließung, Bewahrung und Auffindbarkeit von historischem Kulturgut und Zeugnissen der Bistumsgeschichte.

---

## 3. Funktion des System-Schalters: Ressourcensteuerung & Bestandspolitik

> **Wichtige Klarstellung zur Frage des „Opt-in“:**  
> Das System verlangt **kein individuelles Opt-in der abgebildeten Personen**, da die interne Erschließung durch § 29 KDG gesetzlich legitimiert ist.  
> Der Konfigurationsschalter `ENABLE_FACE_RECOGNITION=false/true` ist vielmehr ein **administratives Steuerungswerkzeug des Archivars**.

### Warum dieser Schalter im Archivalltag unverzichtbar ist:

1. **Ressourcen- & Performance-Gewinn:**
   * Das Laden der Gesichtsmodelle (RetinaFace + ArcFace) bindet dauerhaft ca. 1,5 bis 2 GB RAM/VRAM und verlangsamt die Inferenz.
   * Viele typische Bestände in Diözesanarchiven enthalten **überhaupt keine Personen** (z. B. Architekturaufnahmen von Kirchen und Klöstern, Inventaraufnahmen von Monstranzen, Altären und Kelchen, Paramente, Urkunden oder Siegel).
   * Wird ein solcher Bestand eingelesen, schaltet der Archivar die Gesichtserkennung ab (`--skip-faces` bzw. `ENABLE_FACE_RECOGNITION=false`). Das System verarbeitet die Scans **3- bis 5-mal schneller** und läuft auf Standard-Bürorechnern flüsterleise.

2. **Differenzierte Bestandspolitik (§ 29 Abs. 2 KDG):**
   * § 29 Abs. 2 KDG verlangt angemessene Schutzmaßnahmen zur Wahrung der Grundrechte. Archive unterscheiden hier in der Praxis:
     * **Historische Altbestände (bis ca. 1950/1960):** Priesterporträts, Weihen, Kirchenbau. Alle Personen sind verstorben → **Biometrie permanent AN** (`ENABLE_FACE_RECOGNITION=true`).
     * **Jüngere Bestände / Zeitgeschichte (ab ca. 1980 bis heute):** Pfarrfeste, Erstkommunionen, Jugendtage mit vielen lebenden Gemeindemitgliedern und Kindern → **Biometrie AUS**, reine semantische CLIP-Suche reicht völlig aus.
   * Mit den CLI-Flags (`--enable-faces` vs. `--skip-faces`) behält der Archivar die präzise Kontrolle über jeden einzelnen Bestand.

3. **Dauerhafter Regelbetrieb im internen Archivnetz:**
   * Wenn das System auf einem internen Archivserver steht und primär historische Fotobestände erschließt, kann `ENABLE_FACE_RECOGNITION=true` in der `.env` **dauerhaft aktiviert werden**.
   * Die biometrischen Funktionen stehen dann allen autorisierten Archivaren nahtlos zur Verfügung, während gegenüber dem Diözesandatenschutzbeauftragten (DDSB) die Einhaltung von § 26 KDG (*Privacy by Design*) nachgewiesen werden kann.

---

## 4. Betroffenenrechte & Recht auf Vergessenwerden (§§ 17–25 KDG / Art. 15–21 DSGVO)

Sollten auf Fotografien lebende Personen abgebildet sein, stehen diesen die gesetzlichen Betroffenenrechte zu:

1. **Recht auf Auskunft (§ 17 KDG):** Auskunft darüber, ob und welche Bildmerkmale verarbeitet werden.
2. **Recht auf Berichtigung (§ 18 KDG / Art. 16 DSGVO):**
   * **Manuelle Kuratierung:** Fehlerhafte automatische Personen-Zuweisungen können durch Archivare umgehend korrigiert werden. Über den Ausschluss-Button (*„Nicht diese Person“*, `POST /api/faces/{face_id}/remove-from-cluster`) wird ein Gesicht mit einem Klick aus einem Personen-Cluster gelöst.
   * **Namens-Konsolidierung:** Getrennte Cluster können per Cluster-Merge (`POST /api/faces/clusters/merge`) verschmolzen werden; alle Metadaten betroffener Archivbilder werden in Qdrant vollautomatisch synchronisiert.
3. **Recht auf Löschung („Recht auf Vergessenwerden“, § 19 KDG / Art. 17 DSGVO):**
   * **Punktgenaue API-Löschung & Revisionssicheres De-Accessioning:** Über den Endpunkt `DELETE /api/images/record?path=...` können einzelne Bildvektoren und alle damit verknüpften Gesichtsvektoren sofort und unwiderruflich aus Qdrant entfernt werden.
   * **OAIS-konforme Vorab-Sicherung:** Das System sichert vor dem Löschen automatisch einen unveränderlichen Snapshot aller kryptographischen Hashes (SHA-256, SHA-512), Metadaten und die Rechtsgrundlage als Ereignis `DEACCESSION` in `audit_log` (via `record_deaccession_log`).
   * **Automatisches Pruning:** Wird ein Bild aus dem Dateisystem entfernt, bereinigt der Befehl `indexer.py --prune` oder der Endpunkt `POST /api/system/prune` alle verwaisten Vektoreinträge aus der Datenbank.
4. **Recht auf Einschränkung der Verarbeitung (§ 20 KDG):**
   * Gezielter Ausschluss bestimmter Sammlungen oder Ordner von der Gesichtserkennung über `--skip-faces`.
5. **Widerspruchsrecht & Biometrie-Bereinigung (§ 23 KDG / Art. 21 DSGVO):**
   * Betroffene Personen können der biometrischen Erfassung widersprechen. Über den Endpunkt `POST /api/faces/clusters/{cluster_id}/purge-biometrics` werden sämtliche Gesichtsvektoren dieser Person aus Qdrant gelöscht (`face_count = 0`) sowie zugehörige gecachte Gesichts-Crops in `.cache/thumbnails/` gezielt entfernt, während das historische Digitalisat zur Erfüllung des kirchlichen Dokumentationsauftrags erhalten bleibt.
6. **Schutzfristen & Sperrvermerke für lebende Personen (§ 29 KDG):**
   * Kuratoren können Sperrvermerke mit Datums-Embargo auf Personen- (`POST /api/faces/clusters/{id}/protection`) und Dokumentenebene (`POST /api/images/protection`) verhängen (z. B. 10 Jahre nach Tod oder 100 Jahre nach Geburt). Eine integrierte **KDG-Schutzfristen-Ampel** (`GET /api/archive/kdg/protection-traffic-light`) überwacht ablaufende Fristen proaktiv.
   * Gesperrte Personen und aktive Embargos werden für Lesesaal-Gäste (`viewer`) konsistent in Suche, Details, Geo, Netzwerk, OCR/Zweiblatt und Exporten ausgefiltert; direkte Zugriffe auf Scans, biometrische Vorschaubilder, IIIF-Endpunkte und PREMIS-Exporte werden strikt mit HTTP 403 Forbidden blockiert. Optional lassen sich Lesesaal-Abrufe rein virtuell mit einem Archiv-Wasserzeichen versehen (`VIEWER_WATERMARK_ENABLED`).
   * Das Web-Frontend arbeitet vollständig offline (inklusive lokaler Koordinaten-Kopie statt externer Karten-Links), verbirgt Demo-Schnell-Logins im Produktivbetrieb (`AUTH_DEMO_MODE=false`) und setzt im Lesesaal-Modus den lokalen Browser-Leuchttisch bei Abmeldung sowie nach Inaktivität automatisch zurück (Kiosk-Reset).

---

## 5. Technische und organisatorische Maßnahmen (TOM, § 27 KDG / Art. 32 DSGVO)

* **Zugangsbeschränkung & Berechtigungskonzept (RBAC):** Das System ist für den internen Einsatz konzipiert; kein offener, unauthentifizierter Zugang aus dem öffentlichen Internet. Rollentrennung in `viewer` (Lesesaal), `curator` (Archivar) und `admin` (IT-Leitung).
* **Kryptografische Passwort- & Session-Sicherheit:** Gesalzene PBKDF2-HMAC-SHA256 Passwörter mit 600.000 Runden (`app/core/auth.py`, Mindestlänge 12 Zeichen), HttpOnly- und SameSite-geschützte Session-Cookies (`session_id`, im HTTPS-Betrieb mit `AUTH_COOKIE_SECURE=true`), Sitzungsdauer `AUTH_SESSION_EXPIRE_HOURS=24` sowie Brute-Force-Rate-Limiting (`AUTH_LOGIN_MAX_ATTEMPTS=5`, `AUTH_LOGIN_LOCKOUT_SECONDS=60`, HTTP 429).
* **Sicherheit der Pfade, XML & Air-Gap:** Striktes Verbot von Pfad-Traversierungen (`../`); Anfragen nach Dateien außerhalb der konfigurierten Archivverzeichnisse werden von `validate_safe_image_path` abgewiesen (`ALLOW_DYNAMIC_MOUNT_DIRS=false` als Standard). XML-Verarbeitung nutzt `defusedxml` gegen XXE-/Entity-Bombs. Mit `AIR_GAP_MODE=true` werden automatische KI-Modell-Downloads unterbunden (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`).
* **WORM-Schreibschutz für Master-Scans (`ARCHIVE_READ_ONLY_MASTERS = True`):** Das System greift strikt lesend auf die Originalscans zu (`ALLOW_PHYSICAL_MASTER_ROTATION=false`). Destruktive Modifikationen sind verboten; Bildoptimierungen, Kacheln und Drehungen erfolgen rein mathematisch (virtuell) ohne Bitstream-Änderung.
* **CORS-Einschränkung:** Das Backend beschränkt Web-Aufrufe strikt auf die in `CORS_ORIGINS` definierten Domains.
* **Sichere Hash-Speicherung im Cache:** Temporäre Bild-Thumbnails werden unter MD5-Hash-Namen abgelegt, um Rückschlüsse im Cache zu minimieren.
* **Kuratierte Namensvergabe:** Klarnamen werden nicht automatisiert zugewiesen, sondern bedürfen der manuellen Verifikation durch das Archivpersonal.
* **Ressourcen- & DoS-Begrenzung:** Qdrant-Speicherlimit (16 GB), DecompressionBomb-Schutz (max. 400 MP via `MAX_IMAGE_PIXELS`) und periodischer Garbage-Collection-Flush verhindern Server-Instabilitäten.

---

## 6. Rollenmodell & Schutz des Lesesaals (§ 11 KDG)

Um den Anforderungen an den Schutz besonderer Kategorien personenbezogener Daten (§ 11 KDG) im öffentlichen oder halböffentlichen Lesesaal gerecht zu werden, trennt das System strikt zwischen Lese- und Bearbeitungsrechten:

* **Lesesaal-Modus (`viewer`):**
  * Ermöglicht Archivbesuchern und Gastforschern die Recherche nach freiem Text, Schlagwörtern, Signaturen und Datierungen.
  * **Biometrie- & Schutzfristen-Schutz:** Unbestätigte Gesichtscluster, biometrische Vektoren und durch § 29 KDG gesperrte Personen sind für Lesesaal-Konten unsichtbar.
  * Schreibzugriffe (Metadaten-Speicherung, OCR-Korrektur, Benutzerverwaltung) werden über HTTP 403 Forbidden unterbunden.
* **Kuratoren-Modus (`curator`):**
  * Fachpersonal des Archivs darf Metadaten erfassen, OCR/HTR-Texte korrigieren, Normdaten anreichern, verifizierte Personennamen zuweisen und Schutzfristen verhängen.
* **Administrator-Modus (`admin`):**
  * Vorbehalten für IT und Archivleitung: Durchführung von Massen-Imports, Fixity-Unversehrtheitsprüfungen, System-Pruning, biometrische Purges und Benutzerverwaltung.

---

## 7. Revisionssicherheit, Audit-Trail & Fixity-Monitoring (ISO 14721 OAIS / DIN 31644)

1. **Revisionssicheres Audit-Logging & Behörden-Export:**  
   Sicherheits- und datenschutzrelevante Ereignisse (Löschen von Einträgen nach § 19 KDG, Biometrie-Purges nach § 23 KDG, Festlegung von Schutzfristen nach § 29 KDG, Integritätsabweichungen) werden im SQLite-Audit-Log (`audit_log`) unveränderlich mit Zeitstempel und Benutzeridentität protokolliert.  
   Über den Endpunkt `GET /api/system/audit-log/export` kann das Protokoll jederzeit als **JSON** oder **CSV** für Datenschutzprüfungen heruntergeladen werden.
2. **Duale Checksummen nach Nestor / DIN 31644:**  
   Zur Vorbeugung von Bit-Rot und zur kryptografischen Beweissicherung werden alle Archivmaster synchron mit **SHA-256** und **SHA-512** in einem speicherschonenden I/O-Pass verifiziert.
3. **Autonomer Fixity-Heartbeat-Scheduler (`FixityService`):**  
   Überwacht kontinuierlich im Hintergrund (`FIXITY_AUTO_AUDIT_INTERVAL_HOURS`) die Datenintegrität großer Bestände mittels performantem Transaktions-Batching.
4. **Standardkonformer PREMIS 3.0 Export:**  
   Ermöglicht den lückenlosen Nachweis der langfristigen Unversehrtheit und Authentizität digitaler Archivbestände nach ISO 14721 gegenüber staatlichen und kirchlichen Aufsichtsbehörden.

---

## 8. Mitgeltende Compliance-Dokumente (PSO-Paket)

* [Verzeichnis von Verarbeitungstätigkeiten (§ 31 KDG / Art. 30 DSGVO)](docs/pso/vvt_kdg31.md)
* [DSFA-Schwellwertanalyse & Folgenabschätzung (§ 35 KDG / Art. 35 DSGVO)](docs/pso/dsfa_kdg35.md)
* [Lösch- & Aufbewahrungskonzept](docs/pso/loesch_aufbewahrungskonzept.md)
* [Betriebs- & Incident-Runbook](docs/pso/betriebs_incident_runbook.md)
* [Prüfbericht Sicherheit & RBAC-Tests](docs/pso/pruefbericht_sicherheit_rbac.md)

