# COMS-1 (Chollian-1) L-Band LRIT Software Defined Radio Decoder & Meteorological Analysis Platform

**Course:** Software Defined Radio (SDR) — End Semester Assessment (ESA) Final Project  
**Department:** Electronics and Communication Engineering (B.Tech), PES University  
**Authors:** Hardik J (`PES1UG24EC084`) and Harsh Patnaik (`PES1UG24EC085`)  
**Target Spacecraft:** COMS-1 / Chollian-1 (`SCID = 195`, Geostationary Orbit at `128.2°E`, `1692.14 MHz` L-Band LRIT)  
**Observation Dataset:** 12 May 2019 (`09:24:10 UTC`, `09:39:20 UTC`, `09:54:10 UTC`)

---

## Project Overview & Motivation

This repository contains the complete custom Software Defined Radio (SDR) signal-analysis, demodulation, channel-decoding, decryption, radiometric-calibration, and interactive geospatial visualization pipeline developed to decode a raw complex baseband I/Q capture of South Korea's **COMS-1 (Chollian-1)** geostationary weather satellite.

Our project followed a real-world SDR engineering progression:

1. **Initial Live Capture Attempt (Phase 0 — Meteor-M VHF):** We first attempted live `137 MHz` VHF LRPT reception of the Meteor-M satellite series using an RTL-SDR and SatDump. Analyzing the link budget, antenna polarization mismatch, cascaded Friis noise figure, and the 8-bit RTL2832U ADC dynamic range showed why the available ground setup was insufficient for reliable live lock.
2. **Benchmarking Archived Raw I/Q (`COMS-1.wav`) in SatDump (Step 1):** While searching for raw baseband I/Q captures to work on end-to-end decoding, we obtained a 35-minute raw stereo 16-bit PCM I/Q recording (`COMS-1.wav`, `3.15 GB`, `f_s = 375 kS/s`). Running it through **SatDump v1.2.2** (`GK-2A LRIT` pipeline) confirmed the recording was valid and established our ground-truth reference target: `16,396` CADU frames, `31` decrypted multispectral image segments, and `1` additional cloud-top LRIT file.
3. **Custom End-to-End SDR Decoding & Verification (Steps 2–6):** Starting from public knowledge that COMS-1/GK-2A LRIT uses BPSK, we wrote blind cyclostationary inspection scripts (`wavinspect.py`) to mathematically prove the modulation, symbol rate, carrier offset, and frame periodicity directly from the raw samples, converted the WAV to IEEE-754 `cf32` (`wav-cf32.py`), demodulated and synchronized the stream in **GNU Radio Companion** (`Decoder.grc`), and wrote custom Python implementations of CCSDS soft-decision Viterbi decoding, ASM frame synchronization, LFSR derandomization (`FEC_CADU_Recovery.py`), CCSDS AOS/M_PDU/Space Packet reassembly, and DES-ECB decryption (`CADU_IMG.py`).
4. **Radiometric Analytics & Full-Stack Web Application (Steps 7–8):** After matching all 31 SatDump reference segments with **zero pixel error** (`Max Pixel Diff = 0`, `SSIM = 1.0000`) while recovering **+8 additional valid CADU frames** (`16,404` vs. `16,396`), we built an offline multispectral calibration and optical-flow pipeline (`Color_Analyse.py`) and a full-stack **FastAPI + Leaflet** geostationary weather-analysis dashboard (`APP/COMS1_FINAL_RELEASE_VERIFIED/`).

![End-to-End SDR Project Workflow](Decoding/analysis/project_workflow_diagram.png)

---

## End-to-End Pipeline Summary

