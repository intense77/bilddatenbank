/**
 * Serien- & Stapel-Metadatenbearbeitung (Batch Cataloguing)
 * Verwaltung von Mehrfachauswahl und simultaner Metadatenanpassung
 */

import { escapeHtml } from './utils.js';
import { showToast, showConfirmModal } from './dialogs.js';
import { api } from './api.js';

export const selectedPaths = new Set();
export const selectedItemsMap = new Map();

/**
 * Prüft, ob ein Bildpfad aktuell markiert ist.
 */
export function isItemSelected(filePath) {
  return selectedPaths.has(filePath);
}

/**
 * Schaltet die Markierung eines Bildes um.
 */
export function toggleItemSelection(filePath, itemData = null, btnElement = null) {
  if (!filePath) return false;

  if (selectedPaths.has(filePath)) {
    selectedPaths.delete(filePath);
    selectedItemsMap.delete(filePath);
  } else {
    selectedPaths.add(filePath);
    if (itemData) {
      selectedItemsMap.set(filePath, itemData);
    } else {
      const allResults = window.currentSearchResults || [];
      const lbItems = window.lightboxItems || [];
      const found = allResults.find(i => i.file_path === filePath) ||
                    lbItems.find(i => i.file_path === filePath);
      selectedItemsMap.set(filePath, found || { file_path: filePath, file_name: filePath.split('/').pop() });
    }
  }

  // Button visuell aktualisieren falls übergeben
  if (btnElement) {
    const isSel = selectedPaths.has(filePath);
    if (isSel) {
      btnElement.className = 'selection-checkbox-btn absolute top-2 right-2 p-1.5 rounded-lg border text-xs transition-all shadow-md backdrop-blur-sm z-30 bg-amber-500 text-slate-950 border-amber-400 font-bold opacity-100 cursor-pointer';
      btnElement.innerHTML = '<span>✓</span>';
      btnElement.title = 'Markierung aufheben';
    } else {
      btnElement.className = 'selection-checkbox-btn absolute top-2 right-2 p-1.5 rounded-lg border text-xs transition-all shadow-md backdrop-blur-sm z-30 bg-slate-900/80 border-slate-700/80 text-slate-400 opacity-0 group-hover:opacity-100 hover:text-white hover:bg-slate-800 cursor-pointer';
      btnElement.innerHTML = '<span>☐</span>';
      btnElement.title = 'Für Mehrfachauswahl markieren';
    }

    const card = btnElement.closest('.group');
    if (card) {
      if (selectedPaths.has(filePath)) {
        card.classList.add('ring-2', 'ring-amber-500', 'bg-amber-500/5');
      } else {
        card.classList.remove('ring-2', 'ring-amber-500', 'bg-amber-500/5');
      }
    }
  }

  updateSelectionBar();
  return selectedPaths.has(filePath);
}

/**
 * Markiert alle aktuellen Suchergebnisse.
 */
export function selectAllSearchResults() {
  const items = window.currentRenderedResults || window.currentSearchResults || [];
  if (items.length === 0) return;

  items.forEach(it => {
    if (it.file_path) {
      selectedPaths.add(it.file_path);
      selectedItemsMap.set(it.file_path, it);
    }
  });

  updateSelectionBar();
  refreshAllSelectionCheckboxes();
  showToast(`${selectedPaths.size} Bilder markiert.`, false);
}

/**
 * Markiert alle Bilder auf dem Leuchttisch.
 */
export function selectAllLightboxItems() {
  const items = window.lightboxItems || [];
  if (items.length === 0) return;

  items.forEach(it => {
    if (it.file_path) {
      selectedPaths.add(it.file_path);
      selectedItemsMap.set(it.file_path, it);
    }
  });

  updateSelectionBar();
  refreshAllSelectionCheckboxes();
  showToast(`${selectedPaths.size} Bilder auf dem Leuchttisch markiert.`, false);
}

/**
 * Hebt die gesamte Mehrfachauswahl auf.
 */
export function clearSelection() {
  selectedPaths.clear();
  selectedItemsMap.clear();
  updateSelectionBar();
  refreshAllSelectionCheckboxes();
}

/**
 * Aktualisiert alle Checkboxen im sichtbaren DOM.
 */
