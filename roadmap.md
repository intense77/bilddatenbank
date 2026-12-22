# PSO-Freigabe-Audit & Roadmap (`Bildersuche`)

**Stand:** 22.12.2026  
**Referenz-Commit:** `903d353` (`main` + Phase-4-Abschluss)  
**Teststatus:** 149 Tests grün (`.venv/bin/pytest -q`, inkl. `tests/test_phase2_hardening.py`, `tests/test_phase3_ops_and_compliance.py`, `tests/test_phase4_pso_package.py` & `tests/test_rbac_and_auth.py`)  
**Gesamtstatus:** 🟢 **Phasen 1–4 abgeschlossen – bereit für Build-Host-CVE-Scan & PSO-Einreichung**

---

## 1. Executive Summary

Das lokale Bildarchiv-Suchsystem verfügt über eine starke architektonische und archivfachliche Basis (100 % lokaler Betrieb ohne Cloud-APIs, lokale Frontend-Assets ohne externe CDNs, OAIS/PREMIS 3.0, EAD3/LIDO 1.1, IIIF 3.0, lokales Tesseract-OCR, KDG-§-29-Sperrvermerke, Backup-/Restore-Service).

Nach Integration des aktuellen `origin/main`-Stands (`e8e6e67`) sowie Abschluss von **Phase 1 (`31eb000`)**, **Phase 2** und **Phase 3** sind alle kritischen P0-Blocker, Härtungs-, Integritäts- und Air-Gap-Maßnahmen sowie Supply-Chain-/Ops-/Lizenz-Nachweise umgesetzt. Vor der formalen Einreichung bei der PSO stehen noch der einmalige Build-Host-CVE-Scan (`./scripts/security_scan.sh`) und die finalen Compliance-Dokumente (Phase 4) an.

---

## 2. Roadmap zur PSO-Freigabe

### Phase 1: P0-Blocker (Sicherheit, Auth, § 11 KDG & Qdrant) — ✅ Erledigt

- [x] **Hardcodierte Klartext-Passwörter & statischen Secret-Key entfernt** (`31eb000`)
  - `app/core/config.py`: `AUTH_SECRET_KEY` mit Zufalls-Fallback (`secrets.token_urlsafe(32)`); `AUTH_DEFAULT_*_PASSWORD` auf `Optional[str] = None`.
  - `app/services/metadata_db.py`: Fail-closed-Seeding (nur wenn Passwörter explizit per Env gesetzt sind).
  - `app/core/auth.py`: CLI-Bootstrap `python -m app.core.auth --create-admin`.
  - `.env.example`: `AUTH_*`, `QDRANT_API_KEY`, `QDRANT_IMAGE_TAG` und Bootstrap-Hinweise ergänzt.
- [x] **Quick-Login & Web-UI-Login-Bug behoben** (`fcd228b`, `e8e6e67`)
  - `static/js/auth.js`: Korrekte Nutzung von `apiFetch()` ohne fehlerhafte `res.ok` / `res.json()`-Aufrufe.
  - `static/index.html` / `static/js/auth.js`: Schnell-Login-Buttons ohne Klartext-Passwörter hinter `AUTH_DEMO_MODE=False`.
- [x] **Schreibschutz & lückenlose Viewer-Auth (`AUTH_LESESAAL_ANONYMOUS=False`)** (`e8e6e67`, `31eb000`)
  - `POST /images/xmp/write` erfordert `require_curator`.
  - Alle Lese-, Such-, Bild-, IIIF-, Export-, Fixity-, Thesaurus-, System- und Batch-Endpunkte prüfen `get_current_user` bzw. `require_viewer` (`401` bei deaktiviertem anonymem Lesesaal).
  - Verbleibende Lücken in `app/api/routes/system.py`, `app/api/thesaurus.py`, `app/api/routes/archive.py` und `app/api/routes/iiif.py` geschlossen.
- [x] **§ 11 KDG / § 29 KDG Biometrie-Schutz** (`e8e6e67`, `31eb000`)
  - `GET /faces/clusters` filtert für `viewer` kuratierte, nicht gesperrte Cluster ohne `AttributeError`.
  - `GET/POST /search/faces/by-image` erfordert `require_curator` (wird **vor** `get_face_service` geprüft).
  - `app/api/network.py`: `ENABLE_FACE_RECOGNITION`-Guard ergänzt (zusätzlich zu den bestehenden KDG-§-29-Sperrvermerken).
  - `app/services/xmp_service.py` & `app/api/search.py`: `verified_only`-Filterung für `viewer` in `GET /images/xmp` und `POST /export/xmp-zip`.
