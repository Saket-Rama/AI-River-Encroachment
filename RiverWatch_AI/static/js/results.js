/* Results Dashboard: fetch analysis record, render stats, overlays, Leaflet map, and verification */

document.addEventListener('DOMContentLoaded', async () => {
  const pathParts = window.location.pathname.split('/').filter(Boolean);
  let analysisId = null;
  if (pathParts[0] === 'results' && pathParts[1]) {
    analysisId = parseInt(pathParts[1], 10);
  } else {
    const params = new URLSearchParams(window.location.search);
    if (params.get('id')) analysisId = parseInt(params.get('id'), 10);
  }

  const emptyState = document.getElementById('resultsEmptyState');
  const mainView = document.getElementById('resultsMainView');
  const pickerBody = document.getElementById('resultsPickerBody');

  if (!analysisId || Number.isNaN(analysisId)) {
    emptyState.classList.remove('hidden');
    try {
      const hist = await RiverWatchAPI.request('/api/analysis/history');
      const rows = hist.records || [];
      if (!rows.length) {
        pickerBody.innerHTML = '<tr><td colspan="6" class="text-secondary">No analyses recorded yet. <a href="/analysis" class="fw-600">Run your first analysis &rarr;</a></td></tr>';
      } else {
        pickerBody.innerHTML = rows.map((r) => `
          <tr>
            <td class="fw-600">RW-${r.analysis_id}</td>
            <td>${RiverWatchAPI.escapeHtml(r.locality)}</td>
            <td>${RiverWatchAPI.escapeHtml(RiverWatchAPI.formatDate(r.analysis_date))}</td>
            <td><span class="badge badge--secondary">${RiverWatchAPI.escapeHtml(r.analysis_status)}</span></td>
            <td><span class="badge badge--warning">${RiverWatchAPI.escapeHtml(r.verification_status)}</span></td>
            <td><a href="/results/${r.analysis_id}" class="btn btn--primary btn--sm">Open Results</a></td>
          </tr>
        `).join('');
      }
    } catch (err) {
      pickerBody.innerHTML = `<tr><td colspan="6" class="form-error">${RiverWatchAPI.escapeHtml(err.message)}</td></tr>`;
    }
    return;
  }

  mainView.classList.remove('hidden');

  async function loadRecord() {
    const data = await RiverWatchAPI.request(`/api/analysis/${analysisId}`);
    const rec = data.record;
    const meta = data.metadata || {};
    const artifacts = data.artifacts || {};

    document.getElementById('resIdBadge').textContent = `RW-${rec.analysis_id}`;
    const pBadge = document.getElementById('resPipelineBadge');
    pBadge.textContent = rec.analysis_status;
    pBadge.className = `badge ${rec.analysis_status === 'Completed' ? 'badge--success' : (rec.analysis_status === 'Partial Data' ? 'badge--warning' : 'badge--error')}`;

    const vBadge = document.getElementById('resVerifyBadge');
    vBadge.textContent = rec.verification_status;
    vBadge.className = `badge ${rec.verification_status === 'Verified' ? 'badge--success' : (rec.verification_status === 'Disputed' ? 'badge--error' : 'badge--warning')}`;

    document.getElementById('resLocalityTitle').textContent = rec.locality;
    document.getElementById('resTimestampMeta').textContent =
      `Analyzed on ${RiverWatchAPI.formatDate(rec.analysis_date)} • Submitted by ${rec.analyst_name} (${rec.analyst_department}) • Rainfall Scenario: ${meta.rainfall_scenario || 'Moderate'}`;

    document.getElementById('downloadReportBtn').href = artifacts.report_pdf || '#';
    document.getElementById('disclaimerBanner').innerHTML =
      `<strong>Model Prediction vs. Official Verification:</strong> ${RiverWatchAPI.escapeHtml(meta.disclaimer || '')}`;

    // Verification Box
    const verifyBox = document.getElementById('verificationCurrentBox');
    if (rec.verification_status === 'Verified') {
      verifyBox.className = 'alert alert--success mb-16 text-14';
      verifyBox.innerHTML = `<strong>Verified Finding:</strong> Signed off by ${RiverWatchAPI.escapeHtml(rec.verifier_name || 'Authorized Officer')} on ${RiverWatchAPI.escapeHtml(RiverWatchAPI.formatDate(rec.verified_at))}.`;
    } else if (rec.verification_status === 'Disputed') {
      verifyBox.className = 'alert alert--error mb-16 text-14';
      verifyBox.innerHTML = `<strong>Disputed Finding:</strong> Flagged by ${RiverWatchAPI.escapeHtml(rec.verifier_name || 'Authorized Officer')} for re-survey.`;
    } else {
      verifyBox.className = 'alert alert--warning mb-16 text-14';
      verifyBox.innerHTML = '<strong>AI Prediction Only:</strong> Pending field survey and human verification.';
    }
    document.getElementById('verifyStatusSelect').value = rec.verification_status;
    document.getElementById('verifyNotesInput').value = rec.verification_notes || '';

    // Handle Model Unavailable State Honestly
    const unavailBanner = document.getElementById('modelUnavailableBanner');
    const kpiGrid = document.getElementById('kpiStatsGrid');
    const layerSelect = document.getElementById('overlayLayerSelect');

    if (!meta.model_available) {
      unavailBanner.classList.remove('hidden');
      unavailBanner.innerHTML = `<strong>Trained U-Net Model Unavailable:</strong> ${RiverWatchAPI.escapeHtml(meta.model_unavailable_reason || 'No trained model loaded.')} Only the validated original image preview is displayed.`;
      kpiGrid.classList.add('hidden');
      layerSelect.value = 'preview';
    } else {
      unavailBanner.classList.add('hidden');
      kpiGrid.classList.remove('hidden');

      const risk = meta.flood_risk || {};
      const enc = meta.encroachment || {};
      document.getElementById('statHighRisk').textContent = `${risk.high_risk_pct ?? 0}%`;
      document.getElementById('statModRisk').textContent = `${risk.moderate_risk_pct ?? 0}%`;
      document.getElementById('statLowRisk').textContent = `${risk.low_risk_pct ?? 0}%`;
      document.getElementById('statEncroach').textContent = `${enc.encroached_polygons_count ?? 0} zones`;
      document.getElementById('statEncroachSub').textContent =
        `${enc.encroached_area_pct_of_builtup ?? 0}% of detected built-up area` +
        (enc.encroached_area_sq_meters !== null && enc.encroached_area_sq_meters !== undefined
          ? ` (${enc.encroached_area_sq_meters} m²)`
          : '');
    }

    // Supporting Data Audit
    const avail = meta.data_availability || {};
    const auditItems = [
      { label: 'U-Net Model', ok: Boolean(meta.model_available), note: meta.model_available ? 'Loaded models/unet_model.keras' : 'Missing trained weights' },
      { label: 'Georeferenced CRS', ok: Boolean(meta.is_georeferenced), note: meta.is_georeferenced ? meta.crs : 'Pixel-space image (non-GeoTIFF)' },
      { label: 'DEM Elevation', ok: Boolean(avail.dem && avail.dem.available), note: (avail.dem && (avail.dem.source_file || avail.dem.reason)) || 'Unavailable' },
      { label: 'Official Boundary', ok: Boolean(avail.official_protection_boundary && avail.official_protection_boundary.available), note: (avail.official_protection_boundary && avail.official_protection_boundary.source_file) || 'Derived geometric buffer fallback' },
      { label: 'Historical Flood Data', ok: Boolean(avail.historical_flood && avail.historical_flood.historical_flood_available), note: (avail.historical_flood && avail.historical_flood.note) || 'Unavailable' },
    ];
    document.getElementById('dataAuditList').innerHTML = auditItems.map((item) => `
      <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:8px; padding-bottom:8px; border-bottom:1px solid var(--color-border);">
        <div>
          <div class="text-14 fw-600">${RiverWatchAPI.escapeHtml(item.label)}</div>
          <div class="text-12 text-secondary">${RiverWatchAPI.escapeHtml(item.note)}</div>
        </div>
        <span class="badge ${item.ok ? 'badge--success' : 'badge--warning'}">${item.ok ? 'Available' : 'Unavailable'}</span>
      </div>
    `).join('');

    // Render Interactive Leaflet Map
    document.getElementById('mapModeDesc').textContent = meta.is_georeferenced
      ? `Georeferenced GIS Map (${meta.crs}) with GeoJSON overlays.`
      : 'Non-georeferenced optical imagery loaded in Leaflet pixel-coordinate inspection mode.';

    const initialLayerKey = meta.model_available ? layerSelect.value : 'preview';
    await RiverWatchMap.render({
      containerId: 'leafletMap',
      isGeoreferenced: Boolean(meta.is_georeferenced),
      boundsWgs84: meta.bounds_wgs84,
      imageDimensions: meta.image_dimensions,
      overlayUrl: artifacts[initialLayerKey] || artifacts.preview,
      encroachmentGeoUrl: artifacts.encroachment_geojson,
      floodRiskGeoUrl: artifacts.flood_risk_geojson,
    });

    layerSelect.onchange = () => {
      const nextUrl = artifacts[layerSelect.value] || artifacts.preview;
      RiverWatchMap.swapOverlayImage(nextUrl);
    };

    // Visual Plates Grid
    const plates = [
      { key: 'preview', title: 'Original Satellite Input', tag: 'Source Imagery' },
      { key: 'river', title: 'River Segmentation Mask', tag: 'U-Net Water Class' },
      { key: 'builtup', title: 'Built-up Area Segmentation', tag: 'U-Net Impervious Class' },
      { key: 'encroachment', title: 'Potential Encroachment Overlay', tag: 'Boundary Intersection' },
      { key: 'flood_risk', title: 'Preliminary Flood-Risk Overlay', tag: 'Multi-Factor Vulnerability' },
    ];
    document.getElementById('visualPlatesGrid').innerHTML = plates
      .filter((p) => Boolean(artifacts[p.key]))
      .map((p) => `
        <article class="plate-card">
          <img src="${artifacts[p.key]}" alt="${RiverWatchAPI.escapeHtml(p.title)}" />
          <div class="plate-card__caption" style="display:flex; justify-content:space-between; align-items:center;">
            <span>${RiverWatchAPI.escapeHtml(p.title)}</span>
            <span class="badge badge--primary">${RiverWatchAPI.escapeHtml(p.tag)}</span>
          </div>
        </article>
      `).join('');
  }

  document.getElementById('verifyForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const status = document.getElementById('verifyStatusSelect').value;
    const notes = document.getElementById('verifyNotesInput').value.trim();
    try {
      await RiverWatchAPI.request(`/api/analysis/${analysisId}/verify`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ verification_status: status, verification_notes: notes }),
      });
      await loadRecord();
    } catch (err) {
      alert(err.message || 'Could not update verification status.');
    }
  });

  try {
    await loadRecord();
  } catch (err) {
    mainView.innerHTML = `<div class="alert alert--error">${RiverWatchAPI.escapeHtml(err.message)}</div>`;
  }
});
