/* Analysis Console: drag-and-drop upload, preview, system readiness check, and pipeline execution */

document.addEventListener('DOMContentLoaded', () => {
  const dropzone = document.getElementById('dropzone');
  const fileInput = document.getElementById('satelliteInput');
  const fileMetaBar = document.getElementById('fileMetaBar');
  const fileNameText = document.getElementById('fileNameText');
  const fileDetailsText = document.getElementById('fileDetailsText');
  const previewBox = document.getElementById('imagePreviewBox');
  const previewEl = document.getElementById('imagePreviewEl');
  const localityInput = document.getElementById('localityInput');
  const rainfallSelect = document.getElementById('rainfallSelect');
  const analyzeBtn = document.getElementById('analyzeBtn');
  const analysisForm = document.getElementById('analysisForm');
  const errorBox = document.getElementById('analysisErrorBox');
  const readinessBanner = document.getElementById('systemReadinessBanner');
  const progressPanel = document.getElementById('progressPanel');
  const historyBody = document.getElementById('historyTableBody');

  let selectedFile = null;

  function updateAnalyzeButtonState() {
    analyzeBtn.disabled = !(selectedFile && localityInput.value.trim().length >= 2);
  }

  function handleSelectedFile(file) {
    errorBox.classList.add('hidden');
    if (!file) return;

    const ext = file.name.split('.').pop().toLowerCase();
    if (!['tif', 'tiff', 'png', 'jpg', 'jpeg'].includes(ext)) {
      errorBox.textContent = 'Unsupported file format. Please upload GeoTIFF (.tif/.tiff), PNG, or JPEG.';
      errorBox.classList.remove('hidden');
      selectedFile = null;
      updateAnalyzeButtonState();
      return;
    }

    selectedFile = file;
    fileNameText.textContent = file.name;
    const sizeMb = (file.size / (1024 * 1024)).toFixed(2);
    fileDetailsText.textContent = `Format: .${ext.toUpperCase()} • File Size: ${sizeMb} MB`;
    fileMetaBar.classList.remove('hidden');

    if (['png', 'jpg', 'jpeg'].includes(ext)) {
      const reader = new FileReader();
      reader.onload = (e) => {
        previewEl.src = e.target.result;
        previewBox.classList.remove('hidden');
      };
      reader.readAsDataURL(file);
    } else {
      previewBox.classList.add('hidden');
      fileDetailsText.textContent += ' • GeoTIFF raster preview will render server-side after ingestion.';
    }

    updateAnalyzeButtonState();
  }

  dropzone.addEventListener('click', () => fileInput.click());
  dropzone.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      fileInput.click();
    }
  });

  ['dragenter', 'dragover'].forEach((evtName) => {
    dropzone.addEventListener(evtName, (e) => {
      e.preventDefault();
      dropzone.classList.add('is-dragover');
    });
  });

  ['dragleave', 'drop'].forEach((evtName) => {
    dropzone.addEventListener(evtName, (e) => {
      e.preventDefault();
      dropzone.classList.remove('is-dragover');
    });
  });

  dropzone.addEventListener('drop', (e) => {
    if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleSelectedFile(e.dataTransfer.files[0]);
    }
  });

  fileInput.addEventListener('change', () => {
    if (fileInput.files && fileInput.files.length > 0) {
      handleSelectedFile(fileInput.files[0]);
    }
  });

  localityInput.addEventListener('input', updateAnalyzeButtonState);

  function setStepState(id, state, text) {
    const el = document.getElementById(id);
    if (!el) return;
    el.classList.remove('is-active', 'is-done');
    if (state === 'active') el.classList.add('is-active');
    if (state === 'done') el.classList.add('is-done');
    el.lastElementChild.textContent = text;
  }

  analysisForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (!selectedFile) return;

    errorBox.classList.add('hidden');
    analyzeBtn.disabled = true;
    analyzeBtn.textContent = 'Running Pipeline...';
    progressPanel.classList.remove('hidden');

    setStepState('stepPreprocess', 'active', 'Running');
    setStepState('stepSegment', '', 'Pending');
    setStepState('stepEncroach', '', 'Pending');
    setStepState('stepFlood', '', 'Pending');

    const stepTimer1 = setTimeout(() => {
      setStepState('stepPreprocess', 'done', 'Done');
      setStepState('stepSegment', 'active', 'Running U-Net');
    }, 600);

    const stepTimer2 = setTimeout(() => {
      setStepState('stepSegment', 'done', 'Done');
      setStepState('stepEncroach', 'active', 'Intersecting');
    }, 1400);

    const stepTimer3 = setTimeout(() => {
      setStepState('stepEncroach', 'done', 'Done');
      setStepState('stepFlood', 'active', 'Generating Map & PDF');
    }, 2200);

    const formData = new FormData();
    formData.append('satellite_image', selectedFile);
    formData.append('locality', localityInput.value.trim());
    formData.append('rainfall_scenario', rainfallSelect.value);

    try {
      const resp = await RiverWatchAPI.request('/api/analysis/run', {
        method: 'POST',
        body: formData,
      });
      clearTimeout(stepTimer1);
      clearTimeout(stepTimer2);
      clearTimeout(stepTimer3);
      ['stepPreprocess', 'stepSegment', 'stepEncroach', 'stepFlood'].forEach((id) =>
        setStepState(id, 'done', 'Complete')
      );
      window.location.href = resp.redirect_url;
    } catch (err) {
      clearTimeout(stepTimer1);
      clearTimeout(stepTimer2);
      clearTimeout(stepTimer3);
      errorBox.textContent = err.message || 'Analysis failed.';
      errorBox.classList.remove('hidden');
      analyzeBtn.disabled = false;
      analyzeBtn.textContent = 'Analyze Image';
    }
  });

  async function loadSystemStatus() {
    try {
      const status = await RiverWatchAPI.request('/api/analysis/system-status');
      if (status.unet_model_available) {
        readinessBanner.className = 'alert alert--success mb-24';
        readinessBanner.innerHTML =
          `<strong>AI Model Ready:</strong> Trained U-Net loaded (<code>${RiverWatchAPI.escapeHtml(status.unet_model_path)}</code>). ` +
          `Reference GIS layers detected — DEM: ${status.dem_files_count}, Protection Boundaries: ${status.boundary_files_count}, Rainfall/Flood Records: ${status.rainfall_files_count}.`;
      } else {
        readinessBanner.className = 'alert alert--warning mb-24';
        const tfNote = status.tensorflow_available ? '' : ' TensorFlow native runtime is currently unavailable/blocked on this host.';
        const rioNote = status.rasterio_available ? '' : ' Rasterio GeoTIFF driver is unavailable on this host.';
        readinessBanner.innerHTML =
          `<strong>Trained U-Net Model Unavailable:</strong> Expected weights at <code>${RiverWatchAPI.escapeHtml(status.unet_model_path)}</code>.${RiverWatchAPI.escapeHtml(tfNote + rioNote)} ` +
          `Uploads will be validated and archived honestly as <em>Model Unavailable</em> without fabricating predictions until trained weights and runtime are available.`;
      }
    } catch (err) {
      readinessBanner.className = 'alert alert--error mb-24';
      readinessBanner.textContent = `Unable to verify model readiness: ${err.message}`;
    }
  }

  async function loadHistory() {
    try {
      const data = await RiverWatchAPI.request('/api/analysis/history');
      const rows = data.records || [];
      if (!rows.length) {
        historyBody.innerHTML = '<tr><td colspan="7" class="text-secondary">No analyses have been recorded yet.</td></tr>';
        return;
      }
      historyBody.innerHTML = rows.map((r) => {
        const statusCls = r.analysis_status === 'Completed'
          ? 'badge--success'
          : (r.analysis_status === 'Partial Data' ? 'badge--warning' : 'badge--error');
        const verifyCls = r.verification_status === 'Verified'
          ? 'badge--success'
          : (r.verification_status === 'Disputed' ? 'badge--error' : 'badge--warning');
        return `
          <tr>
            <td class="fw-600">RW-${r.analysis_id}</td>
            <td>${RiverWatchAPI.escapeHtml(r.locality)}</td>
            <td>${RiverWatchAPI.escapeHtml(r.analyst_name)}</td>
            <td>${RiverWatchAPI.escapeHtml(RiverWatchAPI.formatDate(r.analysis_date))}</td>
            <td><span class="badge ${statusCls}">${RiverWatchAPI.escapeHtml(r.analysis_status)}</span></td>
            <td><span class="badge ${verifyCls}">${RiverWatchAPI.escapeHtml(r.verification_status)}</span></td>
            <td><a href="/results/${r.analysis_id}" class="btn btn--secondary btn--sm">View Dashboard</a></td>
          </tr>
        `;
      }).join('');
    } catch (err) {
      historyBody.innerHTML = `<tr><td colspan="7" class="form-error">${RiverWatchAPI.escapeHtml(err.message)}</td></tr>`;
    }
  }

  loadSystemStatus();
  loadHistory();
});