| Stage | Script / Tool | Purpose | Key Measured Results / Outputs |
| :---: | :--- | :--- | :--- |
| **1** | **SatDump v1.2.2** (`SatDumpAnalysis/`) | Ground-truth benchmark on `COMS-1.wav` (`cs16`, `375 kS/s`, `GK-2A LRIT`) | `16,396` CADU frames (`gk2a_lrit.cadu`), `31` segment PNGs, `1` `ADD_CT` `.lrit` |
| **2** | `wavinspect.py` | Blind Welch PSD, `\|IQ\|²` baud clock, `(I+jQ)²` BPSK squaring, software Costas/M&M test, 1,050-window FFT autocorrelation | Confirmed BPSK, `R_s = 128,002.2 Hz`, `f_c = +0.00 Hz`, `±96 kHz` RRC (`α = 0.5`), VCID 63 idle PN lag at `1494` samples (`\|R\| = 0.7824`) |
| **3** | `wav-cf32.py` | Memory-safe 10M-sample chunked `cs16 -> cf32` conversion & full-file ADC quality audit | `coms1_iq.cf32` (`5.868 GiB`, excluded from git), `0` clipped samples (`+7.08 dB` headroom), `0.0000` DC offset, `ρ_IQ = +0.000088` (`89.995°`) |
| **4** | `Decoder.grc` / `coms1_bpsk_receiver.py` | GNU Radio 3.10.12.0 multirate BPSK demodulator & synchronizer | Resampler `512/375` (`512 kHz`, `4 sps`) -> LPF `96 kHz` -> 45-tap RRC -> AGC -> Costas Loop -> M&M Symbol Sync -> `268,838,912` soft symbols & hard bits |
| **5** | `FEC_CADU_Recovery.py` | Vectorized 64-state Rate-1/2 `K=7` soft-decision Viterbi, 32-bit ASM sync (`0x1ACFFC1D`), 255-byte CCSDS LFSR derandomizer | **`16,404` valid CADU frames** (`Decoding/frames/recovered_cadu.bin`) out of `16,408` theoretical max (**+8 frames over SatDump**) |
| **6** | `CADU_IMG.py` | RS(255,223) parity stripping, CCSDS AOS/M_PDU/Space Packet unpacking, KMA Key `0xD7` DES-ECB decryption, segment stitching | `32` `.lrit` files, `31` decrypted segment PNGs, `9` full-disk composites (`Max Pixel Diff = 0`, `SSIM = 1.0000` vs. SatDump) |
| **7** | `Color_Analyse.py` | LRIT Header Type-3 Kelvin LUT calibration (`DN 1–237`), CLAHE pseudocolor/false-color composites, cold-cloud masking, Farnebäck optical flow | `IR1` `<235 K` fraction `7.08% -> 7.10% -> 7.66%`; `IR1` entropy `6.4604 bits`, Sobel `0.0192`; dense 15-minute motion vectors |
| **8** | `APP/COMS1_FINAL_RELEASE_VERIFIED/` & `Explanation.htm` | FastAPI + Leaflet geostationary navigation (`GEOS 128.2°E`), `EPSG:3857` warping, `EPSG:4326` temporal co-registration, NCC tracking, segmentation | 16 API routes, 5 core workspaces, 4 atmospheric terminals, PROJ-verified navigation (`x=772, y=1009 -> 0°N, 128.2°E`), full QA smoke suite |

---

## Step-by-Step Technical Walkthrough

### Step 1: Benchmark Verification in SatDump (`SatDumpAnalysis/`)
Before building custom DSP blocks, `COMS-1.wav` (`3,150,448,684` bytes = `787,612,160` complex `cs16` samples = `2,100.2991 s` at `375 kS/s`) was processed offline through SatDump v1.2.2's `GK-2A LRIT` pipeline (`0 Hz` shift, DC block off, IQ swap off). This produced the reference outputs stored in `SatDumpAnalysis/`:
- `SatDumpAnalysis/gk2a_lrit.cadu` — `16,396` synchronized 1,024-byte CADU frames (`16,789,504` bytes)
- `SatDumpAnalysis/IMAGES/Unknown/` — `31` decrypted grayscale JPEG-to-PNG image segments across `IR1` (`10.8 µm`), `WV` (`6.7 µm`), and `SWIR` (`3.7 µm`)
- `SatDumpAnalysis/LRIT/ADD_CT_04_20190512_093010_00.lrit` — `1` unencrypted additional cloud-top LRIT product (`VCID 11`)

At `R_s = 128,000 sym/s` and Rate-1/2 convolutional coding (`R_b = 64,000 bit/s = 8,000 B/s`), each `1,024`-byte CADU frame spans exactly `0.128 s`, setting a theoretical maximum of `floor(2100.2991 / 0.128) = 16,408` frames in the recording.

