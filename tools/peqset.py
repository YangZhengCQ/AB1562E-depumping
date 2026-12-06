import sys, struct
sys.path.insert(0, sys.argv[1])
from race import Race, pump
slot = int(sys.argv[2])
r = Race()
dst = r.partner_dst()
fr = r.send(0x0900, struct.pack("<HB", 0, slot), timeout=3)
print("agent   set PEQ slot", slot, "->", fr.hex(" ") if fr else None)
pump(0.5)
a = r.send(0x0901, struct.pack("<H", 0), timeout=3)
p = r.relay(dst, 0x0901, struct.pack("<H", 0)) if dst else None
print("agent   PEQ slot now:", a.hex(" ") if a else None)
print("partner PEQ slot now:", p.hex(" ") if p else None)
if p and a and p[-1] != a[-1]:
    fr = r.relay(dst, 0x0900, struct.pack("<HB", 0, slot))
    print("partner not synced; relay set ->", fr.hex(" ") if fr else None)
    p = r.relay(dst, 0x0901, struct.pack("<H", 0))
    print("partner PEQ slot now:", p.hex(" ") if p else None)
