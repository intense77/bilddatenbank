# Prüfbericht: Sicherheits-, RBAC- & Compliance-Tests (`Bildersuche`)

**Dokument-ID:** PSO-TST-2026-01  
**System:** Lokales Bildarchiv-Suchsystem (`Bildersuche`)  
**Version:** 2.0.0  
**Stand:** 22.12.2026  
**Referenz-Commit:** `903d353` (+ Phase-4-Abschluss)

---

## 1. Testumgebung & Gesamtergebnis

| Parameter | Wert |
| :--- | :--- |
| **Testrunner** | `.venv/bin/pytest -q` (Python 3.11) |
| **Testisolation** | `tests/conftest.py` (temporäre Testbenutzer mit Laufzeitpasswörtern) |
| **Gesamtergebnis** | **149 Tests bestanden, 0 fehlgeschlagen** *(siehe Verifikationslauf)* |

---

## 2. Aufschlüsselung der Sicherheits-, RBAC- & Compliance-Testsuiten

| Testdatei | Anzahl Tests | Geprüfte Schutzziele | Status |
| :--- | :---: | :--- | :---: |
| `tests/test_phase1_pso_blockers.py` | 5 | Keine Hardcoded-Credentials, Qdrant `127.0.0.1`/API-Key, Viewer-Auth ohne anonymen Lesesaal, Biometrie-Guards (`/search/faces/by-image`, Netzwerk), XMP-Filterung | ✅ Bestanden |
| `tests/test_phase2_hardening.py` | 10 | PBKDF2 600.000 Runden & Rehash, Passwort-Policy ≥ 12 Zeichen, Session-Invalidierung, WORM-Rotation/XMP-Mirror, Sandbox ohne Existenz-Orakel, IIIF-CORS/Proxy/Size-Limit, XSS/CSV/XML (`defusedxml`), Security-Header, Audit-Log-Events, `AIR_GAP_MODE` | ✅ Bestanden |
| `tests/test_phase3_ops_and_compliance.py` | 5 | Version `2.0.0`, konfigurierbare `IIIF_RIGHTS_URI`, `requirements.txt`/`requirements.lock`/SBOM, gehärtete `systemd`/Nginx/Caddy-Vorlagen, Lizenz- & Doku-Abgleich | ✅ Bestanden |
| `tests/test_phase4_pso_package.py` | 3 | Vollständigkeit der 5 PSO-Dokumente unter `docs/pso/`, Code-Abgleich von `freigabe_it_datenschutz.md` & `datenschutz.md`, CLI `--reset-password` (Policy, Session-Invalidierung, Audit-Log) | ✅ Bestanden |
| `tests/test_rbac_and_auth.py` | 9 | Passwort-Hashing, Seeding, Login/Logout, Rollen-RBAC, § 11 KDG Biometrie- & Cluster-Filterung, Login-Rate-Limiting (HTTP `429`) | ✅ Bestanden |
| `tests/test_kdg_privacy.py` | 7 | Schutzfristen/Embargo (Person & Bild), `DEACCESSION`-Log, IIIF-Embargo-Sperre (`403`), KDG-HTTP-Endpunkte, Path-Traversal in Findbuch-Vorschau, Biometrie-Purge löscht Face-Crops | ✅ Bestanden |
| `tests/test_security_audit.py` | 7 | Server-Binding & Allowlist, Pfadvalidierung, Folder-Browsing-Sandbox, Audit-Log-DB/API, GVFS-Auflösung, Upload-Streaming-Limit | ✅ Bestanden |
| `tests/test_fixity.py` | 8 | SHA-256/SHA-512-Hashing, Bitrot-Erkennung, PREMIS-3.0-XML (Dual-Checksums), Fixity-API/RBAC, Fixity-Heartbeat-Scheduler | ✅ Bestanden |
| `tests/test_ingest_resilience_and_backup.py` | 9 | Disk-Space-Guard, SQLite-`VACUUM INTO`, Backup-Rotation (7d/4w), Qdrant-Snapshot-Download, Restore-Workflow, Ingest-Fehlerprotokoll | ✅ Bestanden |
| *Übrige funktionale Testsuiten* | *86* | Suche, OCR, IIIF, Recto/Verso, Thesaurus, Kuratoren-Mappen, EAD/LIDO-Export, Findbuch-Sync, Gazetteer, Rotation | ✅ Bestanden |
| **Gesamt** | **149** | **Alle Sicherheits-, RBAC-, KDG- und Fachfunktionen** | ✅ **Bestanden** |

---

## 3. Supply-Chain- & SBOM-Nachweise

| Artefakt / Prüfung | Status | Ergebnis / Hinweis |
| :--- | :---: | :--- |
| `requirements.lock` (`.venv/bin/pip freeze`) | ✅ Vorhanden | Alle Python-Abhängigkeiten exakt gepinnt |
| `.venv/bin/pip check` | ✅ Bestanden | `No broken requirements found.` (Exit-Code `0`) |
| `sbom/cyclonedx-sbom.json` | ✅ Vorhanden | CycloneDX 1.5, **94 Komponenten** (inkl. `qdrant/qdrant:v1.13.4`, `tesseract`, `vis-network`, `defusedxml`, optional `jpegtran`) |
| `sbom/SECURITY_SCAN.md` | ✅ Vorhanden | Dokumentiert Offline-Prüfungen & Build-Host-Scan-Anleitung |
| Build-Host-CVE-Abgleich (`./scripts/security_scan.sh`) | ⏳ Ausstehend | Einmalig vor Versand auf Build-Host mit CVE-DB (`pip-audit` + `trivy`) ausführen |

---

## 4. Einordnung vor formaler PSO-Einreichung

Alle automatisierten Sicherheits-, RBAC-, KDG-, Integritäts-, Backup- und Compliance-Prüfungen sind **grün**.  
Vor dem Versand an die PSO ist lediglich noch der in `sbom/SECURITY_SCAN.md` beschriebene einmalige CVE-Scan (`./scripts/security_scan.sh`) auf einem Build-Host mit aktueller Datenbank (`pip-audit` & `trivy`) nachzureichen.
