import os
import sys
import tempfile
import unittest
from datetime import datetime

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from ams import recorder
from ams.alarms import Alarms
from ams.protocol import SENSOR_CHANNELS, TERMINATOR, ProtocolError, parse_frame, parse_setting

# Output of the TH11 firmware: 11 modules, cell 3-5 over voltage, sensor M7 T9 at 45 degC
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "frame_th11.bin"), "rb") as fh:
    BLOCK = fh.read()[:-len(TERMINATOR)]


class Protocol(unittest.TestCase):
    def test_firmware_frame(self):
        f = parse_frame(BLOCK, 11)
        self.assertEqual((f.cycle, f.modules, f.ok, f.faults), (4, 11, False, ("Volt-Fault",)))
        self.assertEqual((f.values["V_accu"], f.values["V_bus"], f.values["Fault"]), (414.51, 409.31, 52))
        self.assertEqual(f.highest_cell(), (4.21, 2, 4))
        self.assertEqual(f.lowest_cell(), (3.602, 7, 3))
        self.assertEqual(f.hottest(), (45.006, 6, 8))
        self.assertEqual((f.volt_high, f.volt_low, f.temp_high, f.temp_avg), (4.21, 3.602, 45.0, 32.1))

    def test_double_channels_are_the_same_sensor(self):
        self.assertEqual(len(SENSOR_CHANNELS), 14)
        for row in parse_frame(BLOCK, 11).temps:
            self.assertEqual((row[0], row[11]), (row[1], row[12]))

    def test_text_before_the_frame(self):
        self.assertEqual(parse_frame(b"\r\nAh value has been reset\r\n\r\n" + BLOCK, 11).cycle, 4)

    def test_every_truncation_is_rejected(self):
        end = len(BLOCK.rstrip(b"\r\n"))
        for n in range(0, end):
            for part in (BLOCK[:n], BLOCK[end - n:]):
                with self.assertRaises(ProtocolError):
                    parse_frame(part, 11)

    def test_lost_bytes_are_rejected(self):
        for i in range(0, len(BLOCK) - 40, 7):
            with self.assertRaises(ProtocolError):
                parse_frame(BLOCK[:i] + BLOCK[i + 40:], 11)

    def test_wrong_module_count(self):
        for n in (10, 12):
            with self.assertRaises(ProtocolError):
                parse_frame(BLOCK, n)

    def test_setting(self):
        self.assertEqual((parse_setting(b"11\r\n"), parse_setting(b" 9\r\n")), (11, 9))
        for bad in (b"", b"0\r\n", b"13\r\n", b"hello\r\n", BLOCK):
            with self.assertRaises(ProtocolError):
                parse_setting(bad)


class Files(unittest.TestCase):
    def test_recording_round_trip(self):
        f = parse_frame(BLOCK, 11)
        with tempfile.TemporaryDirectory() as folder:
            r = recorder.Recorder(folder)
            t = datetime(2026, 12, 28, 14, 0, 0, 500000)
            r.write(f, t)
            r.write(f, t)
            r.close()
            with open(r.path, "a") as fh:
                fh.write("2026-12-28T14:00:0")     # power lost while writing
            data = recorder.load(r.path)
            self.assertEqual(data, [(t, f), (t, f)])
            r.write(f, t)
            r.close()
            self.assertEqual(len(os.listdir(folder)), 2)    # never overwrites

    def test_other_csv_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "x.csv")
            with open(path, "w") as fh:
                fh.write("a,b\n1,2\n")
            with self.assertRaises(ValueError):
                recorder.load(path)


class Warnings(unittest.TestCase):
    def test_new_once_and_hysteresis(self):
        f, a = parse_frame(BLOCK, 11), Alarms()
        f.volts[2][4] = 4.150
        self.assertEqual(len(a.update(f, 4.15, 3.0, 50)), 1)
        self.assertEqual(a.update(f, 4.15, 3.0, 50), [])
        f.volts[2][4] = 4.145
        self.assertEqual((a.update(f, 4.15, 3.0, 50), len(a.active)), ([], 1))
        f.volts[2][4] = 4.10
        a.update(f, 4.15, 3.0, 50)
        self.assertEqual(a.active, {})


if __name__ == "__main__":
    unittest.main()
