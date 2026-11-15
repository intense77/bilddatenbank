/**
 * Konservatorische Zustandsdokumentation & Biometrisches Lebenszeit-Tracking (Phase 4)
 * - ICOM-CC Schadenskartierung (Silberspiegelung, Essigsäure, Glasbruch, Stockflecken, etc.)
 * - Erhaltungsstufen I bis IV & PREMIS 3.0 Anbindung
 * - Biografisches Lebenszeit-Tracking & Altersinvariante Personen-Chronologie (Kapitel 22)
 */

import { escapeHtml } from './utils.js';
import { showToast } from './dialogs.js';

let cachedDamageTypes = [];
let cachedPreservationLevels = [];
let cachedCarrierTypes = [];
let currentModalDamages = [];
let currentActivePreservationLevel = 'I';
let isDamageDrawMode = false;
let pendingDamageBox = null;
let damageDrawListenersBound = false;

// ==============================================================================
// 1. KONSERVATORISCHE SCHADENS-KARTIERUNG (Kapitel 17)
// ==============================================================================

export async function initConservationTypes() {
  try {
    const [dmgRes, lvlRes, carRes] = await Promise.all([
      fetch('/api/archive/conservation/damage-types'),
      fetch('/api/archive/conservation/preservation-levels'),
      fetch('/api/archive/conservation/carrier-types'),
    ]);

    if (dmgRes.ok) {
      const dData = await dmgRes.json();
      cachedDamageTypes = dData.damage_types || [];
      populateDamageTypeSelects();
    }
    if (lvlRes.ok) {
      const lData = await lvlRes.json();
      cachedPreservationLevels = lData.preservation_levels || [];
    }
    if (carRes.ok) {
      const cData = await carRes.json();
      cachedCarrierTypes = cData.carrier_types || [];
      populateCarrierTypeSelect();
    }
  } catch (err) {
    console.debug('Konnte Konservierungstypen nicht vorab laden:', err);
  }
}

function populateDamageTypeSelects() {
  const select = document.getElementById('modal-damage-type-select');
  if (!select || cachedDamageTypes.length === 0) return;

  let html = '<option value="">-- Schadensart auswählen --</option>';
  cachedDamageTypes.forEach(dt => {
    html += `<option value="${escapeHtml(dt.id)}" data-severity="${dt.default_severity}">
      ${dt.icon || '⚠️'} ${escapeHtml(dt.label)}
    </option>`;
  });
  select.innerHTML = html;
}

function populateCarrierTypeSelect() {
  const select = document.getElementById('modal-carrier-type-select');
  if (!select || cachedCarrierTypes.length === 0) return;

  let html = '<option value="">-- Trägermaterial (unbekannt) --</option>';
  cachedCarrierTypes.forEach(ct => {
    html += `<option value="${escapeHtml(ct.id)}">${ct.icon || '📄'} ${escapeHtml(ct.label)}</option>`;
  });
  select.innerHTML = html;
}

export async function populateModalConservation(filePath, metadata) {
  metadata = metadata || {};
  resetPendingDamageBox();
  toggleDamageDrawMode(false);
  const lvl = metadata.preservation_level || 'I';
  currentActivePreservationLevel = lvl;

  // Erhaltungsstufen Buttons anpassen
  selectPreservationLevelUI(lvl);

  // Trägertyp & Notizen
  const carrierSelect = document.getElementById('modal-carrier-type-select');
  if (carrierSelect && metadata.carrier_type) {
    carrierSelect.value = metadata.carrier_type;
  }
  const condNotes = document.getElementById('modal-condition-notes');
  if (condNotes) {
    condNotes.value = metadata.condition_notes || '';
  }

  // Schäden für Bild laden
  await reloadModalDamages(filePath);
}

