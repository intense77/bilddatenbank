# Betriebs- & Incident-Runbook (`Bildersuche`)

**Dokument-ID:** PSO-RUN-2026-01  
**System:** Lokales Bildarchiv-Suchsystem (`Bildersuche`)  
**Version:** 2.0.0  
**Stand:** 22.12.2026  
**Zielgruppe:** IT-Betrieb, Systemadministration, ISB, Archivleitung

---

## SOP-1: Bitrot-Alarm & Fixity-Recovery (OAIS / DIN 31644)

**Auslöser:** Abweichende SHA-256-/SHA-512-Prüfsumme, unlesbare oder fehlende Master-Datei beim Fixity-Heartbeat oder manuellen Audit.

1. **Integritätsstatus prüfen:**
   ```bash
   curl -H "Authorization: Bearer <TOKEN>" https://archiv.example.local/api/fixity/status
   curl -H "Authorization: Bearer <TOKEN>" https://archiv.example.local/api/fixity/corrupted
   ```
2. **PREMIS-Nachweis sichern (Beweissicherung):**
   ```bash
   curl -H "Authorization: Bearer <TOKEN>" \
     "https://archiv.example.local/api/fixity/premis?path=<PFAD_ZUR_DATEI>" \
     -o PREMIS_incident_$(date +%Y%m%d).xml
   ```
3. **Ursache isolieren:**
   * Dateisystem-/Storage-Fehler prüfen (`dmesg`, SMART-Status, NAS/CIFS-Mount-Log).
   * **Wichtig:** Originaldatei **niemals** überschreiben, bevor sie forensisch gesichert wurde.
4. **Wiederherstellung aus unverändertem Offline-/WORM-Backup:**
   * Betroffene Master-Datei aus der unabhängigen Zweit-/Archivkopie (LTO/NAS-Snapshot) wiederherstellen.
   * Dateiberechtigungen (Read-Only für den Dienstbenutzer `bildersuche`) prüfen.
5. **Erneute Verifizierung anstoßen:**
   ```bash
   curl -X POST -H "Authorization: Bearer <TOKEN>" \
     -H "Content-Type: application/json" \
     -d '{"folder_path": null, "calculate_missing": false}' \
     https://archiv.example.local/api/fixity/verify
   ```
6. **Abschluss:** Audit-Log exportieren (`GET /api/system/audit-log/export?format=json`) und Vorfall dokumentieren.

---

## SOP-2: Notfall-Passwort-Reset & Kontosperrung

### Regulärer Passwort-Reset (durch aktiven `admin`)
* Über `PATCH /api/auth/users/{username}` mit neuem Passwort (≥ 12 Zeichen). Alle bestehenden Sessions des Kontos werden automatisch invalidiert.

### Notfall-CLI-Reset (z. B. Verlust des letzten Admin-Passworts)
```bash
sudo -u bildersuche /opt/bildersuche/.venv/bin/python -m app.core.auth \
  --reset-password --username admin
```
* Erzwingt Passwortlänge ≥ 12 Zeichen (interaktive Eingabe ohne Shell-Historie).
* Invalidiert sofort alle aktiven Sessions (`delete_user_sessions`).
* Protokolliert das Ereignis `ADMIN_CLI_PASSWORD_RESET` in `audit_log`.

### Diagnose bei HTTP `429 Too Many Requests` (Login-Lockout)
* Nach `AUTH_LOGIN_MAX_ATTEMPTS` (Standard: `5`) fehlgeschlagenen Versuchen wird der Login für `AUTH_LOGIN_LOCKOUT_SECONDS` (Standard: `60` s) gesperrt.
* Vor einer Freigabe im `audit_log` nach `LOGIN_FAILED`-Häufungen prüfen (Brute-Force-Hinweis).

---

## SOP-3: Offline-Security-Updates & Air-Gap-Patching

Da das Produktivsystem ohne Internetverbindung läuft (`AIR_GAP_MODE=true`), erfolgen Updates zweistufig über einen separaten Build-Host:

1. **CVE-Scan auf dem Build-Host ausführen:**
   ```bash
   ./scripts/security_scan.sh
   ```
   Prüft `requirements.lock` (via `pip-audit`) und das gepinnte Container-Image `qdrant/qdrant:${QDRANT_IMAGE_TAG:-v1.13.4}` (via `trivy`) und aktualisiert `sbom/cyclonedx-sbom.json`.
2. **Offline-Artefakte erstellen (Build-Host):**
   * Python-Wheels: `pip download -r requirements.lock -d wheelhouse/`
   * Qdrant-Image (bei Versionsupdate): `docker save qdrant/qdrant:<TAG> -o qdrant_<TAG>.tar`
   * Transfer auf das Air-Gap-System inkl. SHA-256-Prüfsummendatei.
