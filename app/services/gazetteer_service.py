"""
Pfarreien-Kataster & Visuelle Georeferenzierung (GazetteerService).
Ermöglicht:
1. Territoriale Hierarchie: Bistum -> Dekanat -> Pfarrei -> Filialkirche / Sakralbau.
2. Koordinatenzuweisung (Latitude / Longitude) und Haversine-Umkreissuche.
3. Nächste-Kirche-Ermittlung (Offline Reverse-Geocoding).
4. Sakrale Baukörper-Typisierung (Kirchturm, Portal, Hochaltar, Fassade, Krypta etc.).
"""

import math
import logging
from typing import Any, Dict, List, Optional, Tuple

from app.services.metadata_db import metadata_db

logger = logging.getLogger(__name__)


# Sakrale Baukörper-Klassifikationen für gezielte Architektur-Recherchen
SACRAL_BUILDING_TYPES = [
    {"id": "kathedrale", "label": "Kathedrale / Bischofskirche", "icon": "🏛️", "category": "Gesamtbauwerk"},
    {"id": "basilika", "label": "Basilika / Stiftskirche", "icon": "⛪", "category": "Gesamtbauwerk"},
    {"id": "pfarrkirche", "label": "Pfarrkirche", "icon": "⛪", "category": "Gesamtbauwerk"},
    {"id": "klosterkirche", "label": "Klosterkirche / Abteikirche", "icon": "🏰", "category": "Gesamtbauwerk"},
    {"id": "wallfahrtskirche", "label": "Wallfahrtskirche", "icon": "🌟", "category": "Gesamtbauwerk"},
    {"id": "kapelle", "label": "Kapelle / Gnadenkapelle", "icon": "🕯️", "category": "Gesamtbauwerk"},
    {"id": "kirchturm", "label": "Kirchturm / Glockenturm", "icon": "🗼", "category": "Außenarchitektur"},
    {"id": "fassade", "label": "Kirchenfassade / Westwerk", "icon": "🏛️", "category": "Außenarchitektur"},
    {"id": "portal", "label": "Kirchenportal / Hauptportal", "icon": "🚪", "category": "Außenarchitektur"},
    {"id": "innenraum", "label": "Kirchenschiff / Gesamter Innenraum", "icon": "🪟", "category": "Innenarchitektur"},
    {"id": "hochaltar", "label": "Hochaltar / Altarretabel", "icon": "✨", "category": "Ausstattung"},
    {"id": "seitenaltar", "label": "Seitenaltar", "icon": "🕯️", "category": "Ausstattung"},
    {"id": "kanzel", "label": "Kanzel", "icon": "📜", "category": "Ausstattung"},
    {"id": "chorgestuehl", "label": "Chorgestühl / Presbyterium", "icon": "🪑", "category": "Ausstattung"},
    {"id": "krypta", "label": "Krypta / Grablege", "icon": "✝️", "category": "Innenarchitektur"},
    {"id": "sakristei", "label": "Sakristei", "icon": "🗝️", "category": "Innenarchitektur"},
    {"id": "taufbecken", "label": "Taufstein / Taufbecken", "icon": "💧", "category": "Ausstattung"},
    {"id": "deckenfresko", "label": "Deckenfresko / Gewölbemalerei", "icon": "🎨", "category": "Kunst & Malerei"},
    {"id": "kreuzigungsgruppe", "label": "Kreuzigungsgruppe / Triumphkreuz", "icon": "✝️", "category": "Skulptur"},
]


