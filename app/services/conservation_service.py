"""
Konservatorische Zustandsdokumentation & ICOM-Schadenskartierung (Kapitel 17).
Standardkonforme Erfassung von Alterungsprozessen und physikalischen Schäden
nach ICOM-CC, DIN EN 16095 und ISO 14721 (OAIS/PREMIS).
"""

from typing import Dict, Any, List, Optional
import logging

from app.services.metadata_db import metadata_db

logger = logging.getLogger(__name__)

# ICOM-CC Erhaltungsstufen (DIN EN 16095 / ISO 14721)
ICOM_PRESERVATION_LEVELS = [
    {
        "id": "I",
        "code": "LEVEL_I",
        "label": "Stufe I: Sehr gut / Stabil",
        "badge_color": "emerald",
        "icon": "🟢",
        "description": "Keine erkennbaren Schäden, trocken, chemisch stabil, voll benutzbar.",
    },
    {
        "id": "II",
        "code": "LEVEL_II",
        "label": "Stufe II: Gut / Leichte Alterung",
        "badge_color": "sky",
        "icon": "🔵",
        "description": "Geringfügige Gebrauchsspuren, unkritische Randvergilbung, mechanisch stabil.",
    },
    {
        "id": "III",
        "code": "LEVEL_III",
        "label": "Stufe III: Gefährdet / Mäßig",
        "badge_color": "amber",
        "icon": "🟡",
        "description": "Aktiver Verfall: beginnende Silberspiegelung, Knicke, Risse, Stockflecken. Schutzverpackung erforderlich.",
    },
    {
        "id": "IV",
        "code": "LEVEL_IV",
        "label": "Stufe IV: Akut gefährdet / Restaurierungsbedürftig",
        "badge_color": "rose",
        "icon": "🔴",
        "description": "Akute Schadensprogression: Glasbruch, Essiggeruch (Azetatzerfall), Schimmelbefall, Schichtablösung. Sofortige Quarantäne / Restaurierung notwendig.",
    },
]

# Standardisierte Schadensarten historischer Bildträger
DAMAGE_TYPES = [
    {
        "id": "silver_mirroring",
        "label": "Silberspiegelung (Redox-Schaden)",
        "icon": "🪞",
        "default_severity": "moderate",
        "category": "chemical",
        "description": "Ausscheidung von metallischem Kolloidalsilber an der Gelatineschicht durch Einwirkung von Luftschadstoffen oder Feuchtigkeit.",
    },
    {
        "id": "foxing_mold",
        "label": "Stockflecken / Schimmelbefall",
        "icon": "🦠",
        "default_severity": "critical",
        "category": "biological",
        "description": "Biologischer Pilzbefall oder mikrobielle Fleckenbildung durch zu hohe relative Luftfeuchtigkeit.",
    },
    {
        "id": "tears_creases",
        "label": "Risse / Knicke / Mechanischer Schaden",
        "icon": "✂️",
        "default_severity": "moderate",
        "category": "mechanical",
        "description": "Physische Risse, Eckenabrisse, Falten und Knickspuren im Trägermaterial.",
    },
    {
        "id": "loss_lacuna",
        "label": "Fehlstellen / Schichtablösung",
        "icon": "🕳️",
        "default_severity": "critical",
        "category": "physical",
        "description": "Verlust der Emulsionsschicht, Abplatzungen oder Ausbrüche im Trägerpapier.",
    },
    {
        "id": "glass_breakage",
        "label": "Glasbruch / Riss in Glasplatte",
        "icon": "💥",
        "default_severity": "critical",
        "category": "support",
        "description": "Sprung oder Bruch im Glasplattenträger. Hohes Risiko weiteren Schichtverlusts.",
    },
    {
        "id": "vinegar_syndrome",
        "label": "Essigsäure-Syndrom (Azetatzerfall)",
        "icon": "🧪",
        "default_severity": "critical",
        "category": "chemical",
        "description": "Autokatalytische Zersetzung von Celluloseacetat-Sicherheitsfilm unter Freisetzung von Essigsäure. Geruch, Schrumpfung, Blasenbildung.",
    },
    {
        "id": "fading_yellowing",
        "label": "Vergilbung / Verblassung",
        "icon": "📜",
        "default_severity": "minor",
        "category": "optical",
        "description": "Fotooxidative Verfärbung des Papierträgers oder Ausbleichen der Bildsilber-Dichten durch UV-Strahlung.",
    },
    {
        "id": "surface_dirt",
        "label": "Oberflächenverschmutzung / Klebereste",
        "icon": "🧹",
        "default_severity": "minor",
        "category": "surface",
        "description": "Staub, Fingerabdrücke, Rußpartikel oder Rückstände alter Klebestreifen/Gummierungen.",
    },
]

