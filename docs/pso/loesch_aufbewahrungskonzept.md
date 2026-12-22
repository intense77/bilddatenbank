# Lösch- & Aufbewahrungskonzept (`Bildersuche`)

**Dokument-ID:** PSO-LOK-2026-01  
**System:** Lokales Bildarchiv-Suchsystem (`Bildersuche`)  
**Version:** 2.0.0  
**Stand:** 22.12.2026  
**Rechtsgrundlage:** § 7 Abs. 1 lit. e (Speicherbegrenzung), § 19 (Löschung), § 23 (Widerspruch), § 29 KDG / Art. 5 Abs. 1 lit. e, Art. 17 DSGVO

---

## 1. Grundsatz

Personenbezogene Daten, Sitzungsinformationen, Protokolle, Caches und Sicherungskopien werden nur so lange aufbewahrt, wie es für den jeweiligen archivischen, technischen oder rechtlichen Zweck erforderlich ist. Historische Original-Digitalisate (Master) unterliegen dem WORM-Schutz (`ARCHIVE_READ_ONLY_MASTERS=true`) und werden durch das Suchsystem **nicht automatisch gelöscht**.

---

## 2. Aufbewahrungs- & Löschmatrix

| Datenklasse | Speicherort / Tabelle | Aufbewahrungsfrist | Auslöser | Technische Umsetzung | Verantwortung |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Benutzersitzungen** | SQLite `sessions` | **24 Stunden** (`AUTH_SESSION_EXPIRE_HOURS=24`) | Ablauf der TTL, Logout, Passwortwechsel, Sperrung oder Löschung | Automatisch via `cleanup_expired_sessions()`; sofortig via `delete_user_sessions()` bei `PATCH`/`DELETE /api/auth/users/{username}` und CLI `--reset-password` | System (automatisch) / Admin |
| **Benutzerkonten** | SQLite `users` | Dauer der dienstlichen Berechtigung | Ausscheiden oder Aufgabenwechsel | Deaktivierung (`is_active=0`) oder Löschung (`DELETE /api/auth/users/{username}`) | Admin / Archivleitung |
| **Audit-Log (Betrieb/Zugriff)** | SQLite `audit_log` (ohne `DEACCESSION`) | **24 Monate** *(Empfehlung; ggf. länger gemäß diözesaner Aufbewahrungsordnung)* | Ablauf der Prüffrist | Vor Bereinigung revisionssicherer Export über `GET /api/system/audit-log/export?format=json|csv`, danach kontrollierte Bereinigung durch Admin | Admin / DSB |
| **De-Accessioning-Nachweise** | SQLite `audit_log` (Aktion `DEACCESSION`) | **Dauerhaft** (archivische Nachweispflicht / OAIS) | – (keine Löschung) | Unveränderliche Ablage via `record_deaccession_log()` inkl. Signatur, SHA-256, SHA-512 und Rechtsgrund | Archivleitung |
| **Thumbnail-Cache** | `.cache/thumbnails/` | Flüchtig; max. **`5000 MB`** (`MAX_THUMBNAIL_CACHE_MB`) | Kapazitätsgrenze überschritten oder Biometrie-Purge | Automatisches LRU-Pruning / `POST /api/system/thumbnail-cache/prune`; gezielte Löschung von Gesichts-Crops bei `purge-biometrics` | System / Admin |
| **IIIF-Tile-Cache** | `.cache/iiif_tiles/` | Flüchtig; max. **`5000 MB`** (`MAX_IIIF_CACHE_MB`) | Kapazitätsgrenze überschritten | LRU-Pruning via `POST /api/system/iiif-cache/prune` (Status: `GET /api/system/iiif-cache/stats`) | System / Admin |
| **Online-Backups (SQLite & Qdrant)** | `data/backups/sqlite/`, `data/backups/qdrant/` | **Max. 35 Tage** (7 Tages- + 4 Wochen-Snapshots) | Backup-Rotation nach neuem Snapshot | Automatisch via `BackupService.rotate_backups(keep_days=7, keep_weeks=4)` | System (automatisch) |
| **Archiv-Metadaten & Bildvektoren** | SQLite `metadata`, Qdrant `archive_images` | **Dauerhaft** für Archivgut; sonst bis Löschantrag | § 19 KDG-Löschung oder entfernte Quelldatei | Punktgenau via `DELETE /api/images/record?path=...`; verwaiste Einträge via `indexer.py --prune` oder `POST /api/system/prune` | Curator / Admin |
| **Biometrische Gesichtsdaten** | Qdrant `archive_faces`, SQLite `clusters` | Nur solange aktiv legitimiert (§ 29 KDG) | Widerspruch (§ 23 KDG), Löschantrag oder Aussonderung | Punktgenauer Purge via `POST /api/faces/clusters/{cluster_id}/purge-biometrics` (löscht Vektoren & Crops, erhält Originalbild) | Admin / Curator |
| **Browser-Leuchttisch (Lesesaal)** | Client `localStorage` | Dauer der Browser-Sitzung | Logout oder Inaktivität (Kiosk-Reset) | Automatische Bereinigung durch das Frontend (`static/js/auth.js`) | System (automatisch) |

---

## 3. Umgang mit Backups bei § 19 / § 23 KDG-Löschungen

1. **Sofortige Löschung im Produktivsystem:** Löschanfragen nach § 19 KDG und Biometrie-Purges nach § 23 KDG werden **unverzüglich** in SQLite, Qdrant und `.cache/thumbnails/` vollzogen.
2. **Überschreibung in Online-Backups:** Bereits erzeugte Snapshots unter `data/backups/` werden aus Gründen der Integrität und Wiederherstellbarkeit nicht nachträglich gepatcht, sondern spätestens nach Ablauf der **35-Tage-Rotation** (`keep_days=7, keep_weeks=4`) physisch gelöscht.
3. **Schutz gegen Wiederauferstehung nach einem Restore:** Nach einem Restore aus einem älteren Backup gleicht der Administrator die seit dem Backup-Zeitpunkt protokollierten `DEACCESSION`- und `PURGE_BIOMETRICS`-Einträge aus dem exportierten `audit_log` ab und wendet sie unmittelbar erneut an (siehe [betriebs_incident_runbook.md](betriebs_incident_runbook.md), SOP-4).

---

## 4. Dokumentation & Nachweis

* Jede Bereinigung (`SYSTEM_PRUNE`, `PRUNE_THUMBNAIL_CACHE`, `PRUNE_IIIF_CACHE`), jede Löschung (`DEACCESSION`) und jeder Biometrie-Purge wird mit Zeitstempel und `operator` in `audit_log` protokolliert.
* Quartalsweise Prüfung der Cache-Größen, Backup-Rotation und des Speicherplatzes erfolgt durch den IT-Betrieb gemäß [betriebs_incident_runbook.md](betriebs_incident_runbook.md).
