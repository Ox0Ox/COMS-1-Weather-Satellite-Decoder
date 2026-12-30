# Current validation status

- [x] Nine reconstructed composite PNGs copied from the supplied image archive.
- [x] Three channel LUTs parsed from supplied LRIT Type-3 header records.
- [x] All 31 LRIT image headers parsed: 8 bits/pixel, 1547 columns, compression flag 2.
- [x] Supplied decoder inspected: PIL decode, conversion to 8-bit grayscale, PNG output.
- [x] Composite PNGs match stacked segment PNGs pixel-for-pixel.
- [x] Dashboard labels LUT-derived values as provisional.
- [x] GEOS sweep-y vertical scan sign corrected in inverse, forward and map-boundary transforms.
- [x] Navigation transforms numerically cross-checked against PROJ with the same parameters.
- [x] DN and provisional BT map overlays smoke-tested for all nine observation/channel combinations.
- [ ] Independent coastline/control-point validation of the navigation headers and image placement.
- [ ] Authoritative verification of COMS compression flag 2 semantics.
- [ ] Independent pixel comparison against an independent LRIT decoder or uncompressed reference.
- [ ] DN 0 physical interpretation.
- [ ] Cloud-mask validation against reference products.
- [ ] Any wind, humidity, cloud-top-height or rainfall retrieval validation.

## Important interpretation
The map projection implementation is numerically cross-checked against PROJ, but the actual source geolocation still needs independent geographic control points. LUT-derived brightness temperatures remain provisional because source digital-count preservation is not proven. Do not present humidity, wind, cloud-top height or rainfall as validated retrievals from these images alone.

- [x] Temporal replay controls implemented for all three channels and three UTC observations.
- [x] Adjacent-observation reconstructed-DN difference images and statistics implemented for all six channel/time pairs.
- [x] Temporal differences explicitly mask DN 0 and DN 238–255 and limit calculations to the common top-left source-grid extent.
- [x] Adjacent-observation comparisons resample both images independently onto a shared regular EPSG:4326 grid using the common GEOS navigation model (navigation-based geographic co-registration).
- [ ] Feature-based sub-pixel registration residuals have not been estimated; independent coastline/control-point validation remains outstanding.
- [ ] Cloud-top parallax and terrain correction are not applied.
- [ ] Cloud-motion vector retrieval is not implemented or validated.


## Geographic temporal registration update
- [x] All six adjacent comparisons (IR1, WV, SWIR × two time intervals) tested against a common EPSG:4326 grid.
- [x] Nearest-neighbour sampling preserves integer reconstructed DN values.
- [x] Space/out-of-image pixels and DN 0 / DN 238–255 are masked independently for each image before calculating overlap.
- [x] API reports grid bounds, grid spacing, valid overlap count/percentage and explicit registration limitations.
- [ ] Independent ground-control validation, feature-based residual estimation and cloud parallax correction remain outstanding.


## Independent coastline overlay review
- [x] Generated a visual overlay of the 2019-05-12 09:24:10 IR1 footprint with independently packaged GSHHS/Basemap low-resolution coastlines and country boundaries.
- [x] No obvious uniform multi-degree displacement was identified; no arbitrary navigation correction was applied.
- [ ] Pixel-level independent geolocation validation remains open: the IR1 image does not expose enough unambiguous coastline landmarks in this review to calculate defensible residuals.
- [ ] Obtain identifiable ground-control features or an independent geolocated reference image before declaring navigation validated.

## Apparent feature-displacement implementation and software QA
- [x] Experimental sparse block-matching endpoint implemented for all three channels and both adjacent 15-minute intervals.
- [x] API reports moving and stationary matches separately, correlation-quality classes, rejection counts, and headline summaries restricted to high-correlation-quality vectors.
- [x] Software smoke tests cover all six channel/time pairs, vector accounting, high-confidence-only summary semantics, nonnegative distance/speed, bearing range, and PNG endpoint responses.
- [x] Corrected the cloud-motion smoke test: accepted moderate-confidence vectors do not imply that high-confidence headline statistics must exist. This matters for WV, where one interval currently has one moderate vector and the other has no accepted vectors.
- [ ] Scientific validation against independently tracked cloud features or a trusted reference AMV dataset remains outstanding. The current confidence classes are correlation-quality categories, not calibrated probabilities.
- [ ] These outputs remain apparent reconstructed-image texture displacement, not atmospheric wind or operational atmospheric motion vectors. No cloud-height assignment or parallax correction is applied.

### Current observed smoke-test counts (not meteorological conclusions)
| Channel | 09:24:10–09:39:20 UTC | 09:39:20–09:54:10 UTC |
|---|---:|---:|
| IR1 | 31 accepted (7 high, 24 moderate) | 27 accepted (6 high, 21 moderate) |
| WV | 1 accepted (0 high, 1 moderate) | 0 accepted |
| SWIR | 14 accepted (4 high, 10 moderate) | 12 accepted (1 high, 11 moderate) |

A missing high-confidence summary is intentional when a pair has no high-confidence vectors; it must not be replaced with a statistic computed from moderate-only matches.


## Atmospheric intelligence terminal update
- [x] Point-analysis terminal exposes local IR1 cold-pixel proxy, median LUT temperature in °C, historical local change, and whole-image high-confidence apparent-motion bearing context.
- [x] Image prediction terminal displays region/track summaries and both adjacent geographically registered DN-change fields.
- [x] Robust image-change anomaly candidates use median absolute change + 3 × MAD-scaled robust sigma; values remain reconstructed DN changes.
- [x] Geographic hotspot map retains existing cold-pixel proxy candidates and supports optional temporal-change image overlay.
- [x] Optional settlement context overlay queries OpenStreetMap populated places with population tags and highlights settlements within 100 km of a displayed image-indicator hotspot.
- [x] Compass direction recomputes when channel or observation pair changes and retains animated dial sweep.
- [ ] Rainfall probability/rate, operational atmospheric wind, and population-grid risk are not retrieved from this dataset. Population overlay coverage depends on OpenStreetMap population tags and network access.