export function selectPreservationLevelUI(level) {
  currentActivePreservationLevel = level;
  const buttons = document.querySelectorAll('.preservation-level-btn');
  buttons.forEach(btn => {
    const btnLvl = btn.getAttribute('data-level');
    if (btnLvl === level) {
      btn.classList.add('ring-2', 'ring-amber-400', 'font-bold', 'scale-105');
      btn.classList.remove('opacity-60');
    } else {
      btn.classList.remove('ring-2', 'ring-amber-400', 'font-bold', 'scale-105');
      btn.classList.add('opacity-60');
    }
  });

  const badge = document.getElementById('modal-preservation-badge');
  if (badge) {
    const lvlInfo = cachedPreservationLevels.find(l => l.id === level) || { label: `Stufe ${level}` };
    let colorClass = 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300';
    if (level === 'II') colorClass = 'bg-sky-500/15 border-sky-500/30 text-sky-300';
    if (level === 'III') colorClass = 'bg-amber-500/15 border-amber-500/30 text-amber-300';
    if (level === 'IV') colorClass = 'bg-rose-500/20 border-rose-500/50 text-rose-300 animate-pulse';

    badge.className = `px-2 py-0.5 rounded text-[10px] font-mono border ${colorClass}`;
    badge.textContent = `ICOM ${lvlInfo.label || 'Stufe ' + level}`;
  }
}

export async function reloadModalDamages(filePath) {
  filePath = filePath || window.currentModalImageDetails?.filePath;
  if (!filePath) return;

  try {
    const res = await fetch(`/api/archive/conservation/damages?file_path=${encodeURIComponent(filePath)}`);
    if (!res.ok) return;
    const data = await res.json();
    currentModalDamages = data.damages || [];
    renderModalDamagesList();
    renderDamageAnnotationsOverlay();
  } catch (err) {
    console.debug('Konnte Schäden nicht abrufen:', err);
  }
}

function renderModalDamagesList() {
  const container = document.getElementById('modal-damages-list');
  if (!container) return;

  if (currentModalDamages.length === 0) {
    container.innerHTML = `
      <div class="text-center py-2 text-slate-500 text-[11px]">
        Keine Schäden kartiert (Objekt stabil).
      </div>
    `;
    return;
  }

  let html = '';
  currentModalDamages.forEach(d => {
    const typeInfo = cachedDamageTypes.find(t => t.id === d.damage_type) || { label: d.damage_type, icon: '⚠️' };
    let sevBadge = '<span class="text-[10px] font-mono px-1.5 py-0.2 rounded bg-sky-950 text-sky-300 border border-sky-800">Leicht</span>';
    if (d.severity === 'moderate') {
      sevBadge = '<span class="text-[10px] font-mono px-1.5 py-0.2 rounded bg-amber-950 text-amber-300 border border-amber-800">Mäßig</span>';
    } else if (d.severity === 'critical') {
      sevBadge = '<span class="text-[10px] font-mono px-1.5 py-0.2 rounded bg-rose-950 text-rose-300 border border-rose-800 animate-pulse">Kritisch</span>';
    }

    html += `
      <div class="p-2 rounded-lg bg-slate-900 border border-slate-800 flex items-center justify-between gap-2 text-xs">
        <div class="flex items-center gap-2 truncate">
          <span class="text-base">${typeInfo.icon || '⚠️'}</span>
          <div>
            <div class="font-semibold text-slate-200">${escapeHtml(typeInfo.label)}</div>
            ${d.description ? `<div class="text-[10px] text-slate-400 truncate max-w-[200px]">${escapeHtml(d.description)}</div>` : ''}
          </div>
        </div>
        <div class="flex items-center gap-1.5 shrink-0">
          ${sevBadge}
          <button type="button" onclick="deleteCurrentModalDamage('${escapeHtml(d.id)}')"
            class="text-slate-500 hover:text-rose-400 p-1 transition" title="Schadensannotation löschen">
            ✕
          </button>
        </div>
      </div>
    `;
  });

  container.innerHTML = html;
}

export function renderDamageAnnotationsOverlay() {
  const overlay = document.getElementById('modal-damage-overlay');
  if (!overlay) return;

  overlay.innerHTML = '';
  if (currentModalDamages.length === 0) return;

  currentModalDamages.forEach(d => {
    if (d.box_w > 0 && d.box_h > 0) {
      const box = document.createElement('div');
      box.className = 'absolute border-2 border-rose-500/80 bg-rose-500/10 rounded pointer-events-none transition group';
      box.style.left = `${d.box_x}%`;
      box.style.top = `${d.box_y}%`;
      box.style.width = `${d.box_w}%`;
      box.style.height = `${d.box_h}%`;

      const typeInfo = cachedDamageTypes.find(t => t.id === d.damage_type) || {};
      const tag = document.createElement('span');
      tag.className = 'absolute -top-5 left-0 px-1.5 py-0.5 rounded text-[9px] font-bold font-mono bg-rose-950/90 text-rose-200 border border-rose-500/60 shadow';
      tag.textContent = `${typeInfo.icon || '⚠️'} ${typeInfo.label || d.damage_type}`;
      box.appendChild(tag);

      overlay.appendChild(box);
    }
  });
}