3. **Installation auf dem Zielsystem:**
   ```bash
   # Python-Pakete offline installieren
   sudo -u bildersuche /opt/bildersuche/.venv/bin/pip install --no-index --find-links=wheelhouse/ -r requirements.lock
   # Optional: Qdrant-Image laden & neu starten
   docker load -i qdrant_<TAG>.tar
   # QDRANT_IMAGE_TAG in .env anpassen und Qdrant neu starten
   ./start_qdrant.sh
   # Dienst neu starten
   sudo systemctl restart bildersuche.service
   ```
4. **SBOM & Smoke-Test:**
   ```bash
   sudo -u bildersuche /opt/bildersuche/.venv/bin/python scripts/generate_sbom.py
   curl -sf https://archiv.example.local/api/system/health
   ```

---

## SOP-4: Backup- & Restore-Testprotokoll

### Backup erstellen & prüfen
```bash
# Manuelles Online-Backup (SQLite VACUUM INTO + Qdrant-Snapshot)
curl -X POST -H "Authorization: Bearer <TOKEN>" https://archiv.example.local/api/system/backup

# Vorhandene Backups auflisten
curl -H "Authorization: Bearer <TOKEN>" https://archiv.example.local/api/system/backups
```

### Restore durchführen (nur auf Testinstanz oder im Notfall)
```bash
curl -X POST -H "Authorization: Bearer <TOKEN>" \
  -H "Content-Type: application/json" \
  -d '{"sqlite_file": "<DATEINAME.db>", "confirm": true}' \
  https://archiv.example.local/api/system/backups/restore
```
* **Pflichtprüfung nach Restore:**
  1. SQLite-Integrität: `PRAGMA integrity_check;` liefert `ok`.
  2. SHA-256-Prüfsumme der Qdrant-`.snapshot`-Datei stimmt mit den Backup-Metadaten überein.
  3. **KDG-Nachführung:** `DEACCESSION`- und `PURGE_BIOMETRICS`-Einträge aus dem zuletzt exportierten `audit_log` abgleichen und bei Bedarf erneut anwenden.
  4. Login, Suche und RBAC-Sperre (`viewer` sieht keine gesperrten Objekte) testen.

### Vierteljährliches Restore-Testprotokoll

| Quartal / Datum | Geprüftes SQLite-Backup | Geprüfter Qdrant-Snapshot | `integrity_check` | KDG-Abgleich | Prüfer & Unterschrift |
| :--- | :--- | :--- | :---: | :---: | :--- |
| `____-Q__ / __.__.202_` | `__________________` | `__________________` | `[ ] ok` | `[ ] erledigt` | `__________________` |
| `____-Q__ / __.__.202_` | `__________________` | `__________________` | `[ ] ok` | `[ ] erledigt` | `__________________` |
| `____-Q__ / __.__.202_` | `__________________` | `__________________` | `[ ] ok` | `[ ] erledigt` | `__________________` |
| `____-Q__ / __.__.202_` | `__________________` | `__________________` | `[ ] ok` | `[ ] erledigt` | `__________________` |

---

## SOP-5: Sicherheitsvorfall & Datenschutzverletzung (§ 33 KDG)

1. **Sofortige Eindämmung:**
   * Bei Verdacht auf unberechtigten Zugriff: `sudo systemctl stop bildersuche.service` (bzw. Sperrung im Reverse-Proxy).
   * Kompromittierte Konten deaktivieren und Sessions invalidieren (SOP-2).
2. **Beweissicherung (vor Neustart):**
   * Export des Audit-Logs: `GET /api/system/audit-log/export?format=json` (bzw. direkte Kopie von `data/archive_metadata.db` read-only).
   * Reverse-Proxy- und `journalctl -u bildersuche.service`-Logs sichern.
3. **Meldekette (§ 33 KDG — 72-Stunden-Frist!):**
   * Unverzügliche Meldung an **ISB / IT-Leitung** und **DSB / DDSB**.
   * Bewertung, ob eine Meldepflicht gegenüber dem zuständigen **Katholischen Datenschutzzentrum** (binnen **72 Stunden** ab Kenntnis) sowie eine Benachrichtigung betroffener Personen (§ 34 KDG) besteht.
4. **Wiederanlauf:** Erst nach Ursachenbehebung, Passwort-/Secret-Rotation (`AUTH_SECRET_KEY`, `QDRANT_API_KEY`) und Freigabe durch ISB/DDSB.
