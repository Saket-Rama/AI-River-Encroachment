# RiverWatch AI - Reference Geospatial Data Directory

This folder stores supporting geographical datasets used alongside satellite segmentation outputs.

## Subdirectories
- `dem/` — Digital Elevation Model (`.tif`) rasters (e.g., SRTM 30m / Copernicus DEM) clipped to monitored river basins.
- `boundaries/` — Official river protection / floodway boundary files (`.geojson`, `.shp`, `.gpkg`) defining statutory no-development corridors.
- `rainfall/` — Historical flood records and rainfall intensity baseline files (`.json` / `.csv`) indexed by locality or basin.

## Availability Integrity
If a required dataset (DEM, official protection boundary, or historical flood record) is not present for an analyzed locality/coordinate extent, RiverWatch AI reports its exact availability status (`Available` vs `Unavailable`) and never invents synthetic elevation or flood records.
