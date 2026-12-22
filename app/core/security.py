import os
import re
import json
import logging
from pathlib import Path
from typing import Set, Union
try:
    from fastapi import HTTPException
except ImportError:
    class HTTPException(Exception):  # type: ignore
        def __init__(self, status_code: int = 500, detail: str = ""):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail
from app.core.config import settings

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_EXTENSIONS: Set[str] = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"}


def get_allowed_base_dirs() -> list[Path]:
    """
    Gibt eine Liste aller erlaubten Basisverzeichnisse für Bilddateien zurück.
    Beinhaltet ARCHIVE_DATA_DIR, Verzeichnisse aus ALLOWED_IMAGE_DIRS sowie
    aktiv eingehängte Benutzer- und Systemlaufwerke (GVFS, /media, /mnt).
    """
    allowed_dirs = []
    
    # Primäres Archiv-Verzeichnis
    primary_dir = Path(settings.ARCHIVE_DATA_DIR).resolve()
    allowed_dirs.append(primary_dir)

    # Zusätzliche erlaubte Verzeichnisse
    for d in getattr(settings, "ALLOWED_IMAGE_DIRS", []):
        try:
            p = Path(d).resolve()
            if p not in allowed_dirs:
                allowed_dirs.append(p)
        except Exception:
            continue

    # Dynamisch eingehängte Netzlaufwerke und Wechselmedien nur bei explizitem Opt-In zulassen
    if getattr(settings, "ALLOW_DYNAMIC_MOUNT_DIRS", False):
        try:
            uid = os.getuid()
            for mount_root in [Path(f"/run/user/{uid}/gvfs"), Path("/media"), Path("/mnt")]:
                if mount_root.is_dir():
                    for sub in mount_root.iterdir():
                        if sub.is_dir():
                            r = sub.resolve()
                            if r not in allowed_dirs:
                                allowed_dirs.append(r)
        except Exception:
            pass

    return allowed_dirs


def resolve_archive_path(path_input: Union[str, Path]) -> Path:
    """
    Normalisiert und bereinigt eine Pfadangabe:
    - Entfernt umgebende Anführungszeichen und Whitespaces
    - Normalisiert Windows-Backslashes (z.B. aus SMB/Netzlaufwerken)
    - Löst die Tilde `~` zum Home-Verzeichnis des Nutzers auf
    - Wandelt relative Pfade in absolute Pfade relativ zu ARCHIVE_DATA_DIR um
    - Löst Symlinks und '..' kanonisch auf (.resolve())
    - Dynamische GVFS-Auflösung: Falls ein Netzlaufwerk mit leicht abweichendem
      Servernamen oder IP neu gemountet wurde, wird die Zieldatei im aktiven Mount gefunden.
    """
    if isinstance(path_input, str):
        cleaned = path_input.strip().strip("'\"")
        cleaned = cleaned.replace("\\", "/")
        cleaned = os.path.expanduser(cleaned)
        p = Path(cleaned)
    else:
        p = Path(os.path.expanduser(str(path_input)))

    if not p.is_absolute():
        p = (Path(settings.ARCHIVE_DATA_DIR) / p).resolve()
    else:
        p = p.resolve()

    # Dynamische GVFS-Mount-Kompensation, falls die Datei am gespeicherten Pfad nicht existiert
    if not p.exists():
        p_str = str(p)
        if "/gvfs/" in p_str:
            try:
                uid = os.getuid()
                gvfs_root = Path(f"/run/user/{uid}/gvfs")
                if gvfs_root.is_dir():
                    parts = p.parts
                    if "gvfs" in parts:
                        gvfs_idx = parts.index("gvfs")
                        # parts[gvfs_idx + 1] ist der Mount-Ordner (z.B. smb-share:server=...)
                        # alles danach ist der relative Pfad im Share
                        if len(parts) > gvfs_idx + 2:
                            subpath = Path(*parts[gvfs_idx + 2:])
                            for mount in gvfs_root.iterdir():
                                if mount.is_dir():
                                    candidate = (mount / subpath).resolve()
                                    if candidate.exists():
                                        return candidate
            except Exception:
                pass

    return p


