"""Decompose a stored PEQ preset into per-band (type, freq, gain, Q) estimates."""
import sys, json, struct, math
import numpy as np
bk = json.load(open(sys.argv[1]))
def s32(h, l):
    v = (h << 16) | l; v = v - (1 << 32) if v >= 1 << 31 else v; return v >> 8
for key in sys.argv[2:]:
    b = bytes.fromhex(bk[key]); rid, n = struct.unpack_from("<HH", b, 4); sh = struct.unpack_from("<%dH" % n, b, 8)
    fs = 44100 if rid == 1 else 48000; nb = sh[0]
    g = s32(sh[1 + 10 * nb], sh[2 + 10 * nb]) / 2**18
    f = np.logspace(math.log10(10), math.log10(fs / 2 * 0.999), 4000); z = np.exp(-1j * 2 * np.pi * f / fs)
    rows = []; prod = 1.0
    for k in range(nb):
        w = sh[1 + 10 * k: 11 + 10 * k]
        c = [s32(w[2 * j], w[2 * j + 1]) for j in range(5)]
        b0, b1, b2, a1, a2 = c[0] / 2**23, c[1] / 2**22, c[2] / 2**23, c[3] / 2**22, c[4] / 2**23
        H = (b0 + b1 * z + b2 * z * z) / (1 + a1 * z + a2 * z * z)
        dc = (b0 + b1 + b2) / (1 + a1 + a2); ny = (b0 - b1 + b2) / (1 - a1 + a2)
        mag = np.abs(H); scale = mag[0] if abs(20*math.log10(abs(ny)/abs(dc))) > 1 else None
        rows.append((b0, b1, b2, a1, a2, f, mag, dc, ny))
        prod *= 1.0
    # normalise: per-stage numerators were divided by k_i; restore by assuming each stage is unity far from its action
    print(f"== {key} ({nb} bands, fs={fs}, stored output gain {20*math.log10(g):+.2f} dB)")
    total_norm = 0.0
    for i, (b0, b1, b2, a1, a2, f, mag, dc, ny) in enumerate(rows):
        dcdb, nydb = 20 * math.log10(abs(dc)), 20 * math.log10(abs(ny))
        if abs(dcdb - nydb) > 1.0:  # shelf-like
            kind = "low-shelf" if dcdb > nydb else "high-shelf"
            ref = nydb if kind == "low-shelf" else dcdb   # unity side
            gain = (dcdb - nydb) if kind == "low-shelf" else (nydb - dcdb)
            half = ref + gain / 2; idx = np.argmin(np.abs(20 * np.log10(mag) - half)); fc = f[idx]
            total_norm += ref; print(f"  #{i+1}: {kind}  f~{fc:7.0f} Hz  gain {gain:+5.1f} dB")
        else:
            ref = (dcdb + nydb) / 2; db = 20 * np.log10(mag) - ref; j = np.argmax(np.abs(db)); fc, gain = f[j], db[j]
            hb = np.where(np.abs(db) >= abs(gain) / 2)[0]   # half-dB-gain bandwidth -> Q estimate
            q = fc / (f[hb[-1]] - f[hb[0]]) if len(hb) > 1 and f[hb[-1]] > f[hb[0]] else float('nan')
            total_norm += ref; print(f"  #{i+1}: peak      f~{fc:7.0f} Hz  gain {gain:+5.1f} dB  Q~{q:4.2f}")
    print(f"  (sum of per-stage scaling {total_norm:+.2f} dB + output gain {20*math.log10(g):+.2f} dB = overall level {total_norm + 20*math.log10(g):+.2f} dB)")
