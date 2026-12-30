# Independent geographic overlay review

## Scope
A visual coastline overlay was generated for the 2019-05-12 09:24:10 UTC IR1 composite. The satellite image was transformed using the application's COMS-1 GEOS navigation implementation. Coastline and country-boundary vectors were drawn from the independently packaged GSHHS/Basemap low-resolution dataset.

## Result
- The footprint is broadly consistent with the expected East Asia / western Pacific geographic region.
- The overlay does not show an obvious, uniform multi-degree displacement of the full image footprint.
- This is a visual plausibility check only. It does not establish pixel-level geolocation accuracy because the grayscale IR scene does not provide clearly identifiable coastline landmarks across the full footprint, and the low-resolution coastline dataset is not a survey-grade control source.
- No numerical image-to-coastline residual can responsibly be reported from this test.

## Existing numerical checks
- The navigation implementation was previously cross-checked against PROJ using the same projection parameters.
- The navigation metadata includes a centre reference and a known-pixel reference. The application returns the expected values for those metadata tests.
- These checks establish implementation consistency, not independent validation of the source image's original navigation headers.

## Decision
No global navigation offset or other defensible correction was identified. Do not apply an arbitrary shift. Keep navigation status as provisional pending identifiable ground-control features or an independent geolocated reference image for the same observation.

## Outstanding
- Identify at least 3–5 unambiguous ground-control features visible in the IR1 image and independently geolocate them, or obtain an independently geolocated reference image for the same time.
- Estimate residuals in pixels and kilometres before applying any correction.
- Cloud-top parallax and terrain effects remain outside this surface-navigation check.
- Black edge scanline artefacts remain deferred for final cleanup.