- [x] **Qdrant lokal abgesichert** (`31eb000`)
  - `docker-compose.yml` & `start_qdrant.sh`: Bindung auf `127.0.0.1:6333:6333` und `127.0.0.1:6334:6334`, Image-Tag gepinnt (`qdrant/qdrant:${QDRANT_IMAGE_TAG:-v1.13.4}`), `QDRANT__SERVICE__API_KEY`, `16g`/`24g` Memory-/Swap-Limits.
- [x] **Test-Entkopplung & Phase-1-Regressionstests** (`31eb000`)
  - `tests/conftest.py` (isolierte Session-Testbenutzer mit Laufzeitpasswörtern) und `tests/test_phase1_pso_blockers.py` angelegt; bestehende RBAC-/API-Tests umgestellt.

---

### Phase 2: Härtung, Integrität & Air-Gap-Festigkeit — ✅ Erledigt

**Bereits aus `origin/main` vorhanden:**
- [x] Login-Rate-Limiting (`AUTH_LOGIN_MAX_ATTEMPTS`, `AUTH_LOGIN_LOCKOUT_SECONDS`, HTTP 429) in `app/api/routes/auth.py`
- [x] Konfigurierbares `AUTH_COOKIE_SECURE`-Flag in `app/core/config.py` / `app/api/routes/auth.py`
- [x] Streaming-Upload-Größenlimit (`MAX_UPLOAD_FILE_MB`, HTTP 413) in `app/api/routes/archive.py`
- [x] IIIF-Tile-Cache-Statistik & LRU-Pruning (`/api/system/iiif-cache/stats` & `/prune`)
- [x] Fixity-Heartbeat-Scheduler in `app/services/fixity_service.py`
- [x] Backup-/Restore-Service (`app/services/backup_service.py`, `/api/system/backup*`)

**Umgesetzt in Phase 2:**
- [x] **PBKDF2 auf `600_000` Iterationen angehoben** (`app/core/auth.py`; transparenter Rehash beim nächsten Login in `app/api/routes/auth.py`).
- [x] **Session-Invalidierung bei Passwortwechsel/Sperrung/Löschung** (`metadata_db.delete_user_sessions()` in `PATCH /auth/users/{username}` und `DELETE /auth/users/{username}`).
- [x] **Passwort-Policy** (≥ 12 Zeichen) bei `UserCreateRequest`, `UserUpdateRequest` und CLI-Bootstrap erzwungen.
- [x] **Master-Schreibschutz technisch abgesichert:**
  - Physische Rotation (`virtual=False`) in `POST /images/rotate` erfordert `Role.ADMIN` sowie `ALLOW_PHYSICAL_MASTER_ROTATION=true` und `ARCHIVE_READ_ONLY_MASTERS=false`.
  - XMP-Sidecars standardmäßig ins Mirror-Verzeichnis (`force_mirror=True`) in `app/services/xmp_service.py` & `POST /images/xmp/write` (blockiert `force_mirror=False` bei `ARCHIVE_READ_ONLY_MASTERS=true`).
- [x] **Dateisystem-Sandbox gehärtet** (`app/core/security.py`):
  - Dynamische Mounts (`/media`, `/mnt`, `/run/user/*/gvfs`) nur noch bei explizitem `ALLOW_DYNAMIC_MOUNT_DIRS=true`.
  - Sandbox-Check vor Existenzprüfung (`403` statt `404` als Existenz-Orakel).
- [x] **IIIF- & Header-Härtung:**
  - `Access-Control-Allow-Origin` in `app/api/routes/iiif.py` auf `CORS_ORIGINS` beschränkt (kein `*`).
  - `X-Forwarded-Host` / `X-Forwarded-Proto` nur von `TRUSTED_PROXY_HOSTS` akzeptiert.
  - Zielauflösung (`size`) in `app/services/iiif_service.py` begrenzt (`IIIF_MAX_RENDER_DIM=4096`, `IIIF_MAX_RENDER_PIXELS=16_777_216`).
- [x] **XSS-, CSV- & XML-Härtung:**
  - Inline-`onclick`/`onchange`-Strings in `static/js/lightbox.js` durch `addEventListener` / `dataset` ersetzt.
  - `html.escape()` für Tooltips in `app/services/network_service.py`.
  - CSV-Formel-Escaping (`=`, `+`, `-`, `@`, `\t`, `\r`) in `POST /export/findbuch-csv` und `GET /system/audit-log/export` (`app/api/search.py`).
  - `defusedxml` für XML-Parsing (`app/services/metadata_service.py`, `app/services/findbuch_sync_service.py`) eingesetzt und in `requirements.txt` aufgenommen.
