#!/usr/bin/env python3
"""
CADU_IMG.py (Member A Complete CADU -> LRIT -> DES-ECB Decryption -> Stitched PNGs)
Uses Anaconda's built-in 'cryptography' library (no pycryptodome install required).
"""

from pathlib import Path
from collections import defaultdict
import io
import os
import re
import warnings
from PIL import Image

warnings.filterwarnings("ignore")

# Use Anaconda's pre-installed 'cryptography' library (TripleDES with 8-byte key == Single DES)
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

def des_ecb_decrypt(key_8bytes: bytes, data: bytes) -> bytes:
    decryptor = Cipher(algorithms.TripleDES(key_8bytes), modes.ECB()).decryptor()
    return decryptor.update(data) + decryptor.finalize()

BASE_DIR = Path(".")
CADU_PATH = BASE_DIR / "Decoding" / "frames" / "recovered_cadu.bin"
LRIT_OUT_DIR = BASE_DIR / "Decoding" / "lrit_files"
SEG_OUT_DIR = BASE_DIR / "Decoding" / "segments"
COMP_OUT_DIR = BASE_DIR / "Decoding" / "reconstructed_images"

FRAME_SIZE = 1024
ASM = bytes.fromhex("1ACFFC1D")

def find_des_key_0xd7():
    """Locate 8-byte KMA DES key 0xD7 and print its hex so it can be hardcoded."""
    search_roots = [
        BASE_DIR,
        Path(os.environ.get("APPDATA", "")) / "satdump",
        Path(os.environ.get("LOCALAPPDATA", "")) / "satdump",
        Path("C:/Program Files/SatDump"),
    ]
    candidates = []
    for root in search_roots:
        if root.exists():
            candidates.extend(root.rglob("*Key*.bin"))
            candidates.extend(root.rglob("*key*.bin"))

    for path in candidates:
        data = path.read_bytes()
        if len(data) == 302 and data[:2] == b"\x00\x1e":
            for i in range(30):
                entry = data[2 + i * 10 : 2 + (i + 1) * 10]
                if entry[1] == 0xD7:
                    key8 = entry[2:10]
                    print(f"Loaded KMA DES key 0xD7 ({key8.hex().upper()}) from: {path}")
                    return key8
        elif len(data) == 550:
            mac_key = bytes.fromhex("001F2904C9050000")
            km_data = data[8:548]
            for i in range(30):
                idx_bytes = km_data[i * 18 : i * 18 + 2]
                enc_key = km_data[i * 18 + 2 : (i + 1) * 18]
                if idx_bytes[1] == 0xD7:
                    key8 = des_ecb_decrypt(mac_key, enc_key)[:8]
                    print(f"Decrypted KMA DES key 0xD7 ({key8.hex().upper()}) from: {path}")
                    return key8
    return None

