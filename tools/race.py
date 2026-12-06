"""Minimal Airoha RACE client over BLE using macOS CoreBluetooth (works with an already-connected headset).

Usage:
  race.py info
  race.py raw <cmd_hex4> [payload_hex]          e.g. raw 0A00 0210E803
  race.py nvread <key_hex> [<key_hex> ...]
  race.py nvscan <start_hex> <end_hex> [out.json]   (read-only sweep)
"""
import json
import struct
import sys
import time

import objc
import CoreBluetooth as CB
from Foundation import NSObject, NSRunLoop, NSDate, NSData

SVC = "5052494D-2DAB-0341-6972-6F6861424C45"
CH_TX = "43484152-2DAB-3241-6972-6F6861424C45"  # phone -> device (write)
CH_RX = "43484152-2DAB-3141-6972-6F6861424C45"  # device -> phone (notify)


def pump(sec):
    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(sec))


class Dlg(NSObject):
    def init(self):
        self = objc.super(Dlg, self).init()
        self.state = None
        self.connected = False
        self.chars = {}
        self.ready = False
        self.buf = bytearray()
        self.frames = []
        return self

    def centralManagerDidUpdateState_(self, c):
        self.state = c.state()

    def centralManager_didConnectPeripheral_(self, c, p):
        self.connected = True
        p.discoverServices_([CB.CBUUID.UUIDWithString_(SVC)])

    def centralManager_didFailToConnectPeripheral_error_(self, c, p, e):
        print("connect failed", e)

    def peripheral_didDiscoverServices_(self, p, e):
        for s in p.services():
            p.discoverCharacteristics_forService_(None, s)

    def peripheral_didDiscoverCharacteristicsForService_error_(self, p, s, e):
        for ch in s.characteristics():
            u = ch.UUID().UUIDString().upper()
            self.chars[u] = ch
            print(f"  char {u} props=0x{ch.properties():02x}", file=sys.stderr)
        rx = self.chars.get(CH_RX)
        if rx is not None:
            p.setNotifyValue_forCharacteristic_(True, rx)

    def peripheral_didUpdateNotificationStateForCharacteristic_error_(self, p, ch, e):
        if e:
            print("notify error", e, file=sys.stderr)
        self.ready = True

    def peripheral_didUpdateValueForCharacteristic_error_(self, p, ch, e):
        v = ch.value()
        if v is None:
            return
        self.buf += bytes(v)
        # reassemble RACE frames: 05 TT LL LL ...
        while len(self.buf) >= 4:
            if self.buf[0] not in (0x05, 0x15):
                del self.buf[0]
                continue
            ln = self.buf[2] | (self.buf[3] << 8)
            if len(self.buf) < 4 + ln:
                break
            fr = bytes(self.buf[:4 + ln])
            del self.buf[:4 + ln]
            self.frames.append(fr)

    def peripheral_didWriteValueForCharacteristic_error_(self, p, ch, e):
        if e:
            print("write error", e, file=sys.stderr)


class Race:
    def _write(self, pkt):
        tx = self.d.chars[CH_TX]
        wtype = 1 if (tx.properties() & 0x04) else 0
        mx = int(self.p.maximumWriteValueLengthForType_(wtype)) or 20
        for i in range(0, len(pkt), mx):
            c = pkt[i:i + mx]
            self.p.writeValue_forCharacteristic_type_(NSData.dataWithBytes_length_(c, len(c)), tx, wtype)
            pump(0.03)

    def __init__(self):
        self.d = Dlg.alloc().init()
        self.cm = CB.CBCentralManager.alloc().initWithDelegate_queue_(self.d, None)
        t = time.time()
        while self.d.state is None and time.time() - t < 10:
            pump(0.1)
        ps = self.cm.retrieveConnectedPeripheralsWithServices_([CB.CBUUID.UUIDWithString_(SVC)])
        if not ps:
            raise SystemExit("no connected peripheral with Airoha RACE service")
        self.p = ps[0]
        print("peripheral:", self.p.name(), self.p.identifier().UUIDString(), file=sys.stderr)
        self.p.setDelegate_(self.d)
        self.cm.connectPeripheral_options_(self.p, None)
        t = time.time()
        while not self.d.ready and time.time() - t < 15:
            pump(0.1)
        if not self.d.ready:
            raise SystemExit("GATT setup timed out")

    def send(self, cmd, payload=b"", typ=0x5A, timeout=2.0, want=None):
        pkt = bytes([0x05, typ]) + struct.pack("<HH", 2 + len(payload), cmd) + payload
        self.d.frames.clear()
        self._write(pkt)
        want = cmd if want is None else want
        t = time.time()
        while time.time() - t < timeout:
            pump(0.02)
            for fr in list(self.d.frames):
                rid = struct.unpack_from("<H", fr, 4)[0]
                if rid == want and fr[1] in (0x5B, 0x5D):
                    return fr
        return None

    def nvread(self, key, maxlen=1000, timeout=2.0):
        pump(0.05)  # drain any late frames from a previous command
        self.d.frames.clear()
        fr = self.send(0x0A00, struct.pack("<HH", key, maxlen), timeout=timeout)
        if fr is None:
            return None
        # resp: 05 5B LL LL 00 0A <len LE16> <data>  (per SDK parser: len at [6..7], data from [8])
        n = struct.unpack_from("<H", fr, 6)[0]
        return fr[8:8 + n]

    def nvread_verified(self, key, timeout=1.0):
        a = self.nvread(key, timeout=timeout)
        b = self.nvread(key, timeout=timeout)
        if a == b:
            return a
        c = self.nvread(key, timeout=timeout)
        return c if c in (a, b) else False

    def partner_dst(self):
        """RACE 0x0D00 -> list of (type,id); type 5 = AWS peer (partner earbud)."""
        fr = self.send(0x0D00, b"")
        if fr is None:
            return None
        pairs = [(fr[i], fr[i + 1]) for i in range(6, len(fr) - 1, 2)]
        for t, i in pairs:
            if t == 5:
                return bytes([t, i])
        return None

    def relay(self, dst, cmd, payload=b"", timeout=3.0):
        """Wrap a RACE command in 0x0D01 and send to partner; return the inner response frame."""
        inner = bytes([0x05, 0x5A]) + struct.pack("<HH", 2 + len(payload), cmd) + payload
        pump(0.05)
        self.d.frames.clear()
        outer = dst + inner
        pkt = bytes([0x05, 0x5A]) + struct.pack("<HH", 2 + len(outer), 0x0D01) + outer
        self._write(pkt)
        t = time.time()
        while time.time() - t < timeout:
            pump(0.02)
            for fr in list(self.d.frames):
                rid = struct.unpack_from("<H", fr, 4)[0]
                if rid == 0x0D01 and fr[1] == 0x5D and len(fr) >= 8 + 6:
                    inn = fr[8:]  # skip 05 5D LL LL 01 0D <dst2>
                    if inn[:1] in (b"\x05",) and struct.unpack_from("<H", inn, 4)[0] == cmd:
                        return inn
        return None

    def nvread_partner(self, dst, key):
        a = self.relay(dst, 0x0A00, struct.pack("<HH", key, 1000))
        b = self.relay(dst, 0x0A00, struct.pack("<HH", key, 1000))
        if a is None or a != b:
            return False if a != b else None
        n = struct.unpack_from("<H", a, 6)[0]
        return a[8:8 + n]

    def nvwrite(self, key, data):
        pump(0.05)
        self.d.frames.clear()
        return self.send(0x0A01, struct.pack("<H", key) + data, timeout=3)


