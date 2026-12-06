"""Write a full NVKey over RFCOMM to agent or partner (verification is done separately over BLE).

write_rf.py <toolsdir> <backup.json> <key_hex> <agent|partner> [<offset>=<hex> ...]
With no offset edits, restores the backup value.
"""
import sys, struct, json
sys.path.insert(0, sys.argv[1])
import race_rfcomm as R

bk = json.load(open(sys.argv[2]))
key = int(sys.argv[3], 16)
target = sys.argv[4]
data = bytearray(bytes.fromhex(bk[f"{key:04X}"]))
for e in sys.argv[5:]:
    off, val = e.split("=")
    data[int(off, 0)] = int(val, 16)
data = bytes(data)
print(f"key 0x{key:04X} len={len(data)} head={data[:4].hex(' ')} -> {target}")

r = R.Race(R.bdaddr())
try:
    if target == "agent":
        print("reclaim:", (r.send(0x0A03, struct.pack("<H", len(data))) or b"").hex(" "))
        fr = r.send(0x0A01, struct.pack("<H", key) + data, timeout=5)
    else:
        dst = r.partner_dst()
        print("partner dst:", dst.hex() if dst else None)
        if not dst:
            raise SystemExit("partner not reachable")
        print("reclaim:", (r.relay(dst, 0x0A03, struct.pack("<H", len(data))) or b"").hex(" "))
        fr = r.relay(dst, 0x0A01, struct.pack("<H", key) + data, timeout=6)
    print("write resp:", fr.hex(" ") if fr else None)
finally:
    r.close()
    R.pump(0.5)
