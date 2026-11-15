/**
 * Findbuch-Synchronisation & Pfarreien-Kataster / Georeferenzierung (Phase 3)
 * - Findbuch-Sync (100% Read-Only, CSV/TSV/EAD3)
 * - Pfarreien-Kataster (Bistum -> Dekanat -> Pfarrei -> Kirche)
 * - Koordinatenverortung (WGS84) & Offline Reverse-Geocoding
 */

import { escapeHtml } from './utils.js';
import { showToast } from './dialogs.js';

let selectedFindbuchFile = null;
let currentFindbuchPreviewData = null;
let parishGazetteerList = [];
let parishGazetteerTree = {};

// ==============================================================================
// 1. FINDBUCH-SYNCHRONISATION (100% Read-Only)
// ==============================================================================

export function handleFindbuchFileSelected(event) {
  const file = event.target.files && event.target.files[0];
  if (!file) return;
  selectedFindbuchFile = file;

  const fileNameLabel = document.getElementById('findbuch-selected-filename');
  if (fileNameLabel) {
    fileNameLabel.textContent = `${file.name} (${(file.size / 1024).toFixed(1)} KB)`;
    fileNameLabel.classList.remove('hidden');
  }

  const previewBtn = document.getElementById('findbuch-preview-btn');
  if (previewBtn) previewBtn.disabled = false;

  const previewContainer = document.getElementById('findbuch-preview-container');
  if (previewContainer) previewContainer.classList.add('hidden');
}

