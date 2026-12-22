"""
IIIF Image API 3.0 Service für hochauflösende Archivscans.
Bietet konforme info.json Metadaten, dynamische Kachelung,
Regionszuschnitte, Skalierung und lokales Caching für Deep-Zoom-Viewer (OpenSeadragon / Mirador).
"""

import os
import io
import base64
import hashlib
import logging
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Union
from urllib.parse import unquote
from PIL import Image, ImageOps
try:
    from fastapi import HTTPException
except ImportError:
    class HTTPException(Exception):  # type: ignore
        def __init__(self, status_code: int = 500, detail: str = ""):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

from app.core.config import settings
from app.core.security import validate_safe_image_path

logger = logging.getLogger("archive_app.iiif_service")

# Lokales Cache-Verzeichnis für gerenderte IIIF-Kacheln
IIIF_CACHE_DIR = Path(".cache/iiif_tiles")


class IIIFService:
    def __init__(self, cache_dir: Path = IIIF_CACHE_DIR, max_cache_mb: Optional[int] = None):
        self.cache_dir = cache_dir
        self.max_cache_mb = max_cache_mb if max_cache_mb is not None else getattr(settings, "MAX_IIIF_CACHE_MB", 5000)
        self._write_count = 0
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _touch_file(self, file_path: Path) -> None:
        """Aktualisiert mtime für echtes LRU-Tracking bei Cache-Hits."""
        try:
            os.utime(file_path, None)
        except Exception:
            pass

    def _record_write_and_maybe_prune(self) -> None:
        """Prüft periodisch (alle 100 Kachel-Schreibvorgänge) das Cache-Limit."""
        self._write_count += 1
        if self._write_count % 100 == 0:
            try:
                self.prune_lru()
            except Exception as e:
                logger.debug("Automatische IIIF-LRU-Bereinigung fehlgeschlagen: %s", e)

    def get_cache_stats(self) -> Dict[str, Any]:
        """Liefert Metriken zum aktuellen Füllstand des IIIF-Tile-Caches."""
        total_files = 0
        total_bytes = 0
        try:
            for item in self.cache_dir.rglob("*"):
                if item.is_file() and not ".tmp_" in item.name:
                    total_files += 1
                    total_bytes += item.stat().st_size
        except Exception as e:
            logger.debug("Fehler beim Ermitteln der IIIF-Cache-Statistik: %s", e)

        total_mb = round(total_bytes / (1024 * 1024), 2)
        max_mb = self.max_cache_mb
        usage_pct = round((total_mb / max_mb) * 100, 1) if max_mb > 0 else 0.0
        return {
            "cache_dir": str(self.cache_dir.resolve()),
            "total_files": total_files,
            "total_bytes": total_bytes,
            "total_mb": total_mb,
            "max_cache_mb": max_mb,
            "usage_percent": usage_pct,
            "limit_exceeded": max_mb > 0 and total_mb > max_mb,
        }

    def prune_lru(self, target_mb: Optional[int] = None, force: bool = False) -> Dict[str, Any]:
        """Bereinigt älteste IIIF-Kacheln (LRU), falls das konfigurierte Größenlimit überschritten ist."""
        stats = self.get_cache_stats()
        current_mb = stats["total_mb"]
        max_mb = self.max_cache_mb

        if not force and (max_mb <= 0 or current_mb <= max_mb):
            return {
                "status": "ok",
                "pruned_count": 0,
                "freed_mb": 0.0,
                "current_mb": current_mb,
                "max_cache_mb": max_mb,
            }

        effective_target_mb = target_mb if target_mb is not None else max_mb * 0.8
        target_bytes = int(max(0, effective_target_mb) * 1024 * 1024)

        file_entries = []
        try:
            for item in self.cache_dir.rglob("*"):
                if item.is_file() and ".tmp_" not in item.name:
                    try:
                        st = item.stat()
                        file_entries.append((item, st.st_mtime, st.st_size))
                    except (OSError, FileNotFoundError):
                        continue
        except Exception:
            pass

        # Älteste Zugriffe/Schreibvorgänge zuerst löschen
        file_entries.sort(key=lambda x: x[1])
        total_bytes = sum(x[2] for x in file_entries)
        pruned_count = 0
        freed_bytes = 0

        for file_path, _, size in file_entries:
            if total_bytes <= target_bytes:
                break
            try:
                file_path.unlink()
                total_bytes -= size
                freed_bytes += size
                pruned_count += 1
            except (OSError, FileNotFoundError):
                continue

        # Leere Shard-Unterordner entfernen
        try:
            for sub in self.cache_dir.iterdir():
                if sub.is_dir() and not any(sub.iterdir()):
                    sub.rmdir()
        except Exception:
            pass

        return {
            "status": "pruned",
            "pruned_count": pruned_count,
            "freed_mb": round(freed_bytes / (1024 * 1024), 2),
            "current_mb": round(total_bytes / (1024 * 1024), 2),
            "max_cache_mb": max_mb,
        }

    def encode_identifier(self, file_path: Union[str, Path]) -> str:
        """Kodiert einen Dateipfad in einen URL-sicheren IIIF-Identifier (Base64url)."""
        path_obj = Path(file_path)
        path_str = str(path_obj.resolve() if path_obj.exists() else path_obj)
        return base64.urlsafe_b64encode(path_str.encode("utf-8")).decode("ascii").rstrip("=")

    def resolve_identifier(self, identifier: str) -> Path:
        """
        Löst einen IIIF-Identifier in einen sicheren, validierten Dateipfad auf:
        1. Versucht Base64url-Dekodierung
        2. Versucht URL-Dekodierung / direkten Pfad
        3. Validiert gegen Verzeichnisgrenzen und erlaubte Formate
        """
        if not identifier:
            raise HTTPException(status_code=400, detail="Kein IIIF-Identifier übergeben.")

        candidate_str = identifier
        # 1. Base64url dekodieren (mit Padding-Kompensation)
        try:
            padded = identifier + "=" * ((4 - len(identifier) % 4) % 4)
            decoded_bytes = base64.urlsafe_b64decode(padded)
            decoded_str = decoded_bytes.decode("utf-8")
            # Prüfen, ob dekodierter String wie ein Dateipfad aussieht
            if "/" in decoded_str or "\\" in decoded_str or "." in decoded_str:
                candidate_str = decoded_str
        except Exception:
            candidate_str = unquote(identifier)

        # Falls relativer Pfad bereits mit ARCHIVE_DATA_DIR beginnt
        candidate_p = Path(candidate_str)
        if not candidate_p.is_absolute():
            archive_dir_name = Path(settings.ARCHIVE_DATA_DIR).name
            if candidate_p.parts and candidate_p.parts[0] == archive_dir_name:
                try:
                    candidate_str = str(candidate_p.relative_to(archive_dir_name))
                except Exception:
                    pass

        # 2. Prüfen über Sicherheitsvalidierung
        try:
            file_path = validate_safe_image_path(candidate_str)
            return file_path
        except HTTPException:
            # Fallback: Eventuell relative Pfadangabe zum Archivverzeichnis
            try:
                base_dir = Path(settings.ARCHIVE_DATA_DIR).resolve()
                alt_path = base_dir / candidate_str.lstrip("/\\")
                return validate_safe_image_path(alt_path)
            except Exception:
                raise HTTPException(status_code=404, detail=f"IIIF-Bild '{identifier}' nicht gefunden.")

    decode_identifier = resolve_identifier

    def get_image_info(self, identifier: str, base_url: str) -> Dict[str, Any]:
        """
        Erzeugt das konforme IIIF Image API 3.0 (und 2.1 kompatible) info.json Dokument.
        Ermittelt Bildmaße blitzschnell aus dem Datei-Header.
        """
        file_path = self.resolve_identifier(identifier)
        
        try:
            with Image.open(file_path) as img:
                # Berücksichtige EXIF-Orientierung für korrekte Ausmaße
                width, height = img.size
                exif = img.getexif()
                if exif:
                    orientation = exif.get(0x0112)
                    if orientation in [5, 6, 7, 8]:
                        width, height = height, width
        except Exception as e:
            logger.error("Fehler beim Lesen der Bildmaße für %s: %s", file_path, e)
            raise HTTPException(status_code=500, detail=f"Bildmaße konnten nicht ermittelt werden: {e}")

        # Standard-Kachelgröße für flüssiges Streaming (512x512)
        tile_size = 512
        max_dim = max(width, height)
        scale_factors = [1]
        s = 2
        while s * tile_size <= max_dim * 2:
            scale_factors.append(s)
            s *= 2

        # Vorberechnete Vorschaustufen (Sizes)
        sizes = []
        for target_dim in [256, 512, 1024, 2048]:
            if target_dim < max_dim:
                ratio = target_dim / float(max_dim)
                sizes.append({
                    "width": max(1, int(round(width * ratio))),
                    "height": max(1, int(round(height * ratio))),
                })

        iiif_id = f"{base_url.rstrip('/')}/api/iiif/{identifier}"

        return {
            "@context": "http://iiif.io/api/image/3/context.json",
            "id": iiif_id,
            "@id": iiif_id,  # Abwärtskompatibilität IIIF 2.x
            "type": "ImageService3",
            "protocol": "http://iiif.io/api/image",
            "profile": "level2",
            "width": width,
            "height": height,
            "sizes": sizes,
            "tiles": [
                {
                    "width": tile_size,
                    "height": tile_size,
                    "scaleFactors": scale_factors,
                }
            ],
            "preferredFormats": ["webp", "jpg", "png"],
            "maxWidth": getattr(settings, "IIIF_MAX_RENDER_DIM", 4096),
            "maxHeight": getattr(settings, "IIIF_MAX_RENDER_DIM", 4096),
            "maxArea": getattr(settings, "IIIF_MAX_RENDER_PIXELS", 16_777_216),
            "rights": getattr(settings, "IIIF_RIGHTS_URI", "https://rightsstatements.org/vocab/CNE/1.0/"),
        }

    def render_tile(
        self,
        identifier: str,
        region: str,
        size: str,
        rotation: str,
        quality: str,
        fmt: str,
    ) -> Tuple[bytes, str]:
        """
        Rendert eine einzelne IIIF-Bildkachel bzw. liest sie aus dem lokalen SSD-Cache:
        - region: full | square | x,y,w,h | pct:x,y,w,h
        - size: max | full | w, | ,h | pct:n | w,h | !w,h
        - rotation: n | !n
        - quality: default | color | gray | bitonal
        - fmt: jpg | jpeg | png | webp
        """
        fmt_clean = fmt.lower()
        if fmt_clean == "jpeg":
            fmt_clean = "jpg"
        if fmt_clean not in ["jpg", "png", "webp", "tif", "tiff"]:
            raise HTTPException(status_code=400, detail=f"Nicht unterstütztes Format: '{fmt}'")

        # Cache-Prüfung
        cache_key = hashlib.sha256(
            f"{identifier}:{region}:{size}:{rotation}:{quality}:{fmt_clean}".encode("utf-8")
        ).hexdigest()
        sub_dir = self.cache_dir / cache_key[:2]
        cache_file = sub_dir / f"{cache_key}.{fmt_clean}"

        media_types = {
            "jpg": "image/jpeg",
            "jpeg": "image/jpeg",
            "webp": "image/webp",
            "png": "image/png",
            "tif": "image/tiff",
            "tiff": "image/tiff",
        }
        media_type = media_types.get(fmt_clean, "image/jpeg")

        if cache_file.is_file():
            try:
                self._touch_file(cache_file)
                return cache_file.read_bytes(), media_type
            except Exception as e:
                logger.debug("Cache-Read miss für %s: %s", cache_file, e)

        # Datei laden und aufbereiten
        file_path = self.resolve_identifier(identifier)
        try:
            with Image.open(file_path) as raw_img:
                img = ImageOps.exif_transpose(raw_img)
                orig_w, orig_h = img.size

                # 1. REGION Zuschneiden
                img = self._apply_region(img, region, orig_w, orig_h)

                # 2. SIZE Skalieren
                img = self._apply_size(img, size)

                # 3. ROTATION & Spiegelung
                img = self._apply_rotation(img, rotation)

                # 4. QUALITY (Farbraum)
                img = self._apply_quality(img, quality)

                # 5. Format-Serialisierung
                buf = io.BytesIO()
                if fmt_clean == "jpg":
                    if img.mode in ("RGBA", "LA", "P"):
                        img = img.convert("RGB")
                    img.save(buf, format="JPEG", quality=85, optimize=True)
                elif fmt_clean == "webp":
                    img.save(buf, format="WEBP", quality=85, method=4)
                elif fmt_clean == "png":
                    img.save(buf, format="PNG", optimize=True)
                elif fmt_clean in ["tif", "tiff"]:
                    img.save(buf, format="TIFF")

                tile_bytes = buf.getvalue()

            # Atomares Schreiben in den Cache
            try:
                sub_dir.mkdir(parents=True, exist_ok=True)
                tmp_file = sub_dir / f"{cache_key}.tmp_{os.getpid()}"
                tmp_file.write_bytes(tile_bytes)
                tmp_file.replace(cache_file)
                self._record_write_and_maybe_prune()
            except Exception as cache_err:
                logger.debug("Fehler beim Cachen der IIIF-Kachel: %s", cache_err)

            return tile_bytes, media_type

        except HTTPException:
            raise
        except Exception as e:
            logger.error("Fehler beim Generieren der IIIF-Kachel: %s", e, exc_info=True)
            raise HTTPException(status_code=500, detail=f"Fehler bei Kachelerstellung: {e}")

    def _apply_region(self, img: Image.Image, region: str, orig_w: int, orig_h: int) -> Image.Image:
        """Schneidet den gewünschten IIIF-Bildausschnitt zu."""
        reg = region.strip().lower()
        if reg in ["full", ""]:
            return img

        if reg == "square":
            dim = min(orig_w, orig_h)
            x1 = (orig_w - dim) // 2
            y1 = (orig_h - dim) // 2
            return img.crop((x1, y1, x1 + dim, y1 + dim))

        if reg.startswith("pct:"):
            parts = [float(p) for p in reg[4:].split(",")]
            if len(parts) != 4:
                raise HTTPException(status_code=400, detail=f"Ungültige pct-Region: {region}")
            x = int(round(parts[0] * orig_w / 100.0))
            y = int(round(parts[1] * orig_h / 100.0))
            w = int(round(parts[2] * orig_w / 100.0))
            h = int(round(parts[3] * orig_h / 100.0))
        else:
            parts = [float(p) for p in reg.split(",")]
            if len(parts) != 4:
                raise HTTPException(status_code=400, detail=f"Ungültige Region: {region}")
            x, y, w, h = int(round(parts[0])), int(round(parts[1])), int(round(parts[2])), int(round(parts[3]))

        if w <= 0 or h <= 0:
            raise HTTPException(status_code=400, detail="Regionsbreite und -höhe müssen positiv sein.")

        x1 = max(0, min(orig_w, x))
        y1 = max(0, min(orig_h, y))
        x2 = max(0, min(orig_w, x + w))
        y2 = max(0, min(orig_h, y + h))

        if x2 <= x1 or y2 <= y1:
            raise HTTPException(status_code=400, detail="Region liegt außerhalb des Bildes.")

        return img.crop((x1, y1, x2, y2))

    def _validate_target_size(self, target_w: int, target_h: int) -> None:
        """Begrenzt die Zielauflösung einer IIIF-Kachel (OOM-/DoS-Schutz)."""
        max_dim = max(1, int(getattr(settings, "IIIF_MAX_RENDER_DIM", 4096)))
        max_pixels = max(1, int(getattr(settings, "IIIF_MAX_RENDER_PIXELS", 16_777_216)))
        if target_w <= 0 or target_h <= 0:
            raise HTTPException(status_code=400, detail="Zielbreite und -höhe müssen positiv sein.")
        if target_w > max_dim or target_h > max_dim:
            raise HTTPException(
                status_code=400,
                detail=f"Angeforderte Zielauflösung ({target_w}x{target_h}) überschreitet das Maximum von {max_dim} px pro Kante.",
            )
        if target_w * target_h > max_pixels:
            raise HTTPException(
                status_code=400,
                detail=f"Angeforderte Zielauflösung ({target_w}x{target_h}) überschreitet die maximale Fläche von {max_pixels} Pixeln.",
            )

    def _apply_size(self, img: Image.Image, size_str: str) -> Image.Image:
        """Skaliert den Ausschnitt nach IIIF Image API 3.0 Spezifikation mit OOM-Schutz."""
        s = size_str.strip().lower()
        if s.startswith("^"):
            s = s[1:]  # Upscaling-Erlaubnis-Präfix

        curr_w, curr_h = img.size
        max_dim = max(1, int(getattr(settings, "IIIF_MAX_RENDER_DIM", 4096)))
        max_pixels = max(1, int(getattr(settings, "IIIF_MAX_RENDER_PIXELS", 16_777_216)))

        if s in ["max", "full", ""]:
            if curr_w > max_dim or curr_h > max_dim or curr_w * curr_h > max_pixels:
                scale = min(
                    max_dim / float(curr_w),
                    max_dim / float(curr_h),
                    (max_pixels / float(curr_w * curr_h)) ** 0.5,
                )
                target_w = max(1, int(curr_w * scale))
                target_h = max(1, int(curr_h * scale))
                return img.resize((target_w, target_h), Image.Resampling.LANCZOS)
            return img

        if s.startswith("pct:"):
            pct = float(s[4:])
            if pct <= 0:
                raise HTTPException(status_code=400, detail="Ungültiger Prozentsatz.")
            target_w = max(1, int(round(curr_w * (pct / 100.0))))
            target_h = max(1, int(round(curr_h * (pct / 100.0))))
            self._validate_target_size(target_w, target_h)
            return img.resize((target_w, target_h), Image.Resampling.LANCZOS)

        if s.endswith(","):
            target_w = int(s[:-1])
            if target_w <= 0:
                raise HTTPException(status_code=400, detail="Ungültige Breite.")
            target_h = max(1, int(round(curr_h * (target_w / curr_w))))
            self._validate_target_size(target_w, target_h)
            return img.resize((target_w, target_h), Image.Resampling.LANCZOS)

        if s.startswith(","):
            target_h = int(s[1:])
            if target_h <= 0:
                raise HTTPException(status_code=400, detail="Ungültige Höhe.")
            target_w = max(1, int(round(curr_w * (target_h / curr_h))))
            self._validate_target_size(target_w, target_h)
            return img.resize((target_w, target_h), Image.Resampling.LANCZOS)

        best_fit = False
        if s.startswith("!"):
            best_fit = True
            s = s[1:]

        if "," in s:
            w_str, h_str = s.split(",")
            req_w, req_h = int(w_str), int(h_str)
            if best_fit:
                # Skaliert so, dass das Bild in (req_w, req_h) hineinpasst
                scale = min(req_w / curr_w, req_h / curr_h)
                target_w = max(1, int(round(curr_w * scale)))
                target_h = max(1, int(round(curr_h * scale)))
            else:
                target_w, target_h = req_w, req_h
            self._validate_target_size(target_w, target_h)
            return img.resize((target_w, target_h), Image.Resampling.LANCZOS)

        return img

    def _apply_rotation(self, img: Image.Image, rotation_str: str) -> Image.Image:
        """Rotiert und spiegelt das Bild nach IIIF-Vorgabe."""
        r = rotation_str.strip()
        mirror = False
        if r.startswith("!"):
            mirror = True
            r = r[1:]

        try:
            deg = float(r)
        except ValueError:
            deg = 0.0

        if mirror:
            img = ImageOps.mirror(img)

        # IIIF definiert Drehung im Uhrzeigersinn (+deg) -> Pillow dreht gegen Uhrzeigersinn (-deg)
        if deg % 360 != 0:
            img = img.rotate(-deg, expand=True)

        return img

    def _apply_quality(self, img: Image.Image, quality_str: str) -> Image.Image:
        """Konvertiert den Farbraum gemäß IIIF-Quality-Parameter."""
        q = quality_str.strip().lower()
        if q in ["default", "color", ""]:
            return img
        if q == "gray":
            return img.convert("L")
        if q == "bitonal":
            return img.convert("1")
        return img

    def _build_canvas(
        self,
        base_url: str,
        manifest_id: str,
        canvas_id_suffix: str,
        canvas_label: str,
        item_identifier: str,
        img_path: Path,
    ) -> Dict[str, Any]:
        """Erzeugt einen konformen IIIF Presentation API 3.0 Canvas mit verknüpftem ImageService3."""
        with Image.open(img_path) as img:
            w, h = img.size
            exif = img.getexif()
            if exif:
                orientation = exif.get(0x0112)
                if orientation in [5, 6, 7, 8]:
                    w, h = h, w

        image_service_url = f"{base_url.rstrip('/')}/api/iiif/{item_identifier}"
        canvas_id = f"{manifest_id}/canvas/{canvas_id_suffix}"
        annotation_page_id = f"{canvas_id}/annotation-page"
        annotation_id = f"{canvas_id}/annotation/image"

        return {
            "id": canvas_id,
            "type": "Canvas",
            "label": {"de": [canvas_label]},
            "height": h,
            "width": w,
            "items": [
                {
                    "id": annotation_page_id,
                    "type": "AnnotationPage",
                    "items": [
                        {
                            "id": annotation_id,
                            "type": "Annotation",
                            "motivation": "painting",
                            "body": {
                                "id": f"{image_service_url}/full/max/0/default.jpg",
                                "type": "Image",
                                "format": "image/jpeg",
                                "height": h,
                                "width": w,
                                "service": [
                                    {
                                        "id": image_service_url,
                                        "type": "ImageService3",
                                        "profile": "level2",
                                    }
                                ],
                            },
                            "target": canvas_id,
                        }
                    ],
                }
            ],
        }

    def get_manifest(self, identifier: str, base_url: str) -> Dict[str, Any]:
        """
        Erzeugt ein standardkonformes IIIF Presentation API 3.0 Manifest.
        Bündelt bei Zweiblatt-Beständen (Recto / Verso) automatisch Vorder-
        und Rückseite als sequenzierte Canvases für Mirador, Universal Viewer & OpenSeadragon.
        """
        from app.services.metadata_db import metadata_db

        file_path = self.resolve_identifier(identifier)
        clean_path_str = str(file_path.resolve())
        meta = metadata_db.get_metadata(clean_path_str) or {}

        title = meta.get("title") or meta.get("file_name") or file_path.name
        signature = meta.get("signature")
        date_val = meta.get("date")
        creator = meta.get("creator")
        description = meta.get("description")
        companion_path_str = meta.get("companion_path")
        sheet_role = (meta.get("sheet_role") or "").lower()

        manifest_id = f"{base_url.rstrip('/')}/api/iiif/{identifier}/manifest.json"

        # Strukturierte Metadaten für Viewer-Sidebar
        metadata_entries = []
        if signature:
            metadata_entries.append({"label": {"de": ["Archivsignatur"]}, "value": {"de": [str(signature)]}})
        if title:
            metadata_entries.append({"label": {"de": ["Titel / Bezeichnung"]}, "value": {"de": [str(title)]}})
        if date_val:
            metadata_entries.append({"label": {"de": ["Datierung"]}, "value": {"de": [str(date_val)]}})
        if creator:
            metadata_entries.append({"label": {"de": ["Fotograf / Urheber"]}, "value": {"de": [str(creator)]}})
        if description:
            metadata_entries.append({"label": {"de": ["Beschreibung"]}, "value": {"de": [str(description)]}})
        if meta.get("persons"):
            p_list = meta["persons"] if isinstance(meta["persons"], list) else [meta["persons"]]
            metadata_entries.append({"label": {"de": ["Dargestellte Personen"]}, "value": {"de": [", ".join(p_list)]}})
        if meta.get("verso_notes"):
            metadata_entries.append({"label": {"de": ["Rückseiten-Notiz (Transkription)"]}, "value": {"de": [str(meta["verso_notes"])]}})
        if meta.get("ocr_text"):
            metadata_entries.append({"label": {"de": ["Volltext (OCR)"]}, "value": {"de": [str(meta["ocr_text"])]}})

        canvases = []

        # Prüfen, ob eine Begleitseite (Recto/Verso) existiert
        companion_file: Optional[Path] = None
        if companion_path_str:
            comp_candidate = Path(companion_path_str)
            if comp_candidate.is_file():
                companion_file = comp_candidate.resolve()

        if companion_file:
            comp_identifier = self.encode_identifier(companion_file)
            if sheet_role == "verso":
                # Primärbild ist Verso -> Companion ist Recto (Canvas 1: Recto, Canvas 2: Verso)
                canvases.append(
                    self._build_canvas(
                        base_url, manifest_id, "p1", "Vorderseite (Recto)", comp_identifier, companion_file
                    )
                )
                canvases.append(
                    self._build_canvas(
                        base_url, manifest_id, "p2", "Rückseite (Verso)", identifier, file_path
                    )
                )
            else:
                # Primärbild ist Recto -> Companion ist Verso (Canvas 1: Recto, Canvas 2: Verso)
                canvases.append(
                    self._build_canvas(
                        base_url, manifest_id, "p1", "Vorderseite (Recto)", identifier, file_path
                    )
                )
                canvases.append(
                    self._build_canvas(
                        base_url, manifest_id, "p2", "Rückseite (Verso)", comp_identifier, companion_file
                    )
                )
        else:
            # Einzelseitiges Dokument
            canvases.append(
                self._build_canvas(
                    base_url, manifest_id, "p1", "Digitalisat", identifier, file_path
                )
            )

        manifest = {
            "@context": "http://iiif.io/api/presentation/3/context.json",
            "id": manifest_id,
            "type": "Manifest",
            "label": {"de": [title]},
            "metadata": metadata_entries,
            "rights": getattr(settings, "IIIF_RIGHTS_URI", "https://rightsstatements.org/vocab/CNE/1.0/"),
            "behavior": ["individuals"],
            "items": canvases,
        }
        if description:
            manifest["summary"] = {"de": [str(description)]}

        return manifest


# Globale Instanz des IIIF-Services
iiif_service = IIIFService()
