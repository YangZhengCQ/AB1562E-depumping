"""Realtime PEQ (0x0E03, DSP only, not saved to flash) to agent + partner.
peq_rt.py <toolsdir> flat            -> bypass-equivalent flat curve
peq_rt.py <toolsdir> nv <F260..>      -> push a stored preset's coefficients (from backup json)
"""
import sys, struct, json
sys.path.insert(0, sys.argv[1])
from race import Race, pump

def flat_shorts(gain_db=0.0):
    # 1 biquad: b0=0.5 (Q23), b1=b2=a1=a2=0 ; output gain 2.0*10^(dB/20) (Q18)  => flat at gain_db
    g = int(round(2.0 * 10 ** (gain_db / 20) * 2 ** 18)) << 8
    return [1, 0x4000, 0, 0, 0, 0, 0, 0, 0, 0, 0, (g >> 16) & 0xFFFF, g & 0xFFFF]

def payload_from_rates(rates):
    p = bytes([0]) + struct.pack("<H", len(rates)) + b"\x00\x00"
    for rid, sh in rates:
        p += struct.pack("<HH", rid, len(sh)) + struct.pack("<%dH" % len(sh), *sh)
    return p

if __name__ == "__main__":
    mode = sys.argv[2]
    if mode == "flat":
        gdb = float(sys.argv[3]) if len(sys.argv) > 3 else 0.0
        rates = [(1, flat_shorts(gdb)), (2, flat_shorts(gdb))]
        sh = flat_shorts(gdb); v = (sh[11] << 16) | sh[12]
        print(f"flat curve, output gain {gdb:+.2f} dB (Q18 x{(v >> 8) / 2**18 / 2:.4f})")
    else:
        b = bytes.fromhex(json.load(open(sys.argv[4]))[sys.argv[3]]); p = 4; rates = []
        while p + 4 <= len(b):
            rid, n = struct.unpack_from("<HH", b, p); p += 4
            rates.append((rid, list(struct.unpack_from("<%dH" % n, b, p)))); p += 2 * n
    pl = payload_from_rates(rates)
    print("payload len", len(pl))
    r = Race()
    dst = r.partner_dst()
    fr = r.send(0x0E03, pl, timeout=3)
    print("agent   realtime PEQ:", fr.hex(" ") if fr else None)
    fr = r.relay(dst, 0x0E03, pl) if dst else None
    print("partner realtime PEQ:", fr.hex(" ") if fr else None)