export async function previewFindbuchSync() {
  if (!selectedFindbuchFile) {
    showToast('Bitte wählen Sie zuerst eine Findbuch-Datei (CSV, TSV oder EAD-XML) aus.', 'warning');
    return;
  }

  const statusText = document.getElementById('findbuch-status-text');
  const previewBtn = document.getElementById('findbuch-preview-btn');
  if (statusText) statusText.textContent = 'Analysiere Findbuch und gleiche Signaturen ab...';
  if (previewBtn) previewBtn.disabled = true;

  const strategy = document.getElementById('findbuch-strategy-select')?.value || 'auto';

  const formData = new FormData();
  formData.append('file', selectedFindbuchFile);
  formData.append('match_strategy', strategy);

  try {
    const res = await fetch('/api/archive/findbuch/preview', {
      method: 'POST',
      body: formData,
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    const report = await res.json();
    currentFindbuchPreviewData = report;
    renderFindbuchPreview(report);
    showToast(`Abgleich simuliert: ${report.matched_images_count} von ${report.total_findbuch_records} Sätzen zugeordnet.`, 'success');
  } catch (err) {
    console.error('Fehler bei Findbuch-Vorschau:', err);
    showToast(`Fehler bei Findbuch-Vorschau: ${err.message}`, 'error');
  } finally {
    if (previewBtn) previewBtn.disabled = false;
    if (statusText) statusText.textContent = '';
  }
}

function renderFindbuchPreview(report) {
  const container = document.getElementById('findbuch-preview-container');
  if (!container) return;
  container.classList.remove('hidden');

  const statTotal = document.getElementById('findbuch-stat-total');
  const statMatched = document.getElementById('findbuch-stat-matched');
  const statUnmatched = document.getElementById('findbuch-stat-unmatched');

  if (statTotal) statTotal.textContent = report.total_findbuch_records;
  if (statMatched) statMatched.textContent = report.matched_images_count;
  if (statUnmatched) statUnmatched.textContent = report.unmatched_records_count;

  const tbody = document.getElementById('findbuch-preview-tbody');
  if (!tbody) return;

  if (!report.matches_preview || report.matches_preview.length === 0) {
    tbody.innerHTML = `<tr><td colspan="5" class="px-4 py-6 text-center text-slate-500 font-sans">Keine übereinstimmenden Digitalisate gefunden. Bitte prüfen Sie Signatur- oder Dateinamensmuster.</td></tr>`;
    return;
  }

  tbody.innerHTML = report.matches_preview.map(m => {
    const rec = m.findbuch_record || {};
    const sig = rec.signature || rec.old_signature || '–';
    const fn = m.target_file_name || rec.file_name || '–';
    const oldTitle = m.current_title ? escapeHtml(m.current_title) : '<span class="text-slate-500 italic">Kein Titel</span>';
    const newTitle = m.new_title ? `<strong class="text-emerald-400">${escapeHtml(m.new_title)}</strong>` : oldTitle;

    const confPct = Math.round((m.confidence || 1.0) * 100);
    const ruleLabel = m.match_rule === 'filename_exact' ? 'Dateiname'
                    : m.match_rule === 'signature_exact' ? 'Signatur'
                    : m.match_rule === 'old_signature_exact' ? 'Altsignatur'
                    : 'Namensstamm';

    return `
      <tr class="hover:bg-slate-800/40 transition">
        <td class="px-4 py-2.5 font-mono text-amber-300">${escapeHtml(sig)}</td>
        <td class="px-4 py-2.5 font-mono text-slate-300 truncate max-w-[160px]" title="${escapeHtml(fn)}">${escapeHtml(fn)}</td>
        <td class="px-4 py-2.5">
          <div class="text-[11px] text-slate-400 line-through truncate max-w-[200px]">${oldTitle}</div>
          <div class="text-xs text-slate-100 truncate max-w-[200px]">${newTitle}</div>
        </td>
        <td class="px-4 py-2.5">
          <span class="px-2 py-0.5 rounded text-[10px] font-mono bg-slate-800 border border-slate-700 text-slate-300">${ruleLabel}</span>
        </td>
        <td class="px-4 py-2.5 text-right font-mono">
          <span class="px-2 py-0.5 rounded text-[10px] font-bold ${confPct >= 95 ? 'bg-emerald-950 text-emerald-400 border border-emerald-800/50' : 'bg-amber-950 text-amber-400 border border-amber-800/50'}">
            ${confPct}%
          </span>
        </td>
      </tr>
    `;
  }).join('');
}

export async function applyFindbuchSync() {
  if (!selectedFindbuchFile) {
    showToast('Keine Datei ausgewählt.', 'warning');
    return;
  }

  const overwrite = document.getElementById('findbuch-overwrite-checkbox')?.checked || false;
  const strategy = document.getElementById('findbuch-strategy-select')?.value || 'auto';

  const btn = document.getElementById('findbuch-apply-btn');
  if (btn) btn.disabled = true;

  const formData = new FormData();
  formData.append('file', selectedFindbuchFile);
  formData.append('match_strategy', strategy);
  formData.append('overwrite_existing', overwrite);

  try {
    const res = await fetch('/api/archive/findbuch/sync', {
      method: 'POST',
      body: formData,
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    const data = await res.json();
    showToast(`Findbuch erfolgreich synchronisiert! ${data.updated_count} Digitalisate angereichert (100% Read-Only).`, 'success');

    // Vorschau aktualisieren
    const container = document.getElementById('findbuch-preview-container');
    if (container) {
      const successBanner = document.createElement('div');
      successBanner.className = 'p-3 bg-emerald-950/70 border border-emerald-500/40 rounded-xl text-emerald-200 text-xs flex items-center gap-2 mb-3';
      successBanner.innerHTML = `<span>✓</span> <strong>Erfolgreich ausgeführt:</strong> ${data.updated_count} Bilder wurden mit Findbuch-Metadaten verschmolzen.`;
      container.prepend(successBanner);
    }
  } catch (err) {
    console.error('Fehler bei Findbuch-Sync:', err);
    showToast(`Fehler bei Findbuch-Sync: ${err.message}`, 'error');
  } finally {
    if (btn) btn.disabled = false;
  }
}


// ==============================================================================
// 2. PFARREIEN-KATASTER & GEOREFERENZIERUNG (Kapitel 18)
// ==============================================================================

export async function initParishGazetteer() {
  try {
    const res = await fetch('/api/archive/gazetteer?limit=500');
    if (!res.ok) return;
    const data = await res.json();
    parishGazetteerList = data.results || [];

    // Schnellauswahl-Dropdown im Modal befüllen
    const select = document.getElementById('modal-parish-gazetteer-select');
    if (select && parishGazetteerList.length > 0) {
      let optHtml = '<option value="">-- Schnellauswahl aus Kataster (Kirche wählen) --</option>';
      parishGazetteerList.forEach(item => {
        optHtml += `<option value="${item.id}" data-lat="${item.latitude || ''}" data-lon="${item.longitude || ''}" data-diocese="${escapeHtml(item.diocese)}" data-deanery="${escapeHtml(item.deanery)}" data-parish="${escapeHtml(item.parish)}" data-church="${escapeHtml(item.church_name)}" data-building="${escapeHtml(item.building_type || '')}">
          ${escapeHtml(item.church_name)} (${escapeHtml(item.parish)}, ${escapeHtml(item.diocese)})
        </option>`;
      });
      select.innerHTML = optHtml;
    }

    // Baukörper Dropdown befüllen
    const bTypesRes = await fetch('/api/archive/building-types');
    if (bTypesRes.ok) {
      const bData = await bTypesRes.json();
      const modalBTypeSelect = document.getElementById('modal-geo-building-type');
      if (modalBTypeSelect && bData.building_types) {
        let bHtml = '<option value="">-- Kein spezifischer Baukörper --</option>';
        bData.building_types.forEach(bt => {
          bHtml += `<option value="${escapeHtml(bt.id)}">${bt.icon || '🏛️'} ${escapeHtml(bt.label)}</option>`;
        });
        modalBTypeSelect.innerHTML = bHtml;
      }
    }
  } catch (err) {
    console.debug('Pfarreien-Kataster konnte nicht vorgeladen werden:', err);
  }
}

export function onParishGazetteerSelected(event) {
  const select = event.target;
  const opt = select.selectedOptions && select.selectedOptions[0];
  if (!opt || !opt.value) return;

  const lat = opt.getAttribute('data-lat');
  const lon = opt.getAttribute('data-lon');
  const diocese = opt.getAttribute('data-diocese');
  const deanery = opt.getAttribute('data-deanery');
  const parish = opt.getAttribute('data-parish');
  const church = opt.getAttribute('data-church');
  const building = opt.getAttribute('data-building');

  if (document.getElementById('modal-geo-lat')) document.getElementById('modal-geo-lat').value = lat || '';
  if (document.getElementById('modal-geo-lon')) document.getElementById('modal-geo-lon').value = lon || '';
  if (document.getElementById('modal-geo-diocese')) document.getElementById('modal-geo-diocese').value = diocese || '';
  if (document.getElementById('modal-geo-deanery')) document.getElementById('modal-geo-deanery').value = deanery || '';
  if (document.getElementById('modal-geo-parish')) document.getElementById('modal-geo-parish').value = parish || '';
  if (document.getElementById('modal-geo-church')) document.getElementById('modal-geo-church').value = church || '';
  if (document.getElementById('modal-geo-building-type') && building) {
    document.getElementById('modal-geo-building-type').value = building.toLowerCase();
  }

  renderModalGeoMap(lat, lon, church);
}

export function populateModalGeoreference(metadata) {
  metadata = metadata || {};

  const lat = metadata.latitude !== undefined && metadata.latitude !== null ? metadata.latitude : '';
  const lon = metadata.longitude !== undefined && metadata.longitude !== null ? metadata.longitude : '';

  if (document.getElementById('modal-geo-lat')) document.getElementById('modal-geo-lat').value = lat;
  if (document.getElementById('modal-geo-lon')) document.getElementById('modal-geo-lon').value = lon;
  if (document.getElementById('modal-geo-diocese')) document.getElementById('modal-geo-diocese').value = metadata.diocese || '';
  if (document.getElementById('modal-geo-deanery')) document.getElementById('modal-geo-deanery').value = metadata.deanery || '';
  if (document.getElementById('modal-geo-parish')) document.getElementById('modal-geo-parish').value = metadata.parish || '';
  if (document.getElementById('modal-geo-church')) document.getElementById('modal-geo-church').value = metadata.church_name || '';
  if (document.getElementById('modal-geo-building-type')) {
    document.getElementById('modal-geo-building-type').value = (metadata.building_type || '').toLowerCase();
  }

  const badge = document.getElementById('modal-geo-status-badge');
  if (badge) {
    if (lat && lon) {
      badge.textContent = `${Number(lat).toFixed(4)}°, ${Number(lon).toFixed(4)}°`;
      badge.className = 'px-2 py-0.5 rounded text-[10px] font-mono bg-emerald-500/10 border border-emerald-500/30 text-emerald-300';
    } else {
      badge.textContent = 'Nicht verortet';
      badge.className = 'px-2 py-0.5 rounded text-[10px] font-mono bg-slate-800 text-slate-400';
    }
  }

  renderModalGeoMap(lat, lon, metadata.church_name || metadata.title);
}

export function renderModalGeoMap(lat, lon, label) {
  const mapContainer = document.getElementById('modal-geo-map-box');
  if (!mapContainer) return;

  if (!lat || !lon) {
    mapContainer.innerHTML = `
      <div class="flex flex-col items-center justify-center text-slate-500 p-4 text-center select-none">
        <span class="text-2xl mb-1 opacity-40">🗺️</span>
        <span class="text-[11px]">Keine Koordinaten zugewiesen.</span>
        <span class="text-[10px] text-slate-600 mt-0.5">Wählen Sie oben eine Kirche aus dem Kataster oder tragen Sie Koordinaten ein.</span>
      </div>
    `;
    return;
  }

  const latNum = parseFloat(lat);
  const lonNum = parseFloat(lon);
  const coordsText = `${latNum.toFixed(6)}, ${lonNum.toFixed(6)}`;

  mapContainer.innerHTML = `
    <div class="w-full h-full relative bg-slate-950 flex flex-col items-center justify-center p-3 text-center border border-slate-800 rounded-lg group">
      <div class="absolute inset-0 bg-gradient-to-tr from-slate-950 via-slate-900 to-emerald-950/20 opacity-80 pointer-events-none"></div>
      <!-- Koordinaten-Fadenkreuz Pin -->
      <div class="relative z-10 flex items-center justify-center w-10 h-10 rounded-full bg-emerald-500/20 text-emerald-400 border border-emerald-500/40 shadow-xl mb-1.5 animate-bounce">
        <span class="text-lg">📍</span>
      </div>
      <div class="relative z-10 font-bold text-xs text-slate-100 truncate max-w-[280px]">
        ${escapeHtml(label || 'Verorteter Sakralbau')}
      </div>
      <div class="relative z-10 font-mono text-[11px] text-emerald-400 mt-0.5">
        ${latNum.toFixed(4)}° N, ${lonNum.toFixed(4)}° E
      </div>
      <div class="relative z-10 mt-2 flex items-center gap-2">
        <button type="button" data-copy-coords="${escapeHtml(coordsText)}"
          class="copy-geo-coords-btn px-2.5 py-1 rounded-md bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-amber-300 text-[10px] font-semibold border border-slate-700 transition flex items-center gap-1 shadow cursor-pointer">
          <span>📋</span> <span>Koordinaten kopieren (Offline)</span>
        </button>
      </div>
    </div>
  `;

  const copyBtn = mapContainer.querySelector('.copy-geo-coords-btn');
  if (copyBtn) {
    copyBtn.addEventListener('click', () => {
      const value = copyBtn.getAttribute('data-copy-coords') || coordsText;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(value).then(() => {
          window.showToast && window.showToast(`Koordinaten kopiert: ${value}`, 'success');
        }).catch(() => {
          window.showToast && window.showToast(`Koordinaten: ${value}`, 'info');
        });
      } else {
        window.showToast && window.showToast(`Koordinaten: ${value}`, 'info');
      }
    });
  }
}

export async function detectNearestChurchForModal() {
  const latVal = document.getElementById('modal-geo-lat')?.value;
  const lonVal = document.getElementById('modal-geo-lon')?.value;

  if (!latVal || !lonVal) {
    showToast('Bitte geben Sie zuerst Koordinaten (Breiten- und Längengrad) an.', 'warning');
    return;
  }

  const lat = parseFloat(latVal);
  const lon = parseFloat(lonVal);

  try {
    const res = await fetch(`/api/archive/geo-search?lat=${lat}&lon=${lon}&radius_km=25&limit=1`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();

    // Suche im Kataster
    const gazetteerMatch = parishGazetteerList
      .map(ch => {
        if (!ch.latitude || !ch.longitude) return null;
        // Haversine Distanz
        const dlat = (ch.latitude - lat) * (Math.PI / 180);
        const dlon = (ch.longitude - lon) * (Math.PI / 180);
        const a = Math.sin(dlat / 2) ** 2 + Math.cos(lat * Math.PI / 180) * Math.cos(ch.latitude * Math.PI / 180) * Math.sin(dlon / 2) ** 2;
        const d = 6371 * (2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a)));
        return { ...ch, dist_km: d };
      })
      .filter(Boolean)
      .sort((a, b) => a.dist_km - b.dist_km)[0];

    if (gazetteerMatch && gazetteerMatch.dist_km <= 25) {
      if (document.getElementById('modal-geo-diocese')) document.getElementById('modal-geo-diocese').value = gazetteerMatch.diocese || '';
      if (document.getElementById('modal-geo-deanery')) document.getElementById('modal-geo-deanery').value = gazetteerMatch.deanery || '';
      if (document.getElementById('modal-geo-parish')) document.getElementById('modal-geo-parish').value = gazetteerMatch.parish || '';
      if (document.getElementById('modal-geo-church')) document.getElementById('modal-geo-church').value = gazetteerMatch.church_name || '';
      showToast(`Nächste Kirche erkannt: ${gazetteerMatch.church_name} (${gazetteerMatch.dist_km.toFixed(1)} km entfernt)`, 'success');
    } else {
      showToast('Keine Kirche aus dem Kataster im Umkreis von 25 km gefunden.', 'info');
    }
  } catch (err) {
    console.error('Fehler bei Nächste-Kirche-Ermittlung:', err);
    showToast(`Fehler bei Standortermittlung: ${err.message}`, 'error');
  }
}

export async function saveModalGeoreference() {
  const filePath = window.currentModalImageDetails?.filePath;
  if (!filePath) {
    showToast('Kein Bild geöffnet.', 'warning');
    return;
  }

  const latStr = document.getElementById('modal-geo-lat')?.value?.trim();
  const lonStr = document.getElementById('modal-geo-lon')?.value?.trim();

  if (!latStr || !lonStr) {
    showToast('Bitte geben Sie Breiten- und Längengrad an.', 'warning');
    return;
  }

  const latitude = parseFloat(latStr);
  const longitude = parseFloat(lonStr);
  if (isNaN(latitude) || isNaN(longitude)) {
    showToast('Ungültige Koordinatenwerte.', 'error');
    return;
  }

  const diocese = document.getElementById('modal-geo-diocese')?.value?.trim() || null;
  const deanery = document.getElementById('modal-geo-deanery')?.value?.trim() || null;
  const parish = document.getElementById('modal-geo-parish')?.value?.trim() || null;
  const churchName = document.getElementById('modal-geo-church')?.value?.trim() || null;
  const buildingType = document.getElementById('modal-geo-building-type')?.value?.trim() || null;

  try {
    const res = await fetch('/api/archive/images/georeference', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        file_path: filePath,
        latitude,
        longitude,
        diocese,
        deanery,
        parish,
        church_name: churchName,
        building_type: buildingType,
      }),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    showToast('Georeferenzierung & Katasterzuordnung erfolgreich gespeichert!', 'success');
    populateModalGeoreference({ latitude, longitude, diocese, deanery, parish, church_name: churchName, building_type: buildingType });
  } catch (err) {
    console.error('Fehler beim Speichern der Verortung:', err);
    showToast(`Fehler beim Speichern: ${err.message}`, 'error');
  }
}