### Step 2: Blind Signal Inspection & Cyclostationary BPSK Proof (`wavinspect.py`)
Rather than assuming modulation parameters blindly, `wavinspect.py` inspects the raw I/Q waveform directly and generates the 12-panel diagnostic dashboard (`COMS-1_analysis_v2/images/master_analysis_v2.png`) and 1,050-row autocorrelation persistence log (`COMS-1_analysis_v2/CSV/pn_autocorr_persistence.csv`):
- **Welch PSD (`nperseg = 65,536`, `5.72 Hz/bin`):** Confirms a `±64 kHz` Nyquist bandwidth and `±96 kHz` Root-Raised Cosine (`α = 0.5`) passband with zero carrier drift across the 35-minute capture.
- **Envelope Squaring `|IQ|²` PSD:** Reveals a sharp cyclostationary symbol-clock harmonic at `128,002.2 Hz`, confirming `R_s = 128,000 sym/s`.
- **Complex Squaring `(I + jQ)²` FFT:** Cancels `d_k ∈ {-1, +1}` BPSK phase transitions (`d_k² = +1`) to collapse signal power into a single CW tone at `2·f_c = +0.00 Hz`, proving BPSK modulation and `+0.00 Hz` carrier frequency offset.
- **Software Costas & M&M Loop Test:** Verifies two clean real-axis constellation clusters and a bimodal soft-symbol histogram.
- **Wiener–Khinchin FFT Autocorrelation:** Tracks repeating 255-byte CCSDS PN scrambler lags during `VCID 63` idle frames (`Lag 331` = 113 sym, `Lag 1163` = 397 sym, `Lag 1494` = 510 sym where `|R| = 0.7824`), dropping to `~0.002` during the 4 active encrypted image bursts.

![12-Panel Blind RF and Protocol Verification Dashboard](COMS-1_analysis_v2/images/master_analysis_v2.png)

### Step 3: Baseband `cs16 -> cf32` Conversion & ADC Imperfection Audit (`wav-cf32.py`)
Because `COMS-1.wav` (`3.15 GB`) exceeds the 2 GiB signed 32-bit RIFF WAV header limit (which can truncate reads in standard C++ WAV parsers), `wav-cf32.py` memory-maps the stereo `int16` file in `10,000,000`-sample chunks (`~40 MB` RAM) and streams normalized IEEE-754 `complex64` samples (`x[n] = I[n]/32768.0 + j·Q[n]/32768.0`) to `Decoding/iq/coms1_iq.cf32` (`5.868 GiB`). During the same pass, it logs full-file hardware metrics to `Decoding/analysis/wav_metadata.csv` and generates `amplitude_analysis.png`, `signal_psd.png` (`161.3 kHz` 99% occupied bandwidth), `spectrogram.png`, and `autocorrelation.png`:
- **DC Offset:** `μ_I = -0.0012` counts, `μ_Q = -0.0028` counts (`0.0000` normalized)
- **ADC Clipping & Headroom:** `0` clipped samples out of `787,612,160` (`+7.08 dB` headroom; `6.58 dB` PAPR)
- **Quadrature Orthogonality:** `ρ_IQ = +0.000088` (`0.005°` phase error, `89.995°` I/Q mixer angle)

### Step 4: GNU Radio Companion BPSK Receiver (`Decoder.grc` & `coms1_bpsk_receiver.py`)
The continuous sample-rate DSP chain runs in **GNU Radio 3.10.12.0** (`Decoder.grc`, compiled to `coms1_bpsk_receiver.py`):
1. **File Source (`gr_complex`):** Streams `Decoding/iq/coms1_iq.cf32` at `375 kS/s`.
2. **Rational Resampler (`L = 512`, `M = 375`):** Converts fractional `2.9296875 sps` into `512,000 Hz` (`4.0000 sps`).
3. **Low-Pass FIR Filter (`f_c = 96 kHz`, `Δf = 16 kHz`, Hamming):** Rejects out-of-band noise above the `±96 kHz` RRC mask.
4. **Root-Raised Cosine Matched Filter (`α = 0.5`, `45 taps`):** Maximizes AWGN SNR and achieves Nyquist zero-ISI pulse shaping.
5. **Automatic Gain Control (`rate = 1e-4`, `ref = 1.0`):** Stabilizes envelope amplitude ahead of closed-loop synchronization.
6. **2nd-Order Costas Loop (`order = 2`, `w = 0.00628 rad/samp`):** Tracks residual carrier phase and locks BPSK energy onto the real axis.
7. **Symbol Sync (`Mueller & Müller TED`, `128-arm 8-tap MMSE`, `4 sps -> 1 sps`):** Extracts `268,838,912` synchronized symbols at `128,000 sym/s`.
8. **Complex To Real + Binary Slicer:** Writes `Decoding/demodulated/soft_symbols.bin` (`float32`, `1.00 GiB`) for soft-decision Viterbi decoding and `hard_bits.bin` (`uint8`, `256 MiB`).

