"""Copy a PEQ preset blob and change only its Q18 output gain by <delta_db>.
preset_gain.py <peq_backup.json> <src_key> <delta_db> <out.hex>
"""
import sys, json, struct, math
src = bytes.fromhex(json.load(open(sys.argv[1]))[sys.argv[2]])
delta = float(sys.argv[3])
out = bytearray(src[:4]); p = 4
while p + 4 <= len(src):
    rid, n = struct.unpack_from("<HH", src, p)
    sh = list(struct.unpack_from("<%dH" % n, src, p + 4))
    v = (sh[-2] << 16) | sh[-1]; v = v - (1 << 32) if v >= 1 << 31 else v; g = (v >> 8) / 2**18
    g2 = g * 10 ** (delta / 20)
    w = (int(round(g2 * 2**18)) << 8) & 0xFFFFFFFF
    sh[-2], sh[-1] = (w >> 16) & 0xFFFF, w & 0xFFFF
    print(f"rate {rid}: output gain {20*math.log10(g):+.2f} dB -> {20*math.log10(g2):+.2f} dB")
    out += struct.pack("<HH", rid, n) + struct.pack("<%dH" % n, *sh); p += 4 + 2 * n
assert len(out) == len(src)
open(sys.argv[4], "w").write(bytes(out).hex()); print("blob", len(out), "bytes ->", sys.argv[4])
