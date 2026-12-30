# COMS-1 Weather Analysis — first application build

This application uses the **existing reconstructed grayscale composites** supplied in `Images(1).zip`. It does not decode IQ, CADUs or LRIT payloads at runtime.

## Run on Windows

1. Install Python 3.10 or newer.
2. Extract this project folder.
3. Double-click `run_windows.bat`.
4. Wait for dependencies to install and the server to start.
5. Open http://127.0.0.1:8000 in a browser.

Manual start:

```powershell
py -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
python -m uvicorn backend.main:app --reload
```

## Included

- Nine reconstructed grayscale composites: IR1, SWIR and WV across three UTC observations.
- Original pixel-value (DN) display.
- Provisional LUT mapping using Type-3 calibration LUTs extracted from the supplied LRIT image headers. These are not yet validated physical brightness temperatures.
- Pixel statistics for valid DN 1–237.
- DN 0 reported separately as unclassified; DN 238–255 excluded because their supplied LUT entries are zero.
- IR1 pixel fraction below 235 K, explicitly labelled as a threshold diagnostic rather than total cloud fraction.
- Historical observation selection.
- Three-panel multi-channel comparison viewer for IR1 (10.8 μm), WV (6.7 μm) and SWIR (3.7 μm).
- Shared UTC observation and display-product controls, per-panel channel selectors, adjustable overlay opacity, and synchronized pan/zoom across all three geographic maps.
- Cloud-region segmentation, candidate temporal association, a selectable Visual Track Explorer, geographic centroid path, per-observation region context, and CSV exports.
- Selected-track multi-channel context grid: IR1, WV and SWIR at each of the three observations, centred on the candidate track position. The segmentation boundary is shown only in the channel used to create the track; other channels are geographic context comparisons.
- Track Comparison workspace: select any two candidate tracks from the current tracking run; compare status, observation continuity, start/latest region area, area change, mean-DN change, latest centroid displacement and apparent speed; view both geographic centroid paths on a shared plot; inspect timestamp-by-timestamp region and position values.

## Scientific boundaries

- The data are from 2019-05-12. This is a historical replay, not live weather.
- The supplied LRIT headers identify LUT units as KELVIN. However, the supplied decoder converts compressed LRIT payloads to 8-bit grayscale PNGs. Original DN preservation has not been independently verified, so the application labels the LUT output provisional.
- The valid calibration interval is currently treated as DN 1–237, based on the supplied LUT diagnostics. DN 0 is not silently interpreted as space or cloud.
- The IR1 fraction whose reconstructed PNG values map below 235 K is a provisional pixel statistic. It is **not** a validated cold-cloud fraction, cloud fraction, rainfall estimate, or cloud-top height.
- No surface relative humidity, atmospheric profile, wind speed/direction, cloud-top altitude, or rainfall retrieval is presented.
- Geographic navigation is implemented using the supplied COMS-1 GEOS metadata. Independent coastline/control-point validation, cloud-top parallax and terrain correction remain outstanding.
- Pixel preservation relative to an independent decoder has not yet been demonstrated. The application does not claim independent validation of the reconstruction.

## Project layout

```text
backend/main.py                 FastAPI endpoints and LUT-based calculations
frontend/index.html             Dashboard
frontend/styles.css             Dashboard styling
frontend/app.js                 Observation and channel controls
data/images/                    Nine reconstructed PNG composites
data/lrit/                      Supplied LRIT source files (used to extract LUTs)
data/metadata/manifest.json     Image manifest
data/metadata/calibration_luts.json  Channel LUTs extracted from LRIT headers
```

## API

- `GET /api/observations`
- `GET /api/metrics/{image_id}`
- `GET /api/product/{image_id}/brightness-temperature.png`

Interactive API documentation: http://127.0.0.1:8000/docs

See `validation/lrit_pixel_provenance_audit.md` for the evidence and remaining validation gaps.

## Geostationary navigation (new)

- Projection and CFAC/LFAC/COFF/LOFF are read from LRIT image navigation records.
- Segment Identification records (type 128 in these supplied files) were used to verify that segment start lines are contiguous and the composite starts at LRIT line 1.
- Click a point on the satellite image to query its latitude/longitude.
- API: `GET /api/navigation/{image_id}` and `GET /api/coordinate/{image_id}?x=...&y=...`.
- The centre reference pixel (PNG x=772, y=1009) maps to the sub-satellite point (0°, 128.2°E), a basic internal consistency check.
- Coordinates are geostationary ellipsoid surface-intersection estimates. Cloud-top parallax and terrain elevation are not corrected. Pixels beyond the visible Earth disk return no coordinate.


