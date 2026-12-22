#!/usr/bin/env python3
"""
Erzeugt eine 100 % offline generierte CycloneDX 1.5 JSON SBOM
aus den installierten Python-Paketen sowie den gebündelten
Container-, Frontend- und System-Komponenten.
"""

from __future__ import annotations

import importlib.metadata as md
import json
import os
import re
import subprocess
import uuid
from datetime import datetime, timezone
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
OUT_PATH = ROOT_DIR / "sbom" / "cyclonedx-sbom.json"


def _detect_qdrant_tag() -> str:
    tag = os.environ.get("QDRANT_IMAGE_TAG", "").strip()
    if tag:
        return tag
    compose = ROOT_DIR / "docker-compose.yml"
    if compose.exists():
        match = re.search(r"QDRANT_IMAGE_TAG:-([^}\s]+)", compose.read_text(encoding="utf-8"))
        if match:
            return match.group(1)
    return "v1.13.4"


def _detect_tesseract_version() -> str:
    try:
        res = subprocess.run(
            ["tesseract", "--version"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        first = (res.stdout or res.stderr).splitlines()[0] if (res.stdout or res.stderr) else ""
        match = re.search(r"(\d+\.\d+(?:\.\d+)?)", first)
        if match:
            return match.group(1)
    except Exception:
        pass
    return "5.3.0"


def _extract_license(meta: md.PackageMetadata) -> str | None:
    expr = (meta.get("License-Expression") or "").strip()
    if expr:
        return expr
    lic = (meta.get("License") or "").strip()
    if lic and len(lic) <= 120 and "\n" not in lic:
        return lic
    for cls in meta.get_all("Classifier") or []:
        if cls.startswith("License ::"):
            return cls.split("::")[-1].strip()
    if lic:
        return lic.splitlines()[0].strip()[:120]
    return None


def _python_components() -> list[dict]:
    items: list[dict] = []
    seen: set[str] = set()
    for dist in sorted(md.distributions(), key=lambda d: (d.metadata["Name"] or "").lower()):
        name = (dist.metadata.get("Name") or "").strip()
        version = (dist.version or "").strip()
        if not name or not version:
            continue
        key = f"{name.lower()}=={version}"
        if key in seen:
            continue
        seen.add(key)

        norm_name = re.sub(r"[-_.]+", "-", name).lower()
        comp: dict = {
            "type": "library",
            "name": name,
            "version": version,
            "purl": f"pkg:pypi/{norm_name}@{version}",
        }
        lic = _extract_license(dist.metadata)
        if lic:
            comp["licenses"] = [{"license": {"name": lic}}]
        items.append(comp)
    return items


def _extra_components() -> list[dict]:
    qdrant_tag = _detect_qdrant_tag()
    tesseract_ver = _detect_tesseract_version()
    return [
        {
            "type": "container",
            "name": "qdrant/qdrant",
            "version": qdrant_tag,
            "purl": f"pkg:oci/qdrant?tag={qdrant_tag}",
            "licenses": [{"license": {"id": "Apache-2.0"}}],
            "description": "Lokale Vektordatenbank (Container-Image laut docker-compose.yml)",
        },
        {
            "type": "library",
            "name": "openseadragon",
            "version": "bundled",
            "purl": "pkg:npm/openseadragon",
            "licenses": [{"license": {"id": "BSD-3-Clause"}}],
            "description": "Lokales Frontend-Asset (static/openseadragon.min.js)",
        },
        {
            "type": "library",
            "name": "cropperjs",
            "version": "bundled",
            "purl": "pkg:npm/cropperjs",
            "licenses": [{"license": {"id": "MIT"}}],
            "description": "Lokales Frontend-Asset (static/cropper.min.js)",
        },
        {
            "type": "library",
            "name": "vis-network",
            "version": "bundled",
            "purl": "pkg:npm/vis-network",
            "licenses": [{"license": {"expression": "Apache-2.0 OR MIT"}}],
            "description": "Lokales Frontend-Asset (static/vis-network.min.js)",
        },
        {
            "type": "library",
            "name": "tailwindcss",
            "version": "bundled",
            "purl": "pkg:npm/tailwindcss",
            "licenses": [{"license": {"id": "MIT"}}],
            "description": "Lokales Standalone-CSS (static/style.css)",
        },
        {
            "type": "application",
            "name": "tesseract",
            "version": tesseract_ver,
            "licenses": [{"license": {"id": "Apache-2.0"}}],
            "description": "System-Binary für lokale OCR/HTR (inkl. tessdata deu, deu_latf, eng, lat, osd)",
        },
        {
            "type": "application",
            "name": "jpegtran (libjpeg-turbo)",
            "version": "optional",
            "licenses": [{"license": {"name": "IJG / BSD-3-Clause / Zlib"}}],
            "description": "Optionales System-Binary für verlustfreie physische JPEG-Rotation",
        },
    ]


def main() -> None:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    components = _python_components() + _extra_components()
    sbom = {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{uuid.uuid4()}",
        "version": 1,
        "metadata": {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "tools": [
                {
                    "vendor": "Bildersuche",
                    "name": "scripts/generate_sbom.py",
                    "version": "1.0.0",
                }
            ],
            "component": {
                "type": "application",
                "name": "historisches-bildarchiv-suchsystem",
                "version": "2.0.0",
            },
        },
        "components": components,
    }
    OUT_PATH.write_text(json.dumps(sbom, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"SBOM erstellt: {OUT_PATH} ({len(components)} Komponenten)")


if __name__ == "__main__":
    main()
