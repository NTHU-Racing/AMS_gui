"""Connection and window tests with a fake serial port."""
import os
import sys
import tempfile
import time
import unittest
from types import SimpleNamespace as Port

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import serial
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication

from ams import recorder
from ams.config import Config
from ams.link import auto_candidates
from ams.protocol import TERMINATOR
from ams.window import MainWindow

with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "frame_th11.bin"), "rb") as fh:
    FRAME = fh.read()
app = QApplication.instance() or QApplication([])

ST = Port(device="COM5", vid=0x0483, hwid="USB VID:PID=0483:374B", description="STLink Virtual COM Port")
CH340 = Port(device="COM9", vid=0x1A86, hwid="USB VID:PID=1A86:7523", description="CH340")
FTDI = Port(device="COM12", vid=0x0403, hwid="USB VID:PID=0403:6001", description="FTDI")
BT = Port(device="COM3", vid=None, hwid="BTHENUM\\{00001101}", description="Bluetooth")
COM1 = Port(device="COM1", vid=None, hwid="ACPI\\PNP0501\\0", description="Communications Port")


class Bench:
    """One computer with its ports and an AMS on some of them."""
    def __init__(self, ports, ams):
        self.ports, self.ams = ports, ams
        self.opened, self.commands, self.mode = [], [], "good"

    def open(self, device):
        self.opened.append(device)
        if self.mode == "busy":
            raise serial.SerialException("could not open port: PermissionError(13, 'Access is denied.')")
        if device not in [p.device for p in self.ports]:
            raise serial.SerialException("could not open port: FileNotFoundError")
        return FakeSerial(self, device)


class FakeSerial:
    def __init__(self, bench, device):
        self.b, self.device, self.out = bench, device, b"0\r\n" + TERMINATOR    # rest of an old reply

    def _check(self):
        if self.device not in [p.device for p in self.b.ports]:
            raise serial.SerialException("device removed")

    def reset_input_buffer(self):
        pass

    def close(self):
        pass

    def write(self, data):
        self._check()
        self.b.commands.append((self.device, data))
        if self.device not in self.b.ams or self.b.mode == "silent":
            return
        if data == b"s\n":
            self.out += b"11\r\n" + TERMINATOR
        elif self.b.mode == "skip":
            self.b.mode = "good"
        else:
            self.out += FRAME[:900] + FRAME[1000:] if self.b.mode == "broken" else FRAME

    @property
    def in_waiting(self):
        self._check()
        return len(self.out)

    def read(self, n):
        self._check()
        if not self.out:
            time.sleep(0.05)
        n = min(n, 64)      # arrives in pieces
        out, self.out = self.out[:n], self.out[n:]
        return out


class Candidates(unittest.TestCase):
    def test_which_ports_are_probed(self):
        for ports, last, expected in (
                ([BT, COM1], "", []), ([BT, COM1, ST], "", ["COM5"]), ([BT, CH340], "", ["COM9"]),
                ([CH340, FTDI], "", []), ([CH340, FTDI], "COM12", ["COM12"]), ([CH340, ST, FTDI], "", ["COM5"]),
                ([BT], "COM3", [])):
            self.assertEqual(auto_candidates(ports, last), expected)


