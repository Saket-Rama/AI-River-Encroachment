/* Leaflet.js Interactive GIS Map & Pixel-Space Overlay Renderer */

window.RiverWatchMap = (() => {
  let mapInstance = null;
  let activeOverlayLayer = null;
  let encroachmentGeoLayer = null;
  let floodRiskGeoLayer = null;

  function clearMap() {
    if (mapInstance) {
      mapInstance.remove();
      mapInstance = null;
    }
    activeOverlayLayer = null;
    encroachmentGeoLayer = null;
    floodRiskGeoLayer = null;
  }

  async function render(options) {
    const {
      containerId,
      isGeoreferenced,
      boundsWgs84,
      imageDimensions,
      overlayUrl,
      encroachmentGeoUrl,
      floodRiskGeoUrl,
    } = options;

    clearMap();
    const container = document.getElementById(containerId);
    if (!container || typeof L === 'undefined') return;

    if (isGeoreferenced && Array.isArray(boundsWgs84) && boundsWgs84.length === 4) {
      const [west, south, east, north] = boundsWgs84;
      const leafletBounds = L.latLngBounds([south, west], [north, east]);

      mapInstance = L.map(containerId, { zoomControl: true });
      L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
        attribution: '&copy; OpenStreetMap contributors',
        maxZoom: 19,
      }).addTo(mapInstance);

      if (overlayUrl) {
        activeOverlayLayer = L.imageOverlay(overlayUrl, leafletBounds, { opacity: 0.78 }).addTo(mapInstance);
      }

      if (floodRiskGeoUrl) {
        try {
          const geo = await RiverWatchAPI.request(floodRiskGeoUrl);
          floodRiskGeoLayer = L.geoJSON(geo, {
            style: (feature) => {
              const lbl = feature.properties && feature.properties.label;
              const col = lbl === 'High' ? '#DC4C4C' : '#E9A23B';
              return { color: col, weight: 1.5, fillColor: col, fillOpacity: 0.25 };
            },
            onEachFeature: (feature, layer) => {
              const lbl = (feature.properties && feature.properties.label) || 'Risk Zone';
              layer.bindPopup(`<strong>${RiverWatchAPI.escapeHtml(lbl)} Flood Vulnerability</strong><br/>Preliminary Multi-Factor Estimate`);
            },
          }).addTo(mapInstance);
        } catch (_) {}
      }

      if (encroachmentGeoUrl) {
        try {
          const encGeo = await RiverWatchAPI.request(encroachmentGeoUrl);
          encroachmentGeoLayer = L.geoJSON(encGeo, {
            style: { color: '#DC4C4C', weight: 2, fillColor: '#DC4C4C', fillOpacity: 0.45 },
            onEachFeature: (_f, layer) => {
              layer.bindPopup('<strong>Potential Encroachment</strong><br/>Requires Field Survey Verification');
            },
          }).addTo(mapInstance);
        } catch (_) {}
      }

      mapInstance.fitBounds(leafletBounds);
      return;
    }

    // Non-georeferenced satellite image: Leaflet CRS.Simple image viewer
    const width = (imageDimensions && imageDimensions.width) || 800;
    const height = (imageDimensions && imageDimensions.height) || 600;
    const pixelBounds = [[0, 0], [height, width]];

    mapInstance = L.map(containerId, {
      crs: L.CRS.Simple,
      minZoom: -3,
      maxZoom: 3,
      zoomControl: true,
    });

    if (overlayUrl) {
      activeOverlayLayer = L.imageOverlay(overlayUrl, pixelBounds).addTo(mapInstance);
    }
    mapInstance.fitBounds(pixelBounds);
  }

  function swapOverlayImage(newUrl) {
    if (activeOverlayLayer && newUrl) {
      activeOverlayLayer.setUrl(newUrl);
    }
  }

  return { render, swapOverlayImage };
})();