- [x] **HTTP-Security-Header & API-Exposition** (`app/main.py`):
  - Middleware für `Content-Security-Policy`, `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN`, `Referrer-Policy`, `Permissions-Policy` und `HSTS` (bei HTTPS).
  - `/docs`, `/redoc` & `/openapi.json` nur bei `DEBUG=True` aktiv.
  - `static/todo.html` im Produktivbetrieb (`DEBUG=False`) mit HTTP `404` gesperrt.
- [x] **Audit-Log vervollständigt:**
  - Echter `operator` (`user.username`) bei Cluster-/Face-Mutationen, `ROTATE_IMAGE` und `WRITE_XMP`.
  - Fehlende Events (`LOGIN_SUCCESS`, `LOGIN_FAILED`, `LOGOUT`, `UPDATE_FACE_CURATION_STATUS`, `TOGGLE_FACE_RECOGNITION`, `SYSTEM_PRUNE`, `PRUNE_THUMBNAIL_CACHE`, `PRUNE_IIIF_CACHE`, `INDEX_FOLDER`, `UPLOAD_IMAGES`, `ROLLBACK_IMPORT_BATCH`) lückenlos protokolliert.
- [x] **Air-Gap-Betrieb erzwingbar:**
  - `AIR_GAP_MODE` (`HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`), `CLIP_CACHE_DIR`, `CLIP_LOCAL_WEIGHTS_PATH` und `INSIGHTFACE_MODEL_ROOT` in `app/core/config.py`, `app/services/clip_service.py` und `app/services/face_service.py` (Fail-Closed bei fehlenden lokalen Modellen).
- [x] **Phase-2-Regressionstests:** `tests/test_phase2_hardening.py` angelegt.

---

### Phase 3: Supply-Chain, Ops, Lizenzen & Doku-Abgleich — ✅ Erledigt

- [x] **Dependencies, Lockfile & SBOM:**
  - `requirements.txt` vollständig auf installierte Versionen gepinnt (inkl. `scipy`, `piexif`, `opencv-python`, `scikit-image`, `ImageHash`, `defusedxml`, `Markdown`, `reportlab`, `timm`, `huggingface_hub`, `pytest`, `anyio`, `httpx`).
  - `requirements.lock` via `.venv/bin/pip freeze` erstellt; `.venv/bin/pip check` ohne Konflikte (`No broken requirements found.`).
  - Offline-SBOM-Generator `scripts/generate_sbom.py` → `sbom/cyclonedx-sbom.json` (CycloneDX 1.5, 94 Komponenten inkl. `qdrant/qdrant:v1.13.4`, Frontend-Assets, `tesseract` & `jpegtran`).
  - Scan-Skript `scripts/security_scan.sh` und Protokoll `sbom/SECURITY_SCAN.md` angelegt *(Hinweis: `pip-audit` und `trivy` sind in dieser Offline-Umgebung nicht installiert; CVE-DB-Abgleich vor PSO-Einreichung auf einem Build-Host ausführen)*.
- [x] **Lizenz-Inventar vervollständigt (`lizenzen.md`):**
  - Ergänzt: Tesseract OCR (5.x) & `tessdata`-Modelle, `vis-network`, SciPy, OpenCV, `piexif`, ImageHash, `scikit-image`, `timm`, `huggingface_hub`, `defusedxml`, `httpx`, ReportLab und `jpegtran` / `libjpeg-turbo` (inkl. fehlender Lizenztexte BSD 2-Clause, PSFL 2.0, IJG/libjpeg-turbo).
  - **InsightFace Non-Commercial-Lizenz** explizit als optionales Opt-in-Modul (`ENABLE_FACE_RECOGNITION=false`) abgegrenzt und Einordnungshinweis für die Einrichtung ergänzt.
  - HTML-Dokumentation via `generate_docs_html.py` neu generiert (`Dezember 2026`).
