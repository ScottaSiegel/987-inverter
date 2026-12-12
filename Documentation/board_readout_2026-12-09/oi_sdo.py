#!/usr/bin/env python3
"""Minimal OpenInverter SDO client (libopeninv cansdo.cpp protocol).

  oi_sdo.py [--if slcan --ch /dev/ttyACM0 | --if socketcan --ch can0] [--node 1] CMD ...
    read  <id> [<id> ...]   read parameters/values by unique id (0x21xx index)
    write <id> <value>      write a parameter (range checked by the inverter, live only)
    save                    0x5002 sub 0: save parameters (and CAN map) to flash
    listen [seconds]        print all frames seen on the bus

Values are fixed point x32 on the wire. Requests go to 0x600+node, replies come on 0x580+node.
"""
import argparse, struct, sys, time
import can

ABORTS = {0x06090030: "value out of range", 0x06020000: "invalid index/param", 0x08000000: "general error (save refused, e.g. not in OFF?)"}

def bus_open(a):
    if a.iface == "slcan":
        return can.Bus(interface="slcan", channel=a.ch, bitrate=500000)
    return can.Bus(interface="socketcan", channel=a.ch)

def sdo(bus, node, cmd, index, sub, data=0, timeout=1.0):
    req = struct.pack("<BHBi", cmd, index, sub, data)
    while bus.recv(0) is not None:  # drain
        pass
    bus.send(can.Message(arbitration_id=0x600 + node, data=req, is_extended_id=False))
    end = time.time() + timeout
    while time.time() < end:
        m = bus.recv(end - time.time())
        if m is None:
            break
        if m.arbitration_id == 0x580 + node and len(m.data) == 8:
            rcmd, ridx, rsub, rdata = struct.unpack("<BHBi", bytes(m.data))
            if ridx == index and rsub == sub:
                return rcmd, rdata
    raise TimeoutError("no SDO reply from node %d (index 0x%04x sub %d)" % (node, index, sub))

def pidx(pid):
    return 0x2100 | (pid >> 8), pid & 0xFF

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--if", dest="iface", default="slcan", choices=["slcan", "socketcan"])
    ap.add_argument("--ch", default="/dev/ttyACM0")
    ap.add_argument("--node", type=int, default=1)
    ap.add_argument("cmd")
    ap.add_argument("args", nargs="*")
    a = ap.parse_args()
    bus = bus_open(a)
    try:
        if a.cmd == "read":
            for p in a.args:
                c, d = sdo(bus, a.node, 0x40, *pidx(int(p)))
                print("id %s: %s" % (p, ("%g" % (d / 32)) if c == 0x43 else "ABORT 0x%08x %s" % (d & 0xFFFFFFFF, ABORTS.get(d & 0xFFFFFFFF, ""))))
        elif a.cmd == "write":
            p, v = int(a.args[0]), float(a.args[1])
            c, d = sdo(bus, a.node, 0x23, *pidx(p), data=int(round(v * 32)))
            print("write id %d = %g: %s" % (p, v, "OK" if c == 0x60 else "ABORT 0x%08x %s" % (d & 0xFFFFFFFF, ABORTS.get(d & 0xFFFFFFFF, ""))))
        elif a.cmd == "save":
            c, d = sdo(bus, a.node, 0x23, 0x5002, 0, 0, timeout=2.0)
            print("save:", "OK" if c == 0x60 else "ABORT 0x%08x %s" % (d & 0xFFFFFFFF, ABORTS.get(d & 0xFFFFFFFF, "")))
        elif a.cmd == "listen":
            end = time.time() + (float(a.args[0]) if a.args else 5)
            while time.time() < end:
                m = bus.recv(end - time.time())
                if m:
                    print("%.3f %03x [%d] %s" % (m.timestamp, m.arbitration_id, m.dlc, bytes(m.data).hex(" ")))
        else:
            sys.exit("unknown command " + a.cmd)
    finally:
        bus.shutdown()

if __name__ == "__main__":
    main()