![GNU Radio Companion Flowgraph](Decoding/analysis/gnuradio_flowgraph_diagram.png)

### Step 5: Soft-Decision Viterbi FEC, ASM Sync & CCSDS Derandomization (`FEC_CADU_Recovery.py`)
Reading `soft_symbols.bin`, `FEC_CADU_Recovery.py` executes:
- **Vectorized 64-State Soft-Decision Viterbi Decoding:** Evaluates CCSDS Rate-1/2 `K=7` polynomials (`G1 = 171_oct = 0x79`, `G2 = 133_oct = 0x5B`) across `2,097,152`-symbol chunks with `128`-symbol overlap, automatically locking onto `offset = 1, invert_g2 = False`.
- **32-Bit Bipolar ASM Frame Synchronization:** Correlates against `0x1ACFFC1D` (`|C| >= 26/32`) and checks sign to resolve 180° Costas phase ambiguity (`16,404` normal, `0` inverted).
- **CCSDS 255-Byte PN Derandomization:** XORs bytes `4..1023` of every frame against the `h(x) = x^8 + x^7 + x^5 + x^3 + 1` (`0xFF` seed) LFSR table.
- **Output (`Decoding/frames/recovered_cadu.bin` & `frame_report.txt`):** `16,404` valid CADU frames (`SCID = 195`: `671` VCID 1 SWIR, `288` VCID 2 WV, `1,077` VCID 3 IR1, `573` VCID 11 ADD_CT, `13,795` VCID 63 Idle).

### Step 6: CCSDS Packet Unpacking, DES-ECB Decryption & Image Stitching (`CADU_IMG.py`)
`CADU_IMG.py` parses `Decoding/frames/recovered_cadu.bin` into reconstructed meteorological imagery:
- Strips the 128-byte Reed-Solomon `RS(255,223)` parity tail (`frame[896:1024]`) and extracts the 884-byte AOS `M_PDU` packet zone (`frame[12:896]`) using the 11-bit First Header Pointer (`FHP`).
- Reassembles CCSDS Space Packets, strips 6-byte headers, 2-byte CRC-16 trailers, and 10-byte `CP_PDU` headers to write all `32` `.lrit` files into `Decoding/lrit_files/`.
- Locates KMA DES station key `0xD7` and decrypts all `31` encrypted JPEG image segments using `cryptography`'s `TripleDES(key_8bytes)` single-key DES-ECB identity into `Decoding/segments/`.
- Vertically stitches segments `_01.._04` into `9` composite Earth-disk PNGs in `Decoding/reconstructed_images/` (`1547 × 1234` for `IMG_ENH_32` and `IMG_ENH_33`; partial `1547 × 926` IR1 and `1547 × 618` SWIR/WV for `IMG_ENH_34`).

#### Verification Against SatDump Benchmark

| Metric | SatDump v1.2.2 (`SatDumpAnalysis/`) | Our Custom Pipeline (`Decoding/`) | Verification Status |
| :--- | :---: | :---: | :--- |
| Recovered 1,024-Byte CADU Frames | `16,396` (`gk2a_lrit.cadu`) | **`16,404`** (`recovered_cadu.bin`) | **+8 extra valid frames** (`1.024 s` faster lock; `16,404 / 16,408` max) |
| Extracted `.lrit` Files | `1` unencrypted (`ADD_CT`) + `31` image segments | `32` complete `.lrit` files (`1` `ADD_CT` + `31` image segments) | **100% matched** |
| Decrypted Image Segments (`PNG`) | `31` segments (`IMAGES/Unknown/`) | `31` segments (`Decoding/segments/`) | **Pixel-identical (`Max Pixel Diff = 0`, `SSIM = 1.0000`)** |
| Reconstructed Multi-Epoch Composites | — (segments only) | `9` stitched composites (`IR1`, `WV`, `SWIR` × 3 UTC epochs) | Pixel-for-pixel match with stacked segments |

