"""Set DigitalOutGainIndex of one A2DP volume level in NVKey E010 on both earbuds (verified + ReloadNv).

gainlevel.py <toolsdir> <original_gain.json> <level 0-16> <index>
gainlevel.py <toolsdir> <original_gain.json> restore
gainlevel.py <toolsdir> <original_gain.json> all <index>   (levels 1-16 all = index; diagnostic)
Always starts from the ORIGINAL table, so only one level differs from factory.
"""
import sys, struct, json
sys.path.insert(0, sys.argv[1])
from race import Race, pump

KEY = 0xE010
orig = bytes.fromhex(json.load(open(sys.argv[2]))["E010"])
new = bytearray(orig)
if sys.argv[3] == "all":
    idx = int(sys.argv[4]); assert 0 <= idx <= 100
    for lv in range(1, 17):
        struct.pack_into("<H", new, 2 + 2 * lv, idx)
elif sys.argv[3] != "restore":
    level, idx = int(sys.argv[3]), int(sys.argv[4])
    assert 0 <= level <= 16 and 0 <= idx <= 100, "level 0-16, index 0-100"
    struct.pack_into("<H", new, 2 + 2 * level, idx)
new = bytes(new)
levels = struct.unpack_from("<17H", new, 2)
print("target levels:", levels)

r = Race()
dst = r.partner_dst()
cur = r.nvread_verified(KEY)
if cur is None or len(cur) != len(orig):
    raise SystemExit("unexpected current E010; abort")
fr = r.nvwrite(KEY, new)
print("agent write:", fr.hex(" ") if fr else None, "verify:", r.nvread_verified(KEY) == new)
if dst:
    fr = r.relay(dst, 0x0A01, struct.pack("<H", KEY) + new, timeout=4)
    print("partner write:", fr.hex(" ") if fr else None, "verify:", r.nvread_partner(dst, KEY) == new)
fr = r.send(0x0A09, struct.pack("<H", KEY), timeout=3)
print("agent reload:", fr.hex(" ") if fr else None)
if dst:
    fr = r.relay(dst, 0x0A09, struct.pack("<H", KEY))
    print("partner reload:", fr.hex(" ") if fr else None)
