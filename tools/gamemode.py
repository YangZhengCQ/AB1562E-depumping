import sys, struct
sys.path.insert(0, sys.argv[1])
from race import Race
r = Race()
fr = r.send(0x0901, struct.pack("<H", 6), timeout=3)
print("agent   game mode (0x0901 mod6):", fr.hex(" ") if fr else None)
dst = r.partner_dst()
fr = r.relay(dst, 0x0901, struct.pack("<H", 6)) if dst else None
print("partner game mode (0x0901 mod6):", fr.hex(" ") if fr else None)
d = r.nvread(0xE004); print("E004:", d.hex(" ") if d else None)
fr = r.send(0x0901, struct.pack("<H", 0), timeout=3)
print("agent   PEQ slot (0x0901 mod0):", fr.hex(" ") if fr else None)
d = r.nvread_verified(0xE106); print("agent E106 byte0:", None if not d else hex(d[0]))
d = r.nvread_partner(dst, 0xE106) if dst else None; print("partner E106 byte0:", None if not d else hex(d[0]))