def main():
    a = sys.argv[1:]
    r = Race()
    if a[0] == "info":
        d = r.nvread(0x1002)
        print("chip name nvkey 0x1002:", d, d.hex() if d else None)
    elif a[0] == "raw":
        cmd = int(a[1], 16)
        pl = bytes.fromhex(a[2]) if len(a) > 2 else b""
        fr = r.send(cmd, pl, timeout=3)
        print(fr.hex(" ") if fr else "no response")
    elif a[0] == "nvread":
        for k in a[1:]:
            d = r.nvread(int(k, 16))
            print(f"0x{int(k,16):04X} len={len(d) if d is not None else None} {d.hex(' ') if d else ''}")
    elif a[0] == "partner":
        # partner <key_hex> ...   read NVKeys from the other earbud via relay (read-only)
        dst = r.partner_dst()
        print("partner dst:", dst.hex() if dst else None)
        if dst:
            for k in a[1:]:
                d = r.nvread_partner(dst, int(k, 16))
                print(f"0x{int(k,16):04X} ->", "UNSTABLE" if d is False else (None if d is None else f"len={len(d)} {d[:24].hex(' ')}"))
                if d:
                    open(f"dump/partner_{int(k,16):04X}.bin", "wb").write(d)
    elif a[0] == "mtu":
        for t in (0, 1):
            print("max write len type", t, r.p.maximumWriteValueLengthForType_(t))
    elif a[0] in ("setbyte", "restore"):
        # setbyte <key> <offset> <value_hex> <backup.json>   (both earbuds, verified)
        # restore <key> <backup.json>                         (both earbuds, verified)
        key = int(a[1], 16)
        bk = json.load(open(a[-1]))
        orig = bytes.fromhex(bk[f"{key:04X}"])
        new = bytearray(orig)
        if a[0] == "setbyte":
            new[int(a[2], 0)] = int(a[3], 16)
        new = bytes(new)
        dst = r.partner_dst()
        cur = r.nvread_verified(key)
        print("agent current byte0..3:", cur[:4].hex(" ") if cur else cur)
        fr = r.nvwrite(key, new)
        print("agent write resp:", fr.hex(" ") if fr else None)
        rb = r.nvread_verified(key)
        print("agent verify:", rb == new)
        if dst:
            fr = r.relay(dst, 0x0A01, struct.pack("<H", key) + new, timeout=4)
            print("partner write resp:", fr.hex(" ") if fr else None)
            rbp = r.nvread_partner(dst, key)
            print("partner verify:", rbp == new)
        else:
            print("WARNING: partner not reachable")
    elif a[0] == "backup":
        # backup <out.json> <range|key> ...   e.g. backup b.json E100-E12F E406
        out, bad = {}, []
        for spec in a[2:]:
            s, _, e = spec.partition("-")
            for k in range(int(s, 16), int(e or s, 16) + 1):
                d = r.nvread_verified(k)
                if d is False:
                    bad.append(f"{k:04X}")
                    print(f"0x{k:04X} UNSTABLE", flush=True)
                elif d:
                    out[f"{k:04X}"] = d.hex()
                    print(f"0x{k:04X} len={len(d)} {d[:24].hex(' ')}", flush=True)
        json.dump(out, open(a[1], "w"), indent=1)
        print("saved", len(out), "keys; unstable:", bad)
    elif a[0] == "nvscan":
        s, e = int(a[1], 16), int(a[2], 16)
        out = {}
        for k in range(s, e + 1):
            d = r.nvread(k)
            if d:
                out[f"{k:04X}"] = d.hex()
                print(f"0x{k:04X} len={len(d)} {d[:32].hex(' ')}{' ...' if len(d) > 32 else ''}", flush=True)
        if len(a) > 3:
            json.dump(out, open(a[3], "w"), indent=1)


if __name__ == "__main__":
    main()
