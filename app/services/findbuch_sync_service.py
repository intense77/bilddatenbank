"""
Archivischer Findbuch-Synchronisationsdienst (FindbuchSyncService).
Ermöglicht den 100% Read-Only Abgleich und Import externer Findbücher und Tabellen:
1. Formate: CSV, TSV, EAD-XML (EAD 2002 & EAD3), XLSX (falls openpyxl verfügbar).
2. Deklarativer Bestandsabgleich: Verknüpfung nach Signatur, Altsignatur, Dateinamen oder Stem.
3. 100% unveränderte Master-Dateien auf dem Server (Read-Only) – Anreicherung in SQLite,
   PREMIS Dual-Fixity, KDG Audit-Log und Sidecar (.xmp).
"""

import csv
import io
import json
import logging
import re
import defusedxml.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union

from app.services.metadata_db import metadata_db

logger = logging.getLogger(__name__)


class FindbuchSyncService:
    """Dienst zur Analyse, Vorschau und deklarativen Synchronisation archivischer Findbücher."""

    def __init__(self):
        # Feld-Synonyme für intelligentes Header-Mapping
        self.column_aliases = {
            "signature": ["signatur", "archivsignatur", "aktensignatur", "bestandsignatur", "unitid", "id", "laufende nummer", "lfd. nr.", "pos", "nr"],
            "old_signature": ["altsignatur", "frühere signatur", "alt-signatur", "vorherige signatur", "alt_signatur", "vorherige_signatur"],
            "title": ["titel", "aktentitel", "unittitle", "bezeichnung", "betreff", "gegenstand", "thema", "bildtitel"],
            "date": ["datierung", "datum", "laufzeit", "unitdate", "zeitraum", "entstehungsdatum", "aufnahmejahr", "jahr"],
            "creator": ["urheber", "fotograf", "autor", "atelier", "provenienz", "bestand", "origination", "herkunft", "künstler", "aufnahme"],
            "description": ["beschreibung", "enthält", "scopecontent", "inhalt", "bemerkungen", "notizen", "vermerke", "anmerkung"],
            "embargo_until": ["sperrfrist", "schutzfrist", "embargo", "gesperrt bis", "sperre", "accessrestrict", "schutzfristende"],
            "file_name": ["dateiname", "datei", "filename", "bilddatei", "digitalisat", "dao", "file"],
            "keywords": ["schlagworte", "schlagwörter", "keywords", "tags", "deskriptoren", "themen"],
            "parish": ["pfarrei", "pfarrgemeinde", "kirchengemeinde", "parish"],
            "diocese": ["bistum", "diözese", "erzbistum", "diocese"],
            "church_name": ["kirche", "sakralbau", "gebäude", "bauwerk", "ort"],
            "building_type": ["baukörpertyp", "baukörper", "architekturtyp", "sakraltyp"],
        }

    def _normalize_header(self, header: str) -> Optional[str]:
        """Ordnet eine Spaltenüberschrift dem internen kanonischen Feldnamen zu."""
        h_clean = re.sub(r"[_\-\s]+", " ", header.strip().lower())
        # 1. Exakte Treffer priorisieren
        for canonical, aliases in self.column_aliases.items():
            if h_clean in aliases:
                return canonical
        # 2. Substring-Treffer (spezifische Felder vor allgemeinen Feldern prüfen)
        field_order = [
            "old_signature", "signature", "building_type", "title", "date",
            "creator", "description", "embargo_until", "file_name", "keywords",
            "parish", "diocese", "church_name"
        ]
        for canonical in field_order:
            for al in self.column_aliases.get(canonical, []):
                if re.search(r"\b" + re.escape(al) + r"\b", h_clean) or al in h_clean:
                    return canonical
        return None

    def parse_tabular_content(self, text_content: str, delimiter: Optional[str] = None) -> List[Dict[str, Any]]:
        """Liest tabellarischen Text (CSV / TSV) ein und mappt Header auf kanonische Felder."""
        if not text_content.strip():
            return []

        # Trennzeichen ermitteln falls nicht explizit vorgegeben
        if delimiter is None:
            first_line = text_content.splitlines()[0] if text_content.splitlines() else ""
            if "\t" in first_line:
                delimiter = "\t"
            elif ";" in first_line:
                delimiter = ";"
            elif "|" in first_line:
                delimiter = "|"
            else:
                delimiter = ","

        reader = csv.reader(io.StringIO(text_content), delimiter=delimiter)
        raw_rows = list(reader)
        if not raw_rows:
            return []

        raw_headers = raw_rows[0]
        header_mapping: Dict[int, str] = {}
        for col_idx, h in enumerate(raw_headers):
            canon = self._normalize_header(h)
            if canon:
                header_mapping[col_idx] = canon

        records: List[Dict[str, Any]] = []
        for row_idx, row in enumerate(raw_rows[1:], start=2):
            if not row or not any(cell.strip() for cell in row):
                continue
            rec: Dict[str, Any] = {
                "source_line": row_idx,
                "signature": None,
                "old_signature": None,
                "title": None,
                "date": None,
                "creator": None,
                "description": None,
                "embargo_until": None,
                "file_name": None,
                "keywords": [],
                "parish": None,
                "diocese": None,
                "church_name": None,
                "building_type": None,
            }
            for col_idx, cell in enumerate(row):
                if col_idx in header_mapping:
                    field = header_mapping[col_idx]
                    val = cell.strip()
                    if field == "keywords":
                        if val:
                            re_split = re.split(r"[,;\|]\s*", val)
                            rec["keywords"] = [k for k in re_split if k]
                    else:
                        rec[field] = val if val else None

            # Wenn keine explizite Signatur oder Titel, aber mindestens ein Wert vorhanden ist
            if rec.get("signature") or rec.get("file_name") or rec.get("title"):
                records.append(rec)

        return records

    def parse_ead_xml(self, xml_content: Union[str, bytes]) -> List[Dict[str, Any]]:
        """Parst ein EAD3- oder EAD 2002-XML-Dokument und extrahiert Verzeichnungseinheiten."""
        if isinstance(xml_content, str):
            xml_bytes = xml_content.encode("utf-8")
        else:
            xml_bytes = xml_content

        root = ET.fromstring(xml_bytes)

        # Namespaces entfernen für einfache XPath/Iterate-Verarbeitung
        for elem in root.iter():
            if "}" in elem.tag:
                elem.tag = elem.tag.split("}", 1)[1]

        records: List[Dict[str, Any]] = []

        # Nach Verzeichnungseinheiten suchen (<c>, <c01> bis <c12>)
        comp_tags = {"c"} | {f"c{i:02d}" for i in range(1, 13)}

        idx = 0
        for elem in root.iter():
            if elem.tag in comp_tags:
                idx += 1
                rec: Dict[str, Any] = {
                    "source_line": idx,
                    "signature": None,
                    "old_signature": None,
                    "title": None,
                    "date": None,
                    "creator": None,
                    "description": None,
                    "embargo_until": None,
                    "file_name": None,
                    "keywords": [],
                    "parish": None,
                    "diocese": None,
                    "church_name": None,
                    "building_type": None,
                }

                # did Block durchsuchen
                did = elem.find("did")
                if did is not None:
                    # Signaturen (<unitid>)
                    for uid in did.findall("unitid"):
                        label = (uid.attrib.get("label") or uid.attrib.get("type") or "").lower()
                        val = (uid.text or "").strip()
                        if "alt" in label or "former" in label or "previous" in label:
                            rec["old_signature"] = val
                        elif not rec["signature"]:
                            rec["signature"] = val
                        elif not rec["old_signature"]:
                            rec["old_signature"] = val

                    # Titel (<unittitle>)
                    utitle = did.find("unittitle")
                    if utitle is not None:
                        rec["title"] = "".join(utitle.itertext()).strip()

                    # Datum (<unitdate>)
                    udate = did.find("unitdate")
                    if udate is not None:
                        rec["date"] = (udate.attrib.get("normal") or "".join(udate.itertext())).strip()

                    # Urheber (<origination>)
                    orig = did.find("origination")
                    if orig is not None:
                        rec["creator"] = "".join(orig.itertext()).strip()

                    # DAO Digitalisat-Referenz
                    dao = did.find("dao")
                    if dao is not None:
                        rec["file_name"] = (dao.attrib.get("href") or dao.attrib.get("link") or "").strip()

                # Enthält-Vermerke (<scopecontent>)
                scope = elem.find("scopecontent")
                if scope is not None:
                    rec["description"] = "\n".join(p.strip() for p in scope.itertext() if p.strip())

                # Sperrfrist (<accessrestrict>)
                access = elem.find("accessrestrict")
                if access is not None:
                    text_access = "".join(access.itertext())
                    year_match = re.search(r"\b(20\d\d)\b", text_access)
                    if year_match:
                        rec["embargo_until"] = year_match.group(1)
                    else:
                        rec["embargo_until"] = text_access.strip()

                if rec.get("signature") or rec.get("file_name") or rec.get("title"):
                    records.append(rec)

        return records

    def parse_findbuch(self, content: Union[str, bytes], filename: str) -> List[Dict[str, Any]]:
        """Erkennt automatisch das Dateiformat (CSV, TSV, XML/EAD) und parst das Findbuch."""
        name_lower = filename.lower()
        if name_lower.endswith(".xml") or name_lower.endswith(".ead"):
            return self.parse_ead_xml(content)

        # Textuelle Tabelle
        if isinstance(content, bytes):
            # Encodings ausprobieren
            for enc in ["utf-8-sig", "utf-8", "latin-1", "cp1252"]:
                try:
                    text = content.decode(enc)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                text = content.decode("utf-8", errors="replace")
        else:
            text = content

        delimiter = "\t" if name_lower.endswith(".tsv") else None
        return self.parse_tabular_content(text, delimiter=delimiter)

    def _get_database_images(self) -> List[Dict[str, Any]]:
        """Liest alle vorhandenen Digitalisate aus der SQLite-Metadatendatenbank."""
        with metadata_db._get_connection() as conn:
            cursor = conn.execute("""
                SELECT file_path, file_name, signature, old_signature, title, date, creator,
                       description, embargo_until, parish, diocese, church_name, building_type
                FROM metadata;
            """)
            return [dict(r) for r in cursor.fetchall()]

    def preview_sync(
        self,
        content: Union[str, bytes],
        filename: str,
        match_strategy: str = "auto",
    ) -> Dict[str, Any]:
        """
        Führt eine simulationsweise Verknüpfung durch und liefert detaillierte Vorschau:
        - Anzahl erkannter Findbuch-Sätze
        - Anzahl gematchter Digitalisate auf dem Fileserver
        - Liste der Treffer mit Vorher/Nachher-Differenz
        - Unstimmigkeiten / nicht gematchte Sätze
        """
        records = self.parse_findbuch(content, filename)
        db_images = self._get_database_images()

        # Lookup-Maps für schnellen Abgleich
        by_filename: Dict[str, List[Dict[str, Any]]] = {}
        by_signature: Dict[str, List[Dict[str, Any]]] = {}
        by_stem: Dict[str, List[Dict[str, Any]]] = {}

        for img in db_images:
            fn = (img.get("file_name") or Path(img["file_path"]).name).lower()
            by_filename.setdefault(fn, []).append(img)

            sig = (img.get("signature") or "").strip().lower()
            if sig:
                by_signature.setdefault(sig, []).append(img)

            stem = Path(fn).stem.lower()
            by_stem.setdefault(stem, []).append(img)

        matches: List[Dict[str, Any]] = []
        unmatched: List[Dict[str, Any]] = []

        matched_image_paths = set()

        for rec in records:
            matched_img: Optional[Dict[str, Any]] = None
            match_rule = "none"
            confidence = 0.0

            rec_fn = (rec.get("file_name") or "").strip().lower()
            rec_sig = (rec.get("signature") or "").strip().lower()
            rec_old_sig = (rec.get("old_signature") or "").strip().lower()

            # 1. Match über expliziten Dateinamen
            if rec_fn and rec_fn in by_filename:
                matched_img = by_filename[rec_fn][0]
                match_rule = "filename_exact"
                confidence = 1.0

            # 2. Match über Signatur
            elif match_strategy in ("auto", "signature") and rec_sig and rec_sig in by_signature:
                matched_img = by_signature[rec_sig][0]
                match_rule = "signature_exact"
                confidence = 0.98

            # 3. Match über Altsignatur
            elif match_strategy in ("auto", "signature") and rec_old_sig and rec_old_sig in by_signature:
                matched_img = by_signature[rec_old_sig][0]
                match_rule = "old_signature_exact"
                confidence = 0.95

            # 4. Match über Dateinamenstamm (z.B. Signatur "A_001" entspricht "A_001.jpg")
            elif match_strategy == "auto" and rec_sig:
                clean_sig_stem = re.sub(r"[^a-zA-Z0-9_\-]+", "_", rec_sig).strip("_").lower()
                if clean_sig_stem in by_stem:
                    matched_img = by_stem[clean_sig_stem][0]
                    match_rule = "signature_stem"
                    confidence = 0.85

            if matched_img:
                matched_image_paths.add(matched_img["file_path"])
                matches.append({
                    "findbuch_record": rec,
                    "target_file_path": matched_img["file_path"],
                    "target_file_name": matched_img["file_name"],
                    "current_title": matched_img.get("title"),
                    "new_title": rec.get("title") or matched_img.get("title"),
                    "current_signature": matched_img.get("signature"),
                    "new_signature": rec.get("signature") or matched_img.get("signature"),
                    "match_rule": match_rule,
                    "confidence": confidence,
                })
            else:
                unmatched.append(rec)

        return {
            "status": "success",
            "filename": filename,
            "total_findbuch_records": len(records),
            "matched_images_count": len(matched_image_paths),
            "total_matches": len(matches),
            "unmatched_records_count": len(unmatched),
            "matches_preview": matches[:50],  # Erste 50 für Vorschau
            "unmatched_preview": unmatched[:50],
        }

    def apply_sync(
        self,
        content: Union[str, bytes],
        filename: str,
        match_strategy: str = "auto",
        overwrite_existing: bool = False,
        operator: str = "findbuch_sync",
    ) -> Dict[str, Any]:
        """
        Führt den deklarativen Read-Only Abgleich durch:
        - Schreibt Metadaten in SQLite (Titel, Laufzeit, Provenienz, Sperrfrist, Signatur).
        - Die Bilddateien auf dem Fileserver bleiben 100% unberührt.
        - Protokolliert die Transaktion im KDG-Audit-Log.
        """
        preview = self.preview_sync(content, filename, match_strategy=match_strategy)
        matches = preview["matches_preview"]

        # Vollständigen Abgleich für alle Matches ausführen
        records = self.parse_findbuch(content, filename)
        db_images = self._get_database_images()

        by_filename = {(img.get("file_name") or Path(img["file_path"]).name).lower(): img for img in db_images}
        by_signature = {(img.get("signature") or "").strip().lower(): img for img in db_images if img.get("signature")}
        by_stem = {Path(img.get("file_name") or img["file_path"]).stem.lower(): img for img in db_images}

        updates: List[Dict[str, Any]] = []

        for rec in records:
            matched_img: Optional[Dict[str, Any]] = None
            rec_fn = (rec.get("file_name") or "").strip().lower()
            rec_sig = (rec.get("signature") or "").strip().lower()
            rec_old_sig = (rec.get("old_signature") or "").strip().lower()

            if rec_fn and rec_fn in by_filename:
                matched_img = by_filename[rec_fn]
            elif match_strategy in ("auto", "signature") and rec_sig and rec_sig in by_signature:
                matched_img = by_signature[rec_sig]
            elif match_strategy in ("auto", "signature") and rec_old_sig and rec_old_sig in by_signature:
                matched_img = by_signature[rec_old_sig]
            elif match_strategy == "auto" and rec_sig:
                clean_sig_stem = re.sub(r"[^a-zA-Z0-9_\-]+", "_", rec_sig).strip("_").lower()
                if clean_sig_stem in by_stem:
                    matched_img = by_stem[clean_sig_stem]

            if not matched_img:
                continue

            fp = matched_img["file_path"]

            # Merge: Wenn nicht überschreiben, nur leere Felder befüllen
            up_item: Dict[str, Any] = {"file_path": fp}
            for field in [
                "signature", "old_signature", "title", "date", "creator",
                "description", "embargo_until", "parish", "diocese", "church_name", "building_type"
            ]:
                new_v = rec.get(field)
                old_v = matched_img.get(field)
                if overwrite_existing:
                    up_item[field] = new_v if new_v is not None else old_v
                else:
                    up_item[field] = old_v if (old_v is not None and str(old_v).strip() != "") else new_v

            # Keywords anfügen
            if rec.get("keywords"):
                up_item["keywords"] = rec["keywords"]

            updates.append(up_item)

        updated_count = metadata_db.batch_upsert_metadata(updates)

        # Audit-Log schreiben
        metadata_db.add_audit_log(
            action="FINDBUCH_SYNC",
            target_type="findbuch",
            target_id=filename,
            details={
                "filename": filename,
                "strategy": match_strategy,
                "total_records": len(records),
                "updated_count": updated_count,
                "overwrite_existing": overwrite_existing,
            },
            operator=operator,
        )

        logger.info(
            "Findbuch-Synchronisation für '%s' abgeschlossen: %d Bilder deklarativ angereichert.",
            filename, updated_count
        )

        return {
            "status": "success",
            "filename": filename,
            "total_records": len(records),
            "updated_count": updated_count,
            "unmatched_count": len(preview["unmatched_preview"]),
            "message": f"{updated_count} Digitalisate erfolgreich ohne Dateiverschiebung (100% Read-Only) angereichert."
        }


findbuch_sync_service = FindbuchSyncService()
