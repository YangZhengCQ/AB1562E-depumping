import sys, struct
sys.path.insert(0, sys.argv[1])
from race import Race
r = Race()
key = int(sys.argv[2], 16)
fr = r.send(0x0A09, struct.pack("<H", key), timeout=3)
print("agent reload:", fr.hex(" ") if fr else None)
dst = r.partner_dst()
fr = r.relay(dst, 0x0A09, struct.pack("<H", key)) if dst else None
print("partner reload:", fr.hex(" ") if fr else None)
