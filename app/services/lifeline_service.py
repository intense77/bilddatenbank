"""
Alters- & Zeitstrahl-Mapping für Personen (Kapitel 22).
Age-Invariant Face Tracking & Biografische Chronologie über Jahrzehnte hinweg.
"""

from typing import Dict, Any, List, Optional
import re
import logging

from app.services.metadata_db import metadata_db

logger = logging.getLogger(__name__)

YEAR_REGEX = re.compile(r"(?<!\d)(1[5-9]\d\d|20\d\d)(?!\d)")

# Klerikale und historische Amtstitel zur Namensnormalisierung
CLERICAL_TITLES = {
    "bischof", "erzbischof", "weihbischof", "kardinal", "domkapitular", "domdekan",
    "dompropst", "generalvikar", "abt", "prior", "propst", "pfarrer", "kooperator",
    "kaplan", "pater", "frater", "bruder", "schwester", "alumnus", "seminarist",
    "monsignore", "praepositus", "dr.", "prof."
}


def extract_year(date_str: Optional[str]) -> Optional[int]:
    """Extrahiert ein 4-stelliges Kalenderjahr aus einem Datumsstring oder Dateipfad."""
    if not date_str:
        return None
    match = YEAR_REGEX.search(str(date_str))
    if match:
        year = int(match.group(1))
        if 1500 <= year <= 2030:
            return year
    return None


def determine_life_stage(age: Optional[int], year: Optional[int], bio: Optional[Dict[str, Any]]) -> str:
    """Ermittelt den biografischen Lebensabschnitt anhand von Alter und kirchenhistorischen Meilensteinen."""
    bio = bio or {}
    ord_year = bio.get("ordination_year")
    consec_year = bio.get("consecration_year")

    if consec_year and year and year >= consec_year:
        return "Bischofsamt / Pontifikat"
    if ord_year and year and year >= ord_year:
        if consec_year and year < consec_year:
            return "Priester- / Pfarrerjahre"
        return "Priesterliches Wirken"
    if ord_year and year and year < ord_year:
        return "Alumnus / Priesterseminar"

    if age is not None:
        if age < 20:
            return "Jugend & Ausbildung"
        elif age < 35:
            return "Frühes Erwachsenenalter"
        elif age < 55:
            return "Mittlere Schaffensphase"
        elif age < 70:
            return "Reife Amtsjahre"
        else:
            return "Spätwerk & Altersruhe"

    return "Historische Aufnahme"