## Geographic map workspace (new)
- Select **Geographic map** in the left sidebar.
- Choose observation, spectral channel and map product.
- The backend warps the reconstructed satellite PNG from its COMS-1 geostationary (GEOS) scan grid into EPSG:3857 (Web Mercator) using pure NumPy/Python formulas; no pyproj native DLL is required.
- The browser displays the warped image over OpenStreetMap using Leaflet.
- API metadata: `GET /api/map/{image_id}?product=dn|bt`
- Overlay PNG: `GET /api/map-image/{image_id}.png?product=dn|bt`
- The map uses the supplied LRIT geostationary projection metadata and pure NumPy/Python transformations (no `pyproj` dependency). Map imagery is historical; it is not a live weather feed.
- Surface geolocation only: cloud parallax, terrain elevation and independent ground-control validation remain outstanding.
- Original digital-count preservation remains unverified, so BT overlay remains explicitly provisional.


## Navigation correction (9 November 2026)
The vertical scan-angle sign in the earlier map warp was reversed. The current version uses the GEOS sweep-y convention consistently: positive scan-y is northward, while the supplied negative LFAC maps increasing image line numbers southward. The implementation is numerically cross-checked against PROJ; independent coastline/control-point validation remains outstanding. Side-edge scanline artefacts are retained rather than removed using an unsupported DN threshold. The coordinate at PNG pixel (528,664) is therefore 16.020381°N, 116.575095°E, not south. See `validation/navigation_validation.md`.


## Multi-channel comparison workspace (new)
- Select **Multi-channel viewer** in the left sidebar.
- Compare any combination of IR1, WV and SWIR for one shared UTC observation.
- All three panels use geographic Web-Mercator overlays and synchronized map center/zoom.
- Change the shared observation time or DN/provisional-BT display product; select each panel's channel independently. Overlay opacity and fit-to-footprints controls are provided.
- The viewer does not fuse channels or claim that their pixel values are directly interchangeable. Channel-specific spectral responses and provisional calibration status still apply.

## Validation
From the project root, run `python validation/smoke_test.py` to exercise the home page, observation API, DN/BT map endpoints for all nine images, and the two navigation reference pixels. This smoke test does not replace independent coastline/control-point validation.


## Multi-channel viewer improvements (November 2026)

- The comparison workspace opens one zoom level closer to the shared geographic footprint while retaining a common map centre and synchronized pan/zoom.
- A shared crosshair follows pointer movement in any of the three maps and displays the same surface latitude/longitude in all panels. Clicking pins the displayed coordinate. Cloud-top parallax is not corrected.
- Added an optional `enhanced` display product using a per-image 2nd–98th percentile grayscale stretch. This is a visualization-only transformation: source PNG pixels, DN metrics, and calibration inputs are not modified. Stretch limits are returned in map metadata. Because the stretch is calculated independently per image, displayed grayscale intensity must not be compared quantitatively between channels or observation times. Select `Original grayscale DN` for un-stretched values.
- The default comparison display is enhanced contrast to improve visual interpretation of the WV channel. The BT product remains provisional.


## Temporal analysis workspace (November 2026)
- Select **Temporal analysis** in the left sidebar.
- Replay the three available UTC observations for IR1, WV or SWIR with play/pause, previous/next and 0.5×/1×/2× playback controls.
- Adjacent-observation difference images are now generated by independently inverse-mapping each observation onto a shared regular EPSG:4326 latitude/longitude grid using the common COMS-1 GEOS navigation metadata.
- Sampling uses nearest neighbour to preserve reconstructed integer DN values; no interpolation is applied to the DN samples.
- The grid footprint is based on the smaller source image in each pair. Actual valid overlap is calculated per grid cell after checking Earth visibility, source-image coverage and valid DN range.
- Difference statistics report valid overlap pixels and percentage, geometric overlap, mean absolute DN change, median signed DN change and the 95th percentile absolute DN change.
- Only paired values in DN 1–237 are included. DN 0 and DN 238–255 are excluded. The symmetric diverging colour scale is display-only.
- This is **navigation-based geographic co-registration**, not feature-based registration. No sub-pixel feature shift is estimated. Independent coastline/control-point validation, cloud-top parallax and terrain correction remain outstanding.
- These are differences in reconstructed grayscale PNG values, **not** calibrated radiance or brightness-temperature changes. No cloud-motion vectors or forecast are claimed.
- API: `GET /api/temporal-difference/{from_id}/{to_id}` for statistics and `GET /api/temporal-difference-image/{from_id}/{to_id}.png` for the visualization.
- The third observation has incomplete coverage: IR1 926 rows; WV 618 rows; SWIR 618 rows. The common geographic grid and valid overlap therefore vary by channel and time pair.

