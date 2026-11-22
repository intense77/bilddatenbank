"""
Archiv-Intelligenz-Service (Phase 4):
1. Historisches Fotoatelier- & Stempel-Lexikon (Auto-Datierung über OCR/Rückseiten)
2. Amtszeiten- & Kirchenjahr-Plausibilitätsprüfung (Biografie vs. Bilddatierung)
"""

import json
import re
from typing import Any, Dict, List, Optional

from app.services.metadata_db import metadata_db

LITURGICAL_KEYWORDS = {
    "fronleichnam": "Fronleichnam (Hochfest des Leibes und Blutes Christi)",
    "primiz": "Primiz (Erste Heilige Messe eines Neupriesters)",
    "firmung": "Firmung (Sakramentenspendung durch den Bischof)",
    "glockenweihe": "Glockenweihe",
    "visitation": "Bischöfliche / Dekanats-Visitation",
    "weihetag": "Kirchweihe / Weihejubiläum",
    "prozession": "Liturgische Prozession",
    "wallfahrt": "Wallfahrt / Pilgerzug",
    "weihnacht": "Weihnachtsfestkreis",
    "ostern": "Osterfestkreis",
    "pfingsten": "Pfingstfest",
    "bischofsweihe": "Bischofsweihe",
    "priesterweihe": "Priesterweihe",
}


def extract_year_from_text(date_str: Optional[str]) -> Optional[int]:
    """Extrahiert die erste plausible vierstellige Jahreszahl (1800–2099) aus einem Datumsstring."""
    if not date_str:
        return None
    m = re.search(r"\b(18\d{2}|19\d{2}|20\d{2})\b", str(date_str))
    return int(m.group(1)) if m else None


def detect_studio_dating_hints(text: Optional[str]) -> List[Dict[str, Any]]:
    """Gleicht OCR- oder Rückseiten-Texte gegen das lokale Fotoatelier-Lexikon ab."""
    if not text or not text.strip():
        return []
    lower_txt = text.lower()
    hints: List[Dict[str, Any]] = []
    for studio in metadata_db.list_photo_studios():
        patterns_raw = studio.get("patterns") or ""
        try:
            patterns = json.loads(patterns_raw) if patterns_raw.strip().startswith("[") else [p.strip() for p in patterns_raw.split(",") if p.strip()]
        except Exception:
            patterns = []
        candidates = [studio.get("name", "")] + patterns
        matched_term = next((c for c in candidates if c and c.lower() in lower_txt), None)
        if matched_term:
            hints.append({
                "studio_name": studio.get("name"),
                "city": studio.get("city"),
                "address": studio.get("address"),
                "active_from": studio.get("active_from"),
                "active_to": studio.get("active_to"),
                "matched_term": matched_term,
                "notes": studio.get("notes"),
            })
    return hints


def analyze_image_intelligence(file_path: str) -> Dict[str, Any]:
    """
    Führt Studio-Datierungshinweise sowie eine Amtszeiten- und Kirchenjahr-Plausibilitätsprüfung
    für ein einzelnes Archivbild durch.
    """
    meta = metadata_db.get_metadata(file_path) or {}
    combined_text = " ".join(
        str(x)
        for x in [
            meta.get("title"),
            meta.get("description"),
            meta.get("creator"),
            meta.get("ocr_text"),
            meta.get("verso_notes"),
        ]
        if x
    )

    studio_hints = detect_studio_dating_hints(combined_text)
    image_year = extract_year_from_text(meta.get("date"))

    # Kirchenjahr- / Festkreis-Erkennung
    lower_combined = combined_text.lower()
    liturgical_events = [
        {"keyword": kw, "label": label}
        for kw, label in LITURGICAL_KEYWORDS.items()
        if kw in lower_combined
    ]

    # Personenbezogene Amtszeiten- & Lebensdaten-Plausibilitätsprüfung
    warnings: List[Dict[str, Any]] = []
    persons = meta.get("persons") or []
    if isinstance(persons, str):
        try:
            persons = json.loads(persons) if persons.strip().startswith("[") else [p.strip() for p in persons.split(",") if p.strip()]
        except Exception:
            persons = [persons]

    suggested_from: Optional[int] = None
    suggested_to: Optional[int] = None

    for hint in studio_hints:
        af, at = hint.get("active_from"), hint.get("active_to")
        if af:
            suggested_from = max(suggested_from, af) if suggested_from else af
        if at:
            suggested_to = min(suggested_to, at) if suggested_to else at
        if image_year and ((af and image_year < af) or (at and image_year > at)):
            warnings.append({
                "type": "studio_mismatch",
                "severity": "warning",
                "message": (
                    f"Bildjahr {image_year} liegt außerhalb der Wirkungszeit des Ateliers "
                    f"'{hint['studio_name']}' ({af or '?'}–{at or '?'})."
                ),
            })

    if persons:
        bios = metadata_db.find_biographies_by_names(persons)
        for bio in bios:
            name = bio.get("canonical_name") or "Person"
            b_yr = bio.get("birth_year")
            d_yr = bio.get("death_year")
            ord_yr = bio.get("ordination_year")
            cons_yr = bio.get("consecration_year")

            if image_year:
                if b_yr and image_year < b_yr:
                    warnings.append({
                        "type": "birth_before_image",
                        "severity": "critical",
                        "message": f"Bildjahr {image_year} liegt vor dem Geburtsjahr von {name} ({b_yr}).",
                    })
                if d_yr and image_year > d_yr + 1:
                    warnings.append({
                        "type": "after_death",
                        "severity": "warning",
                        "message": f"Bildjahr {image_year} liegt nach dem Sterbejahr von {name} ({d_yr}).",
                    })
                if cons_yr and image_year < cons_yr and any(t in lower_combined for t in ("bischof", "erzbischof", "kardinal", "weihbischof")):
                    warnings.append({
                        "type": "office_before_consecration",
                        "severity": "warning",
                        "message": f"Kontext nennt Bischofsamt für {name}, Bildjahr {image_year} liegt aber vor der Bischofsweihe ({cons_yr}).",
                    })
                if ord_yr and image_year < ord_yr and any(t in lower_combined for t in ("pfarrer", "priester", "kaplan", "primiz")):
                    warnings.append({
                        "type": "office_before_ordination",
                        "severity": "warning",
                        "message": f"Kontext nennt Priesteramt für {name}, Bildjahr {image_year} liegt aber vor der Priesterweihe ({ord_yr}).",
                    })

    return {
        "file_path": file_path,
        "image_year": image_year,
        "studio_hints": studio_hints,
        "liturgical_events": liturgical_events,
        "warnings": warnings,
        "suggested_year_range": {
            "from": suggested_from,
            "to": suggested_to,
        } if (suggested_from or suggested_to) else None,
    }