def register_allowed_archive_dir(new_dir: Union[str, Path], persist: bool = True) -> Path:
    """
    Registriert ein externes Archiv-Verzeichnis zur Laufzeit in settings.ALLOWED_IMAGE_DIRS,
    sodass Dateien darin autorisiert und vor Path-Traversal geschützt ausgeliefert werden können.
    Persistiert die Liste optional in der .env-Datei.
    """
    p = resolve_archive_path(new_dir)
    if not p.is_dir():
        raise HTTPException(status_code=400, detail=f"Das angegebene Verzeichnis existiert nicht: {p}")

    p_str = str(p)
    if p_str not in settings.ALLOWED_IMAGE_DIRS:
        settings.ALLOWED_IMAGE_DIRS.append(p_str)

    if persist:
        env_path = Path(".env")
        if env_path.exists():
            try:
                content = env_path.read_text(encoding="utf-8")
                dirs_json = json.dumps(settings.ALLOWED_IMAGE_DIRS)
                if re.search(r"^\s*ALLOWED_IMAGE_DIRS\s*=", content, flags=re.MULTILINE):
                    content = re.sub(
                        r"^\s*ALLOWED_IMAGE_DIRS\s*=.*$",
                        f"ALLOWED_IMAGE_DIRS={dirs_json}",
                        content,
                        flags=re.MULTILINE,
                    )
                else:
                    content += f"\nALLOWED_IMAGE_DIRS={dirs_json}\n"
                env_path.write_text(content, encoding="utf-8")
            except Exception as e:
                logger.warning("Konnte ALLOWED_IMAGE_DIRS nicht in .env sichern: %s", e)

    return p


ALLOWED_FINDBUCH_EXTENSIONS: Set[str] = {".csv", ".tsv", ".txt", ".xml"}


def _validate_safe_path(
    path_input: Union[str, Path],
    allowed_extensions: Set[str],
    not_found_detail: str = "Datei nicht gefunden.",
    ext_detail_prefix: str = "Dateiformat",
) -> Path:
    """
    Validiert einen Dateipfad gegen Path-Traversal und nicht erlaubte Dateitypen:
    1. Wandelt den Pfad in einen absoluten, aufgelösten kanonischen Pfad um (eliminiert '../').
    2. Prüft, ob die Datei existiert und eine reguläre Datei ist.
    3. Prüft, ob die Dateiendung zulässig ist.
    4. Prüft, ob die Datei innerhalb eines der erlaubten Archiv-Verzeichnisse liegt.

    Wirft HTTPException (400, 403 oder 404) bei Verstößen.
    """
    if not path_input:
        raise HTTPException(status_code=400, detail="Kein Dateipfad angegeben.")

    try:
        candidate_path = resolve_archive_path(path_input)
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Ungültiger Dateipfad: {e}")

    # Prüfung 1: Sandboxing (Verzeichnisgrenzen) VOR Existenzprüfung (verhindert Existenz-Orakel)
    allowed_dirs = get_allowed_base_dirs()
    is_allowed = False
    for base_dir in allowed_dirs:
        try:
            # candidate_path.is_relative_to(base_dir) in Python >= 3.9
            if candidate_path == base_dir or candidate_path.is_relative_to(base_dir):
                is_allowed = True
                break
        except AttributeError:
            # Fallback für ältere APIs
            try:
                candidate_path.relative_to(base_dir)
                is_allowed = True
                break
            except ValueError:
                continue

    if not is_allowed:
        raise HTTPException(
            status_code=403,
            detail="Zugriff verweigert: Der angeforderte Pfad liegt außerhalb der autorisierten Archivverzeichnisse.",
        )

    # Prüfung 2: Existenz
    if not candidate_path.is_file():
        raise HTTPException(status_code=404, detail=not_found_detail)

    # Prüfung 3: Erlaubtes Dateiformat
    if candidate_path.suffix.lower() not in allowed_extensions:
        raise HTTPException(
            status_code=403,
            detail=f"{ext_detail_prefix} '{candidate_path.suffix}' ist aus Sicherheitsgründen nicht zugelassen.",
        )

    return candidate_path


def validate_safe_image_path(path_input: Union[str, Path]) -> Path:
    """Validiert einen Bild-Dateipfad gegen Path-Traversal und unzulässige Formate."""
    return _validate_safe_path(
        path_input=path_input,
        allowed_extensions=ALLOWED_IMAGE_EXTENSIONS,
        not_found_detail="Bilddatei nicht gefunden.",
        ext_detail_prefix="Dateiformat",
    )


def validate_safe_findbuch_path(path_input: Union[str, Path]) -> Path:
    """Validiert einen Findbuch-Dateipfad (.csv, .tsv, .txt, .xml) gegen Path-Traversal."""
    return _validate_safe_path(
        path_input=path_input,
        allowed_extensions=ALLOWED_FINDBUCH_EXTENSIONS,
        not_found_detail=f"Findbuch-Datei '{path_input}' nicht gefunden.",
        ext_detail_prefix="Findbuch-Dateiformat",
    )