### Step 7: Multispectral Colorization, Kelvin LUT Calibration & Optical Flow (`Color_Analyse.py`)
`Color_Analyse.py` reads the 9 composites and LRIT Header Record Type-3 Kelvin LUTs (`DN 1–237`, excluding `DN 0` and `DN 238–255`) to produce:
- `8 × 8` CLAHE (`clipLimit = 2.5`) pseudocolor products (`inferno` for IR1, `RdBu_r` for WV, `turbo` for SWIR) and top-aligned 3-band false-color composites (`Decoding/COLORED_OUTPUT/` and `Decoding/ANALYSIS_PLOTS/1_multispectral_3x4_showcase.png`).
- Physical brightness-temperature diagnostics (`2_kelvin_calibration_and_cloud_mask.png`), recording stable top-aligned mean temperatures (`IR1`: `272.40 K`, `272.24 K`, `272.22 K`; `WV`: `236.98 K`, `237.12 K`, `237.15 K`), cold-cloud fractions (`IR1 < 235 K`: `7.08%`, `7.10%`, `7.66%`; `< 215 K`: `1.14%`, `1.14%`, `1.09%`), Shannon entropy (`IR1 6.4604 bits`, `SWIR 5.4937 bits`, `WV 4.2985 bits`), and Sobel sharpness (`0.0192`, `0.0097`, `0.0026`).
- Pyramidal Farnebäck dense optical-flow maps across both `910 s` and `890 s` intervals (`3_temporal_flow_and_diff_IR1/SWIR/WV.png`) and tabular summaries (`complete_image_analysis_report.csv`, `detailed_analysis_explanation.txt`).

![3x4 Multispectral Showcase](Decoding/ANALYSIS_PLOTS/1_multispectral_3x4_showcase.png)

![Kelvin LUT Calibration and Cold Cloud Mask](Decoding/ANALYSIS_PLOTS/2_kelvin_calibration_and_cloud_mask.png)

### Step 8: Full-Stack Geostationary Navigation & Weather Web Application (`APP/COMS1_FINAL_RELEASE_VERIFIED/`)
The verified local web platform decouples interactive analysis from raw-IQ decoding, using a Python **FastAPI** backend (`backend/main.py`) and **JavaScript + Leaflet** frontend (`frontend/`):
- **CGMS `GEOS(128.2°E)` Ellipsoidal Navigation:** Implements forward and inverse 3D ellipsoid ray-intersection from LRIT Header Type-2 parameters (`CFAC = 8,170,135`, `LFAC = -8,170,135`, `COFF = 773`, `LOFF = 1,010`), cross-checked against `PROJ` with corrected vertical `sweep-y` sign (`x = 772, y = 1009 -> 0.00°N, 128.20°E`).
- **Map Warping & Temporal Co-Registration:** Reprojects geostationary composites into Web Mercator (`EPSG:3857`) for synchronized 3-channel Leaflet maps and resamples adjacent timestamps via nearest-neighbor onto a common `EPSG:4326` grid for temporal differencing.
- **Motion, Segmentation & Tracking Workspaces:** Provides `9 × 9` sparse Normalized Cross-Correlation (`NCC`) block matching, 8-connected cloud segmentation (`65th` percentile, `80 px` minimum area), greedy `250 km` Haversine candidate region tracking, descriptive track classification, five core analysis workspaces, four atmospheric-analysis terminals, and automated QA validation scripts (`validation/`).

![Geostationary Coastline Overlay Validation](APP/COMS1_FINAL_RELEASE_VERIFIED/validation/independent_coastline_overlay.png)

---

## Repository Structure

