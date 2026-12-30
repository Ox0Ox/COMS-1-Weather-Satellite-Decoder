# Geographic map reprojection validation

## Method
The reconstructed grayscale raster is mapped from the COMS-1 geostationary `GEOS(128.2)` grid to a regular EPSG:3857 grid using NumPy inverse sampling. The output is displayed in Leaflet.

## Corrected scan convention
The vertical scan-angle sign is consistent throughout inverse ray intersection, forward geodetic transform, image-boundary sampling and centre-cross extent sampling. Positive GEOS sweep-y points north; the supplied negative LFAC maps increasing image line numbers south. Pixels above LOFF therefore map north of the sub-satellite point.

## Validation
- Inverse pixel-to-geographic coordinates were compared with PROJ `+proj=geos +sweep=y`, using the navigation ellipsoid and satellite height.
- 476 visible pixel comparisons: maximum latitude/longitude difference `1.60e-12 degrees`.
- The sub-satellite reference pixel `(772,1009)` resolves to `(0°,128.2°E)`.
- Pixel `(528,664)` resolves to approximately `(16.020381°N,116.575095°E)`.
- All nine observation/channel DN and BT map endpoints generated successfully in the application smoke test.
- Longitude is kept continuous around 128.2°E; some bounds extend beyond +180° to avoid an antimeridian discontinuity.

## Data and limitations
- DN overlay: reconstructed 8-bit grayscale values; DN 0 transparent.
- BT overlay: provisional Type-3 LUT visualization; DN outside 1–237 transparent.
- Pixels outside the visible Earth disk are transparent.
- The PROJ comparison validates the inverse projection implementation against the same mathematical projection, not the source navigation headers against independent ground control points. Independent coastline/control-point validation remains outstanding.
- The side-edge scanline artefacts visible in some reprojected outputs are not thresholded away. Their source-data validity has not been established; masking them without source-quality evidence could remove valid observations.
- The lower footprint boundary follows the actual image dimensions and available source coverage; it is not extrapolated.
- Cloud-top parallax, terrain elevation and original DN preservation through the supplied compressed-image decoding path remain unverified.