export function refreshAllSelectionCheckboxes() {
  const checkBtns = document.querySelectorAll('.selection-checkbox-btn');
  checkBtns.forEach(btn => {
    const path = btn.getAttribute('data-path');
    if (!path) return;
    const isSel = selectedPaths.has(path);
    const card = btn.closest('.group');

    if (isSel) {
      btn.className = 'selection-checkbox-btn absolute top-2 right-2 p-1.5 rounded-lg border text-xs transition-all shadow-md backdrop-blur-sm z-30 bg-amber-500 text-slate-950 border-amber-400 font-bold opacity-100 cursor-pointer';
      btn.innerHTML = '<span>✓</span>';
      btn.title = 'Markierung aufheben';
      if (card) card.classList.add('ring-2', 'ring-amber-500', 'bg-amber-500/5');
    } else {
      btn.className = 'selection-checkbox-btn absolute top-2 right-2 p-1.5 rounded-lg border text-xs transition-all shadow-md backdrop-blur-sm z-30 bg-slate-900/80 border-slate-700/80 text-slate-400 opacity-0 group-hover:opacity-100 hover:text-white hover:bg-slate-800 cursor-pointer';
      btn.innerHTML = '<span>☐</span>';
      btn.title = 'Für Mehrfachauswahl markieren';
      if (card) card.classList.remove('ring-2', 'ring-amber-500', 'bg-amber-500/5');
    }
  });
}

/**
 * Aktualisiert die schwebende Aktionsleiste (Floating Action Bar).
 */
export function updateSelectionBar() {
  const bar = document.getElementById('selection-action-bar');
  const countBadge = document.getElementById('selection-count-badge');
  if (!bar) return;

  const count = selectedPaths.size;
  if (count > 0) {
    if (countBadge) countBadge.textContent = `${count} ${count === 1 ? 'Bild' : 'Bilder'} markiert`;
    bar.classList.remove('translate-y-24', 'opacity-0', 'pointer-events-none');
    bar.classList.add('translate-y-0', 'opacity-100');
  } else {
    bar.classList.remove('translate-y-0', 'opacity-100');
    bar.classList.add('translate-y-24', 'opacity-0', 'pointer-events-none');
  }
}

/**
 * Kopiert alle markierten Dateipfade in die Zwischenablage.
 */
export function copySelectedPaths() {
  if (selectedPaths.size === 0) return;
  const paths = Array.from(selectedPaths).join('\n');
  navigator.clipboard.writeText(paths).then(() => {
    showToast(`${selectedPaths.size} markierte Dateipfade in die Zwischenablage kopiert!`, false);
  }).catch(() => {
    showToast('Kopieren fehlgeschlagen.', true);
  });
}

/**
 * Legt alle markierten Bilder auf den Leuchttisch.
 */
export function addSelectedToLightbox() {
  if (selectedPaths.size === 0) return;
  let added = 0;
  selectedPaths.forEach(path => {
    const item = selectedItemsMap.get(path) || { file_path: path };
    if (typeof window.addToLightbox === 'function') {
      if (window.addToLightbox(item)) added++;
    }
  });
  showToast(`${added} markierte Bilder auf den Leuchttisch gelegt!`, false);
}

/**
 * Öffnet den Batch-Editor Dialog für alle markierten oder übergebenen Bilder.
 */
export function openBatchEditModal(customPaths = null) {
  const paths = customPaths || Array.from(selectedPaths);
  if (!paths || paths.length === 0) {
    showToast('Bitte wählen Sie zuerst mindestens ein Bild aus.', true);
    return;
  }

  const modal = document.getElementById('batch-edit-modal');
  if (!modal) return;

  // Header aktualisieren
  const titleEl = document.getElementById('batch-edit-title');
  const countEl = document.getElementById('batch-edit-count-badge');
  if (titleEl) titleEl.textContent = 'Serien- & Stapel-Metadatenbearbeitung';
  if (countEl) countEl.textContent = `${paths.length} ${paths.length === 1 ? 'Bild' : 'Bilder'}`;

  // Miniatur-Strip rendern
  const strip = document.getElementById('batch-edit-thumbnails-strip');
  if (strip) {
    strip.innerHTML = paths.slice(0, 15).map(p => {
      const safeP = encodeURIComponent(p);
      return `
        <div class="w-12 h-12 rounded-lg bg-slate-950 border border-slate-800 overflow-hidden flex-shrink-0 shadow-sm relative group" title="${escapeHtml(p)}">
          <img src="/images/serve?path=${safeP}&max_dim=100" class="w-full h-full object-cover" loading="lazy">
        </div>
      `;
    }).join('') + (paths.length > 15 ? `<div class="w-12 h-12 rounded-lg bg-slate-800 border border-slate-700 flex items-center justify-center text-xs font-mono text-amber-400 font-bold flex-shrink-0">+${paths.length - 15}</div>` : '');
  }

  // Verstecktes Pfadfeld füllen
  const hiddenPathsInput = document.getElementById('batch-edit-paths-input');
  if (hiddenPathsInput) hiddenPathsInput.value = JSON.stringify(paths);

  // Formularfelder und Checkboxen zurücksetzen
  ['title', 'date', 'creator', 'persons', 'keywords', 'description'].forEach(field => {
    const cb = document.getElementById(`batch-apply-${field}`);
    const input = document.getElementById(`batch-input-${field}`);
    if (cb) cb.checked = false;
    if (input) input.value = '';
    toggleBatchFieldState(field, false);
  });

  modal.classList.remove('hidden');
}

