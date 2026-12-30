# LRIT image-value provenance audit — 9 November 2026

## Findings from supplied source files

1. All 31 image LRIT files declare an Image Structure Record with:
   - 8 bits per pixel
   - 1547 columns
   - compression flag = 2
2. Their image-data payloads are substantially smaller than the corresponding uncompressed 8-bit raster sizes. This is consistent with compressed image payloads.
3. The supplied `CADU_IMG.py`:
   - optionally decrypts the payload using DES-ECB when a nonzero key index is present;
   - passes the payload to `PIL.Image.open(...)`;
   - converts the decoded image to 8-bit grayscale using `.convert("L")`;
   - saves the resulting raster as PNG.
4. PNG saving is lossless relative to the decoded grayscale raster, but that does not reverse any loss introduced by the upstream compressed image encoding or grayscale conversion.
5. The nine stitched composites are pixel-identical to their supplied segment PNGs stacked in segment order. This validates stitching only, not preservation of original LRIT samples.
6. `Color_Analyse.py` applies CLAHE to generate separate enhanced display images; its LUT calculations read the original composite grayscale arrays. That avoids using its later CLAHE outputs, but does not establish that those input arrays are unmodified source samples.
7. The Type-3 LUT records declare KELVIN and are present for IR1, SWIR and WV. Applying those LUTs to reconstructed PNG pixel values is currently only a provisional mapping.

## What is not established

- The physical meaning of compression flag 2 has not been independently verified against an authoritative COMS LRIT specification in this audit.
- The original image coding's loss characteristics and exact JPEG mode/quantisation are not independently established from a successful end-to-end decode test.
- No independent decoder output or raw pre-compression pixel reference is available for pixel-by-pixel comparison.
- Therefore the current LUT-derived temperature values and 235 K pixel fractions must not be presented as validated physical measurements.

## Application changes

The dashboard now labels LUT-derived values as provisional, explains the compression/decode uncertainty, and describes the 235 K statistic as a provisional PNG-pixel threshold statistic. No fabricated alternative calibration has been introduced.
