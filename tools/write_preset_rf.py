"""Over RFCOMM: write a PEQ blob (<= ~600 B) into a preset NVKey on both earbuds, verify, ReloadNv, select preset.

write_preset_rf.py <toolsdir> <key_hex> <blob.hex | backup.json> <preset_no>
"""
import sys, struct, json
sys.path.insert(0, sys.argv[1])
import race_rfcomm as R

key = int(sys.argv[2], 16)
src = sys.argv[3]
preset = int(sys.argv[4])
data = bytes.fromhex(json.load(open(src))[f"{key:04X}"] if src.endswith(".json") else open(src).read().strip())
print(f"key 0x{key:04X} <- {len(data)} bytes, then select preset {preset}")


def body(fr):
    return fr[8:8 + struct.unpack_from("<H", fr, 6)[0]] if fr else None


r = R.Race(R.bdaddr())
try:
    dst = r.partner_dst()
    print("partner dst:", dst.hex() if dst else None)
    r.send(0x0A03, struct.pack("<H", len(data)))
    fr = r.send(0x0A01, struct.pack("<H", key) + data, timeout=5)
    print("agent write:", fr.hex(" ") if fr else None,
          "verify:", body(r.send(0x0A00, struct.pack("<HH", key, 1000))) == data)
    if dst:
        r.relay(dst, 0x0A03, struct.pack("<H", len(data)))
        fr = r.relay(dst, 0x0A01, struct.pack("<H", key) + data, timeout=6)
        print("partner write:", fr.hex(" ") if fr else None,
              "verify:", body(r.relay(dst, 0x0A00, struct.pack("<HH", key, 1000))) == data)
    for who, f in (("agent", lambda c, p: r.send(c, p)), ("partner", lambda c, p: r.relay(dst, c, p))):
        if who == "partner" and not dst:
            continue
        fr = f(0x0A09, struct.pack("<H", key)); print(who, "reload:", fr.hex(" ") if fr else None)
        fr = f(0x0900, struct.pack("<HB", 0, preset)); print(who, "select preset:", fr.hex(" ") if fr else None)
    a = r.send(0x0901, struct.pack("<H", 0))
    p = r.relay(dst, 0x0901, struct.pack("<H", 0)) if dst else None
    print("preset now: agent", a[-1] if a else None, " partner", p[-1] if p else None)
finally:
    r.close()
    R.pump(0.5)
