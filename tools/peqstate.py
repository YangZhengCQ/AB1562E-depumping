import sys, struct
sys.path.insert(0, sys.argv[1])
from race import Race
r = Race()
dst = r.partner_dst()
a = r.send(0x0901, struct.pack("<H", 0), timeout=3)
p = r.relay(dst, 0x0901, struct.pack("<H", 0)) if dst else None
print("agent   PEQ preset:", a[-1] if a else None, "|", a.hex(" ") if a else None)
print("partner PEQ preset:", p[-1] if p else None, "|", p.hex(" ") if p else None)
