/**
 * Historisches Bildarchiv - Haupt-Einstiegspunkt (ES6 Modul-Architektur)
 * Orchestriert Submodule (api, dialogs, utils, thesaurus, lightbox, network)
 * und stellt die Window-Bridge für vollständige HTML-Abwärtskompatibilität bereit.
 */

import { api, apiFetch } from './api.js';
import {
  showToast,
  showConfirmModal,
  resolveConfirmModal,
  showUndoToast,
  dismissUndoToast,
  initConfirmAndUndoModals
} from './dialogs.js';
import {
  escapeHtml,
  formatBytes,
  debounce,
  triggerFileDownload
} from './utils.js';
import {
  openThesaurusModal,
  closeThesaurusModal,
  selectThesaurusCategory,
  filterThesaurusModal,
  clearThesaurusFilter,
  applyThesaurusTermToSearch,
  checkAndDisplayThesaurusBanner
} from './thesaurus.js';
import {
  lightboxItems,
  loadLightboxState,
  resetLightboxLocalState,
  saveLightboxState,
  updateLightboxBadge,
  isItemInLightbox,
  addToLightbox,
  removeFromLightbox,
  toggleLightboxItem,
  toggleLightboxCard,
  addAllCurrentResultsToLightbox,
  updateModalLightboxButtonState,
  toggleCurrentModalLightbox,
  handleLightboxTitleChange,
  copyLightboxPaths,
  clearLightboxConfirm,
  updateLightboxItemNote,
  renderLightboxView,
  rotateLightboxCardImage,
  openPdfExportModal,
  closePdfExportModal,
  handlePdfExportSubmit,
  exportLightboxFindbuchCsv,
  exportLightboxEadXml,
  exportLightboxLidoXml,
  exportLightboxPremisXml,
  loadCollectionsList,
  handleCollectionSelectChange,
  loadCollection,
  openSaveCollectionModal,
  closeSaveCollectionModal,
  handleSaveCollectionSubmit,
  openManageCollectionsModal,
  closeManageCollectionsModal,
  handleLoadCollectionFromManage,
  deleteCollectionConfirm,
  exportPublicationZip
} from './lightbox.js';
import {
  isItemSelected,
  toggleItemSelection,
  selectAllSearchResults,
  selectAllLightboxItems,
  clearSelection,
  refreshAllSelectionCheckboxes,
  updateSelectionBar,
  copySelectedPaths,
  addSelectedToLightbox,
  openBatchEditModal,
  closeBatchEditModal,
  toggleBatchFieldState,
  applyBatchEpoch,
  handleBatchEditSubmit,
} from './batch_editor.js';
import {
  initNetworkTab,
  reloadNetworkGraph,
  renderNetworkGraph,
  showNetworkNodeCard,
  closeNetworkNodeCard,
  centerNetworkOnSelectedNode,
  openClusterFromNetworkCard,
  filterSharedFromNetworkCard,
  fitNetworkGraph,
  toggleNetworkPhysics,
  loadClusterCoOccurrences,
  filterClusterSharedImages,
  clearClusterSharedFilter,
  jumpToCluster,
  openNetworkForActiveCluster,
  handleNetworkPersonChange
} from './network.js';

import {
  currentUser,
  fetchCurrentUser,
  updateAuthUI,
  openAuthModal,
  closeAuthModal,
  handleAuthFormSubmit,
  handleLogoutClick,
  fillQuickAuth,
  initViewerKioskReset
} from './auth.js';

import {
  handleFindbuchFileSelected,
  previewFindbuchSync,
  applyFindbuchSync,
  initParishGazetteer,
  populateModalGeoreference,
  saveModalGeoreference,
  onParishGazetteerSelected,
  detectNearestChurchForModal,
  renderModalGeoMap
} from './findbuch_gazetteer.js';

import {
  initConservationTypes,
  populateModalConservation,
  selectPreservationLevelUI,
  reloadModalDamages,
  toggleDamageDrawMode,
  addModalDamage,
  deleteCurrentModalDamage,
  saveModalPreservationStatus,
  openPersonLifelineModal,
  closePersonLifelineModal,
  saveActiveClusterBiography,
  mergeClusterFromSuggestion
} from './conservation_lifeline.js';