function updateDamageCoordsUI() {
  const label = document.getElementById('modal-damage-coords-label');
  const preview = document.getElementById('damage-draw-preview');
  if (pendingDamageBox) {
    if (label) {
      label.textContent = `Bereich: ${pendingDamageBox.box_x.toFixed(0)}%, ${pendingDamageBox.box_y.toFixed(0)}% (${pendingDamageBox.box_w.toFixed(0)}%×${pendingDamageBox.box_h.toFixed(0)}%)`;
      label.className = 'text-[10px] font-mono text-rose-300 truncate';
    }
    if (preview) {
      preview.style.left = `${pendingDamageBox.box_x}%`;
      preview.style.top = `${pendingDamageBox.box_y}%`;
      preview.style.width = `${pendingDamageBox.box_w}%`;
      preview.style.height = `${pendingDamageBox.box_h}%`;
      preview.classList.remove('hidden');
    }
  } else {
    if (label) {
      label.textContent = isDamageDrawMode ? 'Rechteck im Bild aufziehen…' : 'Standard (10%, 10%)';
      label.className = isDamageDrawMode ? 'text-[10px] font-mono text-amber-300 truncate' : 'text-[10px] font-mono text-slate-500 truncate';
    }
    if (preview) preview.classList.add('hidden');
  }
}

function resetPendingDamageBox() {
  pendingDamageBox = null;
  updateDamageCoordsUI();
}

function bindDamageDrawListeners() {
  if (damageDrawListenersBound) return;
  const layer = document.getElementById('damage-draw-layer');
  const preview = document.getElementById('damage-draw-preview');
  if (!layer || !preview) return;
  damageDrawListenersBound = true;

  let startX = 0;
  let startY = 0;
  let drawing = false;

  const toPct = (clientX, clientY) => {
    const rect = layer.getBoundingClientRect();
    const x = Math.max(0, Math.min(100, ((clientX - rect.left) / Math.max(1, rect.width)) * 100));
    const y = Math.max(0, Math.min(100, ((clientY - rect.top) / Math.max(1, rect.height)) * 100));
    return { x, y };
  };

  layer.addEventListener('mousedown', (e) => {
    if (!isDamageDrawMode) return;
    e.preventDefault();
    e.stopPropagation();
    const pt = toPct(e.clientX, e.clientY);
    startX = pt.x;
    startY = pt.y;
    drawing = true;
    preview.style.left = `${startX}%`;
    preview.style.top = `${startY}%`;
    preview.style.width = '0%';
    preview.style.height = '0%';
    preview.classList.remove('hidden');
  });

  window.addEventListener('mousemove', (e) => {
    if (!drawing) return;
    const pt = toPct(e.clientX, e.clientY);
    const left = Math.min(startX, pt.x);
    const top = Math.min(startY, pt.y);
    const width = Math.abs(pt.x - startX);
    const height = Math.abs(pt.y - startY);
    preview.style.left = `${left}%`;
    preview.style.top = `${top}%`;
    preview.style.width = `${width}%`;
    preview.style.height = `${height}%`;
  });

  window.addEventListener('mouseup', (e) => {
    if (!drawing) return;
    drawing = false;
    const pt = toPct(e.clientX, e.clientY);
    const box_x = Number(Math.min(startX, pt.x).toFixed(2));
    const box_y = Number(Math.min(startY, pt.y).toFixed(2));
    const box_w = Number(Math.abs(pt.x - startX).toFixed(2));
    const box_h = Number(Math.abs(pt.y - startY).toFixed(2));
    if (box_w >= 2 && box_h >= 2) {
      pendingDamageBox = { box_x, box_y, box_w, box_h };
      toggleDamageDrawMode(false);
    } else {
      pendingDamageBox = null;
      preview.classList.add('hidden');
    }
    updateDamageCoordsUI();
  });
}

