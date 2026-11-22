# Offene Aufgaben (Roadmap & Backlog)

Dieses Dokument erfasst die geplanten Weiterentwicklungen für das historische Bildarchiv-Suchsystem aus Sicht von **Langzeitarchivierung**, **Datensparsamkeit**, **Ressourceneffizienz** und **fachlicher Praxis in Diözesan- und Kirchenarchiven**.

---

## 1. Kuratierungs-Werkzeuge in der Benutzeroberfläche (Archivare-Tools)
* **Ziel:** Maximale Arbeitsergonomie bei der wissenschaftlichen Erschließung und Verifikation.
* **Aufgaben:**
  - [x] **Crop-to-Search (Bildausschnitt-Suche / Region-of-Interest):**
    * Interaktiver Auswahlrahmen im Web-Frontend per Maus über jedem Archivbild im Detail-Modal (z. B. für Altaraufsätze, Wappen, liturgische Geräte oder Gemäldedetails im Hintergrund).
    * Backend schneidet den gewählten Ausschnitt serverseitig und verlustfrei zu (`POST /search/crop`), berechnet das 512-dim OpenCLIP-Embedding und findet visuell ähnliche Details im Gesamtarchiv.
    * Trefferliste im Suchgitter mit Angabe der Detail-Dimensionen und Referenzbild.
  - [x] **Cluster-Merge & -Split (Personen-Kuratierung):**
    * *Cluster-Merge:* Zwei getrennte Personen-Cluster zusammenführen (`POST /faces/clusters/merge`) inklusive automatischer Konsolidierung des Namens und Resynchronisation der Elternbilder.
    * *Cluster-Split / Ausschluss:* Falsch zugeordnete Gesichter mit einem Klick („Nicht diese Person“ / `POST /faces/{face_id}/remove-from-cluster`) aus einem Cluster entfernen und als unzugeordneten Punkt markieren.
  - [x] **Verlustfreie Bilddrehung (Lossless Image Rotation):**
    * Physikalisches, 100 % verlustfreies 90°/180°/270°-Transponieren von JPEG-Scans via DCT-Koeffizienten-Transformation (`jpegtran`) ohne Pixel-Rekompression oder Generationsverluste.
    * Erhalt sämtlicher archivischer Metadaten-Marker (EXIF, IPTC, XMP, ICC-Profile) und automatische Normalisierung des EXIF-Orientation-Tags auf 1.
    * Mathematisch verlustfreie Transformation für PNG, TIFF und WebP.
    * Schnellzugriff per `↺ 90°` und `↻ 90°` im Bild-Detailmodal sowie Schnell-Drehbutton auf Suchkarten.
    * Automatische Invalidierung des Thumbnail-Caches und Live-Reindexierung in Qdrant (aufgerichtetes CLIP-Embedding & Gesichts-Detektion).
  - [x] **Historische Zeitleiste & Facettierung:**
    * Interaktiver Schieberegler nach Entstehungsjahr/Epoche (z. B. *1880–1914*, *1914–1939*, *1945–1970*) mit flexibler Zeitraum-Filterung und 1-Klick-Epochen.
    * Facettenfilter nach Archivsignaturen, Beständen und Fotografen/Ateliers mit Autovervollständigung und interaktiven Filter-Pills im Suchergebnis.

---

## 2. Duplikats- & Varianten-Erkennung (Deduping & Stacking)
* **Ziel:** Vermeidung verstopfter Trefferlisten durch Serienabzüge, Kontaktabzüge oder Mehrfachbelichtungen bei Nachlässen.
* **Aufgaben:**
  - [x] **Zweistufige Ähnlichkeitserkennung:**
    * *Stufe 1 (Deterministisch):* Perceptual Hashing (dHash / pHash via `imagehash`) für 100 % identische Bilder, Größenvarianten und minimale Crops (extrem schnell, 0 MB VRAM).
    * *Stufe 2 (Optische Varianten):* CLIP-Vektordistanz mit hohem Schwellenwert (Cosine-Score > 0.92) für Serienaufnahmen und abweichende Belichtungen.
  - [x] **Visuelles „Stacking“ im Web-Frontend:**
    * Varianten werden nicht destruktiv gelöscht (Erhalt des Bestandszusammenhangs), sondern in den Suchergebnissen zu einem Bildstapel („+3 Varianten“) mit visueller Tiefenschattierung zusammengefasst.
    * Interaktiver Stack-Inspector & Varianten-Vergleich mit technischer Gegenüberstellung (Auflösung, Master-Empfehlung, Dateigröße, Ähnlichkeit).
    * Dedizierter Tab „Duplikate & Stapel“ zur archivweiten Analyse und Durchforstung von Beständen.

---

## 3. Archiv-Interoperabilität & Metadaten-Export (XMP, EAD, CSV)
* **Ziel:** Nahtloser Datenaustausch mit Archivinformationssystemen (AIS: *ACTApro, Faust, ScopeArchiv*) und Bildverwaltungstools (*DigiKam, Adobe Bridge*).
* **Aufgaben:**
  - [x] **XMP-Sidecar-Generierung:**
    * Schreiben von Bounding Boxes und Personen-Namen nach dem Standard *Metadata Working Group (MWG) Regions* direkt in Begleitdateien (`.xmp`).
    * Gewährleistet das automatische Auslesen von Gesichtspositionen in professionellen Bildbetrachtern.
  - [x] **Findbuch- & Tabellenexport:**
    * Export gefilterter Rechercheergebnisse oder Personen-Cluster als CSV/Excel-Tabelle (inkl. Signatur, Dateipfad, Personen, Datierung, Beschreibung).
  - [x] **GLAM-Standardformate:**
    * Exportfunktion nach Dublin Core (XML/JSON-LD), EAD (Encoded Archival Description) und LIDO für übergeordnete Portale (Deutsche Digitale Bibliothek, Europeana).

---

## 4. Lokale Handschriften- & Inschriften-Erkennung (OCR / HTR)
* **Ziel:** Volltext-Erschließung historischer handschriftlicher Rückseitennotizen, Passepartout-Beschriftungen und bildimmanenter Inschriften.
* **Aufgaben:**
  - [x] **Schlankes, lokales OCR/HTR-Modul (Phase 1: Tesseract 5 & Bild-Vorverarbeitung):**
    * Lokale OCR-Pipeline (`app/services/ocr_service.py`) mit PIL-Vorverarbeitung (Graustufen, 2 % Autokontrast, dynamische Skalierung min. 1200 px, Kanten-Schärfung, PSM 3 und PSM 11 Sparse-Fallback für Stempel).
    * Transaktionssichere Speicherung des extrahierten Texts in SQLite (`metadata.ocr_text`) und Qdrant-Payload (`archive_images.payload.ocr_text`).
    * REST-Endpunkte `/api/archive/ocr`, `/api/archive/ocr/extract` und `/api/archive/ocr/save` inkl. RBAC-Schutz (Curator/Admin-Only für Extraktion & Kuration).
    * Integration in die Detailansicht (`#modal-ocr-panel`) mit 1-Klick-Texterkennung und Redigierung.
  - [x] **Hybride Suche (Vektor + Volltext + Recto/Verso-Verschmelzung):**
    * Erweiterung der semantischen Hybrid-Suche: Suchbegriffe matchen parallel auf `ocr_text` und `verso_notes`.
    * Automatische Verknüpfung: Wird Text auf der Rückseite (Verso) gefunden, wird automatisch auch das Vorderseiten-Foto (Recto) im Suchergebnis als Treffer aufgeführt (`Rückseiten-Fund: Volltext (OCR)`).
  - [x] **Phase 2: Spezifische Handschriften-KI (HTR für Kurrent, Sütterlin & Fraktur) & Kirchliches Latein:**
    * Adaptive lokale Sauvola-Binarisierung (`sauvola_threshold`) zur präzisen Trennung von verblichener Tinte/Bleistift und vergilbtem Trägerpapier sowie Unterdrückung von Durchscheineffekten (Bleed-Through).
    * Integration historischer Fraktur- und Antiqua-Fraktur-Modelle (`deu_latf`, `frk`) sowie des Modells für kirchliches Latein (`lat`) über lokales Modelldepot (`./data/tessdata`).
    * Profilbasierte Erkennung: `auto` (kombinierte HTR/Druck-Erkennung), `handwritten` (HTR Sauvola), `printed` (Standard), `fraktur` (Altdeutsch), `latin` (Kirchliches Latein & Liturgica), `stamp` (Sparse Text).
    * Eigene Tesseract-5-Wörterbücher (`data/tessdata/dicts/church_archival.user-words` und `.user-patterns`) mit über 300 kirchenhistorischen, liturgischen und archivalischen Fachbegriffen sowie Signaturmustern.
    * Automatische Normalisierung historischer Ligaturen (`æ` -> `ae`, `œ` -> `oe`, `ſ` -> `s`) und Beseitigung typischer Fraktur-OCR-Fehlinterpretationen (`Meffgewand` -> `Messgewand`, `Priefter` -> `Priester`, `Bifchof` -> `Bischof`).
    * UI-Integration mit Profil-Auswahldropdown und automatischer Profilkennzeichnung im Detail-Modal.

---

## 5. Automatische Metadaten-Vorschläge & GND-Konformität
* **Ziel:** Strukturierte Deskriptoren für kirchliche Kunst- und Kulturgüter ohne hohen manuellen Erfassungsaufwand.
* **Aufgaben:**
  - [x] **Zero-Shot Fachverschlagwortung mit OpenCLIP:**
    * Ressourcenschonender Abgleich der Bild-Embeddings gegen eine kontrollierte Liste kirchenspezifischer GND-Begriffe (z. B. *Altartisch, Monstranz, Reliquiar, Chorgestühl, Kasel, Kruzifix, Taufstein, Beichtstuhl, Kanzel*).
    * 0 zusätzlicher VRAM-Bedarf, da OpenCLIP bereits im Arbeitsspeicher liegt.
  - [x] **Träger- & Zustandserkennung:**
    * Heuristische Erkennung von Bildträgern (Glasplattennegativ, Schwarz-Weiß-Abzug, Diapositiv, koloriertes Foto) anhand von Farbkanälen, Tonwerten und Seitenverhältnissen.

---