// --- Window-Bridge für 100%ige Abwärtskompatibilität mit HTML onclick/onchange Attributen ---

window.api = api;
window.apiFetch = apiFetch;

// Authentifizierung & Rollenverwaltung (KDG / RBAC)
Object.defineProperty(window, 'currentUser', {
  get: () => currentUser,
  configurable: true,
});
window.fetchCurrentUser = fetchCurrentUser;
window.updateAuthUI = updateAuthUI;
window.openAuthModal = openAuthModal;
window.closeAuthModal = closeAuthModal;
window.handleAuthFormSubmit = handleAuthFormSubmit;
window.handleLogoutClick = handleLogoutClick;
window.fillQuickAuth = fillQuickAuth;

// Dialoge & Benachrichtigungen
window.showToast = showToast;
window.showConfirmModal = showConfirmModal;
window.resolveConfirmModal = resolveConfirmModal;
window.showUndoToast = showUndoToast;
window.dismissUndoToast = dismissUndoToast;
window.initConfirmAndUndoModals = initConfirmAndUndoModals;

// Utilities
window.escapeHtml = escapeHtml;
window.formatBytes = formatBytes;
window.debounce = debounce;
window.triggerFileDownload = triggerFileDownload;

// Kirchlicher Thesaurus
window.openThesaurusModal = openThesaurusModal;
window.closeThesaurusModal = closeThesaurusModal;
window.selectThesaurusCategory = selectThesaurusCategory;
window.filterThesaurusModal = filterThesaurusModal;
window.clearThesaurusFilter = clearThesaurusFilter;
window.applyThesaurusTermToSearch = applyThesaurusTermToSearch;
window.checkAndDisplayThesaurusBanner = checkAndDisplayThesaurusBanner;

// Digitaler Leuchttisch & Export
Object.defineProperty(window, 'lightboxItems', {
  get: () => lightboxItems,
  configurable: true,
});
window.loadLightboxState = loadLightboxState;
window.resetLightboxLocalState = resetLightboxLocalState;
window.saveLightboxState = saveLightboxState;
window.updateLightboxBadge = updateLightboxBadge;
window.isItemInLightbox = isItemInLightbox;
window.addToLightbox = addToLightbox;
window.removeFromLightbox = removeFromLightbox;
window.toggleLightboxItem = toggleLightboxItem;
window.toggleLightboxCard = toggleLightboxCard;
window.addAllCurrentResultsToLightbox = addAllCurrentResultsToLightbox;
window.updateModalLightboxButtonState = updateModalLightboxButtonState;
window.toggleCurrentModalLightbox = toggleCurrentModalLightbox;
window.handleLightboxTitleChange = handleLightboxTitleChange;
window.copyLightboxPaths = copyLightboxPaths;
window.clearLightboxConfirm = clearLightboxConfirm;
window.updateLightboxItemNote = updateLightboxItemNote;
window.renderLightboxView = renderLightboxView;
window.rotateLightboxCardImage = rotateLightboxCardImage;
window.openPdfExportModal = openPdfExportModal;
window.closePdfExportModal = closePdfExportModal;
window.handlePdfExportSubmit = handlePdfExportSubmit;
window.exportLightboxFindbuchCsv = exportLightboxFindbuchCsv;
window.exportLightboxEadXml = exportLightboxEadXml;
window.exportLightboxLidoXml = exportLightboxLidoXml;
window.exportLightboxPremisXml = exportLightboxPremisXml;
window.loadCollectionsList = loadCollectionsList;
window.handleCollectionSelectChange = handleCollectionSelectChange;
window.loadCollection = loadCollection;
window.openSaveCollectionModal = openSaveCollectionModal;
window.closeSaveCollectionModal = closeSaveCollectionModal;
window.handleSaveCollectionSubmit = handleSaveCollectionSubmit;
window.openManageCollectionsModal = openManageCollectionsModal;
window.closeManageCollectionsModal = closeManageCollectionsModal;
window.handleLoadCollectionFromManage = handleLoadCollectionFromManage;
window.deleteCollectionConfirm = deleteCollectionConfirm;
window.exportPublicationZip = exportPublicationZip;

