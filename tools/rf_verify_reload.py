import sys, struct, json
sys.path.insert(0, sys.argv[1])
import race_rfcomm as R
key = int(sys.argv[3], 16)
ref = bytes.fromhex(json.load(open(sys.argv[2]))[f"{key:04X}"])
r = R.Race(R.bdaddr())
try:
    dst = r.partner_dst()
    fr = r.send(0x0A00, struct.pack("<HH", key, 400), timeout=3)
    a = fr[8:8 + struct.unpack_from("<H", fr, 6)[0]] if fr else None
    print("agent   first 400B == expected:", a == ref[:400], " byte0:", a[0] if a else None)
    fr = r.relay(dst, 0x0A00, struct.pack("<HH", key, 400)) if dst else None
    p = fr[8:8 + struct.unpack_from("<H", fr, 6)[0]] if fr else None
    print("partner first 400B == expected:", p == ref[:400], " byte0:", p[0] if p else None)
    fr = r.send(0x0A09, struct.pack("<H", key), timeout=3); print("agent reload:", fr.hex(" ") if fr else None)
    fr = r.relay(dst, 0x0A09, struct.pack("<H", key)) if dst else None; print("partner reload:", fr.hex(" ") if fr else None)
finally:
    r.close(); R.pump(0.5)