/**
 * Schließt den Batch-Editor Dialog.
 */
export function closeBatchEditModal() {
  const modal = document.getElementById('batch-edit-modal');
  if (modal) modal.classList.add('hidden');
}

/**
 * Aktiviert oder deaktiviert ein Eingabefeld im Batch-Editor abhängig von seiner Checkbox.
 */
export function toggleBatchFieldState(fieldName, forceState = null) {
  const cb = document.getElementById(`batch-apply-${fieldName}`);
  const input = document.getElementById(`batch-input-${fieldName}`);
  const container = document.getElementById(`batch-group-${fieldName}`);
  if (!cb || !input) return;

  const isActive = forceState !== null ? forceState : cb.checked;
  cb.checked = isActive;
  input.disabled = !isActive;

  if (isActive) {
    if (container) container.classList.remove('opacity-60');
    input.classList.remove('bg-slate-900', 'text-slate-500', 'cursor-not-allowed');
    input.classList.add('bg-slate-950', 'text-slate-100');
  } else {
    if (container) container.classList.add('opacity-60');
    input.classList.add('bg-slate-900', 'text-slate-500', 'cursor-not-allowed');
    input.classList.remove('bg-slate-950', 'text-slate-100');
  }
}

/**
 * Setzt eine historische Epoche im Datierungsfeld mit einem Klick.
 */
export function applyBatchEpoch(epochVal) {
  const cb = document.getElementById('batch-apply-date');
  const input = document.getElementById('batch-input-date');
  if (cb && input) {
    cb.checked = true;
    toggleBatchFieldState('date', true);
    input.value = epochVal;
    input.focus();
  }
}

/**
 * Sendet das Batch-Update an das Backend.
 */
