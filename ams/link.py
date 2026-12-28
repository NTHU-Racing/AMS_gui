"""Serial connection to the AMS. Runs in its own thread, so the window never waits for the port."""
import threading
import time

import serial
from serial.tools import list_ports
from PyQt5.QtCore import QThread, pyqtSignal

from .protocol import TERMINATOR, ProtocolError, parse_frame, parse_setting

BAUD_RATE = 115200
ST_LINK_VID = 0x0483
AUTO = "auto"


def is_bluetooth(p):
    return "BTHENUM" in (p.hwid or "").upper()


def available_ports():
    """All ports, the likely ones first. Bluetooth ports are at the end."""
    def order(p):
        return (is_bluetooth(p), p.vid != ST_LINK_VID, p.vid is None, len(p.device), p.device)
    return sorted(list_ports.comports(), key=order)


def auto_candidates(ports, last=""):
    """Ports that may be probed without asking.

    Only the ST-LINK port of the Nucleo board, the port that worked last time, or the only USB
    serial port there is. Another device on the same computer must not get our commands.
    """
    usb = [p for p in ports if p.vid is not None and not is_bluetooth(p)]
    pick = [p for p in usb if p.vid == ST_LINK_VID]
    if len(usb) == 1:
        pick = usb
    pick += [p for p in usb if p.device == last and p not in pick]
    pick.sort(key=lambda p: p.device != last)
    return [p.device for p in pick]


def open_serial(device):
    return serial.Serial(device, BAUD_RATE, timeout=0.1, write_timeout=1)


class Link(QThread):
    # The first argument is always the link itself, so that a late signal of an old link can be ignored
    state = pyqtSignal(object, str, str)    # waiting, live or lost; message
    frame = pyqtSignal(object, object)
    bad_frame = pyqtSignal(object, str)

    REPLY_TIMEOUT = 1.5
    MAX_MISSES = 3
    RETRY_DELAY = 1.0

    def __init__(self, port=AUTO, last="", period=0.5, opener=open_serial, ports=available_ports, parent=None):
        super().__init__(parent)
        self.port, self.last, self.period = port, last, period
        self._opener, self._ports = opener, ports
        self._stop = threading.Event()
        self._buffer = b""

    def stop(self):
        self._stop.set()

    def run(self):
        told = None
        while not self._stop.is_set():
            ser, modules, message = self._find()
            if ser is None:
                if message != told:
                    self.state.emit(self, "waiting", message)
                    told = message
                self._stop.wait(self.RETRY_DELAY)
                continue
            told = None
            self.state.emit(self, "live", message)
            try:
                reason = self._poll(ser, modules)
            finally:
                self._close(ser)
            if not self._stop.is_set():
                self.state.emit(self, "lost", reason)

    @staticmethod
    def _close(ser):
        try:
            ser.close()
        except Exception:
            pass

    def _find(self):
        """-> (serial, number of modules, port name) or (None, 0, why not)"""
        if self.port != AUTO:
            names = [self.port]
        else:
            ports = self._ports()
            names = auto_candidates(ports, self.last)
            if not names:
                if any(p.vid is not None and not is_bluetooth(p) for p in ports):
                    return None, 0, "Several serial adapters found. Choose one in Connection > Port"
                return None, 0, "No USB serial port found"
        why = ""
        for name in names:
            if self._stop.is_set():
                break
            try:
                ser = self._opener(name)
            except (serial.SerialException, OSError, ValueError) as e:
                denied = "PermissionError" in str(e) or "Access is denied" in str(e)
                why = name + (" is used by another program" if denied else " cannot be opened")
                continue
            self._buffer = b""
            try:
                ser.reset_input_buffer()
                for _ in range(2):
                    ser.write(b"s\n")
                    end = time.monotonic() + self.REPLY_TIMEOUT
                    while True:
                        block = self._read_block(ser, end)
                        if block is None:
                            break
                        try:
                            modules = parse_setting(block)
                            self.last = name
                            return ser, modules, name
                        except ProtocolError:
                            pass    # rest of an old reply
                why = name + ": no answer from the AMS"
            except (serial.SerialException, OSError):
                why = name + " was disconnected"
            self._close(ser)
        return None, 0, why

    def _read_block(self, ser, end):
        """Bytes up to the next terminator, or None on timeout."""
        while not self._stop.is_set():
            i = self._buffer.find(TERMINATOR)
            if i >= 0:
                block, self._buffer = self._buffer[:i], self._buffer[i + len(TERMINATOR):]
                return block
            if time.monotonic() > end:
                return None
            self._buffer = (self._buffer + ser.read(ser.in_waiting or 1))[-20000:]
        return None

    def _poll(self, ser, modules):
        misses = 0
        while not self._stop.is_set():
            start = time.monotonic()
            try:
                ser.write(b"d\n")
                block = self._read_block(ser, start + self.REPLY_TIMEOUT)
            except (serial.SerialException, OSError):
                return "Cable unplugged or port closed"
            if self._stop.is_set():
                break
            if block is None:
                misses += 1
                self.bad_frame.emit(self, "no reply")
            else:
                try:
                    self.frame.emit(self, parse_frame(block, modules))
                    misses = 0
                except ProtocolError as e:
                    misses += 1
                    self.bad_frame.emit(self, str(e))
            if misses >= self.MAX_MISSES:
                return "The AMS stopped answering"
            self._stop.wait(max(0.0, self.period - (time.monotonic() - start)))
        return ""