export function toggleDamageDrawMode(forceState = null) {
  bindDamageDrawListeners();
  isDamageDrawMode = forceState !== null ? Boolean(forceState) : !isDamageDrawMode;
  const layer = document.getElementById('damage-draw-layer');
  const btn = document.getElementById('modal-damage-draw-btn');
  if (layer) {
    if (isDamageDrawMode) {
      layer.classList.remove('hidden');
    } else {
      layer.classList.add('hidden');
    }
  }
  if (btn) {
    btn.className = isDamageDrawMode
      ? 'auth-require-curator px-2 py-1 rounded bg-rose-600 text-white text-[11px] font-semibold border border-rose-400 transition flex items-center gap-1 cursor-pointer'
      : 'auth-require-curator px-2 py-1 rounded bg-slate-900 hover:bg-slate-800 text-slate-300 text-[11px] border border-slate-700 transition flex items-center gap-1 cursor-pointer';
  }
  updateDamageCoordsUI();
}

export async function addModalDamage() {
  const filePath = window.currentModalImageDetails?.filePath;
  if (!filePath) {
    showToast('Kein Bild geöffnet.', 'warning');
    return;
  }

  const typeSelect = document.getElementById('modal-damage-type-select');
  const severitySelect = document.getElementById('modal-damage-severity-select');
  const descInput = document.getElementById('modal-damage-desc-input');

  const damageType = typeSelect?.value;
  if (!damageType) {
    showToast('Bitte wählen Sie zuerst eine Schadensart aus.', 'warning');
    return;
  }

  const severity = severitySelect?.value || 'moderate';
  const description = descInput?.value?.trim() || null;

  const box = pendingDamageBox || { box_x: 10.0, box_y: 10.0, box_w: 25.0, box_h: 25.0 };

  try {
    const res = await fetch('/api/archive/conservation/damages', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        file_path: filePath,
        damage_type: damageType,
        severity,
        box_x: box.box_x,
        box_y: box.box_y,
        box_w: box.box_w,
        box_h: box.box_h,
        description,
        auto_update_level: true,
      }),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    showToast('Schadensannotation erfolgreich hinzugefügt!', 'success');
    resetPendingDamageBox();
    toggleDamageDrawMode(false);
    if (descInput) descInput.value = '';
    if (typeSelect) typeSelect.value = '';

    await reloadModalDamages(filePath);

    // Erhaltungsstufe neu laden
    const metaRes = await fetch(`/images/details?path=${encodeURIComponent(filePath)}`);
    if (metaRes.ok) {
      const metaData = await metaRes.json();
      const preservationLevel = metaData.metadata?.preservation_level || metaData.preservation_level;
      if (preservationLevel) {
        selectPreservationLevelUI(preservationLevel);
      }
    }
  } catch (err) {
    console.error('Fehler beim Hinzufügen des Schadens:', err);
    showToast(`Fehler beim Speichern: ${err.message}`, 'error');
  }
}

export async function deleteCurrentModalDamage(damageId) {
  if (!damageId) return;

  try {
    const res = await fetch(`/api/archive/conservation/damages/${encodeURIComponent(damageId)}`, {
      method: 'DELETE',
    });

    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    showToast('Schadensannotation gelöscht.', 'info');
    await reloadModalDamages();
  } catch (err) {
    console.error('Fehler beim Löschen des Schadens:', err);
    showToast(`Fehler beim Löschen: ${err.message}`, 'error');
  }
}

export async function saveModalPreservationStatus() {
  const filePath = window.currentModalImageDetails?.filePath;
  if (!filePath) {
    showToast('Kein Bild geöffnet.', 'warning');
    return;
  }

  const condNotes = document.getElementById('modal-condition-notes')?.value?.trim() || null;
  const carrierType = document.getElementById('modal-carrier-type-select')?.value || null;

  try {
    const res = await fetch('/api/archive/conservation/status', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        file_path: filePath,
        preservation_level: currentActivePreservationLevel,
        condition_notes: condNotes,
        carrier_type: carrierType,
      }),
    });

    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      throw new Error(err.detail || `HTTP ${res.status}`);
    }

    showToast(`Erhaltungsstatus (Stufe ${currentActivePreservationLevel}) gespeichert!`, 'success');
  } catch (err) {
    console.error('Fehler beim Speichern des Erhaltungsstatus:', err);
    showToast(`Fehler beim Speichern: ${err.message}`, 'error');
  }
}


