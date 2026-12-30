#!/usr/bin/env python3
"""
Step 5 (CCSDS FEC & CADU Recovery — configured for ./Decoding):
Reads Decoding/demodulated/soft_symbols.bin from GNU Radio, runs CCSDS Rate-1/2 K=7
Viterbi decoding, 0x1ACFFC1D ASM frame sync, and 255-byte CCSDS PN derandomisation.
"""

from pathlib import Path
from collections import Counter
import time
import numpy as np

BASE_DIR = Path(".") / "Decoding"
SOFT_SYM_PATH = BASE_DIR / "demodulated" / "soft_symbols.bin"
DECODED_BITS_PATH = BASE_DIR / "channel_decoded" / "decoded_bits.bin"
RECOVERED_CADU_PATH = BASE_DIR / "frames" / "recovered_cadu.bin"
FRAME_REPORT_PATH = BASE_DIR / "frames" / "frame_report.txt"

ASM_HEX = "1ACFFC1D"
ASM_BYTES = bytes.fromhex(ASM_HEX)
ASM_BITS = np.unpackbits(np.frombuffer(ASM_BYTES, dtype=np.uint8))
ASM_BIPOLAR = 2.0 * ASM_BITS.astype(np.float32) - 1.0

def build_ccsds_trellis(invert_g2=True):
    states = np.arange(64, dtype=np.int32)
    prev_s0 = (states << 1) & 0x3F
    prev_s1 = ((states << 1) | 1) & 0x3F
    in_bit = (states >> 5) & 1

    def parity7(val):
        p = np.zeros_like(val)
        for b in range(7):
            p ^= (val >> b) & 1
        return p

    reg0 = prev_s0 | (in_bit << 6)
    reg1 = prev_s1 | (in_bit << 6)
    g1_0, g2_0 = parity7(reg0 & 0x79), parity7(reg0 & 0x5B)
    g1_1, g2_1 = parity7(reg1 & 0x79), parity7(reg1 & 0x5B)
    if invert_g2:
        g2_0 ^= 1
        g2_1 ^= 1

    return (
        prev_s0, prev_s1,
        2.0 * g1_0.astype(np.float32) - 1.0, 2.0 * g2_0.astype(np.float32) - 1.0,
        2.0 * g1_1.astype(np.float32) - 1.0, 2.0 * g2_1.astype(np.float32) - 1.0,
    )

def viterbi_decode_block(soft_syms, trellis):
    prev_s0, prev_s1, b0_0, b1_0, b0_1, b1_1 = trellis
    n_pairs = len(soft_syms) // 2
    s0 = soft_syms[0 : 2 * n_pairs : 2]
    s1 = soft_syms[1 : 2 * n_pairs : 2]

    metrics = np.zeros(64, dtype=np.float32)
    tb = np.empty((n_pairs, 64), dtype=np.uint8)

    for t in range(n_pairs):
        x, y = s0[t], s1[t]
        m0 = metrics[prev_s0] + (x * b0_0 + y * b1_0)
        m1 = metrics[prev_s1] + (x * b0_1 + y * b1_1)
        pick1 = m1 > m0
        metrics = np.where(pick1, m1, m0)
        tb[t] = np.where(pick1, prev_s1, prev_s0)

    state = int(np.argmax(metrics))
    out_bits = np.empty(n_pairs, dtype=np.uint8)
    for t in range(n_pairs - 1, -1, -1):
        out_bits[t] = (state >> 5) & 1
        state = int(tb[t, state])
    return out_bits

def get_ccsds_pn_table(n_bytes=1020):
    lfsr = 0xFF
    bits = []
    for _ in range(n_bytes * 8):
        bits.append(lfsr & 1)
        nb = ((lfsr >> 7) ^ (lfsr >> 5) ^ (lfsr >> 3) ^ (lfsr >> 0)) & 1
        lfsr = ((lfsr >> 1) | (nb << 7)) & 0xFF
    return np.packbits(np.array(bits, dtype=np.uint8))

PN_TABLE = get_ccsds_pn_table(1020)

