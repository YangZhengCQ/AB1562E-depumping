"""Airoha RACE over classic RFCOMM (SPP UUID 00000000-0000-0000-0099-AABBCCDDEEFF) using macOS IOBluetooth.

Usage:
  race_rfcomm.py <BDADDR> nvread <key_hex>
  race_rfcomm.py <BDADDR> setbyte <key_hex> <offset> <value_hex> <backup.json>   (agent + partner, verified)
  race_rfcomm.py <BDADDR> restore <key_hex> <backup.json>                         (agent + partner, verified)
"""
import json
import struct
import sys
import time

import objc
import IOBluetooth as B
from Foundation import NSObject, NSRunLoop, NSDate

RACE_SPP = "00000000-0000-0000-0099-AABBCCDDEEFF"


def bdaddr():
    """Classic BT address of the earbuds, e.g. export RACE_BDADDR=AA-BB-CC-DD-EE-FF"""
    import os
    a = os.environ.get("RACE_BDADDR")
    if not a:
        raise SystemExit("set RACE_BDADDR=AA-BB-CC-DD-EE-FF (see: system_profiler SPBluetoothDataType)")
    return a


def pump(sec):
    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(sec))


class Dlg(NSObject):
    def init(self):
        self = objc.super(Dlg, self).init()
        self.buf = bytearray()
        self.frames = []
        self.open = False
        self.closed = False
        return self

    def rfcommChannelOpenComplete_status_(self, ch, status):
        self.open = status == 0
        print("rfcomm open status", status, file=sys.stderr)

    def rfcommChannelClosed_(self, ch):
        self.closed = True

    def rfcommChannelData_data_length_(self, ch, data, length):
        try:
            raw = bytes(data.as_buffer(length)) if hasattr(data, "as_buffer") else bytes(data[:length])
        except Exception as e:  # noqa
            print("rx convert error:", type(data), length, repr(e), file=sys.stderr)
            return
        self.buf += raw
        while len(self.buf) >= 4:
            if self.buf[0] not in (0x05, 0x15):
                del self.buf[0]
                continue
            ln = self.buf[2] | (self.buf[3] << 8)
            if len(self.buf) < 4 + ln:
                break
            self.frames.append(bytes(self.buf[:4 + ln]))
            del self.buf[:4 + ln]


class Race:
    def __init__(self, addr):
        self.dev = B.IOBluetoothDevice.deviceWithAddressString_(addr)
        self.dev.performSDPQuery_(None)
        pump(2)
        rec = None
        for s in self.dev.services() or []:
            if s.getServiceName() == "SerialPort":
                rec = s
        if rec is None:
            raise SystemExit("RACE SerialPort SDP record not found")
        # parse channel from protocol descriptor list (attr 0x0004); PyObjC out-param is unreliable
        import re, os
        m = re.search(r"uuid32\(00 00 00 03\), uint32\((\d+)\)", str(rec.attributes().objectForKey_(4)))
        chan = int(os.environ.get("RACE_CH") or (m.group(1) if m else 3))
        print("RACE SPP rfcomm channel", chan, file=sys.stderr)
        self.d = Dlg.alloc().init()
        rc, self.ch = self.dev.openRFCOMMChannelSync_withChannelID_delegate_(None, chan, self.d)
        if rc != 0:
            raise SystemExit(f"openRFCOMMChannel failed rc={rc}")
        t = time.time()
        while not self.d.open and time.time() - t < 5:
            pump(0.1)
        self.mtu = int(self.ch.getMTU())
        print("rfcomm mtu", self.mtu, file=sys.stderr)

    def close(self):
        self.ch.closeChannel()

    def _write(self, pkt):
        for i in range(0, len(pkt), self.mtu):
            c = pkt[i:i + self.mtu]
            rc = self.ch.writeSync_length_(c, len(c))
            if rc != 0:
                print("writeSync rc", rc, file=sys.stderr)

    def send(self, cmd, payload=b"", timeout=3.0, typ=0x5A):
        pump(0.05)
        self.d.frames.clear()
        self._write(bytes([0x05, typ]) + struct.pack("<HH", 2 + len(payload), cmd) + payload)
        t = time.time()
        while time.time() - t < timeout:
            pump(0.02)
            for fr in list(self.d.frames):
                if struct.unpack_from("<H", fr, 4)[0] == cmd and fr[1] in (0x5B, 0x5D):
                    return fr
        return None

    def nvread(self, key):
        fr = self.send(0x0A00, struct.pack("<HH", key, 1000))
        if fr is None:
            return None
        n = struct.unpack_from("<H", fr, 6)[0]
        return fr[8:8 + n]

    def partner_dst(self):
        fr = self.send(0x0D00)
        if fr is None:
            return None
        for i in range(6, len(fr) - 1, 2):
            if fr[i] == 5:
                return bytes([5, fr[i + 1]])
        return None

    def relay(self, dst, cmd, payload=b"", timeout=4.0):
        inner = bytes([0x05, 0x5A]) + struct.pack("<HH", 2 + len(payload), cmd) + payload
        outer = dst + inner
        pump(0.05)
        self.d.frames.clear()
        self._write(bytes([0x05, 0x5A]) + struct.pack("<HH", 2 + len(outer), 0x0D01) + outer)
        t = time.time()
        while time.time() - t < timeout:
            pump(0.02)
            for fr in list(self.d.frames):
                if struct.unpack_from("<H", fr, 4)[0] == 0x0D01 and fr[1] == 0x5D and len(fr) >= 14:
                    inn = fr[8:]
                    if inn[0] == 0x05 and struct.unpack_from("<H", inn, 4)[0] == cmd:
                        return inn
        return None

    def nvread_partner(self, dst, key):
        fr = self.relay(dst, 0x0A00, struct.pack("<HH", key, 1000))
        if fr is None:
            return None
        n = struct.unpack_from("<H", fr, 6)[0]
        return fr[8:8 + n]


def main():
    addr, op = sys.argv[1], sys.argv[2]
    a = sys.argv[3:]
    r = Race(addr)
    try:
        if op == "nvread":
            for k in a:
                d = r.nvread(int(k, 16))
                print(f"0x{int(k,16):04X} len={None if d is None else len(d)} {d[:24].hex(' ') if d else ''}")
        elif op in ("setbyte", "restore"):
            key = int(a[0], 16)
            orig = bytes.fromhex(json.load(open(a[-1]))[f"{key:04X}"])
            new = bytearray(orig)
            if op == "setbyte":
                new[int(a[1], 0)] = int(a[2], 16)
            new = bytes(new)
            cur = r.nvread(key)
            if cur is None or len(cur) != len(orig) or cur[1:] != orig[1:]:
                raise SystemExit("current agent value differs from backup beyond byte0; refusing")
            dst = r.partner_dst()
            print("partner dst", dst.hex() if dst else None)
            print("agent reclaim:", (r.send(0x0A03, struct.pack("<H", len(new))) or b"").hex(" "))
            fr = r.send(0x0A01, struct.pack("<H", key) + new)
            print("agent write resp:", fr.hex(" ") if fr else None)
            print("agent verify:", r.nvread(key) == new)
            if dst:
                print("partner reclaim:", (r.relay(dst, 0x0A03, struct.pack("<H", len(new))) or b"").hex(" "))
                fr = r.relay(dst, 0x0A01, struct.pack("<H", key) + new)
                print("partner write resp:", fr.hex(" ") if fr else None)
                print("partner verify:", r.nvread_partner(dst, key) == new)
    finally:
        r.close()
        pump(0.5)


if __name__ == "__main__":
    main()
