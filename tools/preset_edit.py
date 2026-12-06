"""Replace individual bands inside a stored PEQ blob, keeping other bands' raw coefficients and overall level.
preset_edit.py <toolsdir> <in.hex> <out.hex> <band_no>=<type:freq:gain:q> ...
band q for peaking: if 'keep', reuse Q estimated from the old band (bandwidth fit).
"""
import sys, struct, math
import numpy as np
sys.path.insert(0, sys.argv[1])
from peq_design import biquad, q24

def s32(h, l):
    v = (h << 16) | l; v = v - (1 << 32) if v >= 1 << 31 else v; return v >> 8

def coefs(w):
    c = [s32(w[2*j], w[2*j+1]) for j in range(5)]
    return c[0]/2**23, c[1]/2**22, c[2]/2**23, c[3]/2**22, c[4]/2**23

def H(c, f, fs):
    b0, b1, b2, a1, a2 = c; z = np.exp(-1j*2*np.pi*np.asarray(f, float)/fs)
    return (b0 + b1*z + b2*z*z) / (1 + a1*z + a2*z*z)

def fit_peak_q(c, fs):
    f = np.logspace(1, math.log10(fs/2*0.999), 20000); db = 20*np.log10(np.abs(H(c, f, fs)))
    ref = 20*math.log10(abs(H(c, [0.0], fs)[0])); d = db - ref; j = np.argmax(np.abs(d))
    best = None
    for q in np.linspace(0.3, 30, 3000):  # match shape of RBJ peak with same f0/gain
        t = biquad("pk", f[j], d[j], q, fs); dd = 20*np.log10(np.abs(H(t, f, fs)))
        err = np.max(np.abs(dd - d))
        if best is None or err < best[0]: best = (err, q)
    return f[j], d[j], best[1]

def pack_band(c):
    b0, b1, b2, a1, a2 = c; k = max(abs(b0), abs(b1)/2, abs(b2)) / 0.95; out = []
    for val, frac in ((b0/k, 23), (b1/k, 22), (b2/k, 23), (a1, 22), (a2, 23)):
        w = (q24(val, frac) << 8) & 0xFFFFFFFF; out += [(w >> 16) & 0xFFFF, w & 0xFFFF]
    return out, k

src = bytes.fromhex(open(sys.argv[2]).read().strip()); edits = {}
for e in sys.argv[4:]:
    n, spec = e.split("="); t, fq, g, q = spec.split(":"); edits[int(n)] = (t, float(fq), float(g), q)
out = bytearray(src[:4]); p = 4
F = np.array([20, 25, 31.5, 40, 50, 63, 80, 100, 125, 250, 500, 1000, 2000, 4000, 8000, 12000, 14000, 16000, 16700, 18000, 20000])
while p + 4 <= len(src):
    rid, n = struct.unpack_from("<HH", src, p); sh = list(struct.unpack_from("<%dH" % n, src, p + 4)); p += 4 + 2*n
    fs = 44100.0 if rid == 1 else 48000.0; nb = sh[0]
    g = s32(sh[1+10*nb], sh[2+10*nb]) / 2**18
    old_tot = np.ones(len(F), complex) * g; new_tot = None; ratio = np.ones(len(F), complex)
    for k in range(nb): old_tot *= H(coefs(sh[1+10*k:11+10*k]), F, fs)
    for bno, (t, fq, gain, q) in edits.items():
        i = bno - 1; oc = coefs(sh[1+10*i:11+10*i])
        dc = abs(H(oc, [0.0], fs)[0]); ny = abs(H(oc, [fs / 2 * 0.99999], fs)[0])
        if abs(20 * math.log10(dc / ny)) > 1.0:      # shelf: unity side is the side away from the boost
            k_old = 1.0 / (ny if dc > ny else dc)
        else:                                         # RBJ peak: unity at DC/Nyquist
            k_old = 1.0 / dc
        if q == "keep":
            _, _, q_val = fit_peak_q(oc, fs)
        else:
            q_val = float(q)
        nc = biquad(t, fq, gain, q_val, fs); packed, k_new = pack_band(nc)
        # old stage was (ideal/k_old); new stage is (ideal_new/k_new): compensate in output gain
        g *= k_new / k_old
        sh[1+10*i:11+10*i] = packed
        ratio *= H(nc, F, fs) / (H(oc, F, fs) * k_old)
        if rid == 1: print(f"band {bno}: {t} {fq:g} Hz {gain:+g} dB Q/S={q_val:.2f}  (k_old={k_old:.3f}, k_new={k_new:.3f})")
    w = (q24(g, 18) << 8) & 0xFFFFFFFF; sh[1+10*nb], sh[2+10*nb] = (w >> 16) & 0xFFFF, w & 0xFFFF
    # verify: decode new blob response vs expected (old * ratio)
    dec = np.ones(len(F), complex) * (s32(sh[1+10*nb], sh[2+10*nb]) / 2**18)
    for k in range(nb): dec *= H(coefs(sh[1+10*k:11+10*k]), F, fs)
    exp = old_tot * ratio
    err = np.max(np.abs(20*np.log10(np.abs(dec)) - 20*np.log10(np.abs(exp))))
    print(f"fs={int(fs)}: decoded vs expected max err {err:.3f} dB; peak {20*np.log10(np.abs(dec)).max():+.2f} dB")
    if rid == 1:
        print("   old: " + " ".join(f"{(f'{x:g}' if x < 1000 else f'{x/1000:g}k')}:{v:+.1f}" for x, v in zip(F, 20*np.log10(np.abs(old_tot)))))
        print("   new: " + " ".join(f"{(f'{x:g}' if x < 1000 else f'{x/1000:g}k')}:{v:+.1f}" for x, v in zip(F, 20*np.log10(np.abs(dec)))))
    out += struct.pack("<HH", rid, n) + struct.pack("<%dH" % n, *sh)
assert len(out) == len(src)
open(sys.argv[3], "w").write(bytes(out).hex()); print("blob", len(out), "->", sys.argv[3])
