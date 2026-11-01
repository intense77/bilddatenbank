"""
Kuratoren-Mappen & Publikations-Service für das Historische Bildarchiv.
Verwaltet persistente Sammlungen und generiert druckfertige Publikations-Pakete (Druckerei-ZIP)
inklusive unkomprimierter Master-Originale, druckfähigem PDF-Bildnachweis und Redaktions-CSV.
"""

import csv
import io
import json
import logging
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Union
from PIL import Image

from app.core.security import validate_safe_image_path
from app.services.metadata_db import metadata_db
from app.services.pdf_export_service import pdf_export_service

logger = logging.getLogger("archive_app.collection_service")


class CollectionService:
    def __init__(self):
        self.db = metadata_db

    def create_collection(
        self,
        name: str,
        description: str = "",
        created_by: str = "archivar",
        initial_items: Optional[List[Union[str, Dict[str, Any]]]] = None,
    ) -> Dict[str, Any]:
        """Erstellt eine neue persistente Kuratoren-Mappe und fügt optional Start-Bilder hinzu."""
        clean_name = name.strip() if name else "Unbenannte Mappe"
        coll = self.db.create_collection(
            name=clean_name,
            description=description.strip() if description else "",
            created_by=created_by,
        )
        if initial_items:
            self.db.add_items_to_collection(coll["id"], initial_items)
            coll = self.db.get_collection(coll["id"]) or coll
        return coll

    def list_collections(self) -> List[Dict[str, Any]]:
        """Gibt alle Mappen mit Metadaten, Zähler und Vorschaubild zurück."""
        return self.db.list_collections()

    def get_collection(self, collection_id: str) -> Optional[Dict[str, Any]]:
        """Liest eine Mappe mit allen Detail-Metadaten der enthaltenen Bilder aus."""
        return self.db.get_collection(collection_id)

    def update_collection(
        self, collection_id: str, name: Optional[str] = None, description: Optional[str] = None
    ) -> bool:
        """Aktualisiert Titel und/oder Beschreibung einer Mappe."""
        return self.db.update_collection(
            collection_id=collection_id,
            name=name.strip() if name is not None else None,
            description=description.strip() if description is not None else None,
        )

    def delete_collection(self, collection_id: str) -> bool:
        """Löscht eine Mappe dauerhaft (Originalbilder im Archiv bleiben unangetastet)."""
        return self.db.delete_collection(collection_id)

    def add_items(self, collection_id: str, items: List[Union[str, Dict[str, Any]]]) -> int:
        """Fügt Bilder zu einer bestehenden Mappe hinzu."""
        return self.db.add_items_to_collection(collection_id, items)

    def remove_item(self, collection_id: str, file_path: str) -> bool:
        """Entfernt ein Bild aus einer Mappe."""
        return self.db.remove_item_from_collection(collection_id, file_path)

    def set_items(self, collection_id: str, items: List[Union[str, Dict[str, Any]]]) -> bool:
        """Synchronisiert den Inhalt einer Mappe (z. B. Übernahme des aktuellen Leuchttischs)."""
        return self.db.set_collection_items(collection_id, items)

    def generate_publication_zip(
        self,
        collection_id: str,
        archive_name: str = "Historisches Bildarchiv",
        include_pdf: bool = True,
        include_csv: bool = True,
        rights_notice: str = "Archiv-Nutzungsordnung: Abdruck nur mit Quellenangabe gestattet.",
    ) -> bytes:
        """
        Erstellt ein vollständiges, druckfertiges Publikations- & Druckerei-Paket (ZIP).
        Enthält:
        - master/: Master-Originalscans in voller Auflösung ohne Rekompression
        - bildnachweis.pdf: Druckfähiger DIN A4 Nachweis / Dossier aller enthaltenen Bilder
        - bildnachweis.csv: Tabellarischer Bildnachweis (Excel-kompatibel, UTF-8 BOM, Semikolon)
        - archiv_metadaten.json: Vollständige maschinenlesbare Metadaten
        - LIESMICH_DRUCKEREI.txt: Technische Spezifikationen und Zitationsvorgaben für die Druckerei
        """
        coll = self.get_collection(collection_id)
        if not coll:
            raise ValueError(f"Mappe mit ID '{collection_id}' wurde nicht gefunden.")

        items = coll.get("items", [])
        if not items:
            raise ValueError("Die Mappe enthält keine Bilder für den Export.")

        zip_buffer = io.BytesIO()
        now = datetime.now()
        date_str = now.strftime("%d.%m.%Y")
        time_str = now.strftime("%H:%M:%S")

        with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
            processed_items: List[Dict[str, Any]] = []

            for idx, it in enumerate(items, start=1):
                raw_path = it.get("file_path")
                if not raw_path:
                    continue

                try:
                    safe_path = validate_safe_image_path(raw_path)
                except Exception as e:
                    logger.warning("Datei konnte nicht validiert werden (%s): %s", raw_path, e)
                    continue

                if not safe_path.is_file():
                    logger.warning("Bilddatei existiert nicht auf Speicher: %s", safe_path)
                    continue

                # Bilddimensionen ermitteln
                width, height, color_mode = None, None, "Unbekannt"
                try:
                    with Image.open(safe_path) as pimg:
                        width, height = pimg.size
                        color_mode = pimg.mode
                except Exception:
                    pass

                # Sprechender Dateiname im Master-Ordner
                ext = safe_path.suffix.lower()
                signature = (it.get("signature") or "").strip()
                safe_sig = "".join(c for c in signature if c.isalnum() or c in "._-")
                if safe_sig:
                    zip_img_name = f"{idx:03d}_{safe_sig}_{safe_path.stem[:30]}{ext}"
                else:
                    zip_img_name = f"{idx:03d}_{safe_path.stem[:40]}{ext}"

                # Originaldatei 1:1 in das ZIP schreiben (Bitstream Preservation)
                zf.write(safe_path, arcname=f"master/{zip_img_name}")

                item_info = dict(it)
                item_info["zip_filename"] = f"master/{zip_img_name}"
                item_info["resolution"] = f"{width} x {height} px" if width and height else "Unbekannt"
                item_info["color_mode"] = color_mode
                item_info["file_size_bytes"] = safe_path.stat().st_size
                processed_items.append(item_info)

            # 1. Bildnachweis-Tabelle (CSV)
            if include_csv:
                csv_output = io.StringIO()
                # UTF-8 BOM für fehlerfreie Öffnung in MS Excel
                csv_output.write("\ufeff")
                writer = csv.writer(csv_output, delimiter=";", quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")

                writer.writerow([f"# BILDNACHWEIS & DRUCKFREIGABE: {coll.get('name', 'Kuratoren-Mappe')}"])
                writer.writerow([f"# Institution: {archive_name}"])
                writer.writerow([f"# Datum: {date_str} {time_str}"])
                writer.writerow([f"# Anzahl Abbildungen: {len(processed_items)}"])
                writer.writerow([f"# Rechtehinweis: {rights_notice}"])
                writer.writerow([])

                writer.writerow([
                    "Lfd. Nr.",
                    "Archivsignatur",
                    "Dateiname (im Paket)",
                    "Original-Dateiname",
                    "Titel / Bildinhalt",
                    "Datierung",
                    "Urheber / Fotograf / Atelier",
                    "Dargestellte Personen",
                    "Auflösung (Pixel)",
                    "Farbraum",
                    "Archivalische Notizen",
                    "Vorgeschriebene Zitation / Nachweis"
                ])

                for idx, pi in enumerate(processed_items, start=1):
                    persons_str = ", ".join(pi.get("persons", [])) if pi.get("persons") else ""
                    sig = pi.get("signature") or "o. Sig."
                    title = pi.get("title") or pi.get("file_name") or "Ohne Titel"
                    creator = pi.get("creator") or "Unbekannt"
                    date_val = pi.get("date") or "undatiert"
                    citation = f"{archive_name}, Signatur: {sig} (Foto: {creator}, {date_val})"

                    writer.writerow([
                        idx,
                        sig,
                        pi.get("zip_filename", ""),
                        pi.get("file_name", ""),
                        title,
                        date_val,
                        creator,
                        persons_str,
                        pi.get("resolution", ""),
                        pi.get("color_mode", ""),
                        pi.get("description") or pi.get("collection_item_notes") or "",
                        citation
                    ])

                zf.writestr("bildnachweis.csv", csv_output.getvalue().encode("utf-8-sig"))

            # 2. PDF-Dossier (Druckfähiger Bildnachweis mit Miniaturen)
            if include_pdf and processed_items:
                try:
                    pdf_bytes = pdf_export_service.generate_dossier(
                        items=processed_items,
                        title=f"Bildnachweis: {coll.get('name')}",
                        subtitle=coll.get("description") or f"Publikations-Zusammenstellung ({len(processed_items)} Abbildungen)",
                    )
                    zf.writestr("bildnachweis.pdf", pdf_bytes)
                except Exception as e:
                    logger.error("Fehler beim Erzeugen des PDF-Bildnachweises im ZIP: %s", e)

            # 3. Maschinenlesbare Metadaten (JSON)
            meta_json = {
                "collection_id": coll.get("id"),
                "collection_name": coll.get("name"),
                "collection_description": coll.get("description"),
                "exported_at": now.isoformat(),
                "institution": archive_name,
                "rights_notice": rights_notice,
                "total_images": len(processed_items),
                "items": processed_items,
            }
            zf.writestr(
                "archiv_metadaten.json",
                json.dumps(meta_json, ensure_ascii=False, indent=2).encode("utf-8"),
            )

            # 4. LIESMICH_DRUCKEREI.txt
            readme_text = f"""================================================================================
PUBLIKATIONS-PAKET & DRUCKFREIGABE
================================================================================
Mappe:          {coll.get('name')}
Beschreibung:   {coll.get('description') or 'Keine zusätzliche Beschreibung hinterlegt.'}
Archiv/Quelle:  {archive_name}
Export-Datum:   {date_str} {time_str}
Anzahl Bilder:  {len(processed_items)} Master-Digitalisate

VERZEICHNIS-STRUKTUR:
---------------------
/master/                 Unveränderte Digitalisate in Originalauflösung (100% Bitstream)
bildnachweis.pdf         Druckfähiger Bildnachweis im A4-Layout mit Miniaturen & Zitationen
bildnachweis.csv         Tabellarische Zitations- & Metadatenliste für Redaktion / Satz (Excel)
archiv_metadaten.json    Strukturierte JSON-Metadaten für Repositorien & Layoutprogramme
LIESMICH_DRUCKEREI.txt   Dieses Informationsblatt

TECHNISCHE HINWEISE FÜR DRUCKEREI & HERSTELLUNG:
------------------------------------------------
1. Farbräume:
   Historische SW-Scans und Farbdia-Digitalisate liegen vorwiegend in sRGB oder Graustufen vor.
   Bitte vor der Konvertierung in ISO Coated v2 / PSO coated die archivische Tonwertcharakteristik
   beachten (Schutz vor Absaufen historischer Schatten und vergilbter Lichter).

2. Namenskonvention:
   Die Dateien im Ordner /master/ sind durchnummeriert und tragen nach Möglichkeit die offizielle
   Archivsignatur im Dateinamen (z. B. 001_Signatur_Dateiname.jpg).

3. Gesetzliche & Archivarische Zitationspflicht:
   Bei jeder Veröffentlichung im Druck oder digital ist die im Bildnachweis (CSV/PDF)
   angegebene Zitation verbindlich abzudrucken.

4. Rechtehinweis:
   {rights_notice}

Erstellt mit dem Historischen Bildarchiv-System (OAIS & Bitstream Preservation konform).
================================================================================
"""
            zf.writestr("LIESMICH_DRUCKEREI.txt", readme_text.encode("utf-8"))

        return zip_buffer.getvalue()


collection_service = CollectionService()
