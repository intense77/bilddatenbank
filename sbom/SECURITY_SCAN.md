# Sicherheits- & Supply-Chain-Scan-Protokoll

**Stand:** 22.12.2026  
**Ziel:** Nachweis über Abhängigkeitskonsistenz, Software Bill of Materials (SBOM) und Schwachstellen-Scan-Prozess vor PSO-Einreichung.

---

## 1. Lokal ausgeführte Prüfungen (Offline / Air-Gap-fähig)

| Prüfung | Befehl | Ergebnis |
| :--- | :--- | :--- |
| Python-Abhängigkeitskonsistenz | `.venv/bin/pip check` | `No broken requirements found.` (Exit-Code `0`) |
| Reproduzierbares Lockfile | `.venv/bin/pip freeze > requirements.lock` | Erstellt (alle transitiven Abhängigkeiten exakt gepinnt) |
| CycloneDX 1.5 SBOM | `.venv/bin/python scripts/generate_sbom.py` | `sbom/cyclonedx-sbom.json` erstellt (**94 Komponenten** inkl. `qdrant/qdrant:v1.13.4`, gebündelte Frontend-Assets, `tesseract` und optional `jpegtran`) |

---

## 2. Ausstehender CVE-Datenbank-Abgleich (Build-Host)

In der aktuellen Offline-Umgebung sind weder `pip-audit` noch `trivy` installiert und es besteht kein Zugriff auf externe CVE-Datenbanken (OSV / NVD / Trivy-DB).

Vor der formalen Einreichung bei der PSO ist einmalig auf einem Build-Host mit aktueller CVE-Datenbank das bereitgestellte Skript auszuführen:

```bash
./scripts/security_scan.sh
```

Das Skript prüft und erzeugt folgende Nachweise unter `sbom/`:

1. `sbom/cyclonedx-sbom.json` — aktualisierte CycloneDX-1.5-SBOM
2. `sbom/pip-audit-report.json` — Schwachstellenbericht für `requirements.lock` (via `pip-audit`)
3. `sbom/qdrant-trivy-report.json` — Container-Scan für `qdrant/qdrant:${QDRANT_IMAGE_TAG:-v1.13.4}` (via `trivy`)

Nach dem Lauf werden festgestellte CVEs mit Schweregrad `HIGH` oder `CRITICAL` bewertet, behoben oder im PSO-Einreichungspaket dokumentiert.
