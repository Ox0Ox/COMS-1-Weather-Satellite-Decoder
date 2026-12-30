# Final release QA — 10 November 2026

## Changes in this release candidate

- Removed the residual blue-grey cast from zero-change pixels in temporal DN-difference images. The neutral midpoint is now achromatic RGB `(132, 132, 132)`.
- Strengthened `temporal_smoke_test.py` so every valid temporal-difference pixel is checked for a blue tint (`B > R`), in addition to the existing blue-dominance guard.
- Updated frontend asset query versions to force browsers to fetch the final-release JavaScript and CSS rather than reuse the previous cached assets.
- Added `all_map_products_test.py` to exercise DN and provisional-BT metadata and PNG endpoints for every observation.

## Executed verification

| Check | Result |
|---|---|
| Python compilation (`backend/main.py`, all validation scripts) | PASS |
| JavaScript syntax (`node --check frontend/app.js`) | PASS |
| Application smoke test (home, inventory, reference coordinates, map) | PASS |
| All DN and provisional-BT map endpoints (9 observations × 2 products) | PASS — 18 combinations |
| Temporal comparison (3 channels × 2 adjacent pairs) | PASS — 6 comparisons; strict no-blue-tint guard |
| Apparent feature-displacement API, vector accounting, exports and PNGs | PASS — 6 pairs |
| Region tracking smoke test | PASS — all 3 channels |
| Add-on workspace integration (unique IDs, JS references, workspace controls) | PASS |

## Expert-style review

Software implementation / integration score: **7/10**.

Rationale: application startup and key API routes pass; all nine observations render both map products; temporal outputs pass the strict palette regression; all six displacement pairs pass accounting and export checks; region tracking runs for all channels; frontend IDs and JavaScript references pass static integration checks.

This is an internal code-and-test review, not an independent external expert certification. A browser-driven visual regression test was not available in this environment, so final appearance should still be checked in the target browser after restarting the server and performing a hard refresh.

## Known scientific limitations — do not remove these caveats

- Original LRIT digital-count preservation through the supplied compressed-image decode path is not independently established; LUT-derived brightness-temperature outputs remain provisional.
- Navigation math is cross-checked against PROJ, but independent pixel-level coastline/control-point validation is outstanding. The visual coastline review is only a plausibility check.
- Cloud displacement vectors describe apparent reconstructed-image texture displacement, not validated atmospheric wind or operational atmospheric motion vectors. Cloud-top parallax and feature-height assignment are not applied.
- Only three observation timestamps are present, giving two adjacent 15-minute comparisons per channel.
- Cloud-mask, humidity, rainfall, cloud-top-height and wind retrievals are not validated against independent reference products.
- DN 0 physical interpretation and compression flag semantics remain unresolved.

## Release decision

The application-level checks listed above pass. This does not establish scientific validity of the derived meteorological quantities, nor does it substitute for a final visual check in the user's browser. Keep all provisional / apparent / unvalidated labels in the presentation.
