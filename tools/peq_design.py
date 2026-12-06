"""Design Airoha PEQ coefficients (RBJ cookbook biquads), verify, push realtime (0x0E03) or build NVKey blob.

Bands are given as  type:freq:gain_db:q   types: pk (peaking), ls (low shelf, q = shelf slope S), hs (high shelf)
  peq_design.py <toolsdir> verify  ls:50:10:1 pk:2500:-2:0.9
  peq_design.py <toolsdir> push    ls:50:10:1 pk:2500:-2:0.9 [--master -3]
  peq_design.py <toolsdir> blob <out.hex> ls:50:10:1 ...      (NVKey payload: 02 00 00 00 + rate blocks)
"""
import math, struct, sys
import numpy as np

RATES = [(1, 44100.0), (2, 48000.0)]


def biquad(kind, f0, gain_db, q, fs):
    A = 10 ** (gain_db / 40)
    w0 = 2 * math.pi * f0 / fs
    cw, sw = math.cos(w0), math.sin(w0)
    if kind == "pk":
        al = sw / (2 * q)
        b0, b1, b2 = 1 + al * A, -2 * cw, 1 - al * A
        a0, a1, a2 = 1 + al / A, -2 * cw, 1 - al / A
    elif kind in ("ls", "hs"):
        S = q
        al = sw / 2 * math.sqrt((A + 1 / A) * (1 / S - 1) + 2)
        sa = 2 * math.sqrt(A) * al
        if kind == "ls":
            b0 = A * ((A + 1) - (A - 1) * cw + sa)
            b1 = 2 * A * ((A - 1) - (A + 1) * cw)
            b2 = A * ((A + 1) - (A - 1) * cw - sa)
            a0 = (A + 1) + (A - 1) * cw + sa
            a1 = -2 * ((A - 1) + (A + 1) * cw)
            a2 = (A + 1) + (A - 1) * cw - sa
        else:
            b0 = A * ((A + 1) + (A - 1) * cw + sa)
            b1 = -2 * A * ((A - 1) + (A + 1) * cw)
            b2 = A * ((A + 1) + (A - 1) * cw - sa)
            a0 = (A + 1) - (A - 1) * cw + sa
            a1 = 2 * ((A - 1) - (A + 1) * cw)
            a2 = (A + 1) - (A - 1) * cw - sa
    else:
        raise ValueError(kind)
    return b0 / a0, b1 / a0, b2 / a0, a1 / a0, a2 / a0


def q24(x, frac):
    v = int(round(x * (1 << frac)))
    return max(-(1 << 23), min((1 << 23) - 1, v))


def pack_rate(bands, fs, master_db=0.0):
    shorts = [len(bands)]
    prod = 1.0
    for kind, f0, g, q in bands:
        b0, b1, b2, a1, a2 = biquad(kind, f0, g, q, fs)
        k = max(abs(b0), abs(b1) / 2, abs(b2)) / 0.95  # keep numerator inside Q23/Q22 with margin
        k = max(k, 1e-9)
        prod *= k
        for val, frac in ((b0 / k, 23), (b1 / k, 22), (b2 / k, 23), (a1, 22), (a2, 23)):
            w = (q24(val, frac) << 8) & 0xFFFFFFFF
            shorts += [(w >> 16) & 0xFFFF, w & 0xFFFF]
    g = (q24(prod * 10 ** (master_db / 20), 18) << 8) & 0xFFFFFFFF
    shorts += [(g >> 16) & 0xFFFF, g & 0xFFFF]
    return shorts


def s32(hi, lo):
    v = (hi << 16) | lo
    return (v - (1 << 32) if v >= 1 << 31 else v) >> 8


def decoded_response(shorts, fs, f):
    nb = shorts[0]
    z = np.exp(-1j * 2 * np.pi * f / fs)
    H = np.ones(len(f), complex)
    for k in range(nb):
        w = shorts[1 + 10 * k: 11 + 10 * k]
        c = [s32(w[2 * j], w[2 * j + 1]) for j in range(5)]
        b0, b1, b2, a1, a2 = c[0] / 2**23, c[1] / 2**22, c[2] / 2**23, c[3] / 2**22, c[4] / 2**23
        H *= (b0 + b1 * z + b2 * z * z) / (1 + a1 * z + a2 * z * z)
    g = s32(shorts[1 + 10 * nb], shorts[2 + 10 * nb]) / 2**18
    return 20 * np.log10(np.abs(H * g))


def ideal_response(bands, fs, f, master_db=0.0):
    z = np.exp(-1j * 2 * np.pi * f / fs)
    H = np.ones(len(f), complex)
    for kind, f0, g, q in bands:
        b0, b1, b2, a1, a2 = biquad(kind, f0, g, q, fs)
        H *= (b0 + b1 * z + b2 * z * z) / (1 + a1 * z + a2 * z * z)
    return 20 * np.log10(np.abs(H)) + master_db


def parse_bands(args):
    out = []
    for a in args:
        t, f, g, q = a.split(":")
        out.append((t, float(f), float(g), float(q)))
    return out


def main():
    sys.path.insert(0, sys.argv[1])
    mode = sys.argv[2]
    rest = sys.argv[3:]
    master = 0.0
    if "--master" in rest:
        i = rest.index("--master"); master = float(rest[i + 1]); rest = rest[:i] + rest[i + 2:]
    out_path = None
    if mode == "blob":
        out_path, rest = rest[0], rest[1:]
    bands = parse_bands(rest)
    F = np.array([20, 30, 40, 50, 63, 80, 100, 125, 160, 200, 250, 400, 630, 1000, 1600, 2000, 2500, 3150, 4000, 6300, 10000, 16000], float)
    blocks = []
    for rid, fs in RATES:
        sh = pack_rate(bands, fs, master)
        dec = decoded_response(sh, fs, F); ide = ideal_response(bands, fs, F, master)
        print(f"fs={int(fs)}: max |decoded-ideal| = {np.max(np.abs(dec - ide)):.4f} dB, peak {dec.max():+.2f} dB")
        if rid == 1:
            print("   " + "  ".join(f"{(str(int(f)) if f < 1000 else f'{f/1000:g}k')}:{v:+.1f}" for f, v in zip(F, dec)))
        blocks.append((rid, sh))
    if mode == "push":
        from race import Race
        pl = bytes([0]) + struct.pack("<H", len(blocks)) + b"\x00\x00"
        for rid, sh in blocks:
            pl += struct.pack("<HH", rid, len(sh)) + struct.pack("<%dH" % len(sh), *sh)
        r = Race()
        dst = r.partner_dst()
        fr = r.send(0x0E03, pl, timeout=3); print("agent   realtime PEQ:", fr.hex(" ") if fr else None)
        fr = r.relay(dst, 0x0E03, pl) if dst else None; print("partner realtime PEQ:", fr.hex(" ") if fr else None)
    elif mode == "blob":
        blob = struct.pack("<HH", len(blocks), 0)
        for rid, sh in blocks:
            blob += struct.pack("<HH", rid, len(sh)) + struct.pack("<%dH" % len(sh), *sh)
        open(out_path, "w").write(blob.hex())
        print("blob", len(blob), "bytes ->", out_path)


if __name__ == "__main__":
    main()