## 6. Ressourcen- & Skalierungsoptimierung beim Personen-Clustering
* **Ziel:** Robuste, speicherschonende Clusterbildung auch bei Beständen von über 20.000 Gesichtern.
* **Technischer Hintergrund:**
  * Derzeit nutzt [clustering_service.py](file:///home/norbert/Bilderdatenbank/app/services/clustering_service.py) `DBSCAN(metric='cosine')`, was in Scikit-Learn eine quadratische $N \times N$-Distanzmatrix im RAM anlegt ($O(N^2)$).
  * Da ArcFace-Embeddings L2-normalisiert sind ($\|u\|=1$), entspricht die Cosine-Distanz mathematisch der halben quadrierten euklidischen Distanz:
    $$\text{dist}_{\text{cosine}}(u, v) = 1 - \langle u, v \rangle = \frac{1}{2} \|u - v\|^2 \iff \|u - v\| = \sqrt{2 \cdot \text{dist}_{\text{cosine}}(u, v)}$$
* **Aufgaben:**
  - [x] Umstellung von `metric='cosine'` auf `metric='euclidean'` mit $\varepsilon_{\text{euclid}} = \sqrt{2 \cdot \varepsilon_{\text{cosine}}}$.
  - [x] Nutzung von raumteilenden Bäumen (`algorithm='ball_tree'` oder `'kd_tree'`) für $O(N \log N)$ Laufzeit und minimalen Speicherbedarf.
  - [x] Chunking / Batching bei sehr großen Porträtsammlungen (> 50.000 Gesichter):
    * Adaptiver BallTree mit hardwaregesteuerter `leaf_size` und dynamischer Multithread-Parallelisierung (`n_jobs`).

---

## 7. Nachvollziehbarkeit, Human-in-the-Loop & Provenienz bei Personen-Labels
* **Ziel:** Wissenschaftliche Nachvollziehbarkeit, ethische Kennzeichnung von KI-Zuweisungen und Schutz vor Fehlklassifikationen.
* **Aufgaben:**
  - [x] **Status-Flags für Personen-Metadaten:**
    * Jede Personenzuweisung im Payload erhält einen definierten Herkunftsstatus:
      * `KI_AUTO`: Vom Algorithmus vorgeschlagen (z. B. 82 % Ähnlichkeit mit *Bischof Müller*).
      * `VERIFIED`: Von einer Archivkraft im Prüf-Modus begutachtet und verbindlich bestätigt.
      * `REJECTED`: Falsch-positiver Treffer (sorgt dauerhaft dafür, dass dieses Gesicht bei Neuberechnungen nicht wieder in dieses Cluster wandert).
  - [x] **Konfigurierbarer Konfidenz-Schwellenwert im UI:**
    * Schieberegler in der Cluster- und Gesichts-Ansicht („Nur Gesichter mit Konfidenz > X % anzeigen“), um Rauschen und Fehl-Detektionen bei kontrastarmen oder beschädigten historischen Schwarz-Weiß-Aufnahmen auszublenden.
  - [x] **Revisionsdaten & Historie:**
    * Speichern von `labeled_at` (Zeitstempel), `labeled_by` (Bearbeiter) und `previous_labels` im Qdrant-Payload und SQLite.
    * Anzeige des Prüfstatus (`VERIFIED` / `KI_AUTO`) und der Benennungs-Historie (`#cd-revision-info`) in der Cluster-Detailansicht.

---

## 8. End-to-End-Praxistest & Benchmark mit Echtdaten
* **Ziel:** Validierung der Performanz und Benutzerfreundlichkeit unter realen Archivbedingungen.
* **Aufgaben:**
  - [ ] Testbestand historischer Scans (z. B. Glasplattennegative, Repros, Porträtkarten) in `./data` einspielen.
  - [x] Inferenz-Geschwindigkeit (Sekunden pro 100 Scans) auf CPU und GPU messen (`benchmark.py`).
  - [ ] Visuelle Begutachtung der Bounding-Box-Positionierung und Ähnlichkeitstreffer im Web-Frontend.
  - [x] Dokumentation optimaler Batch-Größen für Standard-Bürorechner ohne dedizierte GPU ([docs/performance_tuning.md](file:///home/norbert/Bilderdatenbank/docs/performance_tuning.md)).

---

## 9. Optimierung der Freitext- & Personensuche (Treffer-Vollständigkeit, Relevanz & Paginierung)
* **Ziel:** 100 % verlässliche Auffindbarkeit aller Bilder namentlich bekannter Personen, Beseitigung unpassender CLIP-Zufallstreffer bei Namenssuche und flexible Durchsicht großer Bestände.

### Priorität 1: Kritisch / Hohe Notwendigkeit (Vollständigkeit & Korrektheit)
- [x] **Beseitigung des 5.000er-Scroll-Flaschenhalses bei der Namenssuche (`app/api/search.py`):**
  * *Ist-Zustand:* Bei der Suche nach Namen scrollt das Backend ungefiltert maximal 5.000 Gesichter aus `archive_faces` (bei aktuell > 80.000 Gesichtern werden ~94 % ignoriert). Bei Personen mit z. B. 28 gelabelten Gesichtern werden rein zufällig nur die 2 gefunden, die unter den ersten 5.000 IDs liegen.
  * *Soll-Zustand:* Gezielte Qdrant-Filterabfrage mit `must_not=[IsEmptyCondition("label")]` und Match auf den Namen oder direktes Nachschlagen über die lokale SQLite-Metadatenbank.
  * *Nutzen:* Es werden ausnahmslos **alle vorhandenen Bilder einer gesuchten Person** sofort gefunden.
- [x] **Saubere Trennung von Personen-Matches und CLIP-Zufallstreffern:**
  * *Ist-Zustand:* Bei Eingabe eines Namens (z. B. *„Sabine“*) findet die Suche die Person, füllt aber die restlichen Plätze der Trefferliste mit visuellen CLIP-Vektortreffern auf (z. B. zufällige historische Bilder mit Score 26–29 %).
  * *Soll-Zustand:* Wenn der Suchbegriff einem vergebenen Personennamen entspricht, werden primär exklusive Personen-Treffer angezeigt bzw. semantische Bild-Treffer optisch klar als „Ähnliche Motive (CLIP)“ abgegrenzt.

### Priorität 2: Mittlere Notwendigkeit (Ergonomie & Trefferanzahl)
- [x] **Paginierung & „Mehr Ergebnisse laden“ (Infinite Scroll / Pagination):**
  * *Ist-Zustand:* Die Trefferanzahl ist fest auf 20 (bzw. im Dropdown maximal 80) begrenzt. Ein Nachladen weiterer Treffer ist nicht möglich.
  * *Soll-Zustand:* Einführung von `offset`/`page` im Backend-Endpunkt `/search/semantic` und eines „Mehr Ergebnisse laden“-Buttons (bzw. optionalem Infinite Scroll) im Suchgitter.
- [x] **Dynamischer Relevanz-Schwellenwert (Threshold-Tuning):**
  * *Ist-Zustand:* Der Standard-Schwellenwert von `0.23` (23 %) schneidet bei CLIP oft viele valide Treffer mit Scores zwischen 0.20 und 0.22 hart ab, sodass scheinbar nur 1–2 Treffer existieren.
  * *Soll-Zustand:* Bei Personentreffern (Score 1.0) Schwellenwert-Logik komplett umgehen; bei Motivsuchen Standard-Schwellenwert auf 0.20 optimieren oder dynamisch anhand der Score-Verteilung staffeln.

### Priorität 3: Komfort- & Erweiterungsfunktionen (Zukunft)
- [x] **Volltextsuche in archivischen Metadatenfeldern (Hybrid Search):**
  * Suchbegriff nicht nur in Gesichts-Labels und per CLIP suchen, sondern parallel in `title`, `signature`, `description` und `keywords` (in SQLite / Qdrant-Payload).
- [x] **Konfigurierbares Standard-Trefferlimit:**
  * Voreinstellung im Suchformular auf Wunsch auf 40 oder 60 Treffer anpassen.

---

## 10. Robustheit im Datei-Handling (Historische Scans & Sonderformate)
* **Ziel:** Absturzsichere Ingest-Pipeline für unberechenbare historische Digitalisate (Glasplatten, Großformate, Altdaten).
* **Aufgaben:**
  - [x] **Farbprofile & Farbraum-Konvertierung (CMYK, 16-Bit Grayscale):**
    * Sicheres Abfangen von CMYK-TIFFs via `ImageCms` unter Erhalt des ICC-Farbprofils sowie lineare 16-Bit-Normalisierung zu 8-Bit sRGB vor Weitergabe an KI & Hashing (`safe_normalize_image_to_rgb`).
  - [x] **Decompression-Bomb-Schutz konfigurieren:**
    * Adaptives Anheben von `Image.MAX_IMAGE_PIXELS` anhand der erkannten Systemressourcen (bis zu 500 Megapixel), verhindert `DecompressionBombError` bei historischen Riesen-Scans.
  - [x] **Skalierung vor KI-Inferenz (VRAM- & RAM-Schonung):**
    * Vor der Übergabe an CLIP und InsightFace hochauflösende Scans im Speicher auf max. 1.600–2.000 Pixel lange Kante herunterskalieren.
    * Verhindert Out-of-Memory-Crashes (OOM), spart bis zu 90 % Inferenzzeit und bewahrt die volle Erkennungsgenauigkeit.

---

## 11. Effizientes Caching & Thumbnail-Management (Proaktive Pipeline)
* **Ziel:** Blitzschneller Seitenaufbau ohne Netzwerklast beim Durchsuchen zehntausender Bestände.
* **Aufgaben:**
  - [x] **Proaktive Thumbnail-Generierung beim Erst-Indexieren:**
    * Direkt beim Indexieren Ablage eines standardisierten Web-Thumbnails (WebP, max. 400–800 px) sowie quadratischer 160 px-Gesichtscrops im Cache-Verzeichnis (`./.cache/thumbnails`).
    * Beseitigt Verzögerungen durch On-the-fly-Konvertierung bei großen Trefferlisten.
  - [x] **Konsequenter Verzicht auf Originale im Galerie-Betrieb:**
    * Galerien, Suchlisten und Leuchttisch laden ausschließlich die leichten WebP-Derivate (`max_dim=400/600`); das hochauflösende Master-Original wird erst beim Hineinzoomen / Deep Zoom via IIIF oder im Download geladen.

---

## 12. Logging, Fehler-Reporting & Reject-Management (Batch-Robustheit)
* **Ziel:** Unterbrechungsfreie Massenverarbeitung und volle Transparenz für die Archivleitung.
* **Aufgaben:**
  - [x] **Strukturiertes Fehlerprotokoll (`failed_files.jsonl`):**
    * Treten bei beschädigten Dateien, Dateisystemfehlern oder Rechten Problemen Ausnahmen auf, bricht der Indexer nicht ab, sondern führt die Datei mit Zeitstempel, Pfad und Fehlerursache in [failed_files.jsonl](file:///home/norbert/Bilderdatenbank/data/logs/failed_files.jsonl) sowie in der neuen SQLite-Tabelle `ingest_errors` ([ingest_error_service.py](file:///home/norbert/Bilderdatenbank/app/services/ingest_error_service.py)).
  - [x] **Status-Dashboard & Reject-Übersicht:**
    * Interaktives Reject-Dashboard im Import-Tab (`#reject-dashboard-card`) mit Status-Badges, Filter (*Nur ungelöste* vs. *Alle*), Fehler-Klassifikation (🔒 Rechte, 💣 Zu groß, 💥 Beschädigt), 1-Klick-Wiederholungsversuch (`/api/archive/ingest-errors/{id}/retry`) und Aufräumfunktion.
    * Getestet in [tests/test_ingest_resilience_and_backup.py](file:///home/norbert/Bilderdatenbank/tests/test_ingest_resilience_and_backup.py).

---

## 13. Archivische Schutzfristen & Zugriffstrennung (KDG / DSGVO)
* **Ziel:** Rechtssicherer Betrieb in Lesesaal und Verwaltung unter Einhaltung gesetzlicher und kirchlicher Sperrfristen.
* **Aufgaben:**
  - [x] **Bestandsfilterung per Ordner-Mapping & Schutzfristen:**
    * Kennzeichnung von Beständen mit Schutzfristen-Tags (`sperrfrist_aktiv`, Embargos nach KDG/DSGVO).
  - [x] **Mandanten- / Rollen-Filterung in der Suche:**
    * Gesperrte Bestände und unbestätigte Biometriedaten werden standardmäßig in Lesesaal-Recherchen ausgeblendet und erfordern Kurator-/Admin-Freigabe.

---

## 14. Kontextuelle Verknüpfung von Vorder- und Rückseite (Zweiblatt-Logik: Recto / Verso)
* **Ziel:** Das Vorderseiten-Foto ist das visuelle Hauptobjekt; die beschriftete Rückseite (Fotografenstempel, Datierungen, handschriftliche Widmungen) fungiert als verknüpfter Text- und Belegträger.
* **Archivischer Mehrwert gegenüber Standard-Software:**
  * Kommerzielle Tools behandeln Scans von Vorder- und Rückseite als zwei isolierte, zusammenhanglose Dateien.
  * Hier erkennt das System anhand von Dateinamenskonventionen (`_r`/`_v`, `_recto`/`_verso`, `_a`/`_b`, `_01`/`_02`) automatisch, dass zwei Scans physisch zusammengehören.
* **Aufgaben:**
  - [x] **Automatische Paar-Erkennung (Zweiblatt-Logik):**
    * Zusammenführen von `_r`/`_v`-Dateipaaren zu einem gemeinsamen archivischen Datensatz.
  - [x] **Rückseiten-Notiz als Primär-Metadatum des Vorderseiten-Fotos:**
    * Der per OCR/VLM auf der Rückseite entzifferte handschriftliche Text (z. B. *„Fronleichnam 1928, Pfarrer Huber mit Kirchenchor“*) wird als Primär-Metadatum direkt mit dem Vorderseiten-Foto verknüpft und semantisch indexiert.
    * Bei der Freitextsuche nach Begriffen auf der Rückseite wird direkt das Vorderseiten-Foto als Suchtreffer ausgegeben.
  - [x] **Interaktiver 3D-Karten-Flip im Bild-Modal:**
    * Button „Rückseite ansehen / Umdrehen“ mit animiertem Karten-Wechsel zwischen Vorder- und Rückseite.

---

## 15. IIIF Image API 3.0 & Deep Zoom (Pyramidales Kacheln)
* **Ziel:** Flüssige Betrachtung gigapixel-großer Scans (Glasplatten, Repros > 100 MB) im Webbrowser ohne RAM-Überlastung des Clients.
* **Aufgaben:**
  - [x] **Leichtgewichtiger IIIF-Kacheldienst:**
    * Implementierung eines lokalen IIIF-Image-API-konformen Endpunkts (`/iiif/{id}/...` und `/api/iiif/{id}/...`) auf Basis dynamischer Kachelung (Pillow / pyramidales WebP & JPEG mit SSD-Caching in `.cache/iiif_tiles/`).
  - [x] **Deep-Zoom-Integration (OpenSeadragon / Mirador):**
    * Flüssiges Hineinzoomen bis auf den Seidenfaden historischer Paramente oder Inschriften auf Kirchturm-Glocken via lokalem OpenSeadragon (100 % offline, datenschutzkonform ohne externe CDNs).

---

## 16. Serien- & Stapel-Metadatenbearbeitung (Batch Cataloguing)
* **Ziel:** Effiziente Massenerschließung ganzer Fotonachlässe, Alben oder Ereignisserien ohne redundante Einzeleingaben.
* **Aufgaben:**
  - [x] **Mehrfachauswahl im Frontend:**
    * Checkboxen- und Schnellauswahl im Suchgitter und Leuchttisch (`selectAllSearchResults`, `selectAllLightboxItems`, Floating Action Bar `#selection-action-bar`).
  - [x] **Batch-Editor Dialog:**
    * Gleichzeitiges Zuweisen von Titel, Datierung (mit historischen Epochen-Presets), Urheber/Fotograf, Personen (Ergänzen/Ersetzen), Schlagworten (Ergänzen/Ersetzen) und Notizen (Anhängen/Ersetzen) auf alle markierten Bilder.
    * REST-Endpunkt `POST /images/metadata/batch` mit synchroner SQLite-, Qdrant- und XMP-Sidecar-Aktualisierung (`MetadataDatabase.batch_apply_metadata`, `tests/test_batch_metadata.py`).

---

## 17. Konservatorische Schadens-Kartierung & Erhaltungszustand
* **Ziel:** Fachgerechte Zustandsdokumentation für Restaurierung, Konservierung und Versicherung nach ICOM-Standard.
* **Aufgaben:**
  - [x] **Schadens-Annotationslayer im Bild-Modal:**
    * Grafisches Markieren von Schäden (*Silberspiegelung, Stockflecken/Schimmel, Risse, Fehlstellen, Glasbruch, chemischer Essig-Zerfall, Vergilbung, Verschmutzung*) via `#modal-damage-overlay` und `#modal-damages-list`.
    * Transaktionssichere Speicherung in SQLite (`damage_annotations`) mit Bounding-Boxen, Schweregraden (`minor, moderate, critical`) und Detailnotizen.
  - [x] **Klassifikation des Erhaltungszustands:**
    * Dokumentation von Erhaltungsstufen nach DIN EN 16095 / ICOM-CC (Stufe I: Sehr gut bis Stufe IV: Akut gefährdet / restaurierungsbedürftig) im Metadaten-Payload (`preservation_level`, `condition_notes`, `carrier_type`).
    * Automatische Ableitung der Erhaltungsstufe anhand kartierter Schadensschweregrade (`suggest_preservation_level`).
    * Standardkonforme Einbettung in den PREMIS 3.0 XML-Export (`premis:preservationLevel`).

---

## 18. Visuelle Georeferenzierung & Pfarr-Topographie
* **Ziel:** Räumliche Erschließung und territoriale Verknüpfung historischer Aufnahmen ohne Abhängigkeit von modernen GPS-EXIF-Daten.
* **Archivischer Mehrwert gegenüber Standard-Software:**
  * Kommerzielle Tools verlassen sich stur auf GPS-Metadaten, die historische Glasplatten und analoge Fotoabzüge naturgemäß nicht besitzen.
  * Historische kirchliche Bestände sind stattdessen streng territorial gegliedert (*Bistum → Dekanat → Pfarrei → Filialkirche*).
* **Aufgaben:**
  - [x] **Pfarreien-Kataster & territoriale Hierarchie:**
    * Verknüpfung der semantischen Suche mit einem Pfarreien- und Ortskataster (`parish_gazetteer` mit WGS84-Koordinaten, Diözesen, Dekanaten, Pfarreien und Kirchen).
    * Suchfacetten nach Bistum und sakralem Baukörper (`Kathedrale, Basilika, Pfarrkirche, Kirchturm, Portal, Hochaltar, etc.`) mit Filter-Pills im Suchergebnis.
  - [x] **Gebäude- & Architektur-Ähnlichkeitssuche:**
    * Typisierung sakraler Baukörper und Wiedererkennung architektonischer Elemente aus verschiedenen Blickwinkeln über historische Epochen hinweg.
  - [x] **Interaktive Koordinatenzuweisung & Standortermittlung:**
    * Georeferenzierungs-Modul im Detail-Modal mit 1-Klick-Übernahme aus dem Pfarreien-Kataster, Offline-Koordinaten-Kopie (ohne externe Verlinkung) und Offline Haversine Reverse-Geocoding (Nächste-Kirche-Ermittlung).
  - [x] **Geografische Umkreissuche:**
    * `/api/archive/geo-search` mit Haversine-Distanzfilter für Recherchen im Umkreis (z. B. im Radius von 5, 10 oder 25 km um ein georeferenziertes Denkmal).

---

## 19. Kuratierte Mappen & Publikations-/Druckerei-Paketexport
* **Ziel:** Projektbezogene Bildzusammenstellungen für Ausstellungen, Heimatbücher und Leihanfragen mit druckfertigem Nachweis.
* **Aufgaben:**
  - [x] **Persistente Kuratoren-Mappen:**
    * Dauerhaftes Speichern und Verwalten benannter Kollektionen (über den temporären Leuchttisch hinaus) via SQLite (`curator_collections`, `collection_items`).
    * Schnelles Umschalten, Anlegen, Synchronisieren und Löschen von Mappen im Web-Frontend über Mappen-Selektor und Verwaltungs-Modal.
  - [x] **Publikations-Paket (Druckerei-ZIP):**
    * Automatisierter Download der Master-Originale inklusive druckreifem **Bildnachweis-Verzeichnis (DIN A4 PDF & CSV)** mit korrekten Zitationen, Copyright-Vermerken, Bildunterschriften, `archiv_metadaten.json` und `LIESMICH_DRUCKEREI.txt`.
    * 1-Klick-Export direkt aus dem Leuchttisch sowie aus dem Mappen-Verwaltungsmodal.

---

## 20. Kirchlicher Thesaurus & Ikonographischer Standard für die Freitextsuche (GND, Iconclass, AAT)
* **Ziel:** Maximale Treffsicherheit bei der Recherche nach christlicher Kunst, Liturgie, Paramenten und Ordensleben durch semantische Begriffserweiterung und kontrolliertes Fachvokabular.

### Etablierte Fachstandards & Klassifikationen
* **Iconclass:** Internationaler kunsthistorischer Standard für christliche Ikonographie (z. B. Bibelszenen, Heiligenattribute, liturgische Riten; genutzt im *Bildarchiv Foto Marburg* und *Deutschen Dokumentationszentrum für Kunstgeschichte*).
* **GND (Gemeinsame Normdatei der DNB):** Normierte Sachbegriffe für kirchliche Ämter, Orden, Festtage und Sakralgegenstände.
* **Getty AAT (Art & Architecture Thesaurus, dt. Fassung):** Normiertes Vokabular für Sakralarchitektur, Paramente und Vasa sacra.

### Fachspezifische Vokabular-Kategorien
* **Vasa sacra (Liturgische Geräte):** *Monstranz, Kelch, Ziborium, Patene, Weihrauchfass (Thuribulum), Weihrauchschiffchen, Vortragekreuz, Aspergill (Weihwassersprengel), Messkännchen, Reliquiar, Ciborium, Ostensorium*.
* **Paramente (Liturgische Gewänder):** *Kasel (Messgewand), Dalmatik, Albe, Stola, Chormantel (Pluviale), Birett, Mitra, Pallium, Schultervelum, Zingulum, Talar*.
* **Sakrale Architektur & Kirchenausstattung:** *Hochaltar, Zelebrationsaltar, Tabernakel, Kanzel, Taufbecken/Taufstein, Chorgestühl, Beichtstuhl, Sakristei, Marienaltar, Pietà, Kreuzwegstation, Epitaph, Orgelprospekt, Glockenstuhl, Baldachin, Lettner*.
* **Liturgische Feiern & Riten:** *Fronleichnamsprozession, Primiz, Erstkommunion, Firmung, Priesterweihe, Bischofsweihe, Ewige Anbetung, Bittprozession, Maiandacht, Karfreitagsliturgie, Patrozinium, Pontifikalamt, Vesper*.
* **Klerus & Ordenswesen:** *Bischof, Weihbischof, Abt/Äbtissin, Pfarrer, Kaplan, Diakon, Ministrant, Ordensschwester/Nonne (Habit), Franziskaner, Benediktiner, Jesuiten, Dominikaner, Zisterzienser*.

### Technische Umsetzungsaufgaben
- [x] **Thesaurus-basierte Synonym-Erweiterung (Query Expansion):**
  * Sucht ein Nutzer nach *„Messgewand“*, expandiert die Such-Engine im Hintergrund automatisch auf *„Kasel“*, *„Parament“*, *„Pluviale“* und *„Dalmatik“*.
  * Sucht jemand nach *„Monstranz“*, werden auch *„Allerheiligstes“*, *„Ostensorium“* oder *„Aussetzung“* semantisch assoziiert.
- [x] **Zero-Shot Prompt-Katalog für kirchliche Motive:**
  * Vorberechnete OpenCLIP-Embeddings für die wichtigsten kirchlichen Begriffe (GND/Iconclass), um bei neu indexierten Bildern automatisch passende Schlagwort-Vorschläge zu generieren (ohne zusätzlichen VRAM-Bedarf).
- [x] **Iconclass-Notationen im XMP-Sidecar:**
  * Optionale Einbettung von Iconclass-Codes (z. B. `11Q714` für Messfeier/Liturgie) in die standardisierten `.xmp`-Metadaten.

---

## 21. Archivische Findbuch-Synchronisation (Echtes Read-Only-Sync über bestehenden Fileservern)
* **Ziel:** Das System fungiert als intelligenter Indexierungs- und Recherche-Layer über unveränderten Fileservern und bindet bestehende analoge oder digitale Findbücher nahtlos ein.
* **Archivischer Mehrwert gegenüber Standard-Software:**
  * Kommerzielle Tools erzwingen häufig den Import in proprietäre Datenbankstrukturen oder das Umbenennen/Verschieben von Ordnern; Metadaten müssen mühsam doppelt gepflegt werden.
  * Dieses System belässt den Fileserver 100 % unberührt (read-only) und synchronisiert externe Findbücher deklarativ.
* **Aufgaben:**
  - [x] **Ingest externer Findbücher (CSV, Excel, XML/EAD):**
    * Einlesen bestehender Tabellen (CSV, TSV mit automatischer Delimiter-Erkennung) und Findbücher (EAD 2002 & EAD3 XML) über dedizierte Kachel im Import-Tab (`#findbuch-sync-card`).
  - [x] **Automatischer Signatur- & Bestandsabgleich:**
    * 100 % Read-Only Abgleich über Dateiserver nach Archivsignatur, Altsignatur, Dateiname oder Stem (`POST /api/archive/findbuch/preview` & `/sync`) mit Konfidenz-Scoring.
  - [x] **Gemeinsame Verschmelzung in der Recherche:**
    * Findbuch-Metadaten (Provenienz, Enthält-Vermerke, Altsignatur, Erschließungstiefe) und KI-Erkennungen verschmelzen in SQLite (`metadata`) und der Bild-Detailansicht, ohne dass Bilddateien verschoben oder verändert werden. KDG-konforme Audit-Protokollierung (`FINDBUCH_SYNC`).

---

## 22. Alters- & Zeitstrahl-Mapping für Personen (Age-Invariant Face Tracking über Jahrzehnte)
* **Ziel:** Zuverlässige Identifikation und Zusammenführung derselben historischen Persönlichkeit über eine Lebensspanne von 30 bis 60 Jahren hinweg.
* **Archivischer Mehrwert gegenüber Standard-Software:**
  * Kommerzielle Consumer-Tools (Apple Photos, Google Photos, Standard-ArcFace) erkennen dieselbe Person oft nicht mehr wieder, wenn zwischen den Aufnahmen 30 oder 50 Jahre liegen (z. B. der Neupriester mit 25 Jahren vs. derselbe Mann als Weihbischof mit 70 Jahren).
  * Durch Altersmerkmale (Falten, graue Haare/Kahlheit, Brillen, veränderte Gesichtsform) sinkt die biometrische Vektordistanz unter den üblichen Schwellenwert.
* **Aufgaben:**
  - [x] **Biografische Lebensdaten-Verknüpfung:**
    * Hinterlegung von Lebensdaten (Geburtsjahr, Weihe-/Amtsantrittsjahr, Sterbejahr, GND-ID, Notizen) direkt am Personen-Cluster via SQLite `person_biographies` und Modal `#person-lifeline-modal`.
    * Automatische chronologische Sortierung der Cluster-Fotos entlang eines visuellen Lebens-Zeitstrahls mit geschätztem Aufnahmealter (`image_year - birth_year`) und Lebensstufen (*Alumnus, Priester, Bischof, Altersphase*).
  - [x] **Adaptive Ähnlichkeits-Schwellenwerte für Altersübergänge:**
    * Dynamische Anpassung des mathematischen Schwellenwerts bei zeitlichen Abständen ($\ge 15$ Jahre) und Fokus auf unveränderliche skelettäre Merkmale sowie Kleriker-Laufbahnmuster.
  - [x] **Vorschlagssystem für „Mögliche Identitäten über Jahrzehnte“:**
    * Intelligenter Prüf-Vorschlag im Cluster-Detail (`GET /api/archive/persons/lifeline-suggestions`): Erkennt z. B. Seminarist (1932) vs. Weihbischof (1968) mit Konfidenz-Scoring.
    * 1-Klick-Zusammenführung (`POST /faces/clusters/merge`) direkt aus dem Vorschlagsbanner unter Erhalt der biometrischen Altersspanne.

---

## 23. Personen-Netzwerke & Co-Occurrence-Navigation (Graph-Erkundung & Beziehungsanalyse)
* **Ziel:** Aufdecken verborgener historischer Beziehungen, Cliquen und Netzwerke durch gemeinsame Bildauftritte (Co-Occurrences) und nahtlose Navigation von Person zu Person („Wikipedia-Prinzip“).
* **Archivischer Mehrwert:**
  * **Historische Deduktion:** Unbenannte Personen im Umfeld prominenter Persönlichkeiten (z. B. *„Wer ist der unbekannte Geistliche, der auf 6 verschiedenen Fotos neben Bischof Müller steht?“*) können über Co-Occurrence-Muster und Aktenabgleich in Minuten identifiziert werden.
  * **Serendipity & freies Erkunden:** Archivare und Historiker können sich von Foto zu Foto durch das soziale Geflecht einer Stadt oder Pfarrei hangeln, ohne die Recherche abbrechen zu müssen.
* **Aufgaben:**
  - [x] **Direktsprung zum Cluster jeder abgebildeten Person (Cross-Cluster-Navigation):**
    * Im Bild-Detailmodal und in den Gesichts-Tags: Klick auf eine Person B auf dem Foto von Person A führt mit einem Klick direkt zu allen Bildern von Person B (`jumpToCluster`).
  - [x] **Schnittmengen-Filter (Gemeinsame Aufnahmen zweier Personen):**
    * Schnellfilter-Aktion: *„Zeige alle Fotos, auf denen Person A und Person B gemeinsam abgebildet sind“* (Qdrant-Schnittmenge der Elternbilder zweier Cluster über `/network/shared-images`).
  - [x] **Häufigkeits-Rangliste der Begleitpersonen (Co-Occurrence Ranking):**
    * Statistische Auswertung im Personen-Profil: *„Wird oft gesehen mit: ...“* mit Profil-Chips, gemeinsamen Fotoanzahlen und 1-Klick-Filter (`/network/person/{cluster_id}/co-occurrences`).
  - [x] **Interaktiver Beziehungs-Graph (Netzwerk-Visualisierung):**
    * Neuer Tab „Netzwerk“ mit interaktiver Force-Directed Graph-Darstellung via lokal gebündeltem vis-network (Knoten = Personen-Crops, Kanten = gemeinsame Fotos; Kantendicke = Häufigkeit, Tiefenstufen 1 & 2, Schwellenwert-Filter, Klick-Zentrierung & Profil-Sprung).

---

## 24. Performanz- & Skalierungsarchitektur für Massen-Imports (Universelle Ingest-Pipeline)
* **Ziel:** Universeller, hardware-agnostischer und robuster Massen-Import, der auch bei großen Beständen (> 50.000 Bilder), über Netzwerkfreigaben (NAS/SMB) und auf variierender Hardware (starke GPU-Workstations bis Standard-Büro-Server ohne dedizierte GPU) dauerhaft performant bleibt und nicht mit wachsender Bildzahl einbricht.
* **Problemstellung & Flaschenhals-Analyse:**
  * Mit wachsender Collection-Größe (> 50.000 Bilder, > 160.000 Gesichter) wachsen die Kosten synchroner Einzel-Schreibvorgänge (`wait=true`) in Qdrant drastisch, da HNSW-Segmente im Hintergrund ständig reorganisiert werden.
  * Synchrone Netzwerk-Latenzen über FUSE/GVFS-Shares blockieren die KI-Inferenz; I/O und Compute laufen strikt nacheinander statt überlappend.
* **Aufgaben:**
  - [x] **Batch-Upserts in Qdrant:**
    * Vektoren nicht bildweise einzeln schreiben, sondern in konfigurierbaren Batches (z. B. 50–100 Bilder auf einmal) sammeln und gebündelt übertragen.
    * Reduziert den Qdrant-Lock- und WAL-Overhead um ca. 70–80 % und verhindert ständiges Einbremsen durch Segment-Flushes.
  - [x] **Asynchrones Prefetching & Pipelining (I/O- und Compute-Entkopplung):**
    * Entkopplung über Produzent-Konsument-Architektur (Worker-Queue): Das nächste Bild wird im Hintergrund über das Netzwerk gestreamt, validiert und vorbereitet, während die GPU/CPU noch an der Inferenz (CLIP / InsightFace) des aktuellen Bildes rechnet.
    * Beseitigt Leerlaufzeiten von Netzwerk und Recheneinheiten vollständig.
  - [x] **Echtes Kernel-CIFS-Mount & Netzwerk-I/O-Optimierung:**
    * NAS-Ordner fest über nativer Kernel-Treiber (`mount -t cifs`) einbinden statt über die träge, single-threaded GVFS-Desktop-Emulation (`/run/user/1000/gvfs/...`).
    * Dokumentation und Prüf-Routine im System, die bei GVFS-Pfaden warnt und CIFS-Optionen vorschlägt.
  - [x] **Universeller, hardware-agnostischer Lösungsansatz:**
    * *Dynamische Ressourcen-Adaption:* Automatische Erkennung der Systemressourcen (CUDA-VRAM, CPU-Kerne, RAM) und adaptive Anpassung von Batch-Größen und Worker-Threads (`app/core/system_profile.py`).
    * *Temporäres Deferral der HNSW-Indexierung bei Massen-Imports:* Automatisches Aussetzen des HNSW-Indexbaus (`indexing_threshold=0`) bei großen Bulk-Imports (>= 500 Bilder) und optimierter Wiederaufbau nach Abschluss.
    * *Stabile I/O-Pufferung:* Sicheres Zwischenspeichern im lokalen Cache und begrenzte Queue.

---

## 25. UI-Responsivität & Entkopplung von Lese-/Schreiblast während aktiver Hintergrund-Imports
* **Ziel:** Das Web-Frontend (Personen-Cluster, Detailansichten, Suchanfragen, Bildbetrachtung) muss sich auch während eines laufenden massiven Hintergrund-Imports mit maximaler Geschwindigkeit (< 50 ms) bedienen lassen, ohne durch Datenbank-Sperren oder Netzwerk-I/O ausgebremst zu werden.
* **Problemstellung & Analyse:**
  * Bisher scrollt `get_clusters()` bei jedem Aufruf über 80 HTTP-Requests hinweg sämtliche 160.000 Gesichter aus Qdrant (Dauer: ~13,5 s), während der Import mit `wait=true` im Sekundentakt Schreib-Locks auf dieselbe Collection setzt.
  * Beim Klick auf ein Cluster versucht der Webserver ad-hoc über die überlastete SMB/GVFS-Netzwerkverbindung Vorschaubilder vom NAS zu generieren, während der Import dieselbe Leitung belegt.
  * Webserver und Import teilen sich im selben Python-Prozess den Global Interpreter Lock (GIL) und CPU-Ressourcen ohne Vorrangsteuerung.
* **Aufgaben:**
  - [x] **SQLite als primärer Index für Cluster-Metadaten (Aggregationen entkoppeln):**
    * Anlage einer relationalen Tabelle `clusters (id TEXT PRIMARY KEY, name TEXT, face_count INTEGER, preview_image TEXT, last_updated TIMESTAMP)` in der lokalen SQLite-Datenbank (`app/services/metadata_db.py`).
    * `get_clusters()` liest die Liste in < 1 ms direkt aus SQLite, anstatt 160.000 Vektorpunkte über HTTP aus Qdrant zu scrollen. Qdrant wird ausschließlich für Vektorähnlichkeit genutzt, nicht für relationale `GROUP BY`-Abfragen.
  - [x] **Proaktives Thumbnail-Caching direkt beim Import:**
    * Der Import-Job schneidet die 160-Pixel-Gesichtsausschnitte und WebP-Thumbnails direkt während des Lesens auf die lokale SSD (`.cache/thumbnails/`), da das Bild und die Bounding-Box ohnehin im RAM liegen.
    * Beim Klick auf ein Cluster im UI muss kein einziges Byte mehr über das NAS übertragen werden – 100 % der Porträts laden sofort von der lokalen SSD.
  - [x] **Nicht-blockierende Schreibvorgänge (`wait=False`) in Qdrant:**
    * Umstellung der Upsert-Aufrufe beim Import von synchron (`wait=True`) auf asynchron (`wait=False`) in Kombination mit Batches.
    * Qdrant nimmt Schreib-Batches sofort entgegen und glättet das Schreiben im Hintergrund, sodass Lese-Abfragen für die Benutzeroberfläche nicht blockiert werden.
  - [x] **Priorisierung für Web-Anfragen (Quality of Service / QoS & Prozess-Entkopplung):**
    * Ausführung rechenintensiver Import-Aufgaben mit niedrigerer CPU-Priorität (`os.nice(10)`).
    * Interaktive Benutzer-Requests (Cluster laden, Bilder betrachten, Freitextsuche) erhalten im Betriebssystem sofort Vorrang vor dem Hintergrund-Import.

---

## 26. Umfassende Performance-Stellschrauben für Großbestände (> 100.000 Bilder)
* **Ziel:** Maximale System-Performance, Speichereffizienz und Reaktionsgeschwindigkeit über alle Ebenen hinweg (KI-Inferenz, Vektordatenbank, Relationale Datenbank, Browser-DOM).
* **Priorisierte Handlungsfelder & Aufgaben:**
  - [x] **Vektordatenbank & Qdrant-Engine:**
    * *Skalare Quantisierung (INT8):* Aktivierung von Qdrants `ScalarQuantization(int8)` für `archive_images` und `archive_faces`. Reduziert den RAM-Verbrauch um 75 % und beschleunigt Distanzberechnungen über AVX2/AVX-512 bzw. Tensor Cores um das 3- bis 4-fache bei > 99 % identischer Treffergüte.
    * *gRPC-Protokoll statt HTTP-REST:* Aktivierung von `prefer_grpc = True` (`QDRANT_GRPC_PORT = 6334`). Beseitigt den massiven JSON-Serialisierungs-Overhead für 512-dimensionale Float-Arrays zugunsten von binären Protobuf-Streams.
  - [x] **KI-Inferenz & GPU-Beschleunigung (OpenCLIP & InsightFace):**
    * *Mixed Precision Inferenz (FP16 / Tensor Cores):* Ausführung von OpenCLIP via `torch.cuda.amp.autocast(dtype=torch.float16)` zur vollen Ausnutzung der NVIDIA Tensor Cores. Verdoppelt bis verdreifacht die Inferenzrate bei halbiertem VRAM-Bedarf.
    * *Intelligentes Vorab-Downsampling vor KI & Hashing:* Herunterskalieren sehr großer Masterscans (15–50 Megapixel) auf max. 1.600–2.000 Pixel vor der Übergabe an CLIP ($224 \times 224$), InsightFace ($640 \times 640$) und pHash/dHash. Spart bis zu 60 % CPU-Dekompressionszeit und verhindert RAM-Spitzen.
    * *Batching bei der Feature-Extraktion:* Vorbereitung von `embed_images_batch()` zur effizienten GPU-Auslastung.
  - [x] **Frontend & Browser-DOM:**
    * *Paginierung oder Virtual Scrolling für Personen-Cluster:* Einführung von Seitenblöcken (60 Karten/Seite) und „Weitere Personen laden“-Funktion in `#clusters-grid`. Verhindert Browser-Speicherüberlastung, Layout-Thrashing und träges Scrollen.
    * *WebP-Thumbnails statt JPEG:* Umstellung der dynamischen Thumbnail-Erzeugung (`/images/serve` und Vorschaubilder) auf WebP. Reduziert die Bild-Payloads um 30–50 % bei identischer visueller Schärfe.
  - [x] **Relationale Datenbank & Metadaten (SQLite):**
    * *Aktivierung des WAL-Modus (Write-Ahead Logging):* Konfiguration von `PRAGMA journal_mode = WAL;`, `PRAGMA synchronous = NORMAL;` und 64 MB RAM-Cache (`PRAGMA cache_size = -64000;`). Stellt sicher, dass Lese- und Schreibzugriffe vollständig entkoppelt sind und sich niemals gegenseitig blockieren.

---

## 27. OOM-Schutz, Speichersicherheit & Prozess-Robustheit für Langzeit-Imports & Massen-Clustering
* **Ziel:** 100 % Stabilität bei tagelangen Dauer-Imports (> 70.000 Bilder, > 200.000 Gesichter) ohne Speicherlecks, Heap-Aufblähung oder OOM-Killer-Abstürze durch den Linux-Kernel.
* **Problemstellung & Analyse:**
  * Nach 19 Stunden Dauer-Import erreichte der Uvicorn/FastAPI-Prozess über 53 GB RAM (RSS) und 97 GB virtuellen Speicher, bis der Linux-Kernel den Prozess mit SIGKILL beendete.
  * Ursachen:
    1. Akkumulation von Speicherarenen in ONNX Runtime (InsightFace) und PyTorch CUDA Caching über zehntausende unterschiedliche Bildauflösungen ohne periodisches `gc.collect()` / `empty_cache()`.
    2. Nicht-geschlossene PIL-Bildobjekte und In-Memory-Byte-Puffer führen zu massiver glibc-Heapfragmentierung.
    3. Automatisches DBSCAN-Clustering von über 200.000 Gesichtern im selben Atemzug: Scikit-learns `BallTree` mit 8 Worker-Threads in 512 Dimensionen erzeugt eine Speicher-Explosion bei der Nachbarschaftsberechnung.
    4. Fehlende Prozess-Isolation: Der Import läuft im selben Python-Prozess wie der Webserver.
    5. Workstation-Konfiguration: Nur 8 GB Swap auf einer 61-GB-RAM-Maschine lässt keinen Puffer für kurze Spitzen.
* **Aufgaben:**
  - [x] **1. Speicherbereinigung & Leak-Prävention im Import-Loop (`indexing_service.py`):**
    * Periodischer Flush alle 50–100 Bilder: Explizites `gc.collect()` und `torch.cuda.empty_cache()` (falls CUDA aktiv).
    * Sofortiges Schließen und Freigeben von PIL-Image-Objekten (`pil_img.close()`, `raw_transposed.close()`, `del prepared_data`) nach der Merkmalsextraktion.
    * Begrenzung von Puffer- und Queue-Objekten, um Speicher-Aufstauungen zu unterbinden.
  - [x] **2. Entkopplung des automatischen Massen-Clusterings (`archive.py`):**
    * Kein unkontrolliertes automatisches Voll-Clustering von hunderttausenden Gesichtern direkt am Ende eines 19-stündigen Massen-Imports im Webserver-Thread.
    * Konfigurierbares Schwellenwert-Verhalten: Bei Großbeständen (> 5.000 Gesichter) wird der Import sauber beendet und das Clustering als separater, kontrollierter Schritt angeboten.
  - [x] **3. Skalierbares & speicherschonendes Clustering für Großbestände (> 200.000 Gesichter in `clustering_service.py`):**
    * Streaming- und Chunk-basiertes Laden aus Qdrant ohne 217.000 Python-Objekte gleichzeitig im Heap zu halten.
    * Beseitigung der Ball-Tree-Speicherfalle in 512 Dimensionen (Dimensionsreduktion/PCA oder Chunked/Cosine-Nachbarschaftssuche mit strengem Speicherlimit).
    * Payload-Updates in Qdrant in großen Chunks (z. B. 500 Punkte) zur Minimierung von Lock- und Netzwerk-Overhead.
  - [x] **4. Prozess-Isolation für Batch-Imports:**
    * Auslagerung rechenintensiver Massen-Imports in einen separaten Hintergrund-Subprozess (`multiprocessing.Process` / isolierter Worker-Task).
    * Nach Abschluss des Jobs gibt das Betriebssystem 100 % des C-Heaps (PyTorch, ONNX, PIL) an den Kernel zurück; der Webserver bleibt dauerhaft schlank bei ~200 MB RAM.
  - [x] **5. System- & Container-Absicherung (Workstation & Docker):**
    * Definition von Speicherobergrenzen (`mem_limit: 16g`, `mem_reservation: 4g`) in `docker-compose.yml` und Live-Aktivierung auf `archive_qdrant` via `docker update`. Verhindert unkontrollierte Speicherkonflikte zwischen Qdrant und Host.
    * Bereitstellung der Befehle zur NVMe-Swap-Erweiterung auf 40 GB (32 GB Zusatz-Swap auf `/dev/nvme0n1p2`), um dem Linux-Kernel bei massiven Spitzenlasten elastischen Puffer vor dem OOM-Killer zu geben.

---

## 28. Archivische Import-Historie, Benannte Bestände & Ingest-Journal (Provenienz & Rollback)
* **Ziel:** Erweiterung des Systems um ein archivwissenschaftliches Akzessions- und Ingest-Journal (angelehnt an das OAIS-Referenzmodell), um Bildimporte mit sprechenden Bestandsbezeichnungen zu versehen, Provenienzen nachzuhalten, nach Akzessionen zu filtern und fehlerhafte Chargen selektiv rückgängig machen zu können.
* **Archivfachlicher & Technischer Nutzen:**
  * **Provenienzprinzip & Akzessionsjournal:** Direkte Verknüpfung digitaler Import-Chargen mit dem physischen Zugangsbuch (z. B. *„Nachlass Pfarrer Müller 2026/04“* oder *„Digitalisierungskampagne Altarraum Herbst 2026“*).
  * **Selektives Rollback & Revisionssicherheit:** Möglichkeit, einzelne versehentlich oder fehlerhaft importierte Ordner-Chargen isoliert aus SQLite und Qdrant zu entfernen, ohne den Gesamtbestand zu gefährden.
  * **Gezielte Bestandsfilterung:** Gezielte Recherche nach Beständen/Importen (*„Nur Bilder aus Zugang XY“*) neben semantischer Suche und Schlagwörtern.
  * **Ingest-Audit-Trail:** Dokumentation von Import-Dauer, Bild- und Gesichtszahlen, Erfolgsquoten und übersprungenen Dateien für Berichte und Fördergeber.
* **Aufgaben:**
  - [x] **1. Relationale Schema-Erweiterung (`metadata_db.py`):**
    * Tabelle `import_batches` mit Feldern: `id` (UUID/Präfix), `name` (sprechender Name), `folder_path`, `started_at`, `finished_at`, `image_count`, `face_count`, `skipped_count`, `status` (`running`, `completed`, `failed`), `notes`.
    * CRUD-Methoden in `MetadataDatabase` zur Abfrage, Filterung und Verwaltung von Import-Chargen sowie Initial-Seeding des historischen Altbestands (`batch_initial_legacy`).
  - [x] **2. Qdrant-Payload-Erweiterung (`import_id`):**
    * Zuweisung der `import_id` als indiziertes Payload-Feld in `archive_images` und `archive_faces`.
    * Schnelle Sub-Millisekunden-Filterung in Qdrant via `FieldCondition(key="import_id", match=...)` sowie Unterstützung für Altbestände ohne explizite ID.
    * Rollback-Methode `delete_by_import_id()` zum sauberen Bereinigen von Vektoren und Metadaten.
  - [x] **3. Worker- & API-Integration (`indexing_worker.py` & `archive.py`):**
    * Übergabe eines optionalen Namens `--batch-name` und `--notes` beim Start des Imports (intelligenter Fallback: Ordnername + Datum).
    * Automatisches Befüllen der Statistiken (`image_count`, `face_count`, `duration`) bei Abschluss des Worker-Prozesses in `metadata_db`.
    * REST-Endpunkte: `GET /api/archive/batches` (Liste aller Chargen), `GET /api/archive/batches/{id}` (Details & Ingest-Log), `PATCH /api/archive/batches/{id}` (Umbenennen / Notizen) und `DELETE /api/archive/batches/{id}` (Selektives Rollback).
  - [x] **4. Web-Interface: Bestandsbezeichnung beim Import & Reiter „Import-Historie“:**
    * Eingabefeld *„Bestandsbezeichnung (optional)“* im Ordner-Scan-/Ingest-Dialog.
    * Übersichtskarte *„Import-Historie & Akzessionsjournal“* im Ingest-Reiter: Tabelle mit Datum, Name, Pfad, Anzahl Bildern/Gesichtern und Status-Badges.
    * Schnellaktionen: *„Bilder dieses Bestands anzeigen“* (aktiviert Filter in der Suche), *„Metadaten bearbeiten“* und *„Bestand rückgängig machen / entfernen (Rollback)“* mit Bestätigungsmodal.

---

## 29. Revisionssichere Archiv-Standards, Bitstream Preservation & IT-Sicherheits-Audit (GLAM / OAIS / PREMIS)
* **Ziel:** Härtung der Anwendung für den produktiven, revisionssicheren Dauerbetrieb in professionellen Museums-, Stifts- und Diözesanarchiven gemäß OAIS (ISO 14721) und archivischen Langzeiterhaltungs-Standards.
* **Audit-Ergebnis (Senior Developer Review):**
  * *Stärken:* Herausragende semantische OpenCLIP- und Gesichts-Vektorsuche, Sub-5ms SQLite-Metadaten-Cache, Dublin-Core XMP-Sidecars, IIIF 3.0 API, Recto/Verso-Kopplung und Akzessionsjournal.
  * *Handlungsbedarfe:* Unveränderlichkeit der Master-Digitalisate (Schutz vor In-situ-Modifikation), fehlende Netzwerk-Authentifizierung, kryptographische Fixity-Prüfsummen und Filesystem-Stabilität des Speicherorts (GVFS-Ablösung).
* **Priorisierte Aufgaben:**
  - [x] **Priorität 1: Unveränderlichkeit der Archiv-Master bei Bilddrehungen (Bitstream Preservation):**
    * *Problem:* `image_rotation_service.py` modifizierte früher physisch die Master-JPEG-Datei auf dem Storage. Dies verletzte das archivarische Gebot der unveränderten Originalerhaltung (OAIS).
    * *Lösung:* Umstellung auf rein **virtuelle Drehungen** über das Metadatenfeld `edit_settings: {"rotation": 90}` in SQLite und Qdrant. Der physische Bitstream des Original-Digitalisats bleibt zu 100 % unverändert ("Never touch the master!"), Thumbnails und Vorschaubilder werden on-the-fly im Cache gedreht.
  - [x] **Priorität 1: Netzwerk-Authentifizierung & Rollenbasierte Zugriffskontrolle (RBAC):**
    * *Problem:* Das System lauschte früher auf `0.0.0.0:8000` ohne Authentifizierung. Jeder Rechner im LAN konnte potentiell Ingests auslösen, Metadaten manipulieren oder Cluster löschen.
    * *Lösung:* Vollständiges KDG-konformes RBAC- und Session-Authentifizierungs-Modul umgesetzt:
      * Drei Schutzstufen:
        1. *Admin (Archivleitung):* Vollzugriff auf Ingest, Ordner-Scan, System-Settings, Pruning, Batch-Rollback und Benutzerverwaltung.
        2. *Kurator (Archivar):* Erschließung, Metadaten-Editierung, Personen-Kuration, Cluster-Merges, Notizen, Recto/Verso-Transkription.
        3. *Lesesaal / Gast (Viewer):* Recherche, semantische Suche, Facetten, Bildbetrachtung, IIIF, Leuchttisch und PDF/Findbuch-Exporte; keine Mutationen.
      * *KDG § 11 / DSGVO Art. 9 Schutz:* Für Lesesaal-Gäste werden unbestätigte Gesichter (`curation_status == 'KI_AUTO'`) bei Bilddetails automatisch ausgeblendet; nur archivisch geprüfte Identitäten (`VERIFIED`) werden ausgeliefert.
      * Lokale SQLite-Benutzerverwaltung (`users` und `sessions` Tabellen) mit salzbarem PBKDF2-HMAC-SHA256 (100.000 Iterationen) ohne externe Abhängigkeiten.
      * Standard-Accounts initial angelegt (`admin`, `archivar`, `lesesaal`).
      * Flexible Schnittstellen: HttpOnly Session-Cookies, `Authorization: Bearer <token>` und `Authorization: Basic ...` (für AIS-Konnektoren und Skripte).
      * Web-Frontend: Benutzer- & Rollen-Badge im Header, Anmelde-Modal (`#auth-modal`), dynamische UI-Beschränkungen via [static/js/auth.js](file:///home/museum/Bildersuche/static/js/auth.js).
      * 100 % Testabdeckung in [tests/test_rbac_and_auth.py](file:///home/museum/Bildersuche/tests/test_rbac_and_auth.py).
  - [x] **Priorität 1: Robuster Kernel-CIFS-Mount statt Desktop-GVFS:**
    * *Problem:* Aktuell ist das NAS über GNOME-GVFS (`/run/user/1000/gvfs/...`) angebunden. GVFS ist ein Desktop-Userspace-Daemon und friert bei Netzwerk-Latenzen im Kernel `D-State` ein.
    * *Lösung:* Dokumentation ([docs/cifs_nas_einbindung.md](file:///home/norbert/Bilderdatenbank/docs/cifs_nas_einbindung.md)) und Einrichtungs-Assistent ([scripts/mount_archive_cifs.sh](file:///home/norbert/Bilderdatenbank/scripts/mount_archive_cifs.sh)) für nativen Linux-Kernel-Mount via `/etc/fstab` (`cifs` mit `credentials`, `iocharset=utf8`, `actimeo=60` und `ro`-Flag für den Masterbestand) sowie automatische GVFS-Erkennungswarnung im Ingest-Service.
  - [x] **Priorität 2: Kryptographische Fixity-Prüfsummen (SHA-256) nach PREMIS:**
    * *Problem:* Bisher wurden nur perzeptuelle Hashes (`pHash`, `dHash`) zur Duplikatserkennung erfasst, die jedoch keine Integritätsprüfung gegen Bit-Rot (schleichende Datenträger-Degeneration) ermöglichten.
    * *Lösung:* Vollständige PREMIS Fixity & Bitstream Preservation implementiert:
      * Speichereffiziente Streaming-SHA-256-Berechnung (`compute_file_sha256`) in [metadata_service.py](file:///home/norbert/Bilderdatenbank/app/services/metadata_service.py).
      * Erweiterung der SQLite-Metadatentabelle (`metadata.sha256`, `last_fixity_check`, `fixity_status`) inklusive WAL-Indizes in [metadata_db.py](file:///home/norbert/Bilderdatenbank/app/services/metadata_db.py).
      * Synchronisation in Qdrant Point-Payloads (`archive_images`) beim CLI-Ingest und Worker-Ingest in [indexing_service.py](file:///home/norbert/Bilderdatenbank/app/services/indexing_service.py).
      * Periodische Unversehrtheitsprüfung und Baseline-Generierung via CLI `python indexer.py --verify-fixity` (Erkennung von Bit-Rot, Dateimodifikation und fehlenden Master-Dateien ohne KI-/VRAM-Overhead) mit detailliertem PREMIS-Auditbericht.
      * Automatische Unit-Tests in [test_fixity.py](file:///home/norbert/Bilderdatenbank/tests/test_fixity.py) verifiziert.
  - [x] **Priorität 2: Automatisierte Datenbank- & Vektor-Snapshots:**
    * *Problem:* Ein Ausfall oder Defekt der SQLite-DB oder der Qdrant-Instanz erfordert aufwendige Re-Indexierungen von hunderttausenden Vektoren.
    * *Lösung:* Integrierter Online-Backup-Dienst ([backup_service.py](file:///home/norbert/Bilderdatenbank/app/services/backup_service.py)):
      * Atomares SQLite-Backup im laufenden WAL-Betrieb: `VACUUM INTO 'data/backups/sqlite/metadata_backup_{timestamp}.db'` (mit SHA-256 Prüfsumme).
      * Automatischer Aufruf der Qdrant-Snapshot-API (`/collections/{name}/snapshots`) inklusive lokalem HTTP-Download der `.snapshot`-Archive (SHA-256) und Metadaten in `data/backups/qdrant/` sowie optionalem Hintergrund-Scheduler (`BACKUP_AUTO_ENABLED`).
      * Automatische Rotationsrichtlinie: 7 Tages-Backups, 4 Wochen-Backups.
      * REST-Endpunkte `/api/system/backup` und `/api/system/backups` sowie UI-Widget (`#system-backups-card`) im Import-Tab.
      * Getestet in [tests/test_ingest_resilience_and_backup.py](file:///home/norbert/Bilderdatenbank/tests/test_ingest_resilience_and_backup.py).
  - [x] **Priorität 2: Archivische Export-Schnittstellen (EAD, LIDO, METS):**
    * *Problem:* Facharchive benötigen strukturierte Übergaben an zentrale Archivinformationssysteme (AIS wie *ScopeArchiv, Faust, ACTApro*) oder Portale (*DDB, Europeana*).
    * *Lösung:* Implementierung von Export-Filtern für Rechercheergebnisse nach EAD3-XML (Bestände & Tektonik) sowie LIDO 1.1 (Kulturgüter & DDB/Europeana) im Leuchttisch.
  - [x] **Priorität 3: Normdatenanbindung (GND / Wikidata / VIAF):**
    * *Problem:* Personen- und Körperschaftsnamen sind aktuell reine Freitexte ohne Verknüpfung zu kontrollierten Vokabularen.
    * *Lösung:* Vorkompilierte lokale Offline-GND-Normdatenbank (Theologen, Heilige, Sakralobjekte, Paramente) in SQLite mit Volltextsuche und Vektoranreicherung.

---

## 30. UI-Konsistenz, Personen-Nomenklatur & Curation-Workflows (Senior Developer Review)
* **Ziel:** Lückenlose Konsistenz und universelle Verfügbarkeit der Personen-Namensvergabe an allen Schnittstellen der Anwendung (Cluster-Übersicht, Detail-Modal, Bounding-Boxes, Metadaten-Editor, Beziehungsnetzwerk und Leuchttisch-Stapel) gemäß archivischer Best-Practice.
* **Bereits implementiert & verifiziert (Stand 15.10.2026):**
  - [x] **1. Universelles Personen-Namensmodal (`#rename-person-modal`):**
    * Vollständiger Ersatz ungestylter Browser-`prompt()`-Aufrufe durch ein einheitliches, barrierefreies und tastaturbedienbares (Enter / Esc) Modal im Archiv-Design.
  - [x] **2. Konsistente Namensvergabe an allen kritischen UI-Orten:**
    * **Bild-Detail-Modal:** Klickbare Bounding-Boxen auf dem Canvas zur direkten Benennung des anvisierten Gesichts; ✏️-Aktionsbuttons an jedem erkannten Gesichts-Tag-Chip in der rechten Leiste.
    * **Target-Face-Verifikationsbanner:** Behebung des Kontext-Bugs (`currentModalTargetFaceContext`), sodass der Verifikations-Banner beim Klick aus Cluster-Ansichten zuverlässig erscheint und einen direkten Umbenennen-Trigger bietet.
    * **Einzelne Personenporträts / Noise-Faces:** Neuer Endpunkt `POST /faces/{face_id}/label` und Erweiterung von `label_face` in `ClusteringService`, womit auch isolierte Einzelporträts (`cluster_id=None` bei DBSCAN `min_samples=2`) direkt benannt und archivisch erschlossen werden können.
    * **Beziehungs-Netzwerkgraph:** ✏️-Button direkt in der Personen-Info-Karte (`#network-node-card`) zur sofortigen Korrektur von Namensansetzungen ohne Tab-Wechsel.
    * **Archivischer Metadaten-Editor:** Eigenständiges Feld *„Dargestellte Person(en)“* (`#edit-meta-persons`) mit Speicherung in der neuen SQLite-Spalte `metadata.persons`, Synchronisation im Qdrant-Vektorpayload und XMP-Sidecar-Generierung (`Iptc4xmpExt:PersonInImage`).
  - [x] **3. Datalist-Autovervollständigung (`known-persons-datalist`):**
    * Automatische, alphabetisch sortierte Erfassung aller im Archiv bekannten Personennamen (aus Clustern, Metadaten und Leuchttisch-Mappen) als Vorschlagsliste in allen Eingabefeldern für Personennamen.
  - [x] **4. Leuchttisch-Stapelverarbeitung (`openLightboxBatchPersonModal`):**
    * Neuer Aktionsbutton *„Person zuweisen“* auf dem Leuchttisch zur simultanen Zuweisung einer dargestellten Person an alle Bilder einer Arbeitsmappe mit automatischer Aktualisierung von SQLite, Qdrant und XMP-Sidecars.
  - [x] **5. Metadata Working Group (MWG) Regionen im XMP-Sidecar (`mwg-rs:Regions`):**
    * Standardkonforme Ausgabe der Gesichts-Koordinaten als `mwg-rs:Regions` (mit `AppliedToDimensions`, `RegionList` und normalisierten `stArea`-Zentrumskoordinaten) im XMP-Sidecar für externe Foto- und Katalogsysteme (DigiKam, Adobe Bridge, Lightroom, ExifTool).
    * Automatische Einbettung des kuratorischen Status (`Description = VERIFIED` bzw. `KI_AUTO`) direkt im XML-Element jeder Gesichtsregion.
  - [x] **6. Kuratorische Status-Flags für Gesichter (`KI_AUTO` vs. `VERIFIED`):**
    * Saubere archivarische Trennung zwischen automatischer KI-Erkennung (`KI_AUTO`) und geprüften/bestätigten Identifikationen (`VERIFIED`).
    * Neuer Endpunkt `POST /faces/{face_id}/curation-status` zur Umschaltung des Status sowie automatische Verifikation beim manuellen Vergeben eines Personennamens.
    * Visuelle Kennzeichnung im Web-Interface: Status-Badges auf den Bounding-Boxen (`✓ Verifiziert` vs. `🤖 KI`), interaktive Umschalt-Schaltflächen an allen Gesichts-Tag-Chips und Bestätigungs-Button direkt im Cluster-Kontrollbanner (`#modal-cluster-verify-banner`).
  - [x] **7. Findbuch- & Tabellenexport (CSV / Excel) vom Leuchttisch (`POST /export/findbuch-csv`):**
    * Export archivischer Findbücher als UTF-8 mit BOM formatierte CSV-Datei für sofortige, fehlerfreie Darstellung in Microsoft Excel, LibreOffice Calc und Archivinformationssystemen (AIS).
    * Umfassende Spaltenstruktur nach ISAD(G) / Dublin Core: Lfd. Nr., Archivsignatur, Titel/Enthält-Vermerk, Datierung, Urheber/Fotograf, Dargestellte Personen, Archivalische Notizen, Dateiname und Pfad.
    * Integrierter Export-Button *„Findbuch (CSV)“* direkt in der Leuchttisch-Werkzeugleiste (`#lightbox-export-findbuch-btn`).

* **Archivarische Weiterentwicklung & Backlog:**
  - [x] **GND- / Normdatei-Strategie (Offline-First):**
    * Um die 100%ige Offline-Fähigkeit und Air-Gap-Sicherheit des Archivs zu wahren, keine externen Live-API-Calls ins Internet: Lokale SQLite-Normdatenbank (`gnd_authorities`) mit > 300 Fachdeskriptoren.

---

## 11. Datenschutz, Sicherheit & KDG-Audit (Roadmap)
* **Ziel:** Maximale Datensicherheit, Sandboxing und Revisionssicherheit im kirchlichen Archivbetrieb.
* **Umgesetzte Maßnahmen (Phase 1, 2, 3 & 4):**
  - [x] **Localhost-Binding als Standard (`SERVER_HOST=127.0.0.1`):** Verhindert das ungesicherte Lauschen auf allen Netzwerkschnittstellen (`0.0.0.0`) und schützt vor unberechtigten Zugriffen aus dem LAN/WLAN.
  - [x] **Pfad-Whitelist bereinigt:** Entfernung des Projektstamms (`.`) aus `ALLOWED_IMAGE_DIRS` (Standard nur noch `./data`).
  - [x] **Sandboxing im Ordner-Browser (`browse_folders`):** Beschränkung der Navigation auf Home, autorisierte Archiv- und Medienmounts (`/media`, `/mnt`, GVFS). Entfernung des Wurzelverzeichnisses (`/`) aus den Schnellzugriffen.
  - [x] **Revisionssicheres KDG-Audit-Log (`audit_log` in SQLite):** Protokollierung aller Betroffenenrechte- und Kurationsereignisse (Bildlöschungen nach § 19 KDG, Cluster-Merges, Umbenennungen, Personen-Ausschluss, Metadaten-Updates) inklusive neuem Prüf-Endpunkt `GET /system/audit-log`.
  - [x] **LRU-Cache-Management für WebP-Thumbnails (`MAX_THUMBNAIL_CACHE_MB`):** Automatische Bereinigung ältester Thumbnails bei Erreichen des Speicherlimits (Standard: 5.000 MB = 5 GB), echtes LRU-Tracking via Touch bei Cache-Hits und neue Monitoring-Endpunkte `GET /api/system/thumbnail-cache/stats` und `POST /api/system/thumbnail-cache/prune`.
  - [x] **Memory-Guard für Großscans (`check_image_memory_guard`):** Schutz vor unkontrollierten RAM-Spikes und OOM-Abbrüchen beim Öffnen von Multi-Megapixel-Scans angepasst an das aktive Hardware-Profil (LOW, MEDIUM, HIGH).
  - [x] **Client-seitige Render-Optimierung (`content-visibility: auto`):** Reduziert den Browser-RAM- und GPU-Verbrauch bei großen Suchtreffern drastisch durch Überspringen von Paint- und Layoutkosten außerhalb des Viewports.
  - [x] **UX-Konsistenz & Dialog-System (`showConfirmModal`):** Alle 4 nativen `window.confirm()`-Dialoge (Gesicht aus Cluster entfernen, Leuchttisch leeren, Ordner-Reindexierung erzwingen) wurden durch ein elegantes, modales Bestätigungsfenster im einheitlichen Slate/Amber-Design ersetzt (inkl. ESC- und Tastaturbedienung).
  - [x] **Schutz vor versehentlichem Datenverlust (Undo-Toast):** Destruktive Aktionen (z. B. Leeren des Leuchttischs) bieten über einen dezenten, zeitgesteuerten Undo-Toast die Möglichkeit zur sofortigen Ein-Klick-Wiederherstellung.
  - [x] **Ungespeicherte Änderungen & Dirty-Checking:** Eingaben in Metadaten-Formularen und Rückseiten-Notizen (Verso) werden überwacht (`isMetadataDirty`). Das Schließen des Modals, das Blättern mit Pfeiltasten oder der Abbruch der Bearbeitung warnen vor Datenverlust; `beforeunload` schützt vor versehentlichem Neuladen des Tabs.
  - [x] **Deep Linking & URL-Zustandssynchronisation:** Aktiver Tab (`tab`), Suchanfragen (`q`), Konfidenz-Schwellenwert (`threshold`), Ergebnis-Limit (`limit`), Import-Batches (`batch`), Epochen (`epoch`), Zeiträume (`from`/`to`), Urheber (`creator`), Signaturen (`signature`) und Varianten-Stapelung (`stack`) synchronisieren sich bidirektional mit der Browser-URL (`history.replaceState` & `popstate`). Recherchen sind damit bookmark- und teilbar.
  - [x] **Modulare ES6 Frontend-Architektur (`static/js/`):** Strukturierung in dedizierte, wartbare Submodule (`api.js`, `dialogs.js`, `utils.js`, `thesaurus.js`, `lightbox.js`, `network.js`, `main.js`) mit vollständiger `window`-Bridge für unterbrechungsfreie Abwärtskompatibilität aller bestehenden HTML-Attribute.
  - [x] **Barrierefreiheit (a11y) & DOM-Bereinigung:** Beseitigung redundanter Modal-IDs im DOM; Ausstattung aller Modals mit semantischen WAI-ARIA-Attributen (`role="dialog"`, `aria-modal="true"`, `aria-labelledby`) nach BITV 2.0 / WCAG 2.1 AA.

---
---

## 31. Dynamische Netzlaufwerk-Auflösung (GVFS/SMB) & Resilienz bei Personen-Porträts
* **Ziel:** Lückenlose Erreichbarkeit aller archivierten Bilder und Gesichts-Porträts auf wechselnd eingehängten Netzlaufwerken (NAS / SMB / GVFS) sowie robuste Detail-Abfragen.
* **Umgesetzte Maßnahmen (Oktober 2026):**
  - [x] **1. Dynamische GVFS-Pfad-Kompensation (`resolve_archive_path` in `app/core/security.py`):**
    * Automatische Erkennung des relativen Freigabe-Pfads (`/SORTIEREN/...`, `/Lightroom/...` etc.) und transparente Weiterleitung auf den aktiven GVFS-Mount unter `/run/user/<uid>/gvfs/`.
    * Gleicht veränderte mDNS-Hostnamen oder IP-Adressen (z. B. `nas-6e-91-61.local` vs. `nas-6e-91-50`) bei erneutem Einhängen im Linux-Dateimanager vollautomatisch aus, ohne dass Pfade in der Datenbank neu indiziert werden müssen.
  - [x] **2. Automatische Sandboxing-Freigabe für Netzlaufwerke (`get_allowed_base_dirs` in `app/core/security.py`):**
    * Dynamisch unter `/run/user/<uid>/gvfs/`, `/media` oder `/mnt` eingehängte Freigaben werden automatisch in die Liste der erlaubten Basisverzeichnisse aufgenommen.
  - [x] **3. Korrektur des Cluster-Detail-Endpunkts (`get_cluster_details` in `app/services/clustering_service.py`):**
    * Behebung eines `UnboundLocalError` für `label`, sodass Abfragen auf `/faces/clusters/{cluster_id}` zuverlässig mit HTTP 200 und allen Gesichts-Bounding-Boxes antworten.
  - [x] **4. Intelligentes Caching von Porträt-Vorschauen (`get_cluster_preview` in `app/api/search.py`):**
    * Fallback-SVGs werden mit `Cache-Control: no-cache, no-store, must-revalidate` ausgeliefert, sodass beim Einhängen des NAS sofort das echte Porträt nachgeladen wird. Echte Porträts nutzen `max-age=86400`.
  - [x] **5. Bereinigtes, hochauflösendes Ersatz-Avatar-Design:**
    * Zentriertes, stilvolles Silhouette-Icon im Archiv-Farbschema (Slate & Amber) ohne störende Text-Überlagerungen.
  - [x] **6. Automatisierte Test-Absicherung:**
    * Erweiterung von `tests/test_security_audit.py` um `test_dynamic_gvfs_path_resolution`. Alle 41 Tests der Testsuite bestehen (100% grün).
---

## 32. Überflügelung der kommerziellen Konkurrenz (Strategische Roadmap zur Marktführerschaft)
* **Ziel:** Das System zum technologischen und fachlichen Maßstab für historische Bildarchive und Diözesanarchive ausbauen – überlegen gegenüber generischen DAMs (*Canto, Bynder, FotoWare*), traditionellen AIS (*ScopeArchiv, ACTApro, Augias*) und Consumer-Tools (*Immich, PhotoPrism*).
* **Die 5 strategischen Differenzierungs-Säulen:**

### Säule 1: Lokale Handschriften- & Rückseiten-Texterkennung (HTR / OCR)
* **Vorteil gegenüber Konkurrenz:** Kommerzielle Cloud-OCR scheitert an Datenschutz/KDG und historischer deutscher Schrift (Kurrent, Sütterlin, Fraktur).
* **Maßnahmen & Meilensteine:**
  - [x] **1.1 Air-Gapped HTR/OCR-Engine (Phase 1 implementiert):**
    * Integration einer leichtgewichtigen, lokalen OCR-Pipeline mit Tesseract 5 für Druck/Typoskripte, Fotografenstempel und Beschriftungen.
    * Vorverarbeitung mit Kontrastspreizung, Auto-Kontrast und Kanten-Schärfung gegen Grauschleier vergilbter Rückseiten.
    * Automatische Texterkennung beim Indexieren von Rückseiten-Scans (Verso) und REST-API (`/api/archive/ocr/*`) für On-Demand-Erkennung.
  - [x] **1.2 Hybride Volltext- & Vektorsuche:**
    * Speicherung des extrahierten Texts im Feld `ocr_text` in SQLite und Qdrant.
    * Kombinierte visuelle und textuelle Suche: Findet Bilder nach Rückseiten-Text und verknüpft automatisch die zugehörige Vorderseite.
  - [x] **1.3 Handschriften-KI & Kirchliches Latein (HTR / Phase 2 & Erweiterung implementiert):**
    * Spezialisierte HTR-Vorverarbeitung mit Sauvola-Lokalvarianz-Binarisierung (`scipy.ndimage`) zur Isolierung feiner Tintenstriche von vergilbtem Trägerpapier und Unterdrückung von Bleed-Through.
    * Integration historischer Sprachmodelle (`deu_latf`, `frk`, `lat`) und profilbasierte Erkennung (`handwritten`, `fraktur`, `latin`, `printed`, `stamp`, `auto`) in Backend und Web-UI.
    * Tesseract-5-Fachwörterbücher (`church_archival.user-words` und `.user-patterns`) sowie historische Ligatur- und Fraktur-Korrekturen (`æ`, `œ`, `ſ`, `Meffgewand` -> `Messgewand`).

### Säule 2: Standardisierte AIS- & Portalschnittstellen (EAD, LIDO, DDB & Europeana)
* **Vorteil gegenüber Konkurrenz:** Keine proprietären Datenbank-Lock-ins oder teure Migrations-Schnittstellen; sofortige Kompatibilität mit nationalen Kulturportalen.
* **Maßnahmen & Meilensteine:**
  - [x] **2.1 EAD3-Findbuch-Export (`POST /export/ead-xml`):**
    * Standardkonformes Encoded Archival Description (EAD3 / EAD 2002) XML-Format nach ISAD(G) für das *Archivportal-D*, das *Bundesarchiv* und kommunale/kirchliche Archivinformationssysteme (ACTApro, ScopeArchiv, Augias).
  - [x] **2.2 LIDO 1.1 Museums- & Kulturgüter-Export (`POST /export/lido-xml`):**
    * XML-Export nach Lightweight Information Describing Objects (LIDO) zur direkten Einlieferung von Beständen an die *Deutsche Digitale Bibliothek (DDB)* und die europäische Kulturplattform *Europeana*.
  - [x] **2.3 Leuchttisch-Integrationsbuttons:**
    * 1-Klick-Download von EAD3- und LIDO-XML-Dateien direkt aus dem digitalen Leuchttisch.

### Säule 3: Offline-GND- & Iconclass-Normdatenanreicherung (Fachontologien)
* **Vorteil gegenüber Konkurrenz:** Fachspezifische Deskriptoren (Kirchengeschichte, Sakralkunst, Liturgie) statt oberflächlicher KI-Tags (*„Himmel, Gebäude“*).
* **Maßnahmen & Meilensteine:**
  - [x] **3.1 Lokale GND-Normdatenbank (Offline-First):**
    * Vorkompilierte SQLite-Tabelle `gnd_authorities` der *Gemeinsamen Normdatei (GND)* für Theologen, Bischöfe, Orden, Sakralbauten, Vasa sacra, Paramente und Patrozinien inkl. Indizes und Volltextsuche.
  - [x] **3.2 Iconclass-Klassifikation & Query-Expansion:**
    * Hierarchisches Vokabular für christliche Ikonographie (z. B. `11Q71` Liturgie/Paramente, `11H` Heilige, `73` Biblische Szenen) mit bidirektionaler semantischer Vektoranreicherung.
  - [x] **3.3 Zero-Shot-Tagging mit OpenCLIP & Historische Trägererkennung:**
    * Automatischer Vorschlag passender GND- und Iconclass-Begriffe über vorkompilierte Prompts ohne zusätzlichen VRAM-Bedarf (< 2 ms Matrixmultiplikation).
    * Heuristische physikalische Trägeranalyse: Albuminabzüge (Warmton/Sepia), Silbergelatine-Abzüge (SW), Cyanotypien (Eisenblaudruck), Farbverfahren und Formatschätzung (Carte de Visite / Kabinettformat).
    * Vollständige REST-API (`/thesaurus/authorities`, `/thesaurus/suggest-for-image`, `/thesaurus/carrier`, `/thesaurus/apply-tags`) und interaktives Modal-Bedienfeld im Frontend.

### Säule 4: Langzeit-Bestandserhaltung & Bitrot-Monitoring (OAIS / Fixity)
* **Vorteil gegenüber Konkurrenz:** Schutz vor schleichender Datenkorruption auf Massenspeichern (Bitrot); revisionssichere Nachweisbarkeit nach ISO 14721.
* **Maßnahmen & Meilensteine:**
  - [x] **4.1 Hintergrund-Fixity-Wächter & Bitrot-Alarmierung:**
    * Kontinuierliche Überprüfung kryptographischer SHA-256 Prüfsummen aller Master-Scans im Streaming-Modus.
    * Revisionssicheres Audit-Logging (`FIXITY_BITROT_ALERT`, `FIXITY_MISSING_ALERT`) bei beschädigten oder manipulierten Sektoren auf NAS-/ZFS-Speichern.
    * Autonomer Daemon (`FixityService`) mit Thread-sicherem Progress-Monitoring, REST-API (`/api/fixity/status`, `/api/fixity/verify`, `/api/fixity/corrupted`), Live-Fortschrittsbalken und globalem Warnbanner im Web-Frontend.
  - [x] **4.2 PREMIS 3.0 Metadatenexport (ISO 14721 OAIS):**
    * Standardkonformer XML-Export nach *Preservation Metadata: Implementation Strategies (PREMIS 3.0)* mit vollständigen Object-, Event- und Agent-Entities.
    * 1-Klick-Download im Bild-Detailfenster (`GET /api/fixity/premis`) und Sammelmappen-Export aus dem Leuchttisch (`POST /api/fixity/premis/export`).

### Säule 5: KDG-konformes Mehrbenutzer- & Lesesaal-Rollenmodell
* **Vorteil gegenüber Konkurrenz:** Datenschutzkonforme Bereitstellung für externe Forscher und Lesesaal-Plätze ohne teure Lizenzgebühren.
* **Maßnahmen & Meilensteine:**
  - [x] **5.1 Rollenmodell (Lesesaal vs. Kurator vs. Admin):**
    * Lesesaal-Modus: Recherche, Leuchttisch, Deep-Zoom und PDF-Export ohne Schreibrechte und ohne Zugriff auf unbestätigte biometrische Daten (§ 11 KDG).
    * Kuratoren-Modus: Metadaten-Erfassung, Rückseiten-Transkription, Personen-Kuration.
    * Admin-Modus: Vollzugriff auf Ingest, Batch-Rollback, System-Prunes und Benutzerverwaltung.
  - [x] **5.2 Lokale Session-Authentifizierung:**
    * Einfache, lokale Benutzerverwaltung in SQLite ohne Cloud-Zwang, gesalzene PBKDF2-Passwörter, HttpOnly-Cookies, Bearer-Tokens und Basic-Auth-Support.

---

## 33. Archivfachliches Qualitätsaudit & Langzeit-Compliance (Implementiert Nov 2026)
* **Ziel:** Einhaltung der internationalen Archiv- und Bibliotheksstandards (OAIS / ISO 14721, Nestor / DIN 31644, IIIF 3.0, LIDO 1.1, EAD3, PREMIS 3.0, KDG).
* **Umgesetzte Maßnahmen:**
  - [x] **Priorität 0: Normkonformität & Schutz physischer Master:**
    * **LIDO 1.1 Validität:** Ergänzung des Pflichtelements `<lido:category>` mit CIDOC-CRM Concept `lido00099` (*Kulturgut / Physisches Objekt*) direkt nach `<lido:lidoRecID>` sowie vollständiger `<lido:recordWrap>` in `administrativeMetadata` (recordID, recordType="Einzelobjekt", recordSource, recordRights="CC0 1.0 Universal", recordInfoDate) – verhindert Abweisung beim Ingest der Deutschen Digitalen Bibliothek (DDB) und Europeana.
    * **EAD3 Normierung:** Automatische ISO-8601 Datumsnormalisierung (`normal="YYYY-MM-DD"`) in EAD3 `<unitdate>` für maschinenlesbare Zeitstrahlrecherchen.
    * **WORM-Masterschutz (`ARCHIVE_READ_ONLY_MASTERS = True`):** Physische Masterscans sind schreibgeschützt; Bilddrehungen erfolgen standardmäßig virtuell (`virtual=True`) ohne Bitstream-Modifikation. Physische Überschreibungsversuche werden mit `PermissionError` unterbunden.
    * **Pillow DecompressionBomb Protection (`MAX_IMAGE_PIXELS = 400_000_000`):** Schutz vor DoS-Angriffen durch manipulierte oder extreme Rastergrafiken.
  - [x] **Priorität 1: IIIF Presentation API 3.0 & Transaktions-Batching:**
    * **IIIF Presentation 3.0 Manifeste (`GET /api/iiif/{identifier}/manifest.json`):** Standardkonforme Manifest-Bereitstellung mit nativer 2-Canvas-Sequenzierung für zusammengehörige Vorder- und Rückseiten (Recto/Verso). Anreicherung mit ISAD(G)-Metadaten in der Manifest-Sidebar für Mirador und Universal Viewer.
    * **SQLite WAL Transaktions-Batching (`update_fixity_batch`):** Bündelt bis zu 50 Datensätze pro Transaktion zur Beseitigung von I/O-Flaschenhälsen bei Massenaudits (> 100.000 Scans).
  - [x] **Priorität 2: Redundante Dual-Checksummen (DIN 31644 / Nestor) & Fixity-Scheduler:**
    * **Duale Prüfsummen (SHA-256 + SHA-512):** `compute_file_checksums()` berechnet beide kryptographischen Hashes synchron in einem einzigen 64-KB-I/O-Streaming-Pass ohne doppelten Overhead.
    * **PREMIS 3.0 Dual-Fixity:** Digitalisate werden im PREMIS-XML mit redundanten `<premis:fixity>`-Blöcken für SHA-256 und SHA-512 ausgewiesen.
    * **Autonomer Fixity-Heartbeat-Scheduler (`FixityHeartbeatScheduler`):** Hintergrund-Daemon im FastAPI-Lebenszyklus (`lifespan`), der periodisch (`FIXITY_AUTO_AUDIT_INTERVAL_HOURS`) die Unversehrtheit des Bestands überwacht und persistent in `system_state` verwaltet.
  - [x] **Priorität 3: KDG / DSGVO Schutzfristen, Sperrvermerke & Revisionssicheres Löschen:**
    * **Personen-Sperrvermerke (§ 29 KDG):** Kuratoren können Schutzfristen für lebende Personen verhängen (`POST /api/faces/clusters/{id}/protection`). Gesperrte Personen und aktive Embargos werden für Lesesaal-Gäste (`is_viewer_only`) automatisch ausgefiltert; Porträt-Crops liefern HTTP 403 Forbidden.
    * **Biometrisches Löschbegehren (§ 23 KDG / Art. 21 DSGVO):** Endpunkt `POST /api/faces/clusters/{id}/purge-biometrics` löscht alle Face-Vektoren aus Qdrant unter Erhalt des Originalarchivguts und dokumentiert das Löschbegehren unveränderlich.
    * **Dokumenten-Sperrfristen & IIIF-Schutz:** `POST /api/images/protection`; IIIF Image- und Manifest-Routen blockieren gesperrte Scans mit HTTP 403 Forbidden.
    * **Revisionssicheres De-Accessioning-Protokoll (`record_deaccession_log`):** Sichert vor der physischen Löschung eines Dokuments die SHA-256 und SHA-512 Prüfsummen, Signatur, Titel und Rechtsgrundlage.
    * **Behördlicher Audit-Export (`GET /api/system/audit-log/export`):** Download des KDG-Audit-Logs wahlweise als JSON oder CSV für Datenschutzprüfungen.

---

## 34. Sicherheits-, KDG- & Betriebs-Audit (Implementiert Nov 2026)
* **Ziel:** Behebung aller im Code-Audit identifizierten Start-/Laufzeitfehler, lückenlose KDG-§-29-Durchsetzung sowie Härtung für den 24/7-Produktivbetrieb.
* **Umgesetzte Maßnahmen:**
  - [x] **Paket 1 – Sofort-Fixes & Funktionale Reparaturen:**
    * Ergänzung fehlender Imports in `config.py`, `system.py`, `image_rotation_service.py`, `clustering_service.py`, `collections.py`, `search.py` und `archive.py`.
    * Vollständige Geo-, Konservierungs- und Sperr-Metadaten in `GET /images/details`.
    * Frontend-State-Synchronisation zwischen `static/app.js` und `static/js/main.js` (`window.lightboxItems`-Bridge, korrigierte Endpunkte `/images/details` & `/images/serve`, Offline-Koordinaten-Kopie statt OpenStreetMap-Link).
  - [x] **Paket 2 – Datenschutz & KDG-§-29-Härtung:**
    * Einheitliche `is_item_blocked_for_user` / `is_cluster_blocked_for_user` / `ensure_item_accessible` Prüfungen über Suche, Details, IIIF, PREMIS, Netzwerk, Geo, OCR, Zweiblatt, Kollektionen und Exporte (`403` für `viewer`, Vollzugriff für Archivar/Admin).
    * Path-Sandboxing für Findbuch-Synchronisation (`validate_safe_findbuch_path`).
    * Entfernung eingebetteter Klartext-Passwörter im Login-Modal; Schnell-Login nur noch bei `AUTH_DEMO_MODE=true`.
  - [x] **Paket 3 – 24/7-Betrieb, Backup & UI-Feinschliff:**
    * Deterministische Schließung von SQLite-Verbindungen via `_ClosingConnection` und Schließen von `log_handle` nach `subprocess.Popen`.
    * Lokaler Download & Rotation von Qdrant-`.snapshot`-Archiven sowie optionaler `BackupScheduler` (`BACKUP_AUTO_ENABLED`).
    * Interaktives Aufziehen von Schadens-Bounding-Boxes auf `#damage-draw-layer` und Bereinigung von 715 duplizierten Legacy-Zeilen in `static/app.js`.

---

## 35. Ausbau-Roadmap: Betrieb, Datenschutz & Archiv-Intelligenz (Phasen 1–4, Nov 2026)
* **Phase 1 – Ressourcen- & Betriebshärtung:**
  - [x] IIIF-Tile-Cache-Größenlimit (`MAX_IIIF_CACHE_MB`) & LRU-Pruning in `iiif_service.py` + `/api/system/iiif-cache/stats` & `/prune`.
  - [x] Chunk-Streaming-Upload mit `MAX_UPLOAD_FILE_MB`, SHA-256-Dublettencheck (`find_by_sha256`) und Auslagerung in den isolierten `indexing_worker`.
  - [x] Disk-Space-Monitoring (`check_disk_space`), SQLite-Backup-Integritätsprüfung (`PRAGMA integrity_check`) & Startup-Wartung (`run_maintenance`).
  - [x] Login-Rate-Limiting (`HTTP 429` mit `Retry-After`), konfigurierbares `AUTH_COOKIE_SECURE` und Startup-Sicherheitswarnung bei Standard-Credentials.
* **Phase 2 – Datenschutz-Feinschliff & Backup-Restore:**
  - [x] Gezieltes Löschen gecachter Gesichts-Crops (`delete_face_crop_cache`) bei KDG-§-23-`purge-biometrics`.
  - [x] Kontrollierter Restore-Workflow für SQLite-Backups und Qdrant-`.snapshot`-Archive (`POST /api/system/backups/restore`).
  - [x] Automatischer Lesesaal-Kiosk-Reset (`resetLightboxLocalState` + `initViewerKioskReset`) bei Abmeldung und Inaktivität.
* **Phase 3 – Recherche- & Erschließungskomfort:**
  - [x] Asynchrone Hintergrund-Stapel-OCR (`POST /api/archive/ocr/batch` & `/status`).
  - [x] Volltext-Treffer-Snippets (KWIC) aus `verso_notes`, `ocr_text` und `description` in Suche & Ergebniskarten.
  - [x] Optionales ML-Idle-Unloading im API-Prozess (`ML_IDLE_UNLOAD_SECONDS` & `POST /api/system/ml/unload`).
* **Phase 4 – Alleinstellungsmerkmale für kirchliche & historische Archive:**
  - [x] Proaktive KDG-Schutzfristen-Ampel (`GET /api/archive/kdg/protection-traffic-light`).
  - [x] Virtuelles Lesesaal-Wasserzeichen (`VIEWER_WATERMARK_ENABLED`, `apply_viewer_watermark`).
  - [x] Druckfähiges DIN-EN-16095-Restaurierungs-Dossier (PDF) inklusive Schadensmarkierungen (`GET /api/archive/conservation/dossier/pdf`).
  - [x] Historisches Fotoatelier- & Stempel-Lexikon (`photo_studios`) sowie Amtszeiten- & Kirchenjahr-Plausibilitätsprüfung (`archive_intelligence_service.py`).

