#!/usr/bin/env python3
"""
COMS-1 / GK-2A LRIT signal and CADU analysis.

Usage:
    python wavinspect.py "COMS-1.wav" "SatDumpAnalysis/gk2a_lrit.cadu"

The WAV must contain two-channel complex IQ data (I in channel 1, Q in
channel 2). The CADU input is expected to contain fixed 1024-byte frames.
"""

from pathlib import Path
import sys
import csv
import math
import struct
import re

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from scipy.io import wavfile
from scipy.signal import welch, correlate, lfilter


# ---------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------

DEFAULT_WAV = "COMS-1.wav"
DEFAULT_CADU = "SatDumpAnalysis/gk2a_lrit.cadu"
OUTPUT_DIR = Path("COMS-1_analysis_v2")

SYMBOL_RATE = 128_000.0
INFO_BIT_RATE = 64_000.0
PLOT_SECONDS = 2.0
CONSTELLATION_POINTS = 40_000
PSD_NPERSEG = 65_536
PSD_NOVERLAP = 32_768
CARRIER_FFT_N = 219

AUTOCORR_SEGMENT_SECONDS = 0.5
AUTOCORR_STEP_SECONDS = 2.0
AUTOCORR_MAX_LAG = 1600

TARGET_LAG_113 = 331
TARGET_LAG_397 = 1163
TARGET_LAG_510 = 1494

CADU_FRAME_BYTES = 1024
CADU_M_PDU_START = 12
CADU_M_PDU_END = 896
CADU_FRAME_SECONDS = 0.128


# ---------------------------------------------------------------------
# General helpers
# ---------------------------------------------------------------------

