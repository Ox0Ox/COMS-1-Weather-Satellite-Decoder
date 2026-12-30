# COMS-1 geostationary navigation validation — corrected vertical scan sign

## Projection parameters
- Projection: `GEOS(128.2)`
- CFAC: `8170135`; LFAC: `-8170135`; COFF: `773`; LOFF: `1010`
- Reference ellipsoid: semi-major axis `6378.169 km`, semi-minor axis `6356.5838 km`
- Satellite distance from Earth centre: `42164.0 km`
- Composite PNG coordinates are zero-based; LRIT column/line coordinates are one-based.

## Defect corrected
The previous ray-intersection and forward-projection code reversed the vertical scan-angle sign. In the GEOS sweep-y convention, positive scan-y points north. Since the supplied LFAC is negative, pixels above LOFF map north of the sub-satellite point and pixels below LOFF map south. The corrected code uses `dz = +sin(scan_y)` in the inverse ray and `scan_y = asin(z / range)` in the forward transform. The boundary and centre-cross calculations use the same convention.

## Reference pixels
- Sub-satellite pixel `(772,1009)` -> `(0.000000°, 128.200000°E)`.
- Pixel `(528,664)` -> approximately `(16.020381°N, 116.575095°E)`. The earlier `16.020381°S` sign in the metadata was wrong.

## Independent numerical cross-check
The corrected pixel-to-geographic transform was compared against the PROJ geostationary `+proj=geos +sweep=y` implementation using the same ellipsoid, satellite height, longitude and LRIT scan-angle scaling. Across 476 visible random source pixels, maximum latitude/longitude difference was `1.63e-11 degrees`. Forward scan-angle checks across 80 visible geodetic test points differed by at most `3.56e-15 degrees`. PROJ is used only for this validation; it is not an application dependency.

## Remaining limitations
- Independent coastline/control-point validation against a georeferenced reference image is still outstanding.
- This is a surface-intersection model; cloud-top parallax and terrain elevation are not corrected.
- The reconstructed PNG's original digital-count preservation through LRIT decompression is not independently established.
- DN 0 physical meaning remains unverified.
