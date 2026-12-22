from typing import Optional
import secrets

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
    from pydantic import Field
except ImportError:
    class BaseSettings:  # type: ignore
        def __init__(self, **kwargs):
            for k, v in self.__class__.__dict__.items():
                if not k.startswith("_") and not callable(v) and not isinstance(v, property):
                    setattr(self, k, getattr(self, k, v))
            for k, v in kwargs.items():
                setattr(self, k, v)

    def SettingsConfigDict(**kwargs):  # type: ignore
        return kwargs

    def Field(default=None, **kwargs):  # type: ignore
        return default


class Settings(BaseSettings):
    """Anwendungs- und Umgebungskonfiguration."""
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    PROJECT_NAME: str = "Historisches Bildarchiv Suchsystem"
    VERSION: str = "2.0.0"
    DEBUG: bool = False

    # Qdrant Vektordatenbank
    QDRANT_HOST: str = "localhost"
    QDRANT_PORT: int = 6333
    QDRANT_GRPC_PORT: int = 6334
    QDRANT_PREFER_GRPC: bool = True
    QDRANT_HTTPS: bool = False
    QDRANT_API_KEY: str | None = None

    # Collections (beide 512-dimensional, Cosine Distance)
    COLLECTION_IMAGES: str = "archive_images"
    COLLECTION_FACES: str = "archive_faces"

    # Vektordimensionen
    CLIP_VECTOR_SIZE: int = 512
    FACE_VECTOR_SIZE: int = 512

    # Hardware Beschleunigung
    DEVICE: str = Field(default="cuda", description="cuda oder cpu")

    # OpenCLIP Konfiguration
    CLIP_MODEL_NAME: str = "ViT-B-32"
    CLIP_PRETRAINED: str = "laion2b_s34b_b79k"

    # Biometrie & Gesichtserkennung (Opt-in nach Art. 9 DSGVO)
    ENABLE_FACE_RECOGNITION: bool = Field(
        default=False,
        description="Aktiviert die biometrische Gesichtserkennung (Opt-in, standardmäßig deaktiviert zur Datensparsamkeit)."
    )

    # InsightFace Konfiguration (wird nur geladen, wenn ENABLE_FACE_RECOGNITION=True)
    INSIGHTFACE_MODEL_NAME: str = "buffalo_l"
    INSIGHTFACE_DET_SIZE: int = 640

    # Automatisches Clustering Schwellenwert (Dank GPU PyTorch FP16 Chunking bis 500.000 Gesichter sicher)
    AUTO_CLUSTER_MAX_FACES: int = Field(
        default=500000,
        description="Maximale Gesichtsanzahl in der Datenbank, bis zu der nach einem Import automatisch geclustert wird. Dank GPU-Beschleunigung auf 500.000 angehoben."
    )

    # Datenverzeichnis für historische Bilder
    ARCHIVE_DATA_DIR: str = "./data"
    ALLOWED_IMAGE_DIRS: list[str] = ["./data"]
    ALLOW_DYNAMIC_MOUNT_DIRS: bool = Field(
        default=False,
        description="Wenn True, werden /media, /mnt und /run/user/<uid>/gvfs automatisch als erlaubte Bildverzeichnisse akzeptiert. Standardmäßig False (strikte Allowlist via ALLOWED_IMAGE_DIRS)."
    )
    THUMBNAIL_CACHE_DIR: str = "./.cache/thumbnails"
    MAX_THUMBNAIL_CACHE_MB: int = Field(
        default=5000,
        description="Maximale Größe des Thumbnail-Caches in Megabyte (Standard: 5.000 MB = 5 GB). Bei Überschreitung greift automatische LRU-Bereinigung."
    )
    MAX_IIIF_CACHE_MB: int = Field(
        default=5000,
        description="Maximale Größe des IIIF-Tile-Caches in Megabyte (Standard: 5.000 MB = 5 GB). Bei Überschreitung greift automatische LRU-Bereinigung."
    )
    IIIF_MAX_RENDER_DIM: int = Field(
        default=4096,
        description="Maximale Kantenlänge (Pixel) einer gerenderten IIIF-Kachel (OOM-Schutz)."
    )
    IIIF_MAX_RENDER_PIXELS: int = Field(
        default=16_777_216,
        description="Maximale Pixelanzahl (Breite x Höhe) einer gerenderten IIIF-Kachel (OOM-Schutz, Standard: 16 MP)."
    )
    IIIF_RIGHTS_URI: str = Field(
        default="https://rightsstatements.org/vocab/CNE/1.0/",
        description="Standard-Rechte-URI (z. B. RightsStatements.org oder Creative Commons) für IIIF info.json und Presentation 3.0 Manifeste."
    )
    MAX_UPLOAD_FILE_MB: int = Field(
        default=250,
        description="Maximale Dateigröße pro Upload-Datei in Megabyte (Schutz vor RAM-/Disk-Erschöpfung)."
    )
    MIN_FREE_DISK_MB: int = Field(
        default=512,
        description="Mindestens erforderlicher freier Speicherplatz in MB für Backups und Health-Warnungen."
    )

    # Schutz archivischer Masterdateien (WORM-Prinzip / "Never touch the master!")
    ARCHIVE_READ_ONLY_MASTERS: bool = Field(
        default=True,
        description="Erzwingt Bitstream Preservation ('Never touch the master!'). Blockiert physische In-Place-Modifikationen der Originalscans und erzwingt virtuelle, non-destruktive Transformationen."
    )
    ALLOW_PHYSICAL_MASTER_ROTATION: bool = Field(
        default=False,
        description="Explizites Admin-Opt-In für physische In-Place-Rotation (virtual=False). Nur wirksam wenn ARCHIVE_READ_ONLY_MASTERS=False."
    )

    # Air-Gap / Offline-Betrieb für lokale KI-Modelle
    AIR_GAP_MODE: bool = Field(
        default=False,
        description="Erzwingt strikten Offline-/Air-Gap-Betrieb (HF_HUB_OFFLINE=1, TRANSFORMERS_OFFLINE=1, keine automatischen Modell-Downloads)."
    )
    CLIP_CACHE_DIR: Optional[str] = Field(
        default=None,
        description="Optionales lokales Cache-Verzeichnis für OpenCLIP-Modelle."
    )
    CLIP_LOCAL_WEIGHTS_PATH: Optional[str] = Field(
        default=None,
        description="Optionaler lokaler Pfad zu OpenCLIP-Gewichtsdateien für Air-Gap-Betrieb."
    )
    INSIGHTFACE_MODEL_ROOT: Optional[str] = Field(
        default=None,
        description="Optionales lokales Wurzelverzeichnis für InsightFace-Modelle."
    )
    MAX_IMAGE_PIXELS: Optional[int] = Field(
        default=400_000_000,
        description="Pillow DecompressionBomb Schwellenwert in Pixeln für hochauflösende Museums- und Reproscans (Standard: 400 Megapixel)."
    )

    # Automatischer Fixity-Heartbeat (OAIS Kontinuierliches Integritäts-Monitoring nach Nestor/DIN 31644)
    FIXITY_AUTO_AUDIT_ENABLED: bool = Field(
        default=False,
        description="Aktiviert den periodischen Fixity-Audit-Hintergrundwächter (z. B. wöchentliche automatische Integritätsprüfung nach Nestor/DIN 31644)."
    )
    FIXITY_AUTO_AUDIT_INTERVAL_HOURS: int = Field(
        default=168,
        description="Intervall für den automatischen Fixity-Hintergrundwächter in Stunden (Standard: 168h = 7 Tage)."
    )

    # Automatische Online-Backups (SQLite WAL + Qdrant-Snapshots)
    BACKUP_AUTO_ENABLED: bool = Field(
        default=False,
        description="Aktiviert den periodischen Hintergrund-Scheduler für automatische SQLite- und Qdrant-Backups."
    )
    BACKUP_AUTO_INTERVAL_HOURS: int = Field(
        default=24,
        description="Intervall für automatische System-Backups in Stunden (Standard: 24h)."
    )
    ML_IDLE_UNLOAD_SECONDS: int = Field(
        default=0,
        description="Entlädt ML-Modelle (OpenCLIP/InsightFace) im API-Prozess nach X Sekunden Inaktivität (0 = deaktiviert)."
    )

    # Server-Binding & Netzwerksicherheit (127.0.0.1 schützt vor unberechtigtem LAN-Zugriff)
    SERVER_HOST: str = Field(default="127.0.0.1", description="Netzwerk-Binding (127.0.0.1 für lokale Datensicherheit, 0.0.0.0 für LAN)")
    SERVER_PORT: int = Field(default=8000, description="Server-Port")

    # Sicherheit & CORS
    CORS_ORIGINS: list[str] = ["http://localhost:8000", "http://127.0.0.1:8000"]
    TRUSTED_PROXY_HOSTS: list[str] = Field(
        default=["127.0.0.1", "::1"],
        description="Liste vertrauenswürdiger Reverse-Proxy-IPs, deren X-Forwarded-Host/-Proto Header akzeptiert werden."
    )

    # KDG-konforme Authentifizierung & Rollenverwaltung (RBAC)
    AUTH_ENABLED: bool = Field(default=True, description="Aktiviert die rollenbasierte Zugriffskontrolle (RBAC)")
    AUTH_SECRET_KEY: str = Field(
        default_factory=lambda: secrets.token_urlsafe(32),
        description="Geheimschlüssel für Sessions/Tokens (für Produktivbetrieb per .env setzen)",
    )
    AUTH_SESSION_EXPIRE_HOURS: int = Field(default=24, description="Gültigkeitsdauer einer Session in Stunden")
    AUTH_LESESAAL_ANONYMOUS: bool = Field(
        default=True,
        description="Erlaubt unauthentifizierten Nutzern den Lesesaal-Modus (Viewer). Bei False ist vor der Recherche ein Login nötig."
    )
    AUTH_DEMO_MODE: bool = Field(
        default=False,
        description="Blendet im Login-Modal Schnell-Login-Buttons für Test-/Schulungszwecke ein.",
    )
    AUTH_COOKIE_SECURE: bool = Field(
        default=False,
        description="Setzt das Secure-Flag am Session-Cookie (im HTTPS-Reverse-Proxy-Betrieb auf True setzen)."
    )
    AUTH_LOGIN_MAX_ATTEMPTS: int = Field(
        default=5,
        description="Maximale fehlgeschlagene Login-Versuche im Zeitfenster vor temporärer Sperre (HTTP 429)."
    )
    AUTH_LOGIN_LOCKOUT_SECONDS: int = Field(
        default=60,
        description="Sperrzeit in Sekunden nach Überschreitung der maximalen fehlgeschlagenen Login-Versuche."
    )
    VIEWER_WATERMARK_ENABLED: bool = Field(
        default=False,
        description="Versieht im Lesesaal-Modus (viewer) ausgelieferte Bilder optional virtuell mit einem Archiv-Wasserzeichen."
    )
    VIEWER_WATERMARK_TEXT: str = Field(
        default="Diözesanarchiv – Nur für Forschungszwecke",
        description="Text für virtuelle Lesesaal-Wasserzeichen."
    )
    AUTH_DEFAULT_ADMIN_USER: str = Field(default="admin", description="Standard-Admin-Benutzername für Initial-Seeding")
    AUTH_DEFAULT_ADMIN_PASSWORD: Optional[str] = Field(
        default=None,
        description="Optionales initiales Admin-Passwort (nur bei leerer Benutzerdatenbank per .env setzen)",
    )
    AUTH_DEFAULT_CURATOR_USER: str = Field(default="archivar", description="Standard-Kurator-Benutzername für Initial-Seeding")
    AUTH_DEFAULT_CURATOR_PASSWORD: Optional[str] = Field(
        default=None,
        description="Optionales initiales Kurator-Passwort (nur bei leerer Benutzerdatenbank per .env setzen)",
    )
    AUTH_DEFAULT_VIEWER_USER: str = Field(default="lesesaal", description="Standard-Lesesaal-Benutzername für Initial-Seeding")
    AUTH_DEFAULT_VIEWER_PASSWORD: Optional[str] = Field(
        default=None,
        description="Optionales initiales Lesesaal-Passwort (nur bei leerer Benutzerdatenbank per .env setzen)",
    )

    # Lokale Texterkennung & Handschriften-KI (OCR / HTR für Rückseiten, Stempel, Kurrent & Fraktur)
    OCR_ENABLED: bool = Field(default=True, description="Aktiviert die lokale OCR-Pipeline (Tesseract 5)")
    OCR_LANGUAGES: str = Field(default="deu+deu_latf+eng", description="Tesseract-Sprachmodelle (z. B. deu, deu+deu_latf+eng)")
    OCR_TESSERACT_CMD: str = Field(default="tesseract", description="Pfad zur Tesseract-Binärdatei")
    OCR_TESSDATA_DIR: Optional[str] = Field(
        default="./data/tessdata",
        description="Verzeichnis für historische Sprachmodelle (z. B. Fraktur, Kurrent). Fallback auf Systempfad."
    )
    OCR_DEFAULT_PROFILE: str = Field(
        default="auto",
        description="Standard-Erkennungsprofil ('auto', 'handwritten', 'printed', 'fraktur')"
    )
    OCR_AUTO_VERSO: bool = Field(
        default=True,
        description="Führt beim Indexieren von Rückseiten (_v, _verso) automatisch OCR durch und verknüpft das Ergebnis mit dem Vorderseiten-Foto"
    )

    @property
    def effective_device(self) -> str:
        """Gibt das tatsächlich verfügbare Device zurück (Fallback auf CPU, falls CUDA nicht verfügbar)."""
        if self.DEVICE.lower().startswith("cuda"):
            try:
                import torch
                if torch.cuda.is_available():
                    return "cuda"
            except ImportError:
                pass
        return "cpu"


settings = Settings()
