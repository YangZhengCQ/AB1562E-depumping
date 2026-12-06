"""List LE peripherals already connected to macOS that expose given services (CoreBluetooth retrieveConnected)."""
import time
import objc
from Foundation import NSObject, NSRunLoop, NSDate
import CoreBluetooth as CB

UUIDS = ["5052494D-2DAB-0341-6972-6F6861424C45",  # Airoha RACE
         "49535343-FE7D-4AE5-8FA9-9FAFD205E455",  # Microchip/ISSC transparent UART
         "180F", "180A", "1800"]


class D(NSObject):
    def init(self):
        self = objc.super(D, self).init()
        self.state = None
        return self

    def centralManagerDidUpdateState_(self, c):
        self.state = c.state()


d = D.alloc().init()
cm = CB.CBCentralManager.alloc().initWithDelegate_queue_(d, None)
t = time.time()
while d.state is None and time.time() - t < 10:
    NSRunLoop.currentRunLoop().runUntilDate_(NSDate.dateWithTimeIntervalSinceNow_(0.2))
print("state", d.state, "(5 = poweredOn)")
for u in UUIDS:
    ps = cm.retrieveConnectedPeripheralsWithServices_([CB.CBUUID.UUIDWithString_(u)])
    for p in ps:
        print(u, "->", p.name(), p.identifier().UUIDString())
