"""CSV recording of every frame, and reading it back for replay."""
import csv
import os
from datetime import datetime

from .protocol import CELLS, CHANNELS, MAX_MODULES, Frame

VALUES = ("V_bus", "V_accu", "A", "Ah", "eeprom_fault", "Fault")
SUMMARY = ("volt_high", "volt_low", "volt_ref", "temp_high", "temp_avg")


def header(modules):
    return (["time", "cycle", "status", *VALUES, *SUMMARY]
            + ["v%d_%d" % (m + 1, c + 1) for m in range(modules) for c in range(CELLS)]
            + ["t%d_%d" % (m + 1, c) for m in range(modules) for c in range(CHANNELS)])


class Recorder:
    def __init__(self, folder):
        self.folder = folder
        self.path = None
        self._file = None
        self._modules = 0

    @property
    def active(self):
        return self._file is not None

    def write(self, frame, when=None):
        when = when or datetime.now()
        if self._file is None or frame.modules != self._modules:
            self._open(frame.modules, when)
        self._writer.writerow(
            [when.isoformat(timespec="milliseconds"), frame.cycle, " ".join(frame.status)]
            + [frame.values.get(k, "") for k in VALUES] + [getattr(frame, k) for k in SUMMARY]
            + [v for row in frame.volts for v in row] + [t for row in frame.temps for t in row])
        self._file.flush()

    def _open(self, modules, when):
        self.close()
        os.makedirs(self.folder, exist_ok=True)
        base = os.path.join(self.folder, when.strftime("AMS_%Y%m%d_%H%M%S"))
        path, n = base + ".csv", 1
        while os.path.exists(path):
            n += 1
            path = "%s_%d.csv" % (base, n)
        self._file = open(path, "x", newline="", encoding="utf-8")
        self._writer = csv.writer(self._file)
        self._writer.writerow(header(modules))
        self.path, self._modules = path, modules

    def close(self):
        if self._file:
            try:
                self._file.close()
            finally:
                self._file = None


def load(path):
    """-> [(datetime, Frame)]. A half-written last line is skipped."""
    with open(path, newline="", encoding="utf-8") as fh:
        rows = csv.reader(fh)
        head = next(rows, [])
        modules = sum(1 for h in head if h.startswith("v") and h.endswith("_1"))
        if not 1 <= modules <= MAX_MODULES or head != header(modules):
            raise ValueError("This is not an AMS recording")
        out = []
        n = 3 + len(VALUES)
        for row in rows:
            try:
                if len(row) != len(head):
                    raise ValueError
                f = Frame(cycle=int(row[1]), status=tuple(row[2].split()))
                f.values = {k: float(v) for k, v in zip(VALUES, row[3:n]) if v != ""}
                nums = [float(x) for x in row[n:]]
                for k, v in zip(SUMMARY, nums):
                    setattr(f, k, v)
                nums = nums[len(SUMMARY):]
                f.volts = [nums[i * CELLS:(i + 1) * CELLS] for i in range(modules)]
                nums = nums[modules * CELLS:]
                f.temps = [nums[i * CHANNELS:(i + 1) * CHANNELS] for i in range(modules)]
                out.append((datetime.fromisoformat(row[0]), f))
            except ValueError:
                continue
    if not out:
        raise ValueError("The recording is empty")
    return out