def write_csv(path, header, rows):
    """Write rows to a CSV file, creating its parent directory."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.writer(csv_file)
        writer.writerow(header)
        writer.writerows(rows)


def db10(values):
    """Convert power values to dB while avoiding log10(0)."""
    return 10.0 * np.log10(np.maximum(values, 1e-20))


def read_wav(path):
    """Read a stereo integer WAV containing I and Q samples."""
    sample_rate, data = wavfile.read(str(path), mmap=True)

    if data.ndim != 2 or data.shape[1] != 2:
        raise ValueError(
            f"Expected a 2-channel stereo WAV (I/Q); found shape {data.shape}."
        )

    if not np.issubdtype(data.dtype, np.integer):
        raise ValueError(
            f"Expected integer PCM WAV samples; found dtype {data.dtype}."
        )

    return sample_rate, data


def get_iq(data, start, count):
    """Return a complex64 IQ slice normalized to approximately [-1, 1]."""
    stop = min(start + count, len(data))
    block = np.asarray(data[start:stop], dtype=np.float32)

    if block.size == 0:
        return np.array([], dtype=np.complex64)

    # Scale according to the WAV integer sample width.
    sample_dtype = data.dtype
    scale = float(max(abs(np.iinfo(sample_dtype).min), np.iinfo(sample_dtype).max))
    block /= scale

    return (block[:, 0] + 1j * block[:, 1]).astype(np.complex64)


def make_spectrum(iq, sample_rate, nperseg=PSD_NPERSEG):
    """Return a centered, two-sided Welch power spectral density."""
    if len(iq) == 0:
        return np.array([]), np.array([])

    nperseg = min(nperseg, len(iq))
    noverlap = min(PSD_NOVERLAP, nperseg // 2)

    frequencies, power = welch(
        iq,
        fs=sample_rate,
        nperseg=nperseg,
        noverlap=noverlap,
        return_onesided=False,
        scaling="density",
    )

    return np.fft.fftshift(frequencies), np.fft.fftshift(power)


def autocorrelation(iq, max_lag):
    """Return normalized magnitude autocorrelation for lags 0..max_lag."""
    x = np.asarray(iq, dtype=np.complex64)
    if len(x) <= max_lag:
        raise ValueError(
            f"Need more than {max_lag} samples for the requested autocorrelation."
        )

    x = x - np.mean(x)
    n_samples = len(x)
    result = correlate(x, x, mode="full", method="fft")
    result = result[n_samples - 1 : n_samples + max_lag]

    if abs(result[0]) == 0:
        return np.zeros(max_lag + 1, dtype=np.float64)

    return np.abs(result / result[0])


# ---------------------------------------------------------------------
# Pulse shaping and BPSK demodulation
# ---------------------------------------------------------------------

def design_rrc_taps(sample_rate, symbol_rate, alpha=0.35, num_taps=65):
    """Create Root-Raised-Cosine matched-filter taps."""
    if not 0.0 < alpha <= 1.0:
        raise ValueError("RRC roll-off alpha must be in the range (0, 1].")
    if num_taps % 2 == 0:
        raise ValueError("num_taps must be odd.")

    symbol_period = 1.0 / symbol_rate
    time_axis = (
        np.arange(num_taps, dtype=np.float64) - (num_taps - 1) / 2.0
    ) / sample_rate

    taps = np.zeros_like(time_axis)

    for index, time_value in enumerate(time_axis):
        scaled_time = time_value / symbol_period

        if abs(time_value) < 1e-12:
            taps[index] = 1.0 - alpha + (4.0 * alpha / math.pi)

        elif abs(abs(time_value) - symbol_period / (4.0 * alpha)) < 1e-12:
            taps[index] = (
                alpha / math.sqrt(2.0)
                * (
                    (1.0 + 2.0 / math.pi)
                    * math.sin(math.pi / (4.0 * alpha))
                    + (1.0 - 2.0 / math.pi)
                    * math.cos(math.pi / (4.0 * alpha))
                )
            )

        else:
            numerator = (
                math.sin(math.pi * scaled_time * (1.0 - alpha))
                + 4.0
                * alpha
                * scaled_time
                * math.cos(math.pi * scaled_time * (1.0 + alpha))
            )
            denominator = (
                math.pi
                * scaled_time
                * (1.0 - (4.0 * alpha * scaled_time) ** 2)
            )

            # The singular points are handled by the two branches above.
            taps[index] = numerator / denominator

    energy = np.sum(taps**2)
    if energy <= 0:
        raise ValueError("RRC filter has zero energy.")

    return taps / math.sqrt(energy)


def demodulate_bpsk_slice(
    iq,
    sample_rate,
    symbol_rate=SYMBOL_RATE,
    initial_frequency_hz=103.0,
):
    """
    Coarse frequency wipe, RRC filtering, BPSK Costas carrier recovery,
    and a Mueller-and-Muller timing loop on a short IQ slice.
    """
    if len(iq) < 100:
        return np.array([], dtype=np.complex64)

    iq = np.asarray(iq, dtype=np.complex64)
    iq = iq - np.mean(iq)
    iq = iq / (np.std(iq) + 1e-12)

    # 1. Coarse carrier-frequency correction.
    sample_indices = np.arange(len(iq), dtype=np.float64)
    wiped_iq = iq * np.exp(
        -1j * 2.0 * np.pi * (initial_frequency_hz / sample_rate) * sample_indices
    )

    # 2. RRC matched filter.
    taps = design_rrc_taps(
        sample_rate,
        symbol_rate,
        alpha=0.35,
        num_taps=65,
    )
    filtered = lfilter(taps, 1.0, wiped_iq)

    # 3. Decision-directed BPSK Costas loop and fractional timing recovery.
    samples_per_symbol = sample_rate / symbol_rate

    phase = 0.0
    frequency = 0.0
    costas_alpha = 0.015
    costas_beta = 0.0001

    mu = 0.0
    omega = samples_per_symbol
    gain_mu = 0.02
    gain_omega = 0.0001

    last_symbol = 0.0 + 0.0j
    index = 65
    output_symbols = []

    while index < len(filtered) - 2:
        integer_index = int(index)
        fraction = mu

        sample_0 = filtered[integer_index]
        sample_1 = filtered[integer_index + 1]
        sample = sample_0 + fraction * (sample_1 - sample_0)

        # Derotate using the current Costas-loop phase estimate.
        symbol = sample * complex(math.cos(-phase), math.sin(-phase))
        output_symbols.append(symbol)

        # BPSK phase detector.
        phase_error = symbol.real * symbol.imag
        frequency += costas_beta * phase_error
        phase += frequency + costas_alpha * phase_error
        phase = (phase + math.pi) % (2.0 * math.pi) - math.pi

        # Mueller-and-Muller timing error detector.
        current_decision = 1.0 if symbol.real >= 0 else -1.0
        previous_decision = 1.0 if last_symbol.real >= 0 else -1.0
        timing_error = (
            previous_decision * symbol.real
            - current_decision * last_symbol.real
        )

        omega += gain_omega * timing_error
        mu += omega + gain_mu * timing_error

        step = int(math.floor(mu))
        index += max(step, 1)
        mu -= step
        last_symbol = symbol

    output_symbols = np.asarray(output_symbols, dtype=np.complex64)

    # Discard the initial loop-lock transient.
    if len(output_symbols) > 4000:
        output_symbols = output_symbols[4000:]

    return output_symbols


# ---------------------------------------------------------------------
# CADU parsing and LRIT extraction
# ---------------------------------------------------------------------

def parse_and_extract_cadu(cadu_path, output_dir):
    """
    Parse fixed 1024-byte CADUs, count SCIDs/VCIDs, identify VCID 63
    intervals, and save M_PDU zones for VCIDs 0, 2, and 3.

    This function assumes the input file is already frame-aligned and
    that bytes 12..895 contain the 884-byte M_PDU zone.
    """
    if not cadu_path.exists():
        return None

    raw = cadu_path.read_bytes()
    n_frames = len(raw) // CADU_FRAME_BYTES

    if n_frames == 0:
        raise ValueError(f"No complete {CADU_FRAME_BYTES}-byte CADU frames found.")

    remainder = len(raw) % CADU_FRAME_BYTES
    if remainder:
        print(
            f"Warning: ignoring {remainder} trailing bytes that do not form "
            "a complete CADU frame."
        )

    vcids = np.zeros(n_frames, dtype=np.int32)
    scid_counts = {}
    vcid_counts = {}

    mpdu_streams = {
        0: bytearray(),
        2: bytearray(),
        3: bytearray(),
    }

    for frame_index in range(n_frames):
        frame_start = frame_index * CADU_FRAME_BYTES
        frame = raw[frame_start : frame_start + CADU_FRAME_BYTES]

        # SCID and VCID are extracted from the 16-bit spacecraft-ID field.
        header_word = struct.unpack(">H", frame[4:6])[0]
        scid = (header_word >> 6) & 0xFF
        vcid = header_word & 0x3F

        vcids[frame_index] = vcid
        scid_counts[scid] = scid_counts.get(scid, 0) + 1
        vcid_counts[vcid] = vcid_counts.get(vcid, 0) + 1

        if vcid in mpdu_streams:
            mpdu_streams[vcid].extend(
                frame[CADU_M_PDU_START:CADU_M_PDU_END]
            )

    # Find contiguous runs of VCID 63. One frame is assumed to represent
    # 0.128 seconds, matching the supplied recording's framing assumption.
    vcid63_intervals = []
    in_run = False
    start_frame = 0

    for frame_index, vcid in enumerate(vcids):
        if vcid == 63 and not in_run:
            in_run = True
            start_frame = frame_index

        elif vcid != 63 and in_run:
            in_run = False
            vcid63_intervals.append(
                (
                    start_frame * CADU_FRAME_SECONDS,
                    frame_index * CADU_FRAME_SECONDS,
                    frame_index - start_frame,
                )
            )

    if in_run:
        vcid63_intervals.append(
            (
                start_frame * CADU_FRAME_SECONDS,
                n_frames * CADU_FRAME_SECONDS,
                n_frames - start_frame,
            )
        )

    extract_dir = output_dir / "extracted_lrit"
    extract_dir.mkdir(parents=True, exist_ok=True)

    found_files = []
    channel_names = {
        0: "VIS",
        2: "WV",
        3: "IR1",
    }

    for vcid, stream in mpdu_streams.items():
        channel_name = channel_names[vcid]
        clean_bin_path = (
            extract_dir / f"VCID_{vcid}_{channel_name}_clean_mpdu.bin"
        )
        clean_bin_path.write_bytes(stream)

        # Search the concatenated M_PDU data for LRIT filename strings.
        stream_text = stream.decode("latin1")
        filename_pattern = r"IMG_FD_02_[A-Z0-9_]+\.lrit"

        for match in re.finditer(filename_pattern, stream_text):
            found_files.append(
                (vcid, channel_name, match.start(), match.group(0))
            )

    return {
        "n_frames": n_frames,
        "scids": scid_counts,
        "vcid_counts": vcid_counts,
        "vcid63_intervals": vcid63_intervals,
        "found_files": found_files,
        "extract_dir": extract_dir,
    }


# ---------------------------------------------------------------------
# Main analysis
# ---------------------------------------------------------------------

def main():
    wav_path = (
        Path(sys.argv[1]) if len(sys.argv) > 1 else Path(DEFAULT_WAV)
    )
    cadu_path = (
        Path(sys.argv[2]) if len(sys.argv) > 2 else Path(DEFAULT_CADU)
    )

    if not wav_path.exists():
        raise FileNotFoundError(
            f"Cannot find WAV file: {wav_path.resolve()}"
        )

    csv_dir = OUTPUT_DIR / "CSV"
    image_dir = OUTPUT_DIR / "images"
    csv_dir.mkdir(parents=True, exist_ok=True)
    image_dir.mkdir(parents=True, exist_ok=True)

    sample_rate, data = read_wav(wav_path)
    n_samples = len(data)
    duration = n_samples / sample_rate

    if sample_rate <= 0:
        raise ValueError(f"Invalid WAV sample rate: {sample_rate}")

    # 1. Initial window: intended to represent the idle/fill section.
    plot_sample_count = min(int(PLOT_SECONDS * sample_rate), n_samples)
    iq_initial = get_iq(data, 0, plot_sample_count)
    iq_initial -= np.mean(iq_initial)

    # 2. Middle window: intended to represent active image payload.
    middle_start_seconds = min(150.0, duration / 2.0)
    middle_start_sample = int(middle_start_seconds * sample_rate)
    iq_middle = get_iq(data, middle_start_sample, plot_sample_count)
    iq_middle -= np.mean(iq_middle)

    if len(iq_middle) < 10:
        raise ValueError("The selected middle IQ window is too short.")

    # 3. Initial-section complex IQ spectrum.
    frequency_iq, power_iq = make_spectrum(iq_initial, sample_rate)

    # 4. Squared-signal spectrum: BPSK squaring can expose the carrier term.
    carrier_sample_count = min(len(iq_middle), CARRIER_FFT_N)
    squared_input = iq_middle[:carrier_sample_count] ** 2
    squared_fft_size = len(squared_input)

    squared_spectrum = np.fft.fftshift(
        np.fft.fft(squared_input, n=squared_fft_size)
    )
    squared_frequencies = np.fft.fftshift(
        np.fft.fftfreq(squared_fft_size, d=1.0 / sample_rate)
    )
    squared_power_db = db10(np.abs(squared_spectrum) ** 2)

    carrier_mask = np.abs(squared_frequencies) <= 5000
    if not np.any(carrier_mask):
        raise ValueError("No FFT bins available for carrier estimation.")

    peak_2fc_hz = float(
        squared_frequencies[carrier_mask][
            np.argmax(squared_power_db[carrier_mask])
        ]
    )
    estimated_carrier_hz = peak_2fc_hz / 2.0

    # 5. Envelope-fluctuation PSD.
    middle_power = np.abs(iq_middle) ** 2
    middle_power -= np.mean(middle_power)

    frequency_power, psd_power = welch(
        middle_power,
        fs=sample_rate,
        nperseg=min(65_536, len(middle_power)),
        noverlap=min(32_768, len(middle_power) // 2),
    )
    power_db = db10(psd_power)

    clock_mask = (
        (frequency_power >= 120_000)
        & (frequency_power <= 136_000)
    )
    if not np.any(clock_mask):
        raise ValueError(
            "The sample rate does not provide bins in the 120-136 kHz "
            "clock-search range."
        )

    clock_peak_hz = float(
        frequency_power[clock_mask][
            np.argmax(power_db[clock_mask])
        ]
    )

    # 6. Initial-section autocorrelation.
    autocorr_input = iq_initial[: min(200_000, len(iq_initial))]
    if len(autocorr_input) <= AUTOCORR_MAX_LAG:
        raise ValueError(
            "Initial IQ window is too short for the configured autocorrelation."
        )

    autocorr_values = autocorrelation(
        autocorr_input,
        AUTOCORR_MAX_LAG,
    )
    autocorr_lags = np.arange(len(autocorr_values))

    # 7. Demodulate the middle BPSK slice.
    recovered_symbols = demodulate_bpsk_slice(
        iq_middle,
        sample_rate,
        symbol_rate=SYMBOL_RATE,
        initial_frequency_hz=estimated_carrier_hz,
    )

    # 8. Track selected autocorrelation lags over the recording.
    segment_length = max(
        10_000,
        int(AUTOCORR_SEGMENT_SECONDS * sample_rate),
    )
    step_length = max(
        10_000,
        int(AUTOCORR_STEP_SECONDS * sample_rate),
    )

    persistence_rows = []

    if n_samples >= segment_length:
        for start_sample in range(
            0,
            n_samples - segment_length + 1,
            step_length,
        ):
            segment = get_iq(data, start_sample, segment_length)

            if len(segment) <= AUTOCORR_MAX_LAG + 2:
                continue

            segment_autocorr = autocorrelation(
                segment,
                AUTOCORR_MAX_LAG,
            )

            persistence_rows.append(
                [
                    start_sample / sample_rate,
                    float(segment_autocorr[TARGET_LAG_113]),
                    float(segment_autocorr[TARGET_LAG_397]),
                    float(segment_autocorr[TARGET_LAG_510]),
                ]
            )

    write_csv(
        csv_dir / "pn_autocorr_persistence.csv",
        [
            "section_start_seconds",
            "corr_lag331_113sym",
            "corr_lag1163_397sym",
            "corr_lag1494_510sym",
        ],
        persistence_rows,
    )

    # 9. Parse CADU file if it exists.
    cadu_info = parse_and_extract_cadu(cadu_path, OUTPUT_DIR)

    # -----------------------------------------------------------------
    # Master figure (3 rows x 4 columns)
    # -----------------------------------------------------------------

    plt.rcParams.update({"font.size": 8.5})
    figure, axes = plt.subplots(3, 4, figsize=(22, 13))
    axes = axes.ravel()

    figure.suptitle(
        "COMS-1 (Chollian-1, SCID 195 @ 128.2°E) — "
        "Signal & Protocol Analysis\n"
        f"{sample_rate:,} samples/s | "
        f"Symbol rate: {SYMBOL_RATE:,.0f} symbols/s BPSK | "
        f"Estimated carrier offset: {estimated_carrier_hz:+.2f} Hz | "
        "2019-04-16 05:40:20 UTC",
        fontsize=14,
        fontweight="bold",
    )

    # 1. Complex IQ PSD.
    axes[0].plot(
        frequency_iq / 1e3,
        db10(power_iq),
        linewidth=0.6,
        color="tab:blue",
    )
    axes[0].axvline(
        -64,
        color="red",
        linestyle="--",
        linewidth=0.8,
        label="±64 kHz Nyquist",
    )
    axes[0].axvline(
        64,
        color="red",
        linestyle="--",
        linewidth=0.8,
    )
    axes[0].set_title("1. Complex IQ PSD")
    axes[0].set_xlabel("Frequency (kHz)")
    axes[0].set_ylabel("PSD (dB/Hz)")
    axes[0].legend()
    axes[0].grid(True, alpha=0.3)

    # 2. PSD of envelope fluctuations.
    axes[1].plot(
        frequency_power / 1e3,
        power_db,
        linewidth=0.6,
        color="tab:purple",
    )
    axes[1].axvline(
        clock_peak_hz / 1e3,
        color="red",
        linestyle="--",
        linewidth=0.9,
        label=f"Peak: {clock_peak_hz / 1e3:.2f} kHz",
    )
    axes[1].set_xlim(0, sample_rate / 2e3)
    axes[1].set_title("2. PSD of |IQ|² Fluctuations")
    axes[1].set_xlabel("Frequency (kHz)")
    axes[1].legend()
    axes[1].grid(True, alpha=0.3)

    # 3. Squared IQ spectrum.
    zoom_squared = np.abs(squared_frequencies) <= 2000
    axes[2].plot(
        squared_frequencies[zoom_squared],
        squared_power_db[zoom_squared],
        linewidth=0.6,
        color="tab:green",
    )
    axes[2].axvline(
        peak_2fc_hz,
        color="red",
        linestyle="--",
        linewidth=0.9,
        label=(
            f"2fc = {peak_2fc_hz:+.1f} Hz "
            f"(fc = {estimated_carrier_hz:+.1f} Hz)"
        ),
    )
    axes[2].set_title("3. Squared IQ² Spectrum")
    axes[2].set_xlabel("Frequency (Hz)")
    axes[2].legend()
    axes[2].grid(True, alpha=0.3)

    # 4. Raw unsynchronized IQ scatter.
    raw_take = min(CONSTELLATION_POINTS, len(iq_middle))
    axes[3].scatter(
        iq_middle[:raw_take].real,
        iq_middle[:raw_take].imag,
        s=1,
        alpha=0.25,
        color="tab:gray",
    )
    axes[3].set_title("4. Raw IQ Scatter")
    axes[3].set_xlabel("I")
    axes[3].set_ylabel("Q")
    axes[3].axis("equal")
    axes[3].grid(True, alpha=0.3)

    # 5. Recovered BPSK constellation.
    symbol_take = min(CONSTELLATION_POINTS, len(recovered_symbols))
    axes[4].scatter(
        recovered_symbols[:symbol_take].real,
        recovered_symbols[:symbol_take].imag,
        s=1,
        alpha=0.25,
        color="tab:blue",
    )
    axes[4].set_title("5. Recovered BPSK Constellation")
    axes[4].set_xlabel("In-Phase (I)")
    axes[4].set_ylabel("Quadrature (Q)")
    axes[4].set_xlim(-2.5, 2.5)
    axes[4].set_ylim(-2.5, 2.5)
    axes[4].grid(True, alpha=0.3)

    # 6. Recovered soft-symbol histogram.
    if len(recovered_symbols):
        axes[5].hist(
            recovered_symbols.real,
            bins=120,
            color="tab:blue",
            alpha=0.8,
        )
    axes[5].set_title("6. Demodulated Soft-Symbol Distribution")
    axes[5].set_xlabel("Soft-symbol amplitude (I)")
    axes[5].grid(True, alpha=0.3)

    # 7. Extended autocorrelation.
    axes[6].plot(
        autocorr_lags,
        autocorr_values,
        linewidth=0.7,
        color="tab:blue",
    )
    axes[6].axvline(
        TARGET_LAG_113,
        color="red",
        linestyle="--",
        linewidth=0.8,
        label="Lag 331 (113 symbols)",
    )
    axes[6].axvline(
        TARGET_LAG_397,
        color="darkorange",
        linestyle="--",
        linewidth=0.8,
        label="Lag 1163 (397 symbols)",
    )
    axes[6].axvline(
        TARGET_LAG_510,
        color="green",
        linestyle="--",
        linewidth=0.8,
        label="Lag 1494 (510 symbols)",
    )
    axes[6].set_title("7. Extended IQ Autocorrelation")
    axes[6].set_xlabel("Lag (samples)")
    axes[6].legend(fontsize=7)
    axes[6].grid(True, alpha=0.3)

    # 8. Autocorrelation persistence and VCID 63 intervals.
    if persistence_rows:
        persistence_array = np.asarray(persistence_rows)
        axes[7].plot(
            persistence_array[:, 0],
            persistence_array[:, 1],
            linewidth=0.8,
            label="Lag 331 (113 symbols)",
        )
        axes[7].plot(
            persistence_array[:, 0],
            persistence_array[:, 3],
            linewidth=0.7,
            alpha=0.75,
            label="Lag 1494 (510 symbols)",
        )

    if cadu_info:
        for interval_index, (start_time, end_time, _) in enumerate(
            cadu_info["vcid63_intervals"]
        ):
            axes[7].axvspan(
                start_time,
                end_time,
                color="red",
                alpha=0.22,
                label=(
                    "VCID 63 idle frames"
                    if interval_index == 0
                    else None
                ),
            )

    axes[7].set_title("8. PN Autocorrelation vs. VCID 63 Intervals")
    axes[7].set_xlabel("Recording time (s)")
    axes[7].legend(fontsize=7)
    axes[7].grid(True, alpha=0.3)

    # 9-11. Beginning, middle, and end PSDs.
    plot_sections = [
        (0.0, min(10.0, duration), "Beginning"),
        (
            max(0.0, duration / 2.0 - 5.0),
            min(duration, duration / 2.0 + 5.0),
            "Middle",
        ),
        (max(0.0, duration - 10.0), duration, "End"),
    ]

    for section_index, (start_time, end_time, label) in enumerate(
        plot_sections
    ):
        segment = get_iq(
            data,
            int(start_time * sample_rate),
            int((end_time - start_time) * sample_rate),
        )
        segment -= np.mean(segment)

        segment_frequency, segment_power = make_spectrum(
            segment,
            sample_rate,
        )

        axes[8 + section_index].plot(
            segment_frequency,
            db10(segment_power),
            linewidth=0.6,
        )
        axes[8 + section_index].axvline(
            estimated_carrier_hz,
            color="red",
            linestyle=":",
            linewidth=0.8,
            label=f"fc = {estimated_carrier_hz:+.1f} Hz",
        )
        axes[8 + section_index].set_xlim(-5000, 5000)
        axes[8 + section_index].set_title(
            f"{9 + section_index}. PSD ±5 kHz — {label}"
        )
        axes[8 + section_index].set_xlabel("Frequency (Hz)")
        axes[8 + section_index].legend(fontsize=7)
        axes[8 + section_index].grid(True, alpha=0.3)

    # 12. Summary panel.
    axes[11].axis("off")

    cadu_summary = "CADU file not found."
    if cadu_info:
        vcid_counts = cadu_info["vcid_counts"]
        scid_summary = ", ".join(
            f"{scid}: {count}" for scid, count in sorted(cadu_info["scids"].items())
        )
        cadu_summary = (
            f"CADU frames: {cadu_info['n_frames']}\n"
            f"SCID counts: {scid_summary}\n"
            f"VCID 3 (IR1): {vcid_counts.get(3, 0)} frames\n"
            f"VCID 0 (VIS): {vcid_counts.get(0, 0)} frames\n"
            f"VCID 2 (WV): {vcid_counts.get(2, 0)} frames\n"
            f"VCID 63 (Idle): {vcid_counts.get(63, 0)} frames\n"
            f"LRIT filename matches: {len(cadu_info['found_files'])}"
        )

    summary_text = (
        "MEASURED / CONFIGURED PARAMETERS\n"
        "--------------------------------\n"
        "Modulation assumption: BPSK\n"
        f"Configured symbol rate: {SYMBOL_RATE:,.1f} symbols/s\n"
        f"Configured information bit rate: {INFO_BIT_RATE:,.1f} bit/s\n"
        f"Envelope PSD peak: {clock_peak_hz:,.1f} Hz\n"
        f"Estimated carrier offset: {estimated_carrier_hz:+.2f} Hz\n"
        f"Squared-spectrum peak: {peak_2fc_hz:+.2f} Hz\n\n"
        "SELECTED AUTOCORRELATION LAGS\n"
        "-----------------------------\n"
        f"Lag 331:  {autocorr_values[TARGET_LAG_113]:.4f}\n"
        f"Lag 1163: {autocorr_values[TARGET_LAG_397]:.4f}\n"
        f"Lag 1494: {autocorr_values[TARGET_LAG_510]:.4f}\n\n"
        "CADU SUMMARY\n"
        "------------\n"
        f"{cadu_summary}"
    )

    axes[11].text(
        0.02,
        0.98,
        summary_text,
        va="top",
        ha="left",
        fontsize=8.0,
        family="monospace",
    )

    figure.tight_layout(rect=[0, 0, 1, 0.94])

    output_image = image_dir / "master_analysis_v2.png"
    figure.savefig(
        output_image,
        dpi=160,
        bbox_inches="tight",
    )
    plt.close(figure)

    print(f"Master analysis plot saved to: {output_image.resolve()}")

    if cadu_info:
        print(
            "Clean M_PDU streams saved to: "
            f"{cadu_info['extract_dir'].resolve()}"
        )


if __name__ == "__main__":
    main()