```text
.
├── README.md                                  # Project overview & step-by-step guide
├── requirements.txt                           # Python dependencies for pipeline scripts
├── .gitignore                                 # Excludes raw WAV, cf32, and large binary streams
├── wavinspect.py                              # Step 2: Blind RF, BPSK squaring, clock PSD & autocorr proof
├── wav-cf32.py                                # Step 3: Chunked cs16 WAV -> cf32 converter & ADC audit
├── Decoder.grc                                # Step 4: GNU Radio Companion 3.10.12.0 BPSK flowgraph
├── coms1_bpsk_receiver.py                     # Step 4: Compiled GNU Radio Python receiver
├── FEC_CADU_Recovery.py                       # Step 5: Rate-1/2 K=7 soft Viterbi, ASM sync & LFSR descrambler
├── CADU_IMG.py                                # Step 6: CCSDS AOS/M_PDU unpacker, DES-ECB decryptor & stitcher
├── Color_Analyse.py                           # Step 7: CLAHE, Type-3 Kelvin LUT calibration & Farnebäck flow
├── Explanation.htm                            # Interactive HTML pipeline explorer (open in any browser)
├── SatDumpAnalysis/                           # Step 1: SatDump v1.2.2 ground-truth benchmark outputs
│   ├── gk2a_lrit.cadu                         #   16,396 reference CADU frames
│   ├── IMAGES/Unknown/                        #   31 reference decrypted segment PNGs
│   └── LRIT/                                  #   ADD_CT_04 reference LRIT file
├── COMS-1_analysis_v2/                        # Step 2 outputs (12-panel dashboard & autocorr persistence CSV)
├── Decoding/                                  # Steps 3–7 pipeline outputs
│   ├── analysis/                              #   wav_metadata.csv, PSD, spectrogram, autocorr & diagrams
│   ├── frames/                                #   recovered_cadu.bin (16,404 CADUs) & frame_report.txt
│   ├── lrit_files/                            #   32 extracted COMS-1 .lrit files (with Type-2/Type-3 headers)
│   ├── segments/                              #   31 decrypted grayscale segment PNGs
│   ├── reconstructed_images/                  #   9 stitched Earth-disk composite PNGs
│   ├── ANALYSIS_PLOTS/                        #   Multispectral showcase, Kelvin masks, Farnebäck flow & CSV/TXT
│   └── COLORED_OUTPUT/IMG_ENH_32/             #   Sample 4-panel enhanced comparison & false-color PNG
├── APP/COMS1_FINAL_RELEASE_VERIFIED/          # Step 8: Full-stack FastAPI + Leaflet weather analysis platform
│   ├── backend/main.py                        #   FastAPI server (16 endpoints, GEOS navigation, tracking)
│   ├── frontend/                              #   Leaflet UI (index.html, app.js, styles.css)
│   ├── data/                                  #   Reconstructed composites, LRIT headers & parsed JSON metadata
│   ├── validation/                            #   Automated smoke/QA test scripts & validation reports
│   ├── requirements.txt                       #   Web application Python dependencies
│   ├── run_windows.bat                        #   One-click Windows launcher
│   └── run_linux_mac.sh                       #   Linux/macOS launcher
└── Report/                                    # Final ESA documentation
    ├── SDR_ESA_Project_Report.pdf             #   Complete technical project report
    └── Presentation.pdf                       #   Project presentation slides
```

### Excluded Large Files (Not Uploaded to GitHub)
To comply with GitHub file size limits, the following raw and intermediate binary streams are excluded via `.gitignore` and can be regenerated locally if you supply `COMS-1.wav`:
- `COMS-1.wav` (`3.15 GB`) — Raw stereo `cs16` baseband I/Q capture (`375 kS/s`, 35 min)
- `Decoding/iq/coms1_iq.cf32` (`5.87 GiB`) — Generated by `wav-cf32.py`
- `Decoding/demodulated/soft_symbols.bin` (`1.00 GiB`) and `hard_bits.bin` (`256 MiB`) — Generated by `Decoder.grc`
- `Decoding/channel_decoded/decoded_bits.bin` (`16.0 MiB`) — Intermediate Viterbi bit dump generated by `FEC_CADU_Recovery.py`

---

## How to Run & Reproduce

### Option A: Run Directly from Included Decoded Products (No `COMS-1.wav` Required)

Install the pipeline dependencies (Python 3.10+):
```bash
pip install -r requirements.txt
```

