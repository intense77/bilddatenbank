#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

mkdir -p sbom

echo "=== 1. Python-Abhängigkeitsprüfung (pip check) ==="
if [ -x ".venv/bin/pip" ]; then
  .venv/bin/pip check
else
  pip check
fi

echo "=== 2. CycloneDX-SBOM aktualisieren ==="
if [ -x ".venv/bin/python" ]; then
  .venv/bin/python scripts/generate_sbom.py
else
  python3 scripts/generate_sbom.py
fi

echo "=== 3. Schwachstellen-Scan Python (pip-audit) ==="
PIP_AUDIT_BIN=""
if [ -x ".venv/bin/pip-audit" ]; then
  PIP_AUDIT_BIN=".venv/bin/pip-audit"
elif command -v pip-audit >/dev/null 2>&1; then
  PIP_AUDIT_BIN="pip-audit"
fi

if [ -n "$PIP_AUDIT_BIN" ]; then
  "$PIP_AUDIT_BIN" -r requirements.lock --format json -o sbom/pip-audit-report.json
  echo "OK: sbom/pip-audit-report.json erstellt."
else
  echo "HINWEIS: pip-audit ist nicht installiert. Bitte auf Build-Host mit CVE-DB ausführen."
fi

echo "=== 4. Schwachstellen-Scan Qdrant-Container (trivy) ==="
QDRANT_TAG="${QDRANT_IMAGE_TAG:-v1.13.4}"
if command -v trivy >/dev/null 2>&1; then
  trivy image --format json -o sbom/qdrant-trivy-report.json "qdrant/qdrant:${QDRANT_TAG}"
  echo "OK: sbom/qdrant-trivy-report.json erstellt."
else
  echo "HINWEIS: trivy ist nicht installiert. Bitte auf Build-Host mit Trivy-DB ausführen."
fi

echo "=== Fertig ==="
