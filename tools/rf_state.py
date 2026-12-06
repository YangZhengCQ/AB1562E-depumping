"""Read-only state check over RFCOMM (works without macOS audio connection)."""
import sys, struct, json
sys.path.insert(0, sys.argv[1])
import race_rfcomm as R
orig = json.load(open(sys.argv[2]))          # backup_dsp.ORIGINAL.json
gain = json.load(open(sys.argv[3]))          # gain_tables.ORIGINAL.json
peq = json.load(open(sys.argv[4]))           # peq_keys.ORIGINAL.json
r = R.Race(R.bdaddr())
def rd(key, ml=1000):
    fr = r.send(0x0A00, struct.pack("<HH", key, ml), timeout=3)
    if fr is None: return None
    n = struct.unpack_from("<H", fr, 6)[0]; return fr[8:8 + n]
try:
    print("chip:", rd(0x1002))
    for m, name in ((0, "PEQ preset"), (6, "game mode")):
        fr = r.send(0x0901, struct.pack("<H", m), timeout=2)
        print(f"{name}:", fr[-1] if fr else None)
    e106 = rd(0xE106, 400)
    print("E106 first 400B == factory except byte0:", e106 is not None and e106[1:] == bytes.fromhex(orig["E106"])[1:400], " byte0 =", e106[0] if e106 else None)
    for k, src in (("E010", gain), ("E020", gain), ("E110", orig), ("F233", peq), ("F234", peq), ("F260", peq), ("F261", peq), ("F263", peq)):
        d = rd(int(k, 16), 500)
        ref = bytes.fromhex(src[k])[:500]
        print(f"{k}: {'== factory' if d == ref else 'DIFFERS (len %s vs %s)' % (None if d is None else len(d), len(ref))}")
    d = rd(0xF262, 500)
    print("F262:", None if d is None else f"len {len(d)}", "(ours=104, factory=224)")
finally:
    r.close(); R.pump(0.5)
