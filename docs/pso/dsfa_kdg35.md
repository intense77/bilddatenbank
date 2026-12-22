# DSFA-Schwellwertanalyse & Datenschutz-Folgenabschätzung nach § 35 KDG / Art. 35 DSGVO

**Dokument-ID:** PSO-DSFA-2026-01  
**System:** Lokales Bildarchiv-Suchsystem (`Bildersuche`)  
**Version:** 2.0.0  
**Stand:** 22.12.2026  
**Geltungsbereich:** Alle Bestände im internen Archivbetrieb (insb. optionale biometrische Gesichtserkennung)

---

## 1. Schwellwertanalyse (KDG § 35 / Art. 35 DSGVO)

Gemäß § 35 Abs. 1 KDG (analog Art. 35 DSGVO) ist eine Datenschutz-Folgenabschätzung (DSFA) durchzuführen, wenn eine Form der Verarbeitung — insbesondere bei Verwendung neuer Technologien — voraussichtlich ein **hohes Risiko** für die Rechte und Freiheiten natürlicher Personen zur Folge hat.

### Kriterienprüfung (Positivliste / Schwellwertkriterien)

| Kriterium | Betriebsmodus A<br>(`ENABLE_FACE_RECOGNITION=false`, **Standard**) | Betriebsmodus B<br>(`ENABLE_FACE_RECOGNITION=true`, **Opt-in**) |
| :--- | :---: | :---: |
| 1. Systematische Bewertung / Scoring / Profiling | Nein | Nein (nur geometrische Ähnlichkeit, keine Demografie) |
| 2. Automatisierte Entscheidungen mit Rechtswirkung | Nein | Nein (menschliche Kuratierung zwingend) |
| 3. Systematische Überwachung | Nein | Nein (ruhendes Archivmaterial, keine Echtzeit-Kamera) |
| 4. **Besondere Kategorien (§ 11 KDG), insb. biometrische Daten** | **Nein** | **Ja** (512-dim ArcFace-Embeddings) |
| 5. Datenverarbeitung in großem Umfang | Teilweise (Archivbestand) | Teilweise (Porträts/Gruppenfotos) |
| 6. Zusammenführung von Datensätzen | Nein | Nur intern innerhalb des Archivs |
| 7. Daten schutzbedürftiger Betroffener (z. B. Kinder) | Ggf. zufällig auf historischen Fotos | **Ja**, falls jüngere Bestände einbezogen werden |
| 8. Einsatz neuer / innovativer KI-Technologien | Ja (lokales OpenCLIP + OCR) | **Ja** (lokales InsightFace/ArcFace + OpenCLIP) |
| 9. Verhinderung der Ausübung von Rechten | Nein | Nein (Purge- & Sperrfunktionen vorhanden) |

### Ergebnis der Schwellwertanalyse

* **Betriebsmodus A (Standard: `ENABLE_FACE_RECOGNITION=false`):**  
  Es werden **keine biometrischen Daten** erzeugt oder verarbeitet. Die semantische Volltext-/CLIP-Suche läuft vollständig lokal im Air-Gap-Betrieb. **Ergebnis: Kein voraussichtlich hohes Risiko — keine formale DSFA-Pflicht.**
* **Betriebsmodus B (Opt-in: `ENABLE_FACE_RECOGNITION=true`):**  
  Da zwei Schwellwertkriterien erfüllt sind (biometrische Daten nach § 11 KDG + innovative KI-Technologie, potenziell bei jüngeren Beständen lebende Personen inkl. Minderjährige), wird **vorsorglich die nachfolgende vollständige DSFA durchgeführt**. Für ausschließlich historische Altbestände mit ausschließlich verstorbenen Personen ist das KDG nach allgemeiner Auffassung (analog ErwG 27 DSGVO) nicht unmittelbar anwendbar; die Schutzmaßnahmen gelten dennoch analog (KAO).

---

## 2. Systematische Beschreibung der Verarbeitung & Datenflüsse