The global observation/channel/product controls are now scoped to the Satellite analysis workspace; the Multi-channel viewer and Temporal analysis each retain their own controls to avoid duplicate selectors.


### Geographic temporal registration update (November 2026)
- All six adjacent-observation comparisons (three channels × two time pairs) now resample both source images independently onto a shared EPSG:4326 grid.
- The API reports geographic bounds, grid spacing, valid overlap percentage, source coverage, mask policy and registration caveats. `registration_error_pixels` is intentionally null because no independent ground-control or feature-based residual estimate exists.
- Validation command: `python validation/temporal_smoke_test.py`. It verifies all six registered statistics and PNG endpoints. Passing this test confirms software operation and common-grid sampling, not absolute geolocation accuracy.

## Experimental apparent cloud-feature displacement

The Temporal Analysis workspace includes a sparse block-matching experiment for each adjacent observation pair. It samples both observations on the same navigation-derived EPSG:4326 grid, downsamples the grid by 2, and uses normalized cross-correlation (NCC) on small image patches to estimate apparent texture displacement. The overlay reports accepted vector count, mean NCC, and median displacement in common-grid pixels.

This is **not** a wind retrieval or validated atmospheric motion vector (AMV) product. It does not estimate cloud-top height, correct cloud parallax, apply operational AMV quality control, or independently validate geolocation. Low vector counts—especially in low-texture WV imagery—must be treated as insufficient tracking evidence, not as zero wind. DN values remain reconstructed grayscale counts with unverified radiometric provenance.

API:
- `GET /api/cloud-motion/{from_id}/{to_id}` — sparse displacement metadata and accepted vectors.
- `GET /api/cloud-motion-image/{from_id}/{to_id}.png` — image with accepted displacement vectors overlaid.

## Apparent-displacement vector export
When a temporal observation pair is selected, the Apparent Cloud-Feature Displacement panel enables **Export accepted vectors (CSV)**. The export includes all accepted vectors (high and moderate correlation-quality classes), their source channel and UTC interval, common-grid coordinates, start/end latitude-longitude, apparent displacement, apparent speed, bearing, NCC score, uniqueness score, and confidence class. It does not include rejected blocks or stationary matches. The CSV is an audit/export of the experimental image-feature matcher; its geographic speed is not validated atmospheric wind.

Direct API: `/api/cloud-motion-export/{from_id}/{to_id}.csv`.

### Individual apparent-displacement vector audit

In Temporal Analysis, select a channel and an interval with accepted vectors. The
Individual Vector Audit selector displays the source 9×9 matching patch and the
matched target 9×9 patch for each accepted vector, alongside its geographic
coordinates, grid shift, distance, apparent speed, bearing, NCC and uniqueness.
The patch view is a diagnostic of the matcher input/output, not independent proof
that a physical cloud feature was tracked. CSV export remains available for the
full accepted-vector list.

## Cloud detection and segmentation

Open **Cloud segmentation** in the sidebar, choose an observation and channel, then run detection. The default method thresholds reconstructed grayscale DN at a selected percentile and labels 8-connected regions. You can adjust bright/dark polarity, percentile, and minimum component area. The app displays a coloured mask overlay and a region inventory with pixel area, mean DN, image centroid, and approximate navigation-derived latitude/longitude. Use **Export inventory CSV** to save the detected region list.

These are exploratory image regions, not validated meteorological cloud objects. DN values are reconstructed and not verified original counts; threshold segmentation can merge adjacent structures or include non-cloud texture. Pixel area is in image pixels, not km². The feature is intended as a first-pass inventory for later region selection and cross-channel/time comparison.


## Cloud Region Tracking

The Cloud Region Tracking workspace associates segmented image regions between the three available observations for a selected channel. Defaults match the Cloud Segmentation workspace: 65th percentile, bright regions, and 80-pixel minimum area; maximum centroid separation defaults to 250 km.

The matcher performs greedy one-to-one association between consecutive observations using geographic centroid distance and a broad region-area ratio gate. It reports candidate track IDs, matched/new/disappeared region counts, centroid displacement, bearing, apparent speed, and area change. CSV export contains one row per region observation within each candidate track.

Important: these are candidate associations of thresholded image regions, not verified meteorological cloud identities. Apparent speed is geographic centroid displacement divided by the nominal observation interval; it is not wind speed. Region splits, merges, threshold changes, parallax, and segmentation artefacts can affect track continuity.


## Visual Track Explorer

After running Cloud Region Tracking, click any row in the candidate track inventory. The selected track opens an integrated inspection panel with:
- A geographic centroid path connecting the observations where the track has a candidate match.
- One independently contrast-stretched context image for each available observation, with the selected segmented-region boundary outlined.
- Per-observation region ID, pixel area, mean reconstructed DN, centroid, latitude/longitude, step displacement, apparent speed, and area change.
- A CSV export containing only the selected track's observation history.

