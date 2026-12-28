"""Serial text protocol of the AMS firmware (print_info_gui / print_info_setting in BMS_HMI.cpp).

    send "s\\n" -> number of modules
    send "d\\n" -> one full data frame

Every reply ends with TERMINATOR.
"""
import re
from dataclasses import dataclass, field

TERMINATOR = b"\r" * 10 + b"\n"
CELLS = 12
CHANNELS = 16
MAX_MODULES = 12

# The TH11 slave board has 14 sensors on 16 multiplexer channels:
# channels 0 and 1 are the same sensor (PTC2), so are channels 11 and 12 (PTC12).
# ref: NTHU_BMS_Slave.SchDoc, 2026-03-21
SENSOR_CHANNELS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 14, 15)

# Shutdown limits in the firmware (main.h, main.cpp)
CELL_MAX_V = 4.20
CELL_MIN_V = 2.50
TEMP_MAX_C = 58.5


class ProtocolError(Exception):
    pass


@dataclass
class Frame:
    cycle: int = 0
    values: dict = field(default_factory=dict)  # V_bus, V_accu, A, Ah, eeprom_fault, Fault
    status: tuple = ()                          # BMS-OK, ChargeOK, Volt-Fault, ...
    volts: list = field(default_factory=list)   # [module][cell]
    temps: list = field(default_factory=list)   # [module][multiplexer channel]
    volt_high: float = 0.0
    volt_low: float = 0.0
    volt_ref: float = 0.0
    temp_high: float = 0.0
    temp_avg: float = 0.0

    @property
    def modules(self):
        return len(self.volts)

    @property
    def ok(self):
        return "BMS-OK" in self.status

    @property
    def faults(self):
        return tuple(s for s in self.status if s not in ("BMS-OK", "ChargeOK"))

    def highest_cell(self):
        return max(((v, m, c) for m, row in enumerate(self.volts) for c, v in enumerate(row)))

    def lowest_cell(self):
        return min(((v, m, c) for m, row in enumerate(self.volts) for c, v in enumerate(row)))

    def hottest(self):
        """(temperature, module, sensor index into SENSOR_CHANNELS)"""
        return max(((row[ch], m, s) for m, row in enumerate(self.temps)
                    for s, ch in enumerate(SENSOR_CHANNELS)))


def parse_setting(block):
    text = block.decode("ascii", "replace").strip()
    if not re.fullmatch(r"\d{1,2}", text) or not 1 <= int(text) <= MAX_MODULES:
        raise ProtocolError("not a module count: %r" % text[:40])
    return int(text)


def _floats(line, count):
    out = [float(x) for x in line.split()]
    if len(out) != count:
        raise ProtocolError("expected %d values, got %d" % (count, len(out)))
    return out


def parse_frame(block, modules):
    """Parse one data block. Raises ProtocolError unless the frame is complete."""
    lines = block.decode("ascii", "replace").replace("\r", "").split("\n")
    # Other messages can come before the frame: start at the last "#<cycle>" line
    start = [i for i, s in enumerate(lines) if re.fullmatch(r"#\d+", s)]
    if not start:
        raise ProtocolError("no frame header")
    lines = lines[start[-1]:]
    while lines and not lines[-1]:
        lines.pop()
    if len(lines) != 3 + (modules + 2) + (modules + 1) + (modules + 1):
        raise ProtocolError("wrong number of lines: %d" % len(lines))
    try:
        f = Frame(cycle=int(lines[0][1:]), status=tuple(lines[2].split()))
        for item in lines[1].split():
            key, value = item.split(":")
            f.values[key] = float(value)
        for key in ("V_bus", "V_accu", "Fault"):
            if key not in f.values:
                raise ProtocolError("missing " + key)
        p = 3
        f.volts = [_floats(s, CELLS) for s in lines[p:p + modules]]
        p += modules
        f.volt_high, f.volt_low = _floats(lines[p], 2)
        f.volt_ref, = _floats(lines[p + 1], 1)
        p += 2
        f.temps = [_floats(s, CHANNELS) for s in lines[p:p + modules]]
        f.temp_high, f.temp_avg = _floats(lines[p + modules], 2)
    except ValueError as e:
        raise ProtocolError(str(e))
    return f