* **Architektur:** 100 % lokaler On-Premises-/Air-Gap-Betrieb (`AIR_GAP_MODE=true`). Keine Cloud-APIs, keine Drittlandübermittlung, keine externen CDNs.
* **Modell-Pipeline (Betriebsmodus B):** Lokale Inferenz mit InsightFace (`buffalo_l`, RetinaFace + ArcFace 512-dim). Speicherung ausschließlich in der lokal gebundenen Qdrant-Instanz (`127.0.0.1:6333/6334`, abgesichert durch `QDRANT_API_KEY`).
* **Datensparsamkeit:** Es werden **keine** demografischen Attribute (Alter, Geschlecht, Emotion, Ethnie) berechnet oder gespeichert. Keine Klarnamen-Auto-Zuweisung: Jede Benennung eines Clusters erfordert eine manuelle Kuratoren-Bestätigung.
* **Rollenmodell:** Strenge Trennung in `viewer` (Lesesaal), `curator` (Erschließung) und `admin` (IT/Archivleitung). Bei `AUTH_LESESAAL_ANONYMOUS=false` ist ein Login vor jeder Recherche Pflicht.

---

## 3. Notwendigkeit und Verhältnismäßigkeit

* **Zweck & Rechtsgrundlage:** Kirchliches Archivprivileg (§ 29 Abs. 1 KDG / Art. 89 DSGVO) zur wissenschaftlichen und historischen Erschließung großer Fotobestände, bei denen eine rein manuelle Personenzuordnung personell nicht leistbar ist.
* **Mildere Mittel geprüft:** Manuelle Verschlagwortung allein deckt Massenbestände nicht ab. Cloud-KI (Azure/AWS/Google) ist unzulässig und unverhältnismäßig (Drittlandtransfer, Kosten, Verlust der Datenhoheit).
* **Privacy by Design (§ 26 KDG / Art. 25 DSGVO):**
  1. Biometrie ist ab Werk **ausgeschaltet** (`ENABLE_FACE_RECOGNITION=false`).
  2. Bestände mit lebenden Personen (z. B. ab ca. 1980) lassen sich per `--skip-faces` gezielt ausschließen.
  3. Unbestätigte Cluster, biometrische Koordinaten und gesperrte Personen (§ 29 Abs. 2 KDG) sind für `viewer` unsichtbar (HTTP `403`).
  4. `GET/POST /api/search/faces/by-image` ist auf `curator`/`admin` beschränkt (Prüfung vor Modell-Zugriff).
  5. **Punktgenauer Biometrie-Purge (§ 23 KDG):** `POST /api/faces/clusters/{id}/purge-biometrics` löscht alle Vektoren und Vorschaubilder einer Person, ohne das Kulturgut-Original zu zerstören.

---

## 4. Risikobewertung & Bewältigungsmaßnahmen

Bewertungsskala: **1 = gering**, **2 = mittel**, **3 = hoch**, **4 = sehr hoch** (Risiko = Eintrittswahrscheinlichkeit × Schweregrad, Skala 1–16).