// ==============================================================================
// 2. BIOGRAFISCHES LEBENSZEIT-TRACKING (Kapitel 22)
// ==============================================================================

let currentActiveTimelineClusterId = null;

export async function openPersonLifelineModal(clusterId, personName) {
  currentActiveTimelineClusterId = clusterId;
  const modal = document.getElementById('person-lifeline-modal');
  if (!modal) return;

  modal.classList.remove('hidden');

  const titleElem = document.getElementById('lifeline-modal-person-name');
  if (titleElem) titleElem.textContent = personName || 'Personen-Profil';

  const container = document.getElementById('lifeline-timeline-container');
  if (container) {
    container.innerHTML = `
      <div class="flex items-center justify-center p-8 text-slate-500">
        <div class="animate-spin rounded-full h-6 w-6 border-b-2 border-amber-500 mr-2"></div>
        <span>Lade biografische Chronologie und Lebensabschnitte...</span>
      </div>
    `;
  }

  try {
    const [tlRes, bioRes] = await Promise.all([
      fetch(`/api/archive/persons/${encodeURIComponent(clusterId)}/timeline`),
      fetch(`/api/archive/persons/${encodeURIComponent(clusterId)}/biography`),
    ]);

    let timelineData = null;
    let bioData = null;

    if (tlRes.ok) {
      const json = await tlRes.json();
      timelineData = json.data;
    }
    if (bioRes.ok) {
      const json = await bioRes.json();
      bioData = json.biography || {};
    }

    populateBiographyForm(bioData, personName);
    renderLifelineTimeline(timelineData);
    checkLifelineSuggestionsForCluster(clusterId);
  } catch (err) {
    console.error('Fehler beim Laden des Lebenszeitstrahls:', err);
    if (container) container.innerHTML = `<p class="text-rose-400 p-4">Fehler beim Laden: ${escapeHtml(err.message)}</p>`;
  }
}

export function closePersonLifelineModal() {
  const modal = document.getElementById('person-lifeline-modal');
  if (modal) modal.classList.add('hidden');
  currentActiveTimelineClusterId = null;
}

function populateBiographyForm(bio, fallbackName) {
  bio = bio || {};
  if (document.getElementById('bio-canonical-name')) {
    document.getElementById('bio-canonical-name').value = bio.canonical_name || fallbackName || '';
  }
  if (document.getElementById('bio-birth-year')) {
    document.getElementById('bio-birth-year').value = bio.birth_year || '';
  }
  if (document.getElementById('bio-death-year')) {
    document.getElementById('bio-death-year').value = bio.death_year || '';
  }
  if (document.getElementById('bio-ordination-year')) {
    document.getElementById('bio-ordination-year').value = bio.ordination_year || '';
  }
  if (document.getElementById('bio-consecration-year')) {
    document.getElementById('bio-consecration-year').value = bio.consecration_year || '';
  }
  if (document.getElementById('bio-gnd-id')) {
    document.getElementById('bio-gnd-id').value = bio.gnd_id || '';
  }
  if (document.getElementById('bio-notes')) {
    document.getElementById('bio-notes').value = bio.biographical_notes || '';
  }
}

export async function saveActiveClusterBiography() {
  if (!currentActiveTimelineClusterId) return;

  const canonicalName = document.getElementById('bio-canonical-name')?.value?.trim() || null;
  const birthYear = parseInt(document.getElementById('bio-birth-year')?.value) || null;
  const deathYear = parseInt(document.getElementById('bio-death-year')?.value) || null;
  const ordinationYear = parseInt(document.getElementById('bio-ordination-year')?.value) || null;
  const consecrationYear = parseInt(document.getElementById('bio-consecration-year')?.value) || null;
  const gndId = document.getElementById('bio-gnd-id')?.value?.trim() || null;
  const notes = document.getElementById('bio-notes')?.value?.trim() || null;

  try {
    const res = await fetch(`/api/archive/persons/${encodeURIComponent(currentActiveTimelineClusterId)}/biography`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        canonical_name: canonicalName,
        birth_year: birthYear,
        death_year: deathYear,
        ordination_year: ordinationYear,
        consecration_year: consecrationYear,
        biographical_notes: notes,
        gnd_id: gndId,
      }),
    });

    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    showToast('Biografische Lebensdaten erfolgreich gespeichert!', 'success');

    // Zeitstrahl mit den neuen Lebensdaten neu berechnen
    const tlRes = await fetch(`/api/archive/persons/${encodeURIComponent(currentActiveTimelineClusterId)}/timeline`);
    if (tlRes.ok) {
      const json = await tlRes.json();
      renderLifelineTimeline(json.data);
    }
  } catch (err) {
    console.error('Fehler beim Speichern der Biografie:', err);
    showToast(`Fehler beim Speichern: ${err.message}`, 'error');
  }
}