- [x] **Produktions-Deployment & Betrieb:**
  - Reverse-Proxy-Vorlagen mit TLS/HTTPS (`deploy/nginx-bildersuche.conf`, `deploy/Caddyfile`), gehärtete `systemd`-Unit (`deploy/bildersuche.service`, Non-Root, ohne `--reload`) und Betriebs-Checkliste (`deploy/README.md`) bereitgestellt.
  - Versionsnummern auf `2.0.0` vereinheitlicht (`app/core/config.py` `VERSION` & `freigabe_it_datenschutz.md`).
  - Konfigurierbare `IIIF_RIGHTS_URI` (Standard: `https://rightsstatements.org/vocab/CNE/1.0/`) in `app/core/config.py`, `app/services/iiif_service.py` und `.env.example`.
  - Dokumentationsabgleich (`freigabe_it_datenschutz.md`, `datenschutz.md`): Cookie-Name `session_id`, `AUTH_COOKIE_SECURE=true`, `ALLOW_DYNAMIC_MOUNT_DIRS=false`, `defusedxml`, HTTP-Security-Header, `AIR_GAP_MODE=true`, Qdrant gRPC `6334` & `QDRANT_API_KEY`.
  - Test-Artefakt `data/test_rbac_img.xmp` entfernt und Cleanup in `tests/test_rbac_and_auth.py` erweitert.
- [x] **Phase-3-Regressionstests:** `tests/test_phase3_ops_and_compliance.py` angelegt.

---

### Phase 4: PSO-Einreichungspaket finalisieren — ✅ Erledigt

- [x] Aktualisiertes **[freigabe_it_datenschutz.md](freigabe_it_datenschutz.md)** & **[datenschutz.md](datenschutz.md)** (100 % deckungsgleich mit Code & Konfiguration: TLS-Reverse-Proxy-Architektur, `vis-network`, `400 MP`, `audit_log`/`DEACCESSION`, konsistente `/api/...`-Pfade, Session-/Lockout-/WORM-Parameter, Verweise auf `docs/pso/*`; HTML via `generate_docs_html.py` neu generiert).
- [x] **Verzeichnis von Verarbeitungstätigkeiten (VVT)** nach § 31 KDG / Art. 30 DSGVO: **[docs/pso/vvt_kdg31.md](docs/pso/vvt_kdg31.md)** (VVT-01 bis VVT-06).
- [x] **DSFA-Schwellwertanalyse / Datenschutz-Folgenabschätzung** nach § 35 KDG / Art. 35 DSGVO: **[docs/pso/dsfa_kdg35.md](docs/pso/dsfa_kdg35.md)** (Betriebsmodus A ohne Biometrie vs. Betriebsmodus B mit optionaler Biometrie, Risikomatrix & Auflagen).
- [x] **Lösch- & Aufbewahrungskonzept**: **[docs/pso/loesch_aufbewahrungskonzept.md](docs/pso/loesch_aufbewahrungskonzept.md)** (Fristen für `sessions`, `users`, `audit_log`/`DEACCESSION`, `.cache/`, Backups 7d/4w, Qdrant/SQLite & Kiosk-`localStorage`).
- [x] **Betriebs- & Incident-Runbook**: **[docs/pso/betriebs_incident_runbook.md](docs/pso/betriebs_incident_runbook.md)** (SOP-1 Bitrot/Fixity, SOP-2 Passwort-Reset inkl. neuem CLI-Befehl `python -m app.core.auth --reset-password`, SOP-3 Offline-Updates, SOP-4 Backup-/Restore-Testprotokoll, SOP-5 § 33 KDG Incident-Meldung).
- [x] **Nachweis der Sicherheits- & RBAC-Tests** inkl. SBOM und aktuellem Scan-Protokoll: **[docs/pso/pruefbericht_sicherheit_rbac.md](docs/pso/pruefbericht_sicherheit_rbac.md)** sowie Phase-4-Regressionstests **`tests/test_phase4_pso_package.py`**.
- *(Offener externer Schritt vor Versand: einmaliger CVE-Datenbank-Abgleich `./scripts/security_scan.sh` auf einem Build-Host mit `pip-audit` und `trivy`, siehe [sbom/SECURITY_SCAN.md](sbom/SECURITY_SCAN.md)).*

---

## 3. Hinweise für den bestehenden lokalen Betrieb

- In der lokalen `.env` sollten `AUTH_LESESAAL_ANONYMOUS=false` (bzw. bewusst `true` für reinen Lesesaal-Kiosk), `AUTH_SECRET_KEY` und `QDRANT_API_KEY` gemäß [.env.example](.env.example) gesetzt werden.
- Nach dem Update Qdrant neu starten (`./start_qdrant.sh`), damit die neuen `127.0.0.1`-Portbindungen, das gepinnte Image und der API-Key greifen.
- Bereits bestehende Konten in `data/archive_metadata.db` (`admin`, `archivar`, `lesesaal`) sollten starke neue Passwörter erhalten.