class Window(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.config = Config(os.path.join(self.tmp.name, "s.ini"))
        self.config.save(sound=False, folder=os.path.join(self.tmp.name, "rec"), rate=10.0)

    def start(self, ports, ams, connect=True):
        self.bench = Bench(ports, ams)
        self.w = MainWindow(self.config, dict(opener=self.bench.open, ports=lambda: list(self.bench.ports)))
        self.w.setAttribute(Qt.WA_DontShowOnScreen)
        self.w.show()
        self.longest = 0
        if connect:
            self.w.toggle_connection()

    def tearDown(self):
        self.w.close()
        app.processEvents()
        self.tmp.cleanup()

    def until(self, condition, limit=8):
        end = time.monotonic() + limit
        while not condition():
            self.assertLess(time.monotonic(), end, "timeout; state: " + self.w.detail_label.text())
            t = time.monotonic()
            app.processEvents()
            self.longest = max(self.longest, time.monotonic() - t)
            time.sleep(0.005)

    def events(self):
        return [self.w.events.item(i).text()[10:] for i in range(self.w.events.count())]

    def test_connect_show_unplug_and_reconnect(self):
        self.start([BT, COM1, ST], ["COM5"])
        self.until(lambda: self.w.frame and len(self.w.points) > 3)
        self.assertEqual(set(self.bench.opened), {"COM5"})
        self.assertEqual(self.w.state_label.text(), "BMS FAULT")
        self.assertIn("Cell 3-5 high: 4.210 V", self.w.warning_label.text())
        self.assertEqual(self.w.value_labels["pack"].text(), "414.51 V")
        self.assertTrue(self.w.recorder.active)
        self.assertEqual(self.config.last_port, "COM5")

        self.bench.ports.remove(ST)
        self.until(lambda: not self.w.live)
        self.assertIsNotNone(self.w.view.frame)                 # the last values stay
        self.assertEqual(self.w.value_labels["pack"].text(), "414.51 V")
        self.assertIn("Showing the last values", self.w.detail_label.text())
        self.assertFalse(self.w.recorder.active)

        moved = Port(**{**vars(ST), "device": "COM7"})          # comes back under another name
        self.bench.ports.append(moved)
        self.bench.ams.append("COM7")
        self.until(lambda: self.w.live and self.w.recorder.active)
        self.w.toggle_connection()
        self.assertEqual((self.w.source, self.w.value_labels["pack"].text()), ("off", "414.51 V"))
        files = [f for f in os.listdir(self.config.folder) if not f.startswith("AMS_events")]
        self.assertEqual(len(files), 2)
        self.assertGreater(len(recorder.load(os.path.join(self.config.folder, files[0]))), 2)
        self.assertIn("BMS opened the shutdown circuit", self.events())
        self.assertLess(self.longest, 0.2)

    def test_skipped_and_broken_replies(self):
        self.start([ST], ["COM5"])
        self.until(lambda: len(self.w.points) > 1)
        self.bench.mode = "skip"
        self.until(lambda: self.w.bad_frames == 1)
        n = len(self.w.points)
        self.until(lambda: len(self.w.points) > n)
        self.assertTrue(self.w.live)
        self.bench.mode = "broken"
        self.until(lambda: "Connection lost. The AMS stopped answering" in self.events())
        self.bench.mode = "good"
        self.until(lambda: self.w.live)
        self.assertEqual({q[1] for q in self.w.points}, {4.21})     # no half frame was shown

    def test_silent_board_does_not_freeze_the_window(self):
        self.start([ST], [])
        self.until(lambda: "no answer" in self.w.detail_label.text())
        t = time.monotonic()
        self.w.toggle_connection()
        self.assertLess(time.monotonic() - t, 0.1)
        self.assertLess(self.longest, 0.2)

    def test_busy_port_and_unknown_adapters(self):
        self.start([ST], ["COM5"], connect=False)
        self.bench.mode = "busy"
        self.w.toggle_connection()
        self.until(lambda: "COM5 is used by another program" in self.w.detail_label.text())
        self.w.toggle_connection()
        self.bench.mode, self.bench.ports[:] = "good", [CH340, FTDI, BT]
        self.bench.ams.append("COM12")
        self.w.toggle_connection()
        self.until(lambda: "Choose one" in self.w.detail_label.text())
        self.assertEqual(self.bench.commands, [])               # nothing was sent to unknown devices
        self.w._choose_port("COM12")
        self.until(lambda: self.w.live and self.w.frame)
        self.assertEqual({d for d, _ in self.bench.commands}, {"COM12"})

    def test_simulator_is_not_recorded_and_not_kept(self):
        self.start([ST], ["COM5"], connect=False)
        self.w.connect_link("simulator")
        self.until(lambda: len(self.w.points) > 2)
        self.assertIn("SIMULATED", self.w.status_left.text())
        self.assertEqual(self.w.state_label.text(), "BMS OK")
        self.w.connect_link("serial")
        self.assertIsNone(self.w.frame)
        self.until(lambda: len(self.w.points) > 2)
        self.assertEqual({q[5] for q in self.w.points}, {414.51})
        self.w.toggle_connection()
        files = [f for f in os.listdir(self.config.folder) if not f.startswith("AMS_events")]
        self.assertEqual(len(files), 1)

    def test_replay(self):
        self.start([ST], ["COM5"])
        self.until(lambda: len(self.w.points) > 5)
        self.w.toggle_connection()
        path = self.w.recorder.path
        self.w.start_replay(path)
        self.assertIn("REPLAY", self.w.status_left.text())
        self.until(lambda: not self.w.replay_timer.isActive())
        self.assertEqual(self.w.replay_pos, len(self.w.replay) - 1)
        self.assertEqual(self.events().count("Volt-Fault"), 1)
        self.w.slider.setValue(1)
        self.assertEqual(self.w.replay_pos, 1)
        self.w.close_replay()
        self.assertEqual((self.w.source, self.w.frame), ("off", None))

    def test_settings_are_kept(self):
        self.start([], [], connect=False)
        self.w.change_settings(appearance="contrast", warn_cell_high=4.11, sound=False, auto_connect=True)
        c = Config(os.path.join(self.tmp.name, "s.ini"))
        self.assertEqual((c.appearance, c.warn_cell_high, c.sound, c.auto_connect), ("contrast", 4.11, False, True))

    def test_recording_folder_not_writable(self):
        blocker = os.path.join(self.tmp.name, "file")
        open(blocker, "w").close()
        self.config.save(folder=blocker)
        self.start([ST], ["COM5"])
        self.until(lambda: len(self.w.points) > 3)
        self.assertEqual(sum(e.startswith("Recording stopped") for e in self.events()), 1)


if __name__ == "__main__":
    unittest.main()
