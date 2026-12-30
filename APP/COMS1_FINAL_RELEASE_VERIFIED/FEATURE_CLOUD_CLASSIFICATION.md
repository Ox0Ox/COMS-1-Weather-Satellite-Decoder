# COMS-1 Cloud-region classification

## Added in this build
- Exploratory classification panel in **Cloud Region Tracking**.
- Rule-based descriptive labels for every candidate track: transient/single-observation, expanding, contracting, persistent broad, persistent high-DN, persistent compact, variable-intensity, or continued feature.
- Classification basis displayed per row; track IDs, region sequence, observation count, mean area, mean reconstructed DN, area change, and observation coverage.
- Class filter and text search.
- CSV export of the complete classification inventory.

## How to use
1. Run `run_windows.bat`.
2. Open **Cloud region tracking**.
3. Run **Track regions**.
4. Scroll to **Cloud-region classification** and click **Classify regions**.
5. Filter/search results or export the CSV.

## Method and limitations
Labels are deterministic heuristics based on candidate track metadata: observation persistence, first-to-last area change, mean pixel area relative to the dataset median, mean reconstructed DN relative to the dataset median, and DN range. They are descriptive image-feature categories, not validated meteorological cloud types, cloud genera, precipitation classes, cloud heights, or probabilities. The underlying segmentation and region associations inherit the existing reconstructed-DN, thresholding, navigation, and candidate-matching limitations. The classifier does not claim cross-channel physical identity.