| Nr. | Risiko | Brutto (W × S) | Implementierte Gegenmaßnahmen (TOMs) | Netto / Restrisiko (W × S) |
| :--- | :--- | :---: | :--- | :---: |
| **R1** | Unbefugter Zugriff auf biometrische Rohdaten / unbestätigte Cluster im Lesesaal | 3 × 3 = **9 (hoch)** | RBAC-Rollenzwang (`AUTH_LESESAAL_ANONYMOUS=false`), strikte Filterung für `viewer`, HTTP `403` auf gesperrte Personen & `/api/search/faces/by-image`, Kiosk-Reset im Browser. | 1 × 3 = **3 (gering)** |
| **R2** | Fehlzuordnung / Falschbenennung einer lebenden Person | 3 × 2 = **6 (mittel)** | Keine automatische Klarnamen-Vergabe; Pflicht zur manuellen Kuratoren-Prüfung; 1-Klick-Korrektur (`POST /api/faces/{id}/remove-from-cluster`), Cluster-Merge & Audit-Log. | 1 × 2 = **2 (gering)** |
| **R3** | Datenabfluss / Missbrauch durch Netzwerkangriff oder Cloud-Transfer | 2 × 4 = **8 (hoch)** | Air-Gap (`AIR_GAP_MODE=true`), Qdrant nur `127.0.0.1` + `QDRANT_API_KEY`, TLS-Reverse-Proxy, `AUTH_COOKIE_SECURE=true`, PBKDF2 600.000 Runden, HTTP-Security-Header, `defusedxml`, Rate-Limiting (HTTP 429). | 1 × 3 = **3 (gering)** |
| **R4** | Verstoß gegen Widerspruchs- oder Löschrecht (§ 19 / § 23 KDG) | 2 × 3 = **6 (mittel)** | Punktgenauer Biometrie-Purge (`purge-biometrics`), vollständige Datensatzlöschung (`DELETE /api/images/record`), `DEACCESSION`-Protokoll in `audit_log`, 35-Tage-Backup-Rotation. | 1 × 2 = **2 (gering)** |
| **R5** | Veränderung oder Verlust historischer Master-Dateien | 2 × 4 = **8 (hoch)** | `ARCHIVE_READ_ONLY_MASTERS=true`, `ALLOW_PHYSICAL_MASTER_ROTATION=false`, virtuelle Rotation & XMP-Mirror, Dual-Fixity (SHA-256/SHA-512), Fixity-Scheduler, Backups mit `PRAGMA integrity_check`. | 1 × 3 = **3 (gering)** |
| **R6** | Rechtliches/Lizenz-Risiko bei kommerzieller Nutzung von InsightFace-Modellen | 2 × 2 = **4 (gering–mittel)** | InsightFace explizit als optionales Opt-in isoliert (`ENABLE_FACE_RECOGNITION=false`) und in [lizenzen.md](../../lizenzen.md) dokumentiert. | 1 × 2 = **2 (gering)** |

---

## 5. Restrisiko-Bewertung & verbindliche Auflagen

Das **Netto-Restrisiko** liegt in allen Szenarien im **geringen Bereich (≤ 3)**. Ein Betrieb im internen Archivnetz ist unter Einhaltung folgender Auflagen datenschutzrechtlich vertretbar:

1. **Standard-Deaktivierung:** `ENABLE_FACE_RECOGNITION` bleibt `false`, solange keine ausdrückliche Freigabe durch Archivleitung und DDSB für einen konkreten Altbestand vorliegt.
2. **Bestandstrennung:** Jüngere Bestände mit potenziell lebenden Personen (insb. Kinder/Gemeindeveranstaltungen ab ca. 1980) werden grundsätzlich mit `--skip-faces` indexiert.
3. **Zugriffshärtung:** Produktivbetrieb ausschließlich hinter TLS-Reverse-Proxy mit `AUTH_LESESAAL_ANONYMOUS=false` (oder bewusst dokumentiertem Kiosk-Modus), `AUTH_DEMO_MODE=false` und `AUTH_COOKIE_SECURE=true`.
4. **Lizenz-Freigabe (nur Betriebsmodus B):** Vor Aktivierung von InsightFace ist durch die Einrichtung die Vereinbarkeit mit den InsightFace-Lizenzbedingungen (non-commercial research) zu bestätigen (siehe [lizenzen.md](../../lizenzen.md)).
5. **Re-Evaluation:** Eine erneute Prüfung erfolgt bei wesentlichen Funktionsänderungen (z. B. Öffnung ins Internet, Anbindung neuer KI-Modelle oder Aufhebung des Air-Gap-Modus).

---

## 6. Stellungnahme & Freigabe (DDSB / ISB)

| Rolle | Ergebnis / Auflagen | Name & Datum | Unterschrift |
| :--- | :--- | :--- | :--- |
| **Datenschutzbeauftragte(r) (DDSB)** | `[ ] Freigabe Modus A` &nbsp; `[ ] Freigabe Modus A+B` &nbsp; `[ ] Mit Auflagen` | _______________________ | _______________________ |
| **Archivleitung** | Kenntnisnahme & Einhaltung der Bestandstrennung | _______________________ | _______________________ |