class LifelineService:
    """Service zur Verwaltung biografischer Lebensdaten und Erstellung von Lebenszeitstrahlen."""

    def __init__(self, db=None):
        self.db = db or metadata_db

    def upsert_biography(
        self,
        cluster_id: str,
        canonical_name: Optional[str] = None,
        birth_year: Optional[int] = None,
        death_year: Optional[int] = None,
        ordination_year: Optional[int] = None,
        consecration_year: Optional[int] = None,
        biographical_notes: Optional[str] = None,
        gnd_id: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Speichert oder aktualisiert biografische Lebensdaten eines Personen-Clusters."""
        return self.db.upsert_person_biography(
            cluster_id=cluster_id,
            canonical_name=canonical_name,
            birth_year=birth_year,
            death_year=death_year,
            ordination_year=ordination_year,
            consecration_year=consecration_year,
            biographical_notes=biographical_notes,
            gnd_id=gnd_id,
        )

    def get_biography(self, cluster_id: str) -> Optional[Dict[str, Any]]:
        """Liest die Biografie zu einem Personen-Cluster."""
        return self.db.get_person_biography(cluster_id)

    def build_cluster_timeline(self, cluster_id: str, faces: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Erstellt einen chronologisch sortierten Lebenszeitstrahl für alle Gesichter eines Clusters.
        Berechnet für jedes Porträt das geschätzte Lebensalter zum Aufnahmezeitpunkt.
        """
        bio = self.db.get_person_biography(cluster_id) or {}
        birth_year = bio.get("birth_year")

        timeline_entries = []
        known_years = []

        for face in faces:
            file_path = face.get("file_path")
            meta = self.db.get_metadata(file_path) if file_path else None
            meta = meta or {}

            # Jahr ermitteln (aus Metadaten date oder Dateipfad)
            raw_date = meta.get("date") or face.get("date")
            parsed_year = extract_year(raw_date) or extract_year(file_path)

            age = None
            if birth_year and parsed_year:
                age = parsed_year - birth_year
                if age < 0 or age > 115:
                    age = None  # Unplausibel (falsche Datierung)

            if parsed_year:
                known_years.append(parsed_year)

            stage = determine_life_stage(age, parsed_year, bio)

            timeline_entries.append({
                "face_id": face.get("face_id") or face.get("id"),
                "file_path": file_path,
                "file_name": meta.get("file_name") or (file_path.split("/")[-1] if file_path else "Unbekannt"),
                "title": meta.get("title") or "Archivporträt",
                "signature": meta.get("signature"),
                "date_raw": raw_date,
                "parsed_year": parsed_year,
                "estimated_age": age,
                "life_stage": stage,
                "bbox": face.get("bbox"),
                "bbox_percent": face.get("bbox_percent"),
                "confidence": face.get("confidence"),
            })

        # Chronologisch sortieren: Aufnahmen mit bekanntem Jahr zuerst aufsteigend, dann undatierte
        timeline_entries.sort(
            key=lambda x: (
                0 if x["parsed_year"] is not None else 1,
                x["parsed_year"] or 9999,
                x["file_name"] or ""
            )
        )

        min_year = min(known_years) if known_years else None
        max_year = max(known_years) if known_years else None
        span_years = (max_year - min_year) if (min_year and max_year) else 0

        return {
            "cluster_id": cluster_id,
            "biography": bio,
            "total_portraits": len(faces),
            "dated_portraits_count": len(known_years),
            "earliest_year": min_year,
            "latest_year": max_year,
            "timespan_years": span_years,
            "timeline": timeline_entries,
        }

    def generate_cross_decade_suggestions(
        self,
        clusters: List[Dict[str, Any]],
        min_year_gap: int = 15,
        max_year_gap: int = 65,
    ) -> List[Dict[str, Any]]:
        """
        Archivweites Altersinvariantes Matching:
        Identifiziert Cluster-Paare, die dieselbe Persönlichkeit in unterschiedlichen
        Lebensphasen darstellen könnten (z. B. junger Priester 1930 vs. Bischof 1965).
        """
        suggestions = []
        bios = {b["cluster_id"]: b for b in self.db.get_all_person_biographies()}

        # 1. Cluster mit ihren Zeitfenstern und Namen vorbereiten
        cluster_summaries = []
        for c in clusters:
            cid = c.get("id") or c.get("cluster_id")
            cname = c.get("name") or c.get("label") or ""
            bio = bios.get(cid, {})

            # Datumsspanne aus den Gesichtern des Clusters ermitteln
            years = []
            for f in c.get("faces", []):
                fp = f.get("file_path")
                meta = self.db.get_metadata(fp) if fp else None
                y = extract_year(meta.get("date") if meta else None) or extract_year(fp)
                if y:
                    years.append(y)

            min_y = min(years) if years else None
            max_y = max(years) if years else None
            mean_y = sum(years) / len(years) if years else None

            # Token für Namensvergleich aufbereiten (ohne kirchliche Titel)
            clean_tokens = set()
            for token in re.findall(r"\b[A-Za-zÄÖÜäöüß]+\b", cname.lower()):
                if token not in CLERICAL_TITLES and len(token) > 2:
                    clean_tokens.add(token)

            cluster_summaries.append({
                "cluster_id": cid,
                "name": cname,
                "face_count": c.get("face_count", len(c.get("faces", []))),
                "preview_image": c.get("preview_image"),
                "bio": bio,
                "min_year": min_y,
                "max_year": max_y,
                "mean_year": mean_y,
                "clean_tokens": clean_tokens,
            })

        # 2. Paarweiser Vergleich der Cluster
        n = len(cluster_summaries)
        for i in range(n):
            for j in range(i + 1, n):
                c1 = cluster_summaries[i]
                c2 = cluster_summaries[j]

                # Zeitabstand prüfen
                if c1["mean_year"] is None or c2["mean_year"] is None:
                    continue

                earlier = c1 if c1["mean_year"] <= c2["mean_year"] else c2
                later = c2 if c1["mean_year"] <= c2["mean_year"] else c1
                gap = round(later["mean_year"] - earlier["mean_year"])

                if not (min_year_gap <= gap <= max_year_gap):
                    continue

                # Namens- und Heuristikprüfung
                shared_tokens = earlier["clean_tokens"].intersection(later["clean_tokens"])
                has_name_match = len(shared_tokens) > 0

                # Biografische Plausibilität prüfen (Lebensspanne)
                bio_earlier = earlier["bio"]
                bio_later = later["bio"]

                birth_y = bio_earlier.get("birth_year") or bio_later.get("birth_year")
                death_y = bio_earlier.get("death_year") or bio_later.get("death_year")

                # Wenn Lebensdaten bekannt sind, muss der Spätzweig vor dem Todesjahr liegen
                if death_y and later["mean_year"] > death_y:
                    continue
                if birth_y and earlier["mean_year"] < birth_y + 10:
                    continue

                confidence = 0.50
                reasons = [f"Zeitlicher Abstand: {gap} Jahre (Aufnahmen ca. {int(earlier['mean_year'])} vs. {int(later['mean_year'])})"]

                if has_name_match:
                    matched_words = ", ".join(f"'{t.capitalize()}'" for t in shared_tokens)
                    confidence += 0.35
                    reasons.append(f"Übereinstimmende Namensbestandteile: {matched_words}")
                else:
                    # Keine identischen Namen, aber plausibler Kleriker-Titelübergang
                    # z. B. unbenannt / Alumnus -> Pfarrer / Bischof
                    earlier_name_l = earlier["name"].lower()
                    later_name_l = later["name"].lower()
                    if ("alumnus" in earlier_name_l or "seminarist" in earlier_name_l) and ("bischof" in later_name_l or "pfarrer" in later_name_l):
                        confidence += 0.20
                        reasons.append("Typische klerikale Laufbahn-Progression (Seminarist ➔ Amtsträger)")

                if birth_y:
                    est_age_earlier = int(earlier["mean_year"] - birth_y)
                    est_age_later = int(later["mean_year"] - birth_y)
                    reasons.append(f"Biografisch konsistent: Alter ~{est_age_earlier} Jahre vs. ~{est_age_later} Jahre")
                    confidence += 0.10

                if confidence >= 0.60:
                    suggestions.append({
                        "earlier_cluster": {
                            "id": earlier["cluster_id"],
                            "name": earlier["name"] or "Unbenanntes Personen-Cluster",
                            "face_count": earlier["face_count"],
                            "preview_image": earlier["preview_image"],
                            "estimated_year": int(earlier["mean_year"]),
                        },
                        "later_cluster": {
                            "id": later["cluster_id"],
                            "name": later["name"] or "Unbenanntes Personen-Cluster",
                            "face_count": later["face_count"],
                            "preview_image": later["preview_image"],
                            "estimated_year": int(later["mean_year"]),
                        },
                        "year_gap": gap,
                        "confidence": round(min(confidence, 0.98), 2),
                        "reasons": reasons,
                    })

        # Nach Konfidenz sortieren
        suggestions.sort(key=lambda s: s["confidence"], reverse=True)
        return suggestions


lifeline_service = LifelineService()