def extract_lrit_from_cadu(cadu_file: Path, lrit_dir: Path):
    raw = cadu_file.read_bytes()
    n_frames = len(raw) // FRAME_SIZE
    print(f"Reading {cadu_file}: {n_frames:,} CADU frames ({len(raw):,} bytes)")

    vc_buffers = defaultdict(bytearray)
    vc_last_seq = {}
    ccsds_packets = defaultdict(list)

    for i in range(n_frames):
        frame = raw[i * FRAME_SIZE : (i + 1) * FRAME_SIZE]
        if frame[:4] != ASM:
            continue

        word = int.from_bytes(frame[4:6], "big")
        vcid = word & 0x3F
        vc_seq = int.from_bytes(frame[6:9], "big")
        if vcid == 63:
            continue

        if vcid in vc_last_seq and vc_seq != ((vc_last_seq[vcid] + 1) & 0xFFFFFF):
            vc_buffers[vcid].clear()
        vc_last_seq[vcid] = vc_seq

        fhp = int.from_bytes(frame[10:12], "big") & 0x07FF
        zone = frame[12:896]

        buf = vc_buffers[vcid]
        if not buf:
            if fhp != 0x07FF and fhp < 884:
                buf.extend(zone[fhp:])
        else:
            buf.extend(zone)

        while len(buf) >= 6:
            w0 = int.from_bytes(buf[0:2], "big")
            w1 = int.from_bytes(buf[2:4], "big")
            w2 = int.from_bytes(buf[4:6], "big")
            if w0 == 0 and w1 == 0 and w2 == 0:
                buf.clear()
                break
            apid = w0 & 0x07FF
            total_len = 6 + w2 + 1
            if len(buf) < total_len:
                break
            pkt = bytes(buf[:total_len])
            del buf[:total_len]
            if apid != 2047:
                ccsds_packets[vcid].append(pkt)

    lrit_dir.mkdir(parents=True, exist_ok=True)
    saved_lrit = []

    for vcid, pkts in sorted(ccsds_packets.items()):
        cur = bytearray()
        for pkt in pkts:
            w1 = int.from_bytes(pkt[2:4], "big")
            seq_flags = (w1 >> 14) & 0x03
            payload = pkt[6:-2]
            if seq_flags == 1:
                cur = bytearray(payload[10:])
            elif seq_flags == 0 and cur:
                cur.extend(payload)
            elif seq_flags == 2 and cur:
                cur.extend(payload)
                lrit_bytes = bytes(cur)
                cur.clear()
                if len(lrit_bytes) >= 16:
                    total_hdr_len = int.from_bytes(lrit_bytes[4:8], "big")
                    pos = 0
                    fname = f"VCID_{vcid}_{len(saved_lrit)}.lrit"
                    key_idx = 0
                    while pos + 3 <= total_hdr_len and pos + 3 <= len(lrit_bytes):
                        htype = lrit_bytes[pos]
                        hlen = int.from_bytes(lrit_bytes[pos + 1 : pos + 3], "big")
                        if hlen < 3:
                            break
                        hbody = lrit_bytes[pos + 3 : pos + hlen]
                        if htype == 4:
                            fname = hbody.decode("ascii", errors="ignore").strip("\x00 ")
                        elif htype == 7 and len(hbody) >= 4:
                            key_idx = hbody[3]
                        pos += hlen
                    out_p = lrit_dir / fname
                    out_p.write_bytes(lrit_bytes)
                    saved_lrit.append((out_p, total_hdr_len, key_idx))
    print(f"Extracted {len(saved_lrit)} valid .lrit files to {lrit_dir}")
    return saved_lrit

def decrypt_and_stitch(saved_lrit, des_key):
    SEG_OUT_DIR.mkdir(parents=True, exist_ok=True)
    COMP_OUT_DIR.mkdir(parents=True, exist_ok=True)

    decoded_segments = 0
    for lrit_path, hdr_len, key_idx in saved_lrit:
        if not lrit_path.name.upper().startswith("IMG_"):
            continue
        raw = lrit_path.read_bytes()
        payload = raw[hdr_len:]
        if key_idx != 0 and des_key is not None:
            n_blk = (len(payload) // 8) * 8
            payload = des_ecb_decrypt(des_key, payload[:n_blk]) + payload[n_blk:]
        try:
            img = Image.open(io.BytesIO(payload)).convert("L")
            seg_png = SEG_OUT_DIR / (lrit_path.stem + ".png")
            img.save(seg_png)
            decoded_segments += 1
        except Exception as e:
            print(f"  Error decoding JPEG segment {lrit_path.name}: {e}")

    print(f"Decrypted and saved {decoded_segments} PNG image segments to {SEG_OUT_DIR}")

    pattern = re.compile(r"(IMG_ENH_\d+)_(IR1|SWIR|WV)_(\d{8})_(\d{6})_(\d+)\.png", re.I)
    groups = defaultdict(list)
    for p in SEG_OUT_DIR.glob("*.png"):
        m = pattern.fullmatch(p.name)
        if m:
            prod, ch, dt, tm, seg = m.groups()
            groups[(prod, ch, dt, tm)].append((int(seg), p))

    for (prod, ch, dt, tm), segs in sorted(groups.items()):
        segs.sort(key=lambda x: x[0])
        imgs = [Image.open(p).convert("L") for _, p in segs]
        w = imgs[0].width
        h = sum(im.height for im in imgs)
        comp = Image.new("L", (w, h))
        y = 0
        for im in imgs:
            comp.paste(im, (0, y))
            y += im.height
        out_name = f"{prod}_{ch}_{dt}_{tm}_COMPOSITE.png"
        comp.save(COMP_OUT_DIR / out_name)
        print(f"  Stitched Final Image: {out_name} ({w}x{h}) from {len(imgs)} segments")

if __name__ == "__main__":
    lrit_list = extract_lrit_from_cadu(CADU_PATH, LRIT_OUT_DIR)
    key_d7 = find_des_key_0xd7()
    if key_d7:
        decrypt_and_stitch(lrit_list, key_d7)
        print(f"\nSUCCESS! Check '{COMP_OUT_DIR.resolve()}' for your 9 reconstructed Earth images!")