def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Berechnet die Großkreisentfernung zweier Koordinaten in Kilometern nach der Haversine-Formel."""
    R = 6371.0088  # Mittlerer Erdradius in km
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)

    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))
    return R * c


class GazetteerService:
    """Dienst zur Verwaltung des Pfarreien-Katasters und raumbezogener Abfragen."""

    def get_building_types(self) -> List[Dict[str, str]]:
        """Gibt die vordefinierten sakralen Baukörpertypen zurück."""
        return SACRAL_BUILDING_TYPES

    def search_gazetteer(
        self,
        diocese: Optional[str] = None,
        deanery: Optional[str] = None,
        query: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Sucht im Pfarreien- und Kirchenkataster nach Namen, Orten oder Patronaten."""
        return metadata_db.get_parish_gazetteer(
            diocese=diocese, deanery=deanery, search=query, limit=limit
        )

    def get_territorial_tree(self) -> Dict[str, Any]:
        """Liefert den hierarchischen Gliederungsbaum: Bistum -> Dekanat -> Kirchen."""
        return metadata_db.get_gazetteer_tree()

    def get_parish_by_id(self, parish_id: int) -> Optional[Dict[str, Any]]:
        """Liefert die Details einer bestimmten Pfarrei oder Kirche."""
        return metadata_db.get_parish_entry(parish_id)

    def add_church(
        self,
        diocese: str,
        deanery: str,
        parish: str,
        church_name: str,
        patronage: Optional[str] = None,
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        building_type: Optional[str] = None,
        description: Optional[str] = None,
        alternate_names: Optional[str] = None,
    ) -> int:
        """Legt eine neue Kirche oder Kapelle im Kataster an."""
        return metadata_db.add_parish_gazetteer_entry(
            diocese=diocese,
            deanery=deanery,
            parish=parish,
            church_name=church_name,
            patronage=patronage,
            latitude=latitude,
            longitude=longitude,
            building_type=building_type,
            description=description,
            alternate_names=alternate_names,
        )

    def find_nearest_church(
        self,
        latitude: float,
        longitude: float,
        max_distance_km: float = 25.0,
    ) -> Optional[Dict[str, Any]]:
        """
        Ermittelt die nächstgelegene Kirche aus dem Kataster für gegebene Koordinaten.
        Funktioniert 100% lokal und offline (Offline Reverse-Geocoding für Sakralbauten).
        """
        all_churches = metadata_db.get_parish_gazetteer(limit=1000)
        closest: Optional[Dict[str, Any]] = None
        min_dist = float("inf")

        for ch in all_churches:
            ch_lat = ch.get("latitude")
            ch_lon = ch.get("longitude")
            if ch_lat is not None and ch_lon is not None:
                dist = haversine_distance_km(latitude, longitude, ch_lat, ch_lon)
                if dist < min_dist:
                    min_dist = dist
                    closest = dict(ch)
                    closest["distance_km"] = round(dist, 2)

        if closest and min_dist <= max_distance_km:
            return closest
        return None

    def georeference_image(
        self,
        file_path: str,
        latitude: float,
        longitude: float,
        parish_id: Optional[int] = None,
        diocese: Optional[str] = None,
        deanery: Optional[str] = None,
        parish: Optional[str] = None,
        church_name: Optional[str] = None,
        building_type: Optional[str] = None,
        operator: str = "curator",
    ) -> bool:
        """Verknüpft ein Bild mit Koordinaten und territorialer Pfarreizuordnung."""
        return metadata_db.update_image_geo(
            file_path=file_path,
            latitude=latitude,
            longitude=longitude,
            parish_id=parish_id,
            diocese=diocese,
            deanery=deanery,
            parish=parish,
            church_name=church_name,
            building_type=building_type,
            operator=operator,
        )

    def batch_georeference(
        self,
        file_paths: List[str],
        latitude: Optional[float] = None,
        longitude: Optional[float] = None,
        parish_id: Optional[int] = None,
        diocese: Optional[str] = None,
        deanery: Optional[str] = None,
        parish: Optional[str] = None,
        church_name: Optional[str] = None,
        building_type: Optional[str] = None,
        operator: str = "curator",
    ) -> int:
        """Verknüpft mehrere Bilder gesammelt mit einem Kirchenstandort oder Koordinaten."""
        return metadata_db.batch_update_image_geo(
            file_paths=file_paths,
            latitude=latitude,
            longitude=longitude,
            parish_id=parish_id,
            diocese=diocese,
            deanery=deanery,
            parish=parish,
            church_name=church_name,
            building_type=building_type,
            operator=operator,
        )

    def get_geo_images_for_map(
        self,
        diocese: Optional[str] = None,
        parish: Optional[str] = None,
        limit: int = 500,
    ) -> List[Dict[str, Any]]:
        """Liefert Bilddaten für die Kartendarstellung."""
        return metadata_db.get_geo_images(diocese=diocese, parish=parish, limit=limit)

    def search_by_geo_radius(
        self,
        latitude: float,
        longitude: float,
        radius_km: float = 10.0,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        """
        Führt eine geografische Umkreissuche über alle archivierten Bilder durch.
        Berechnet die exakte Distanz in km.
        """
        candidates = metadata_db.get_geo_images(limit=2000)
        results: List[Dict[str, Any]] = []

        for item in candidates:
            img_lat = item.get("latitude")
            img_lon = item.get("longitude")
            if img_lat is not None and img_lon is not None:
                dist = haversine_distance_km(latitude, longitude, img_lat, img_lon)
                if dist <= radius_km:
                    res = dict(item)
                    res["distance_km"] = round(dist, 2)
                    results.append(res)

        results.sort(key=lambda x: x["distance_km"])
        return results[:limit]


gazetteer_service = GazetteerService()
