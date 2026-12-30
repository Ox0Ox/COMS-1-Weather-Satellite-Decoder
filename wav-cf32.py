#!/usr/bin/env python3
"""
Step 1 (Member A - Tasks A1 & A4):
Memory-safe chunked conversion of COMS-1.wav (cs16) -> coms1_iq.cf32 (complex64)
and generation of all required Task A1 deliverables.
"""

from pathlib import Path
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy.io import wavfile
from scipy.signal import welch, spectrogram, correlate

BASE_DIR = Path(".")
WAV_PATH = BASE_DIR / "COMS-1.wav"
ANALYSIS_DIR = BASE_DIR / "Decoding" / "analysis"
IQ_DIR = BASE_DIR / "Decoding" / "iq"
IQ_OUT_PATH = IQ_DIR / "coms1_iq.cf32"

CHUNK_SAMPLES = 10_000_000  # ~40 MB per chunk in RAM

def main():
    ANALYSIS_DIR.mkdir(parents=True, exist_ok=True)
    IQ_DIR.mkdir(parents=True, exist_ok=True)

    sample_rate, data = wavfile.read(str(WAV_PATH), mmap=True)
    n_samples = len(data)
    duration_s = n_samples / sample_rate
    print(f"Opened {WAV_PATH.name}: {n_samples:,} samples @ {sample_rate:,} Hz ({duration_s:.2f} s)")

    # Running accumulators for exact full-file Task A1 statistics
    sum_i = 0.0
    sum_q = 0.0
    sum_i2 = 0.0
    sum_q2 = 0.0
    sum_iq = 0.0
    peak_i = 0
    peak_q = 0
    clipped_count = 0

    # Stream-convert int16 stereo WAV -> interleaved complex64 (cf32)
    with open(IQ_OUT_PATH, "wb") as f_out:
        for start in range(0, n_samples, CHUNK_SAMPLES):
            stop = min(start + CHUNK_SAMPLES, n_samples)
            block = data[start:stop]
            i_ch = block[:, 0].astype(np.float64)
            q_ch = block[:, 1].astype(np.float64)

            sum_i += np.sum(i_ch)
            sum_q += np.sum(q_ch)
            sum_i2 += np.sum(i_ch ** 2)
            sum_q2 += np.sum(q_ch ** 2)
            sum_iq += np.sum(i_ch * q_ch)
            peak_i = max(peak_i, int(np.max(np.abs(block[:, 0]))))
            peak_q = max(peak_q, int(np.max(np.abs(block[:, 1]))))
            clipped_count += int(np.sum((np.abs(block[:, 0]) >= 32767) | (np.abs(block[:, 1]) >= 32767)))

            # Task A4 exact normalization: x[n] = I[n]/32768 + j*Q[n]/32768
            iq_cf32 = np.empty(len(block), dtype=np.complex64)
            iq_cf32.real = block[:, 0].astype(np.float32) / 32768.0
            iq_cf32.imag = block[:, 1].astype(np.float32) / 32768.0
            iq_cf32.tofile(f_out)

            if (start // CHUNK_SAMPLES) % 10 == 0 or stop == n_samples:
                print(f"  Converted {stop:,} / {n_samples:,} samples ({100.0 * stop / n_samples:.1f}%)")

    mean_i = sum_i / n_samples
    mean_q = sum_q / n_samples
    rms_i = np.sqrt(sum_i2 / n_samples)
    rms_q = np.sqrt(sum_q2 / n_samples)
    cov_iq = (sum_iq / n_samples) - (mean_i * mean_q)
    std_i = np.sqrt(max(0.0, (sum_i2 / n_samples) - mean_i ** 2))
    std_q = np.sqrt(max(0.0, (sum_q2 / n_samples) - mean_q ** 2))
    corr_iq = cov_iq / (std_i * std_q + 1e-15)

    # Save Task A1 wav_metadata.csv
    meta_df = pd.DataFrame([{
        "filename": WAV_PATH.name,
        "channels": 2,
        "sample_rate_hz": sample_rate,
        "sample_format": "16-bit signed PCM (cs16)",
        "num_samples": n_samples,
        "duration_seconds": round(duration_s, 4),
        "i_mean_int16": round(mean_i, 4),
        "q_mean_int16": round(mean_q, 4),
        "i_dc_offset_norm": round(mean_i / 32768.0, 6),
        "q_dc_offset_norm": round(mean_q / 32768.0, 6),
        "i_rms_norm": round(rms_i / 32768.0, 5),
        "q_rms_norm": round(rms_q / 32768.0, 5),
        "i_peak_norm": round(peak_i / 32768.0, 5),
        "q_peak_norm": round(peak_q / 32768.0, 5),
        "clipped_samples": clipped_count,
        "iq_correlation": round(corr_iq, 6),
    }])
    meta_csv_path = ANALYSIS_DIR / "wav_metadata.csv"
    meta_df.to_csv(meta_csv_path, index=False)
    print(f"Saved metadata to {meta_csv_path}")

    # Load an active payload slice (t = 260.0 s, inside Burst 1) & idle slice (t = 0.0 s) for A1 plots
    active_offset = int(min(260.0, duration_s / 2.0) * sample_rate)
    slice_len = int(2.0 * sample_rate)  # 2 seconds = 750,000 samples
    iq_active = (
        data[active_offset : active_offset + slice_len, 0].astype(np.float32)
        + 1j * data[active_offset : active_offset + slice_len, 1].astype(np.float32)
    ) / 32768.0
    iq_idle = (
        data[0:slice_len, 0].astype(np.float32)
        + 1j * data[0:slice_len, 1].astype(np.float32)
    ) / 32768.0

    # Plot 1: amplitude_analysis.png (Time-domain waveform + I/Q histogram)
    fig, axes = plt.subplots(2, 1, figsize=(10, 6))
    t_us = np.arange(500) / sample_rate * 1e6
    axes[0].plot(t_us, iq_active[:500].real, label="I (In-Phase)", linewidth=0.9)
    axes[0].plot(t_us, iq_active[:500].imag, label="Q (Quadrature)", linewidth=0.9, alpha=0.85)
    axes[0].set_title("COMS-1 Time-Domain I/Q Waveform (500 Samples)")
    axes[0].set_xlabel("Time (µs)")
    axes[0].set_ylabel("Normalized Amplitude")
    axes[0].legend()
    axes[0].grid(True, alpha=0.3)

    axes[1].hist(iq_active.real, bins=120, alpha=0.6, label="I Amplitude Distribution", density=True)
    axes[1].hist(iq_active.imag, bins=120, alpha=0.6, label="Q Amplitude Distribution", density=True)
    axes[1].set_title(f"I/Q Amplitude Histogram (I/Q Corr = {corr_iq:.4f}, Clipped = {clipped_count})")
    axes[1].set_xlabel("Normalized Amplitude")
    axes[1].set_ylabel("Density")
    axes[1].legend()
    axes[1].grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(ANALYSIS_DIR / "amplitude_analysis.png", dpi=150)
    plt.close(fig)

    # Plot 2: signal_psd.png (Welch PSD + Occupied Bandwidth)
    freqs, psd = welch(iq_active - np.mean(iq_active), fs=sample_rate, nperseg=65536, return_onesided=False)
    freqs, psd = np.fft.fftshift(freqs), np.fft.fftshift(psd)
    psd_db = 10.0 * np.log10(np.maximum(psd, 1e-20))
    # Estimate 99% occupied bandwidth
    cum_pwr = np.cumsum(psd) / np.sum(psd)
    f_low = freqs[np.searchsorted(cum_pwr, 0.005)]
    f_high = freqs[np.searchsorted(cum_pwr, 0.995)]
    occ_bw_khz = (f_high - f_low) / 1e3

    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(freqs / 1e3, psd_db, linewidth=0.7, color="tab:blue")
    ax.axvline(-64, color="red", linestyle="--", label="±64 kHz Nyquist BW")
    ax.axvline(64, color="red", linestyle="--")
    ax.axvline(-96, color="darkorange", linestyle=":", label=f"±96 kHz RRC (α=0.5) | Measured 99% OBW: {occ_bw_khz:.1f} kHz")
    ax.axvline(96, color="darkorange", linestyle=":")
    ax.set_title("COMS-1 Baseband Power Spectral Density (PSD)")
    ax.set_xlabel("Frequency (kHz)")
    ax.set_ylabel("PSD (dB/Hz)")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(ANALYSIS_DIR / "signal_psd.png", dpi=150)
    plt.close(fig)

    # Plot 3: spectrogram.png
    f_spec, t_spec, sxx = spectrogram(
        iq_active - np.mean(iq_active), fs=sample_rate, nperseg=2048, noverlap=1024, return_onesided=False
    )
    f_spec = np.fft.fftshift(f_spec)
    sxx = np.fft.fftshift(sxx, axes=0)
    fig, ax = plt.subplots(figsize=(10, 5))
    im = ax.pcolormesh(t_spec, f_spec / 1e3, 10.0 * np.log10(np.maximum(sxx, 1e-20)), shading="auto", cmap="viridis")
    ax.set_title("COMS-1 Baseband Spectrogram (2.0 s Active Window)")
    ax.set_xlabel("Time (s)")
    ax.set_ylabel("Frequency (kHz)")
    fig.colorbar(im, ax=ax, label="Power/Frequency (dB/Hz)")
    fig.tight_layout()
    fig.savefig(ANALYSIS_DIR / "spectrogram.png", dpi=150)
    plt.close(fig)

    # Plot 4: autocorrelation.png
    x_ac = iq_idle[:200_000] - np.mean(iq_idle[:200_000])
    ac_full = correlate(x_ac, x_ac, mode="full", method="fft")
    ac = np.abs(ac_full[len(x_ac) - 1 : len(x_ac) + 1600])
    ac /= ac[0]
    fig, ax = plt.subplots(figsize=(10, 5))
    ax.plot(np.arange(len(ac)), ac, linewidth=0.8)
    ax.axvline(331, color="red", linestyle="--", label=f"Lag 331 (113 sym): {ac[331]:.4f}")
    ax.axvline(1163, color="darkorange", linestyle="--", label=f"Lag 1163 (397 sym): {ac[1163]:.4f}")
    ax.axvline(1494, color="green", linestyle="--", label=f"Lag 1494 (510 sym): {ac[1494]:.4f}")
    ax.set_title("COMS-1 Extended IQ Autocorrelation (VCID 63 Idle PN Periodicity)")
    ax.set_xlabel("Lag (samples)")
    ax.set_ylabel("Normalized |R(τ)|")
    ax.legend()
    ax.grid(True, alpha=0.3)
    fig.tight_layout()
    fig.savefig(ANALYSIS_DIR / "autocorrelation.png", dpi=150)
    plt.close(fig)
    print(f"All Task A1 plots and Task A4 {IQ_OUT_PATH.name} generated successfully.")

if __name__ == "__main__":
    main()