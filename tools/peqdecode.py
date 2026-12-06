import json, struct, sys
import numpy as np
bk = json.load(open(sys.argv[1]))
def s32(hi, lo):
    v = (hi << 16) | lo
    return (v - (1 << 32) if v >= 1 << 31 else v) >> 8
def parse(key):
    b = bytes.fromhex(bk[key]); p = 4; rates = []
    while p + 4 <= len(b):
        rid, n = struct.unpack_from("<HH", b, p); p += 4
        rates.append((rid, struct.unpack_from("<%dH" % n, b, p))); p += 2 * n
    return rates
def response(s, fs, f):
    nb = s[0]; z = np.exp(-1j * 2 * np.pi * f / fs); H = np.ones(len(f), complex); bqs = []
    for k in range(nb):
        w = s[1 + 10 * k: 11 + 10 * k]
        b0, b1, b2, a1, a2 = (s32(w[2*j], w[2*j+1]) for j in range(5))
        b0, b1, b2, a1, a2 = b0 / 2**23, b1 / 2**22, b2 / 2**23, a1 / 2**22, a2 / 2**23
        H *= (b0 + b1 * z + b2 * z * z) / (1 + a1 * z + a2 * z * z); bqs.append((b0, b1, b2, a1, a2))
    g = s32(s[1 + 10 * nb], s[2 + 10 * nb]) / 2**18
    return 20 * np.log10(np.abs(H * g)), bqs, g
def centre(bq, fs):
    # pole angle -> approx centre frequency; gain at that freq
    b0, b1, b2, a1, a2 = bq
    r = np.roots([1, a1, a2]); ang = abs(np.angle(r[0])); fc = ang * fs / (2 * np.pi)
    return fc
F = np.array([20, 31, 63, 125, 250, 500, 1000, 2000, 4000, 8000, 12000, 16000], float)
for key in sys.argv[2:]:
    rid, s = parse(key)[0]; fs = 44100 if rid == 1 else 48000
    r, bqs, g = response(s, fs, F)
    print(f"{key}: {s[0]} bands, output gain {20*np.log10(g):+.1f} dB, approx. centre freqs: " + ", ".join(f"{centre(b, fs):.0f}" for b in bqs))
    print("     " + "  ".join(f"{(str(int(f)) if f < 1000 else str(int(f/1000))+'k')}:{v:+.1f}" for f, v in zip(F, r)))