export async function handleBatchEditSubmit(event) {
  if (event) event.preventDefault();

  const hiddenPathsInput = document.getElementById('batch-edit-paths-input');
  let paths = [];
  try {
    paths = JSON.parse(hiddenPathsInput.value);
  } catch (_) {
    paths = Array.from(selectedPaths);
  }

  if (!paths || paths.length === 0) {
    showToast('Keine Bilder ausgewählt.', true);
    return;
  }

  // Felder erfassen
  const applyTitle = document.getElementById('batch-apply-title')?.checked || false;
  const title = document.getElementById('batch-input-title')?.value.trim() || null;

  const applyDate = document.getElementById('batch-apply-date')?.checked || false;
  const date = document.getElementById('batch-input-date')?.value.trim() || null;

  const applyCreator = document.getElementById('batch-apply-creator')?.checked || false;
  const creator = document.getElementById('batch-input-creator')?.value.trim() || null;

  const applyPersons = document.getElementById('batch-apply-persons')?.checked || false;
  const personsRaw = document.getElementById('batch-input-persons')?.value.trim() || '';
  const personsMode = document.querySelector('input[name="batch_persons_mode"]:checked')?.value || 'append';
  const persons = personsRaw ? personsRaw.split(',').map(p => p.trim()).filter(Boolean) : [];

  const applyKeywords = document.getElementById('batch-apply-keywords')?.checked || false;
  const keywordsRaw = document.getElementById('batch-input-keywords')?.value.trim() || '';
  const keywordsMode = document.querySelector('input[name="batch_keywords_mode"]:checked')?.value || 'append';
  const keywords = keywordsRaw ? keywordsRaw.split(',').map(k => k.trim()).filter(Boolean) : [];

  const applyDescription = document.getElementById('batch-apply-description')?.checked || false;
  const description = document.getElementById('batch-input-description')?.value.trim() || null;
  const descriptionMode = document.querySelector('input[name="batch_description_mode"]:checked')?.value || 'append';

  const updateXmp = document.getElementById('batch-update-xmp-cb')?.checked ?? true;

  // Prüfen, ob mindestens ein Feld aktiviert ist
  if (!applyTitle && !applyDate && !applyCreator && !applyPersons && !applyKeywords && !applyDescription) {
    showToast('Bitte aktivieren Sie mindestens ein Feld zur Stapelaktualisierung.', true);
    return;
  }

  const submitBtn = document.getElementById('batch-edit-submit-btn');
  const originalHtml = submitBtn ? submitBtn.innerHTML : '';
  if (submitBtn) {
    submitBtn.disabled = true;
    submitBtn.innerHTML = '<span class="animate-spin inline-block">⏳</span> <span>Aktualisiere Stapel...</span>';
  }

  try {
    showToast(`Aktualisiere Metadaten für ${paths.length} Bilder...`, false);

    const payload = {
      paths,
      title,
      apply_title: applyTitle,
      date,
      apply_date: applyDate,
      creator,
      apply_creator: applyCreator,
      description,
      apply_description: applyDescription,
      description_mode: descriptionMode,
      persons,
      apply_persons: applyPersons,
      persons_mode: personsMode,
      keywords,
      apply_keywords: applyKeywords,
      keywords_mode: keywordsMode,
      update_xmp: updateXmp,
    };

    const res = await api.post('/images/metadata/batch', payload);

    showToast(`✓ ${res.updated_count} Bilder erfolgreich per Stapelverarbeitung aktualisiert!`, false);

    // Lokalen Zustand der Bilder in Leuchttisch und Suchergebnissen synchronisieren
    paths.forEach(p => {
      // Leuchttisch aktualisieren
      if (Array.isArray(window.lightboxItems)) {
        const lbItem = window.lightboxItems.find(it => it.file_path === p);
        if (lbItem) {
          if (applyTitle) lbItem.title = title;
          if (applyDate) lbItem.date = date;
          if (applyCreator) lbItem.creator = creator;
          if (applyDescription) {
            lbItem.notes = descriptionMode === 'append' && lbItem.notes
              ? `${lbItem.notes}\n${description}`
              : (description || '');
          }
          if (applyPersons) {
            lbItem.persons = personsMode === 'append'
              ? Array.from(new Set([...(lbItem.persons || []), ...persons]))
              : persons;
          }
        }
      }

      // Suchergebnisse aktualisieren
      const allResults = window.currentSearchResults || [];
      const sItem = allResults.find(it => it.file_path === p);
      if (sItem) {
        if (applyTitle) sItem.title = title;
        if (applyDate) sItem.date = date;
        if (applyCreator) sItem.creator = creator;
        if (applyPersons) {
          sItem.persons = personsMode === 'append'
            ? Array.from(new Set([...(sItem.persons || []), ...persons]))
            : persons;
        }
      }
    });

    // Re-Render von Leuchttisch oder Suche falls sichtbar
    if (typeof window.renderLightboxView === 'function') {
      const activeTab = document.getElementById('tab-lightbox');
      if (activeTab && !activeTab.classList.contains('hidden')) {
        window.renderLightboxView();
      }
    }

    if (typeof window.renderSearchResults === 'function') {
      const grid = document.getElementById('results-grid');
      const searchTab = document.getElementById('tab-search');
      if (grid && searchTab && !searchTab.classList.contains('hidden') && window.currentRenderedResults) {
        window.renderSearchResults(window.currentRenderedResults, grid);
      }
    }

    closeBatchEditModal();
    clearSelection();
  } catch (err) {
    console.error('Fehler bei der Stapelbearbeitung:', err);
    showToast(`Stapelbearbeitung fehlgeschlagen: ${err.message}`, true);
  } finally {
    if (submitBtn) {
      submitBtn.disabled = false;
      submitBtn.innerHTML = originalHtml;
    }
  }
}