function renderLifelineTimeline(data) {
  const container = document.getElementById('lifeline-timeline-container');
  if (!container || !data) return;

  const items = data.timeline || [];
  if (items.length === 0) {
    container.innerHTML = `
      <div class="text-center py-10 text-slate-500">
        <p class="text-sm">Keine Gesichter oder Porträts in diesem Cluster gefunden.</p>
      </div>
    `;
    return;
  }

  // Header-Zusammenfassung
  const spanText = data.timespan_years > 0 ? `${data.timespan_years} Jahre Spanne (${data.earliest_year}–${data.latest_year})` : (data.earliest_year ? `Aufnahmen um ${data.earliest_year}` : 'Undatierter Bestand');

  let html = `
    <div class="mb-4 p-3 rounded-xl bg-slate-900 border border-slate-800 flex flex-wrap items-center justify-between gap-3 text-xs">
      <div class="flex items-center gap-3">
        <span class="text-amber-400 font-bold font-mono text-sm">⏳ ${spanText}</span>
        <span class="text-slate-400">&bull;</span>
        <span class="text-slate-300">👥 ${data.total_portraits} Porträts (${data.dated_portraits_count} datiert)</span>
      </div>
      <div class="text-[11px] text-slate-400">
        Sortierung: Chronologisch entlang des Lebensalters
      </div>
    </div>
    <div class="relative pl-6 space-y-6 before:content-[''] before:absolute before:left-2.5 before:top-3 before:bottom-3 before:w-0.5 before:bg-gradient-to-b before:from-amber-500 before:via-sky-500 before:to-purple-500">
  `;

  items.forEach((item, idx) => {
    const yearDisplay = item.parsed_year ? `${item.parsed_year}` : 'Undatiert';
    const ageBadge = item.estimated_age !== null ? `<span class="px-2 py-0.5 rounded text-[10px] font-bold font-mono bg-amber-500/15 border border-amber-500/30 text-amber-300">Alter: ~${item.estimated_age} Jahre</span>` : '';

    html += `
      <div class="relative group">
        <!-- Zeitstrahl-Knotenpunkt -->
        <div class="absolute -left-6 top-3 w-4 h-4 rounded-full bg-slate-950 border-2 border-amber-400 flex items-center justify-center shadow-md shadow-amber-500/20">
          <div class="w-1.5 h-1.5 rounded-full bg-amber-400"></div>
        </div>

        <!-- Porträt-Karte -->
        <div class="p-3.5 rounded-xl bg-slate-900/90 border border-slate-800 hover:border-slate-700 transition flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 shadow-md">
          <div class="flex items-center gap-3">
            <div class="w-16 h-16 rounded-xl bg-slate-950 border border-slate-800 overflow-hidden shrink-0 flex items-center justify-center relative cursor-pointer"
                 onclick="openImageModal('${escapeHtml(item.file_path || '')}', '${escapeHtml(item.file_name || '')}')">
              <img src="/images/serve?path=${encodeURIComponent(item.file_path || '')}&max_dim=200" class="w-full h-full object-cover group-hover:scale-105 transition" alt="Porträt" loading="lazy">
            </div>
            <div>
              <div class="flex items-center gap-2">
                <span class="font-bold text-sm text-slate-100 font-mono">${escapeHtml(yearDisplay)}</span>
                ${ageBadge}
                <span class="px-2 py-0.5 rounded text-[10px] font-medium bg-slate-800 text-slate-300">${escapeHtml(item.life_stage)}</span>
              </div>
              <div class="text-xs text-slate-300 font-medium mt-1 truncate max-w-md">${escapeHtml(item.title)}</div>
              <div class="text-[11px] text-slate-500 font-mono mt-0.5">${escapeHtml(item.signature || item.file_name)}</div>
            </div>
          </div>
          <div class="shrink-0">
            <button type="button" onclick="openImageModal('${escapeHtml(item.file_path || '')}', '${escapeHtml(item.file_name || '')}')"
              class="px-2.5 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 hover:text-amber-400 text-xs font-medium border border-slate-700 transition flex items-center gap-1 shadow-sm">
              <span>🔍 Detail</span>
            </button>
          </div>
        </div>
      </div>
    `;
  });

  html += `</div>`;
  container.innerHTML = html;
}