1. **Re-run Radiometric Calibration, Cloud Masks & Optical Flow (Step 7):**
   ```bash
   python Color_Analyse.py
   ```
   Regenerates `Decoding/COLORED_OUTPUT/` (all 3 timestamps) and `Decoding/ANALYSIS_PLOTS/` directly from the included `Decoding/reconstructed_images/` and `Decoding/lrit_files/`.

2. **Re-run CCSDS Unpacking & DES-ECB Image Reconstruction from Included CADUs (Step 6):**
   ```bash
   python CADU_IMG.py
   ```
   Reads the included `Decoding/frames/recovered_cadu.bin` (`16,404` CADU frames) and extracts all 32 `.lrit` files. To run the DES-ECB decryption step (`0xD7`), ensure SatDump's KMA `EncryptionKeyMessage.bin` (or a `*Key*.bin` file) is present in the project directory or standard SatDump installation path.

3. **Launch the Interactive Weather Analysis Web Application (Step 8):**
   - **Windows:** Double-click `APP/COMS1_FINAL_RELEASE_VERIFIED/run_windows.bat`
   - **Linux / macOS / Manual:**
     ```bash
     cd APP/COMS1_FINAL_RELEASE_VERIFIED
     python -m venv .venv
     # Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
     pip install -r requirements.txt
     python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
     ```
   Open `http://127.0.0.1:8000` in your browser (API docs at `http://127.0.0.1:8000/docs`).  
   To run the automated QA checks from inside `APP/COMS1_FINAL_RELEASE_VERIFIED`:
   ```bash
   python validation/smoke_test.py
   python validation/all_map_products_test.py
   python validation/temporal_smoke_test.py
   python validation/cloud_motion_smoke_test.py
   python validation/region_tracking_smoke_test.py
   ```

4. **Explore the Interactive Documentation & Final Report:**
   - Open `Explanation.htm` in any modern web browser for an interactive walkthrough of every pipeline stage.
   - Read [`Report/SDR_ESA_Project_Report.pdf`](Report/SDR_ESA_Project_Report.pdf) and [`Report/Presentation.pdf`](Report/Presentation.pdf).

### Option B: Full End-to-End Reproduction Starting from Raw `COMS-1.wav`

Place `COMS-1.wav` (375 kS/s stereo 16-bit signed PCM I/Q recording of COMS-1 LRIT) in the repository root, install `requirements.txt` plus **GNU Radio 3.10+**, and run in order:

```bash
# Step 2: Blind RF, BPSK squaring, clock PSD & FFT autocorrelation analysis
python wavinspect.py COMS-1.wav SatDumpAnalysis/gk2a_lrit.cadu

# Step 3: Chunked cs16 -> cf32 baseband conversion & ADC quality audit
python wav-cf32.py

# Step 4: Create output directory and run GNU Radio BPSK demodulator (or open Decoder.grc in GRC)
mkdir -p Decoding/demodulated
python coms1_bpsk_receiver.py

# Step 5: Soft-decision Rate-1/2 K=7 Viterbi FEC, ASM sync & CCSDS PN derandomization
python FEC_CADU_Recovery.py

# Step 6: CCSDS packet reassembly, LRIT extraction, DES-ECB decryption & image stitching
python CADU_IMG.py

# Step 7: Multispectral colorization, Kelvin LUT calibration & Farnebäck optical flow
python Color_Analyse.py
```

---

## Scientific Interpretation Notes

As documented in `Report/SDR_ESA_Project_Report.pdf` and `APP/COMS1_FINAL_RELEASE_VERIFIED/validation/`, this platform explicitly separates directly computed signal/image measurements from calibrated operational meteorological retrievals:
- **Provisional Brightness Temperatures:** LRIT Header Type-3 LUTs (`DN 1–237`) map digital counts to Kelvin, while original DN preservation through the compressed-JPEG decode path has not been independently verified against an uncompressed reference decoder.
- **Apparent Feature Displacement:** Dense Farnebäck optical flow and sparse `9 × 9` NCC block matching measure apparent image-texture motion on the reprojected grid rather than radiosonde-validated atmospheric motion vectors (AMVs).
- **Surface Geolocation Only:** `GEOS(128.2°E)` ray intersection maps pixels onto the WGS84/CGMS Earth ellipsoid without cloud-top parallax or terrain elevation corrections.
