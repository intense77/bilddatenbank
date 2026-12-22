# Produktions-Deployment-Checkliste (`Bildersuche`)

Diese Vorlagen dienen dem gehärteten On-Premises-/Air-Gap-Betrieb hinter einem TLS-Reverse-Proxy.

## Enthalten
- `nginx-bildersuche.conf` — Nginx Reverse-Proxy mit TLS 1.2/1.3, HSTS und 260-MB-Upload-Limit
- `Caddyfile` — Alternative Caddy-Konfiguration mit internem oder bereitgestelltem TLS-Zertifikat
- `bildersuche.service` — Gehärtete `systemd`-Unit (Non-Root-User, ohne `--reload`, `ProtectSystem=strict`)

## Wichtige `.env`-Einstellungen im Produktivbetrieb

```env
DEBUG=false
SERVER_HOST=127.0.0.1
SERVER_PORT=8000

# TLS-Reverse-Proxy & CORS
CORS_ORIGINS=["https://archiv.example.local"]
TRUSTED_PROXY_HOSTS=["127.0.0.1", "::1"]
AUTH_COOKIE_SECURE=true

# Authentifizierung & Secrets
AUTH_ENABLED=true
AUTH_LESESAAL_ANONYMOUS=false
AUTH_DEMO_MODE=false
AUTH_SECRET_KEY=<openssl rand -base64 32>

# Qdrant (nur localhost + API-Key)
QDRANT_API_KEY=<openssl rand -hex 32>
QDRANT_IMAGE_TAG=v1.13.4

# Air-Gap / Bestandserhaltung / IIIF
AIR_GAP_MODE=true
ARCHIVE_READ_ONLY_MASTERS=true
ALLOW_PHYSICAL_MASTER_ROTATION=false
ALLOW_DYNAMIC_MOUNT_DIRS=false
IIIF_RIGHTS_URI=https://rightsstatements.org/vocab/CNE/1.0/
```

## Einrichtung (Kurzablauf)

1. Systembenutzer anlegen (ohne Login-Shell):
   ```bash
   sudo useradd --system --home-dir /opt/bildersuche --shell /usr/sbin/nologin bildersuche
   ```
2. `systemd`-Unit installieren und aktivieren:
   ```bash
   sudo cp deploy/bildersuche.service /etc/systemd/system/bildersuche.service
   sudo systemctl daemon-reload
   sudo systemctl enable --now bildersuche.service
   ```
3. Reverse-Proxy aktivieren (Nginx **oder** Caddy) und TLS-Zertifikate hinterlegen.
4. Initiales Admin-Konto anlegen (falls Datenbank leer):
   ```bash
   sudo -u bildersuche /opt/bildersuche/.venv/bin/python -m app.core.auth --create-admin
   ```
5. Prüfen, dass Qdrant (`127.0.0.1:6333`, `127.0.0.1:6334`) und Uvicorn (`127.0.0.1:8000`) nicht direkt aus dem LAN erreichbar sind.