# Historische Trägermaterialien (Klassifikation)
HISTORIC_CARRIER_TYPES = [
    {"id": "glass_plate", "label": "Glasplatten-Negativ (Trockenplatte)", "icon": "🪟"},
    {"id": "gelatin_silver_print", "label": "Silbergelatine-Abzug (Baryt / PE)", "icon": "🖼️"},
    {"id": "albumin_print", "label": "Albumin-Abzug (19. Jh.)", "icon": "📜"},
    {"id": "cellulose_nitrate", "label": "Cellulosenitrat-Film (hochentzündlich)", "icon": "⚠️"},
    {"id": "cellulose_acetate", "label": "Celluloseacetat-Sicherheitsfilm", "icon": "🎞️"},
    {"id": "cyanotype", "label": "Zyanotypie (Blaudruck)", "icon": "🔷"},
    {"id": "ferrotype", "label": "Ferrotypie / Tintype (Blechträger)", "icon": "🛡️"},
    {"id": "daguerreotype", "label": "Daguerreotypie (versilberte Kupferplatte)", "icon": "🪞"},
    {"id": "slide_color", "label": "Farbdiapositiv (Kleinbild / Mittelformat)", "icon": "📽️"},
    {"id": "paper_print", "label": "Moderner Fotoabzug", "icon": "📄"},
]


class ConservationService:
    """Zentraler Service zur konservatorischen Zustandsdokumentation und Schadenskartierung."""

    def __init__(self, db=None):
        self.db = db or metadata_db

    def get_damage_types(self) -> List[Dict[str, Any]]:
        """Liefert alle vordefinierten ICOM-Schadensarten."""
        return DAMAGE_TYPES

    def get_preservation_levels(self) -> List[Dict[str, Any]]:
        """Liefert die standardisierten ICOM-Erhaltungsstufen I bis IV."""
        return ICOM_PRESERVATION_LEVELS

    def get_carrier_types(self) -> List[Dict[str, Any]]:
        """Liefert typische historische Fototrägermaterialien."""
        return HISTORIC_CARRIER_TYPES

    def suggest_preservation_level(self, damages: List[Dict[str, Any]]) -> str:
        """
        Leitet aus den erfassten Schäden eine konservatorische Erhaltungsstufe ab:
        - Stufe IV (Akut gefährdet): Bei Glasbruch, Essigsäure, Schimmel oder min. 1 'critical' Schaden.
        - Stufe III (Gefährdet): Bei Silberspiegelung, Rissen oder min. 1 'moderate' Schaden.
        - Stufe II (Leichte Alterung): Bei Vergilbung, Schmutz oder 'minor' Schäden.
        - Stufe I (Sehr gut): Keine erfassten Schäden.
        """
        if not damages:
            return "I"

        critical_types = {"glass_breakage", "vinegar_syndrome", "foxing_mold", "loss_lacuna"}
        has_critical = any(
            d.get("severity") == "critical" or d.get("damage_type") in critical_types
            for d in damages
        )
        if has_critical:
            return "IV"

        moderate_types = {"silver_mirroring", "tears_creases"}
        has_moderate = any(
            d.get("severity") == "moderate" or d.get("damage_type") in moderate_types
            for d in damages
        )
        if has_moderate:
            return "III"

        return "II"

    def add_damage_annotation(
        self,
        file_path: str,
        damage_type: str,
        severity: str = "moderate",
        box_x: float = 0.0,
        box_y: float = 0.0,
        box_w: float = 0.0,
        box_h: float = 0.0,
        description: Optional[str] = None,
        created_by: Optional[str] = None,
        auto_update_level: bool = True,
    ) -> Dict[str, Any]:
        """Erstellt eine neue Schadensannotation und aktualisiert bei Bedarf die Erhaltungsstufe."""
        annotation = self.db.add_damage_annotation(
            file_path=file_path,
            damage_type=damage_type,
            severity=severity,
            box_x=box_x,
            box_y=box_y,
            box_w=box_w,
            box_h=box_h,
            description=description,
            created_by=created_by,
        )

        if auto_update_level:
            all_damages = self.db.get_damage_annotations(file_path)
            suggested = self.suggest_preservation_level(all_damages)
            current_meta = self.db.get_metadata(file_path) or {}
            current_level = current_meta.get("preservation_level")
            # Nur herabstufen (höhere Zahl), nie stillschweigend von Hand vergebene Stufen überschreiben
            if not current_level or current_level < suggested:
                self.db.update_preservation_status(file_path, preservation_level=suggested)

        return annotation

    def get_damages_for_image(self, file_path: str) -> List[Dict[str, Any]]:
        """Liest alle Schadensannotationen für ein bestimmtes Bild."""
        return self.db.get_damage_annotations(file_path)

    def delete_damage_annotation(self, annotation_id: str) -> bool:
        """Löscht eine Schadensannotation."""
        return self.db.delete_damage_annotation(annotation_id)

    def set_preservation_status(
        self,
        file_path: str,
        preservation_level: str,
        condition_notes: Optional[str] = None,
        carrier_type: Optional[str] = None,
    ) -> bool:
        """Setzt die ICOM-Erhaltungsstufe und Konservierungsnotizen."""
        if preservation_level not in ("I", "II", "III", "IV"):
            raise ValueError(f"Ungültige Erhaltungsstufe: {preservation_level}. Erlaubt sind: I, II, III, IV.")
        return self.db.update_preservation_status(
            file_path=file_path,
            preservation_level=preservation_level,
            condition_notes=condition_notes,
            carrier_type=carrier_type,
        )

    def get_conservation_summary(self) -> Dict[str, Any]:
        """Liefert archivweite Statistiken zur Bestandserhaltung."""
        return self.db.get_conservation_summary()


conservation_service = ConservationService()