def main():
    if not SOFT_SYM_PATH.exists():
        raise FileNotFoundError(f"Cannot find {SOFT_SYM_PATH}. Run GNU Radio flowgraph first!")

    DECODED_BITS_PATH.parent.mkdir(parents=True, exist_ok=True)
    RECOVERED_CADU_PATH.parent.mkdir(parents=True, exist_ok=True)

    soft_mmap = np.memmap(SOFT_SYM_PATH, dtype=np.float32, mode="r")
    total_syms = len(soft_mmap)
    print(f"Loaded {SOFT_SYM_PATH}: {total_syms:,} soft symbols")

    # Test both symbol pair alignments (0 vs 1) and G2 inversion conventions on a 200k-symbol slice
    best_cfg = (0, True)
    best_peak = 0.0
    for offset in (0, 1):
        for inv_g2 in (True, False):
            trellis = build_ccsds_trellis(invert_g2=inv_g2)
            test_bits = viterbi_decode_block(soft_mmap[offset : offset + 131072], trellis)
            b_bip = 2.0 * test_bits.astype(np.float32) - 1.0
            corr = np.correlate(b_bip, ASM_BIPOLAR, mode="valid")
            max_c = float(np.max(np.abs(corr)))
            print(f"  Test (offset={offset}, invert_g2={inv_g2}): max |ASM corr| = {max_c:.1f} / 32.0")
            if max_c > best_peak:
                best_peak = max_c
                best_cfg = (offset, inv_g2)

    best_offset, best_inv_g2 = best_cfg
    trellis = build_ccsds_trellis(invert_g2=best_inv_g2)
    print(f"Locked Viterbi config: offset={best_offset}, invert_g2={best_inv_g2} (peak={best_peak:.1f}/32.0)")

    # Decode full stream in chunks of 2,097,152 symbols
    CHUNK_SYMS = 2_097_152
    OVERLAP_SYMS = 128
    all_decoded_bits = []
    t0 = time.time()

    for start in range(best_offset, total_syms - OVERLAP_SYMS, CHUNK_SYMS):
        stop = min(start + CHUNK_SYMS + OVERLAP_SYMS, total_syms)
        chunk_bits = viterbi_decode_block(soft_mmap[start:stop], trellis)
        valid_len = min(CHUNK_SYMS // 2, len(chunk_bits))
        all_decoded_bits.append(chunk_bits[:valid_len])
        elapsed = time.time() - t0
        print(f"  Decoded {stop:,} / {total_syms:,} symbols ({100.0 * stop / total_syms:.1f}%) [{elapsed:.1f}s]")

    decoded_bits = np.concatenate(all_decoded_bits)
    np.packbits(decoded_bits).tofile(DECODED_BITS_PATH)
    print(f"Saved {DECODED_BITS_PATH}")

    # Frame sync on 32-bit ASM (0x1ACFFC1D) & derandomise 1020-byte payload
    b_bip = 2.0 * decoded_bits.astype(np.float32) - 1.0
    corr = np.correlate(b_bip, ASM_BIPOLAR, mode="valid")

    cadus = bytearray()
    scid_vcid_counts = Counter()
    normal_frames = 0
    inverted_frames = 0

    i = 0
    limit = len(decoded_bits) - 8192
    while i <= limit:
        if abs(corr[i]) >= 26.0:
            f_bits = decoded_bits[i : i + 8192].copy()
            if corr[i] < 0:
                f_bits ^= 1
                inverted_frames += 1
            else:
                normal_frames += 1

            f_bytes = bytearray(np.packbits(f_bits))
            f_bytes[:4] = ASM_BYTES
            f_bytes[4:] = np.bitwise_xor(
                np.frombuffer(f_bytes[4:], dtype=np.uint8), PN_TABLE
            ).tobytes()

            word = int.from_bytes(f_bytes[4:6], "big")
            vn = (word >> 14) & 0x03
            scid = (word >> 6) & 0xFF
            vcid = word & 0x3F
            scid_vcid_counts[(vn, scid, vcid)] += 1

            cadus.extend(f_bytes)
            i += 8192
        else:
            i += 1

    RECOVERED_CADU_PATH.write_bytes(cadus)
    n_cadus = len(cadus) // 1024

    report_lines = [
        "COMS-1 LRIT PART 1 (MEMBER A) CADU RECOVERY REPORT",
        "==================================================",
        f"Total Recovered CADUs      : {n_cadus}",
        f"Output File Size (Bytes)   : {len(cadus):,}",
        f"Frame Length (Bytes)       : 1024 (4B ASM + 1020B Derandomised AOS Frame)",
        f"Viterbi Alignment & G2 Inv : offset={best_offset}, invert_g2={best_inv_g2}",
        f"Normal / Inverted Frames   : {normal_frames} normal, {inverted_frames} inverted",
        "",
        "DETECTED (VERSION, SCID, VCID) FRAME COUNTS:",
    ]
    for (vn, scid, vcid), cnt in sorted(scid_vcid_counts.items()):
        report_lines.append(f"  VN={vn} | SCID={scid:3d} | VCID={vcid:2d} : {cnt:6d} frames")

    report_text = "\n".join(report_lines)
    FRAME_REPORT_PATH.write_text(report_text, encoding="utf-8")
    print("\n" + report_text)

if __name__ == "__main__":
    main()