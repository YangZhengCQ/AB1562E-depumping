import sys, struct
sys.path.insert(0, sys.argv[1])
from race import Race
r = Race()
fr = r.send(0x0901, struct.pack("<H", 0), timeout=3)
print("agent   0x0901 module0:", fr.hex(" ") if fr else None)
dst = r.partner_dst()
fr = r.relay(dst, 0x0901, struct.pack("<H", 0)) if dst else None
print("partner 0x0901 module0:", fr.hex(" ") if fr else None)