// Serien- & Stapel-Metadatenbearbeitung (Batch Cataloguing)
window.isItemSelected = isItemSelected;
window.toggleItemSelection = toggleItemSelection;
window.selectAllSearchResults = selectAllSearchResults;
window.selectAllLightboxItems = selectAllLightboxItems;
window.clearSelection = clearSelection;
window.refreshAllSelectionCheckboxes = refreshAllSelectionCheckboxes;
window.updateSelectionBar = updateSelectionBar;
window.copySelectedPaths = copySelectedPaths;
window.addSelectedToLightbox = addSelectedToLightbox;
window.openBatchEditModal = openBatchEditModal;
window.closeBatchEditModal = closeBatchEditModal;
window.toggleBatchFieldState = toggleBatchFieldState;
window.applyBatchEpoch = applyBatchEpoch;
window.handleBatchEditSubmit = handleBatchEditSubmit;

// Personen-Netzwerk
window.initNetworkTab = initNetworkTab;
window.reloadNetworkGraph = reloadNetworkGraph;
window.renderNetworkGraph = renderNetworkGraph;
window.showNetworkNodeCard = showNetworkNodeCard;
window.closeNetworkNodeCard = closeNetworkNodeCard;
window.centerNetworkOnSelectedNode = centerNetworkOnSelectedNode;
window.openClusterFromNetworkCard = openClusterFromNetworkCard;
window.filterSharedFromNetworkCard = filterSharedFromNetworkCard;
window.fitNetworkGraph = fitNetworkGraph;
window.toggleNetworkPhysics = toggleNetworkPhysics;
window.loadClusterCoOccurrences = loadClusterCoOccurrences;
window.filterClusterSharedImages = filterClusterSharedImages;
window.clearClusterSharedFilter = clearClusterSharedFilter;
window.jumpToCluster = jumpToCluster;
window.openNetworkForActiveCluster = openNetworkForActiveCluster;
window.handleNetworkPersonChange = handleNetworkPersonChange;

// Findbuch-Synchronisation & Pfarreien-Kataster (Phase 3)
window.handleFindbuchFileSelected = handleFindbuchFileSelected;
window.previewFindbuchSync = previewFindbuchSync;
window.applyFindbuchSync = applyFindbuchSync;
window.initParishGazetteer = initParishGazetteer;
window.populateModalGeoreference = populateModalGeoreference;
window.saveModalGeoreference = saveModalGeoreference;
window.onParishGazetteerSelected = onParishGazetteerSelected;
window.detectNearestChurchForModal = detectNearestChurchForModal;
window.renderModalGeoMap = renderModalGeoMap;

// Konservatorische Zustandsdokumentation & Biometrisches Lebenszeit-Tracking (Phase 4)
window.initConservationTypes = initConservationTypes;
window.populateModalConservation = populateModalConservation;
window.selectPreservationLevelUI = selectPreservationLevelUI;
window.reloadModalDamages = reloadModalDamages;
window.toggleDamageDrawMode = toggleDamageDrawMode;
window.addModalDamage = addModalDamage;
window.deleteCurrentModalDamage = deleteCurrentModalDamage;
window.saveModalPreservationStatus = saveModalPreservationStatus;
window.openPersonLifelineModal = openPersonLifelineModal;
window.closePersonLifelineModal = closePersonLifelineModal;
window.saveActiveClusterBiography = saveActiveClusterBiography;
window.mergeClusterFromSuggestion = mergeClusterFromSuggestion;

window.openActiveClusterLifeline = function() {
  const cluster = window.activeCluster;
  const clusterId = cluster && (cluster.cluster_id || cluster.id);
  if (!clusterId) {
    window.showToast && window.showToast('Kein aktives Personen-Cluster ausgewählt.', 'warning');
    return;
  }
  openPersonLifelineModal(clusterId, cluster.label || cluster.name || 'Personen-Cluster');
};

// Initialisierung bei Start
if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', () => {
    fetchCurrentUser();
    initViewerKioskReset();
    initParishGazetteer();
    initConservationTypes();
  });
} else {
  fetchCurrentUser();
  initViewerKioskReset();
  initParishGazetteer();
  initConservationTypes();
}

console.info('ArchiveApp ES6 Core Modules erfolgreich initialisiert.');
