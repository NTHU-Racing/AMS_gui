"""A stand-in for the serial port that answers like the firmware, to use the GUI without an AMS."""
import math
import time

from .protocol import CELLS, CHANNELS, TERMINATOR

EOL = "\r\n"


class SimulatedSerial:
    def __init__(self, device="Simulator", modules=11):
        self.modules, self._out, self._start, self._cycle = modules, b"", time.monotonic(), 0

    def reset_input_buffer(self):
        self._out = b""

    def close(self):
        pass

    @property
    def in_waiting(self):
        return len(self._out)

    def read(self, n):
        if not self._out:
            time.sleep(0.02)
        out, self._out = self._out[:n], self._out[n:]
        return out

    def write(self, data):
        if data[:1] == b"s":
            self._out += ("%2d" % self.modules + EOL).encode() + TERMINATOR
        elif data[:1] == b"d":
            self._out += self.reply(time.monotonic() - self._start)
        return len(data)

    def reply(self, t):
        self._cycle += 6
        amps = 35 + 30 * math.sin(t / 9)
        base = 3.92 - 0.02 * (t / 60) - amps * 0.0006
        volts = [[base + 0.004 * math.sin(m * 5 + c * 3) - (0.035 if (m, c) == (7, 3) else 0)
                  + (0.018 if (m, c) == (2, 4) else 0) for c in range(CELLS)] for m in range(self.modules)]
        warm = 31 + 6 * (1 - math.exp(-t / 240))
        row = (1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 11, 13, 14, 15)
        temps = [[warm + 1.8 * math.sin(m * 2 + s * 1.7) + (3 if (m, s) == (6, 8) else 0) for s in row]
                 for m in range(self.modules)]
        flat, heat = [v for r in volts for v in r], [x for r in temps for x in r]
        pack = sum(flat)
        s = ["#%d" % (self._cycle % 65536),
             "V_bus:%.2f V_accu:%.2f A:%.1f Ah:%.2f eeprom_fault:0 Fault:0" % (pack - 0.6, pack, amps, t * 35 / 3600),
             "BMS-OK ChargeOK "]
        s += ["".join("%.4f " % v for v in r) for r in volts]
        s += ["%.4f %.4f " % (max(flat), min(flat)), "%.4f" % min(flat)]
        s += ["".join("%.3f " % x for x in r) for r in temps]
        s += ["%.1f %.1f" % (max(heat), sum(heat) / len(heat))]
        s += ["-" * CELLS] * self.modules + ["0"]
        return (EOL.join(s) + EOL).encode() + TERMINATOR
