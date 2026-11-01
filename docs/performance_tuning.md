# Performance-Tuning & Empfohlene Batch-Größen

Dieser Leitfaden dokumentiert die optimalen Parameter und Konfigurationen für den Betrieb des historischen Bildarchiv-Suchsystems auf Standard-Bürorechnern (reiner CPU-Betrieb ohne dedizierte Grafikkarte) sowie auf dedizierten GPU-Workstations.

---

## 1. Hardware-Profile & Richtwerte

| Profil | CPU | RAM | GPU / VRAM | CLIP Batch-Größe | Face-Det Worker | Empfohlene Chunk-Größe |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Profil A: Standard-Büro-PC** | 4-6 Kerne (Intel Core i5 / AMD Ryzen 5) | 16 GB DDR4 | Keine (CPU only) | `8` | `2` Threads | `250` Bilder / Batch |
| **Profil B: Leistungsstarker Archiv-PC** | 8-12 Kerne (Intel Core i7/i9) | 32 GB DDR4/DDR5 | Keine (CPU AVX2/AVX-512) | `16` | `4` Threads | `500` Bilder / Batch |
| **Profil C: GPU-Workstation / Server** | 8-16 Kerne | 32-64 GB | NVIDIA RTX (ab 8 GB VRAM) | `64` | `6` Threads | `2.000` Bilder / Batch |

---

## 2. Optimale Konfiguration für Standard-Bürorechner (CPU-Betrieb)

Standard-Arbeitsplatzrechner in Kirchen- und Diözesanarchiven verfügen in der Regel über keine dedizierte NVIDIA-GPU. Das System wurde daher von Grund auf so optimiert, dass es auch rein auf der CPU mit mathematischen Vektor-Optimierungen (AVX2/FMA) stabil und ressourcenschonend arbeitet:

### 2.1. Ingest & Embedding (`app/core/config.py` oder Umgebungsvariablen)
* **`CLIP_BATCH_SIZE=8`**:
  * Auf der CPU führt eine Batch-Größe von 8 Bildern zu optimaler L1/L2-Cache-Nutzung. Größere Batches (> 16) bringen auf der CPU kaum Durchsatzgewinn, erhöhen jedoch den Spitzen-RAM-Bedarf.
* **`DEVICE=cpu`**:
  * OpenCLIP (`ViT-B-32`) nutzt PyTorch mit Intel MKL / OneDNN, wodurch bis zu 8–15 Bilder pro Sekunde auf modernen Mehrkern-CPUs verarbeitet werden.
* **`FACE_DETECTION_CONFIDENCE=0.65`**:
  * Ein moderater Schwellenwert filtert Bildrauschen auf alten Glasplattennegativen heraus und spart unnötige Embedding-Berechnungen für Bildflecken.

### 2.2. Thumbnail- & Cache-Größen
* **WebP-Thumbnail-Cache (`data/thumbnails/`)**:
  * Standardmäßig 160 px für Gesichts-Crops und 480 px für Suchansichten im Leuchttisch.
  * WebP Quality 80 liefert brillante Bildqualität bei nur 15–25 KB pro Vorschau.
  * Dies entlastet sowohl das Netzlaufwerk als auch den Browser-Speicher bei großen Trefferlisten.

### 2.3. SQLite WAL-Modus (Write-Ahead Logging)
Das System aktiviert beim Start automatisch:
```sql
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
PRAGMA cache_size=-64000; -- 64 MB Arbeitsspeicher-Cache
```
Dadurch können parallele Suchanfragen und Hintergrund-Indexierungen ohne gegenseitige Sperren (Locking) gleichzeitig ausgeführt werden.

---

## 3. Empfehlungen bei sehr großen Beständen (> 20.000 Bilder)

1. **Initialer Erst-Import:**
   * Importieren Sie neue Bestände vorzugsweise in Tranchen von 2.000 bis 5.000 Bildern oder nutzen Sie die Hintergrund-Task-Warteschlange über Nacht.
2. **Cluster-Berechnung:**
   * Durch die Umstellung auf den quadratwurzel-transformierten euklidischen BallTree arbeitet das Clustering selbst bei 50.000 Gesichtern in $O(N \log N)$ und benötigt weniger als 300 MB RAM.
3. **Speicherort:**
   * Halten Sie die Datenbank (`data/db/metadata.db`) und die Vektordatenbank (`data/qdrant/`) stets auf einer lokalen NVMe/SSD, während die Bild-Master-Scans auf dem Netzlaufwerk (NAS) liegen dürfen.
