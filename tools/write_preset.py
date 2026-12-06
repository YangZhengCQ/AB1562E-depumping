"""Write a PEQ coefficient blob into a preset NVKey on both earbuds, ReloadNv, and select that preset.

write_preset.py <toolsdir> <key_hex> <blob.hex | backup.json> <preset_no>
"""
import sys, struct, json
sys.path.insert(0, sys.argv[1])
from race import Race, pump

key = int(sys.argv[2], 16)
src = sys.argv[3]
preset = int(sys.argv[4])
if src.endswith(".json"):
    data = bytes.fromhex(json.load(open(src))[f"{key:04X}"])
else:
    data = bytes.fromhex(open(src).read().strip())
print(f"key 0x{key:04X} <- {len(data)} bytes, then select preset {preset}")

r = Race()
dst = r.partner_dst()

r.send(0x0A03, struct.pack("<H", len(data)), timeout=3)
fr = r.nvwrite(key, data)
print("agent write:", fr.hex(" ") if fr else None, "verify:", r.nvread_verified(key) == data)
if dst:
    r.relay(dst, 0x0A03, struct.pack("<H", len(data)))
    fr = r.relay(dst, 0x0A01, struct.pack("<H", key) + data, timeout=4)
    print("partner write:", fr.hex(" ") if fr else None, "verify:", r.nvread_partner(dst, key) == data)

targets = [("agent", lambda c, p: r.send(c, p, timeout=3))]
if dst:
    targets.append(("partner", lambda c, p: r.relay(dst, c, p)))
for who, f in targets:
    fr = f(0x0A09, struct.pack("<H", key))
    print(who, "reload:", fr.hex(" ") if fr else None)
    fr = f(0x0900, struct.pack("<HB", 0, preset))
    print(who, "select preset:", fr.hex(" ") if fr else None)

pump(0.3)
a = r.send(0x0901, struct.pack("<H", 0), timeout=3)
p = r.relay(dst, 0x0901, struct.pack("<H", 0)) if dst else None
print("preset now: agent", a[-1] if a else None, " partner", p[-1] if p else None)