export async function checkLifelineSuggestionsForCluster(clusterId) {
  const banner = document.getElementById('lifeline-suggestion-banner');
  if (!banner) return;

  try {
    const res = await fetch('/api/archive/persons/lifeline-suggestions?min_year_gap=15');
    if (!res.ok) return;
    const data = await res.json();
    const suggestions = data.suggestions || [];

    // Finde Vorschläge, die dieses Cluster betreffen
    const match = suggestions.find(s => s.earlier_cluster?.id === clusterId || s.later_cluster?.id === clusterId);

    if (match) {
      banner.classList.remove('hidden');
      const isEarlier = match.earlier_cluster?.id === clusterId;
      const partner = isEarlier ? match.later_cluster : match.earlier_cluster;
      const roleText = isEarlier ? 'Spätere Aufnahmen (höheres Lebensalter)' : 'Frühere Aufnahmen (jüngere Lebensphase)';

      banner.innerHTML = `
        <div class="p-3.5 rounded-xl bg-gradient-to-r from-purple-950/80 to-slate-900 border border-purple-500/40 text-xs text-purple-200 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-3 shadow-lg">
          <div class="flex items-center gap-3">
            <span class="text-2xl">⏳</span>
            <div>
              <div class="font-bold text-slate-100 flex items-center gap-2">
                <span>Altersinvariante Identitäts-Hypothese:</span>
                <span class="px-1.5 py-0.5 rounded text-[10px] font-mono bg-purple-500/20 text-purple-300 border border-purple-500/40">
                  ${Math.round(match.confidence * 100)} % Konfidenz
                </span>
              </div>
              <div class="text-slate-300 mt-0.5">
                Könnte identisch sein mit <strong>"${escapeHtml(partner.name || 'Unbenannt')}"</strong> (${roleText}, Zeitabstand: ${match.year_gap} Jahre).
              </div>
              <div class="text-[10px] text-purple-300 mt-1">${match.reasons.join(' • ')}</div>
            </div>
          </div>
          <button type="button" onclick="mergeClusterFromSuggestion('${escapeHtml(match.earlier_cluster.id)}', '${escapeHtml(match.later_cluster.id)}')"
            class="px-3 py-1.5 rounded-xl bg-purple-600 hover:bg-purple-500 text-white font-bold text-xs transition shadow flex items-center gap-1.5 shrink-0">
            <span>🔗</span> <span>Cluster über Dekaden verschmelzen</span>
          </button>
        </div>
      `;
    } else {
      banner.classList.add('hidden');
      banner.innerHTML = '';
    }
  } catch (err) {
    console.debug('Konnte Dekaden-Vorschläge nicht prüfen:', err);
  }
}

export async function mergeClusterFromSuggestion(sourceId, targetId) {
  if (!confirm('Möchten Sie diese beiden über Jahrzehnte getrennten Cluster zusammenführen? Alle Gesichter werden konsolidiert.')) return;

  try {
    const res = await fetch('/faces/clusters/merge', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_cluster_id: sourceId,
        target_cluster_id: targetId,
      }),
    });

    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    showToast('Cluster erfolgreich über Jahrzehnte hinweg verschmolzen!', 'success');
    closePersonLifelineModal();
    if (window.loadClusters) window.loadClusters();
  } catch (err) {
    console.error('Fehler bei Cluster-Verschmelzung:', err);
    showToast(`Fehler: ${err.message}`, 'error');
  }
}