The path is a simple longitude/latitude plot of candidate centroids, not a map projection. Missing observations are shown explicitly. The context image endpoint re-runs the same segmentation settings and outlines the region ID at that observation. These are algorithmic candidate associations, not verified cloud-object identities; apparent speed is not wind speed.


### Visual Track Explorer styling cache fix

Both CSS and JavaScript assets now use a new versioned URL to prevent browsers reusing the earlier tracking page assets. This fixes the unstyled summary/history layout and observation cards appearing at intrinsic image width.

## Five integrated analysis workspaces (2026-11-10)

This build adds five connected workspaces to the existing COMS-1 research application:

1. **Cloud Statistics Dashboard** — channel region counts, candidate-track persistence, mean segmented area by observation, and mean reconstructed DN by channel. Settings are explicit and results are calculated from the existing region-tracking API.
2. **Time-lapse Satellite Animation** — browser replay of the three supplied historical images for IR1, WV, or SWIR, with play/pause, frame stepping, speed control, and timeline scrubbing.
3. **Interactive Track Map** — Leaflet map with candidate centroid markers and dashed candidate-association paths; channel, track-status, and display-limit filters.
4. **Analysis Report Generator** — downloadable self-contained HTML report with dataset scope, selected-channel tracking summary, optional track inventory, method, and limitations.
5. **Dataset Explorer** — searchable/filterable catalog of all supplied image products with dimensions, image links, and CSV catalog export.

### Use
Open each new workspace from the left navigation. The statistics dashboard, track map, and report generator calculate their outputs when their respective action buttons are pressed. The time-lapse and dataset explorer use the image inventory loaded at startup.

### Scope
The app contains three historical observation times and three spectral channels. Statistics are derived from reconstructed 8-bit grayscale DN and heuristic segmentation/tracking. Candidate tracks are not verified cloud identities; apparent displacement is not wind speed. Geographic plotting uses supplied navigation metadata, without independent ground-control validation or cloud-parallax correction. The report generator intentionally repeats these limitations.

### Validation performed for this build
- `node --check frontend/app.js`
- `python -m py_compile backend/main.py`
- Existing `validation/smoke_test.py`
- Existing `validation/region_tracking_smoke_test.py` for IR1, WV, and SWIR
- HTML inventory check: no duplicate element IDs; every literal JavaScript `$()` element reference exists in the page
- All five new workspace containers and navigation controls are present


## Atmospheric intelligence terminals (experimental)

Four additional workspaces are included: Precipitation Intelligence, Image-based Prediction,
Geographic Risk Hotspots, and Cloud-motion Compass.

These terminals derive indicators from the historical reconstructed COMS-1 images and the
existing image-region/cloud-motion algorithms. They do not produce validated precipitation
probabilities, rainfall rates, atmospheric winds, operational forecasts, or official hazard
warnings. The precipitation index uses a provisional IR1 LUT cold-pixel proxy; hotspots are
coarse image-derived candidate locations. The compass animates its sweep as an interface
element, while its needle direction is calculated from the selected historical image pair.
The available archive contains only three observations over approximately 30 minutes.

Start the application using the existing `run_windows.bat` or the documented Uvicorn command.


## Atmospheric intelligence terminals (updated)

- **Precipitation intelligence:** point-based IR1 image analysis reports local cold-pixel fraction, median LUT-derived temperature in °C, historical change across the available frames, and image-wide apparent-motion context. The image indicator is not a calibrated rainfall probability or rainfall-rate retrieval.
- **Image prediction:** summarizes region-count and candidate-association changes across the three available observations and displays geographically co-registered DN-change fields. Robust anomaly candidates are defined as absolute DN changes above median absolute change plus three MAD-scaled robust standard deviations.
- **Geographic risk hotspots:** retains the existing coarse IR1 cold-pixel proxy markers. Optional temporal-change overlay displays the latest registered image-change field. Optional settlement overlay queries OpenStreetMap populated-place features carrying population tags and compares them with nearby image indicators (100 km proximity). This is settlement context, not a gridded population-density or census exposure model; coverage depends on OSM tags and network access.
- **Cloud-motion compass:** animated compass display is driven by selected high-confidence apparent image-feature displacement vectors. It represents image displacement direction, not atmospheric wind direction or a live weather instrument.
- Visible explanatory/limitation note panels were removed from the main interface as requested. Technical limitations remain documented here and in API metadata.
- The IR1 diagnostic threshold is displayed as −38.15 °C (equivalent to 235 K); underlying calculations retain the source threshold in Kelvin.
- Footer branding: “This is the property of Velvox pvt. ltd.”
