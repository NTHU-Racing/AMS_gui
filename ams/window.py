import csv
import os
from bisect import bisect_left
from collections import deque
from datetime import datetime

from PyQt5.QtCore import Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (QAction, QActionGroup, QApplication, QComboBox, QFileDialog, QGridLayout, QHBoxLayout,
                             QLabel, QListWidget, QMainWindow, QMessageBox, QPushButton, QSlider, QVBoxLayout, QWidget)

from . import recorder, theme
from .alarms import Alarms
from .dialogs import ReportDialog, SettingsDialog
from .link import AUTO, Link, available_ports, is_bluetooth
from .pack_view import PackView
from .simulator import SimulatedSerial
from .trend import Trend

TREND_MINUTES = (1, 5, 30)
SEARCHING = "Looking for the AMS"
VALUES = (("pack", "Pack voltage"), ("bus", "Bus voltage"), ("amps", "Current"), ("ah", "Used capacity"),
          ("high", "Highest cell"), ("low", "Lowest cell"), ("diff", "Difference"),
          ("hot", "Hottest sensor"), ("avg", "Average temp."), ("count", "Fault counter"))


def point(when, f):
    return (when.timestamp(), f.volt_high, f.volt_low, f.temp_high, f.temp_avg, f.values["V_accu"])


class MainWindow(QMainWindow):
    def __init__(self, config, link_options=None):
        super().__init__()
        self.config, self.link_options = config, link_options or {}
        self.link, self.old_links, self.source = None, [], "off"   # off, serial, simulator, replay
        self.frame = self.frame_time = None
        self.live = False
        self.points = deque(maxlen=30 * 60 * 3)
        self.recorder, self.record_failed = recorder.Recorder(config.folder), False
        self.alarms, self.last_faults, self.last_ok = Alarms(), (), None
        self.bad_frames = 0
        self.replay, self.replay_times, self.replay_points, self.replay_pos = [], [], [], 0
        self.setWindowTitle("AMS Monitor")
        self._build()
        self._menus()
        self.apply_settings()
        self.replay_timer = QTimer(self, interval=50, timeout=self._replay_tick)
        self.clock = QTimer(self, interval=1000, timeout=self._second)
        self.clock.start()
        self._show_state()

    # ---- layout
    def _build(self):
        self.view = PackView()
        self.trends = (
            Trend("Cell voltage (V)", (("highest", 1, "line_a"), ("lowest", 2, "line_b")), "V", 3, 0.02),
            Trend("Temperature (\u00b0C)", (("highest", 3, "line_a"), ("average", 4, "line_b")), "\u00b0C", 1, 2),
            Trend("Pack voltage (V)", (("", 5, "text"),), "V", 1, 2))
        self.state_label, self.detail_label, self.warning_label = QLabel(objectName="state"), \
            QLabel(objectName="detail"), QLabel(objectName="warning")
        for label in (self.detail_label, self.warning_label):
            label.setWordWrap(True)
        self.warning_label.hide()
        self.connect_button = QPushButton("Connect", clicked=self.toggle_connection)
        self.value_labels = {}
        grid = QGridLayout()
        grid.setContentsMargins(12, 4, 12, 4)
        grid.setVerticalSpacing(0)
        for i, (key, name) in enumerate(VALUES):
            grid.addWidget(QLabel(name, objectName="dim"), i, 0)
            value = self.value_labels[key] = QLabel("\u2013", objectName="value")
            grid.addWidget(value, i, 1, Qt.AlignRight)
        self.events = QListWidget()
        self.events.setFocusPolicy(Qt.NoFocus)
        self.events.setSelectionMode(QListWidget.NoSelection)
        self.events.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.events.setWordWrap(True)
        self.events.setMinimumHeight(40)

        side = QWidget(objectName="side")
        side.setAttribute(Qt.WA_StyledBackground)
        side.setFixedWidth(276)
        col = QVBoxLayout(side)
        col.setContentsMargins(1, 0, 0, 0)
        col.setSpacing(0)
        col.addWidget(self.state_label)
        col.addWidget(self.detail_label)
        col.addWidget(self.warning_label)
        row = QHBoxLayout()
        row.setContentsMargins(12, 8, 12, 4)
        row.addWidget(self.connect_button)
        col.addLayout(row)
        col.addLayout(grid)
        for t in self.trends:
            col.addWidget(t, 2)
        section = QLabel("Events", objectName="section")
        section.setContentsMargins(12, 6, 0, 2)
        col.addWidget(section)
        row = QHBoxLayout()
        row.setContentsMargins(8, 0, 4, 4)
        row.addWidget(self.events)
        col.addLayout(row, 3)

        self.play_button = QPushButton("Pause", clicked=self._toggle_play)
        self.slider = QSlider(Qt.Horizontal)
        self.slider.valueChanged.connect(self._replay_seek)
        self.replay_label = QLabel()
        self.speed = QComboBox()
        for s in (1, 5, 20, 100):
            self.speed.addItem("%d\u00d7" % s, s)
        self.replay_bar = QWidget()
        row = QHBoxLayout(self.replay_bar)
        row.setContentsMargins(10, 5, 10, 5)
        for w in (self.play_button, self.slider, self.replay_label, self.speed,
                  QPushButton("Close recording", clicked=self.close_replay)):
            row.addWidget(w, 1 if w is self.slider else 0)
        self.replay_bar.hide()

        left = QVBoxLayout()
        left.setSpacing(0)
        left.addWidget(self.view, 1)
        left.addWidget(self.replay_bar)
        body = QWidget()
        row = QHBoxLayout(body)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addLayout(left, 1)
        row.addWidget(side)
        self.setCentralWidget(body)
        self.status_left, self.status_right = QLabel(), QLabel()
        self.status_left.setContentsMargins(8, 0, 0, 0)
        self.statusBar().addWidget(self.status_left, 1)
        self.statusBar().addPermanentWidget(self.status_right)

    def _menus(self):
        bar = self.menuBar()
        m = bar.addMenu("&File")
        m.addAction("Open recording...", self.open_recording, "Ctrl+O")
        m.addAction("Open recording folder", self.open_folder)
        m.addSeparator()
        m.addAction("Module report...", self.show_report, "Ctrl+R")
        m.addSeparator()
        m.addAction("Exit", self.close)

        m = bar.addMenu("&Connection")
        self.connect_action = m.addAction("Connect", self.toggle_connection, "F5")
        self.port_menu = m.addMenu("Port")
        self.port_menu.aboutToShow.connect(self._fill_ports)
        m.addSeparator()
        m.addAction("Simulated AMS", lambda: self.connect_link("simulator"))

        m = bar.addMenu("&View")
        self.mode_actions = self._choices(m.addMenu("Color mode"), theme.MODES,
                                          lambda k: self.change_settings(appearance=k))
        self.trend_actions = self._choices(m.addMenu("Plot length"),
                                           [(n, "%d min" % n) for n in TREND_MINUTES],
                                           lambda n: self.change_settings(trend_minutes=n))
        action = QAction("Full screen", self, checkable=True, shortcut="F11")
        action.toggled.connect(lambda on: self.showFullScreen() if on else self.showNormal())
        m.addAction(action)

        bar.addAction("&Settings", self.open_settings)

    def _choices(self, menu, items, chosen):
        group, actions = QActionGroup(self), {}
        for key, name in items:
            a = actions[key] = QAction(name, self, checkable=True)
            a.triggered.connect(lambda _=False, k=key: chosen(k))
            group.addAction(a)
            menu.addAction(a)
        return actions

    def _fill_ports(self):
        self.port_menu.clear()
        items = [(AUTO, "Find the AMS automatically")]
        ports = self.link_options.get("ports", available_ports)()
        items += [(p.device, "%s   %s" % (p.device, "Bluetooth" if is_bluetooth(p) else
                                          (p.description or "").replace("(%s)" % p.device, "").strip())) for p in ports]
        if self.config.port not in [k for k, _ in items]:
            items.append((self.config.port, self.config.port + "   not connected"))
        actions = self._choices(self.port_menu, items, self._choose_port)
        actions[self.config.port].setChecked(True)

    def _choose_port(self, port):
        self.config.save(port=port)
        if self.source == "serial":
            self.connect_link("serial")

    # ---- settings
    def open_settings(self):
        d = SettingsDialog(self.config, self)
        theme.set_title_bar(d, self.colors["dark"])
        if d.exec_():
            self.change_settings(**d.values())

    def change_settings(self, **changes):
        rate, folder = self.config.rate, self.config.folder
        self.config.save(**changes)
        if folder != self.config.folder or not self.config.record:
            self.recorder.close()
            self.recorder.folder = self.config.folder
        self.record_failed = False
        self.apply_settings()
        if rate != self.config.rate and self.link:
            self.link.period = 1 / self.config.rate

    def apply_settings(self):
        c = self.config
        self.colors = theme.colors(c.appearance)
        QApplication.instance().setPalette(theme.palette(self.colors))
        QApplication.instance().setStyleSheet(theme.stylesheet(self.colors))
        theme.set_title_bar(self, self.colors["dark"])
        q = theme.qcolors(self.colors)
        self.view.set_colors(q)
        self.view.set_warnings(c.warn_cell_high, c.warn_cell_low, c.warn_temp)
        for t in self.trends:
            t.set_colors(q)
        for actions, key in ((self.mode_actions, c.appearance), (self.trend_actions, c.trend_minutes)):
            if key in actions:
                actions[key].setChecked(True)
        if self.frame:
            self.alarms.update(self.frame, c.warn_cell_high, c.warn_cell_low, c.warn_temp)
            self._show_warnings()
            self._show_trends()

    # ---- connection
    def toggle_connection(self):
        if self.source in ("serial", "simulator"):
            self.disconnect_link()
        else:
            self.connect_link("serial")

    def connect_link(self, source):
        self.close_replay()
        self.disconnect_link(quiet=True)
        for old in self.old_links:
            old.wait(400)
        period = 1 / self.config.rate
        if source == "simulator":
            link = Link("Simulator", period=period, opener=SimulatedSerial)
        else:
            link = Link(self.config.port, self.config.last_port, period, **self.link_options)
        link.state.connect(self._link_state)
        link.frame.connect(self._live_frame)
        link.bad_frame.connect(self._bad_frame)
        self.link, self.source, self.bad_frames = link, source, 0
        self.points.clear()
        self._reset_history()
        self.link_message = SEARCHING
        link.start()
        self._show_state()

    def disconnect_link(self, quiet=False):
        if self.link:
            link, self.link = self.link, None
            link.stop()
            self.old_links = [x for x in self.old_links if x.isRunning()] + [link]
            if self.live and not quiet:
                self.log("Disconnected")
            self.recorder.close()
        if self.source == "simulator":
            self._clear_frame()
        self.live, self.source = False, "off"
        self._show_state()

    def _clear_frame(self):
        """Simulated and replayed values must not stay as if they were the last real ones."""
        self.frame = self.frame_time = None
        self.view.show_frame(None)
        for label in self.value_labels.values():
            label.setText("\u2013")
        self.points.clear()
        for t in self.trends:
            t.show_points([], 1)
        self._reset_history()

    def _reset_history(self):
        self.alarms.clear()
        self.last_faults, self.last_ok = (), None
        self._show_warnings()

    def _link_state(self, link, state, message):
        if link is not self.link:
            return
        self.live = state == "live"
        self.link_message = message
        if state == "live":
            self.log("Connected: " + message)
            if self.source == "serial":
                self.config.save(last_port=message)
        elif state == "lost":
            self.log("Connection lost. " + message)
            self.recorder.close()
            if self.config.sound:
                QApplication.beep()
        self._show_state()

    def _bad_frame(self, link, why):
        if link is not self.link:
            return
        self.bad_frames += 1
        self._show_status_bar()

    def _live_frame(self, link, frame):
        if link is not self.link:
            return
        now = datetime.now()
        self.points.append(point(now, frame))
        if self.source == "serial" and self.config.record and not self.record_failed:
            try:
                self.recorder.write(frame, now)
            except OSError as e:
                self.record_failed = True
                self.recorder.close()
                self.log("Recording stopped: %s" % (e.strerror or e))
        self.show_frame(frame, now)

    # ---- showing data
    def show_frame(self, f, when, notify=True):
        self.frame, self.frame_time = f, when
        self.view.show_frame(f)
        c, v = self.config, f.values
        high, low, hot = f.highest_cell(), f.lowest_cell(), f.hottest()
        texts = dict(pack="%.2f V" % v["V_accu"], bus="%.2f V" % v["V_bus"],
                     amps="%.1f A" % v["A"] if "A" in v else "\u2013", ah="%.2f Ah" % v["Ah"] if "Ah" in v else "\u2013",
                     high="%.3f V  (%d-%d)" % (high[0], high[1] + 1, high[2] + 1),
                     low="%.3f V  (%d-%d)" % (low[0], low[1] + 1, low[2] + 1),
                     diff="%.0f mV" % ((high[0] - low[0]) * 1000),
                     hot="%.1f \u00b0C  (%d-%d)" % (hot[0], hot[1] + 1, hot[2] + 1),
                     avg="%.1f \u00b0C" % f.temp_avg, count="%d" % v["Fault"])
        for key, text in texts.items():
            self.value_labels[key].setText(text)
        new = self.alarms.update(f, c.warn_cell_high, c.warn_cell_low, c.warn_temp)
        if notify:
            new_faults = [x for x in f.faults if x not in self.last_faults]
            tripped = not f.ok and self.last_ok is not False
            for x in new:
                self.log("Warning: " + x, when)
            for x in new_faults:
                self.log(x, when)
            for x in self.last_faults:
                if x not in f.faults:
                    self.log(x + " cleared", when)
            if tripped:
                self.log("BMS opened the shutdown circuit", when)
            if (new or new_faults or tripped) and c.sound and self.source != "replay":
                QApplication.beep()
        self.last_faults, self.last_ok = f.faults, f.ok
        self._show_warnings()
        self._show_trends()
        self._show_state()

    def _show_warnings(self):
        self.warning_label.setText("\n".join(self.alarms.active.values()))
        self.warning_label.setVisible(bool(self.alarms.active))

    def _show_trends(self):
        window = self.config.trend_minutes * 60
        if self.source == "replay":
            end = self.replay_pos + 1
            points = self.replay_points[bisect_left(self.replay_times, self.replay_times[self.replay_pos] - window):end]
        else:
            points = list(self.points)
        for t in self.trends:
            t.show_points(points, window)

    def _show_state(self):
        f = self.frame
        if f:
            state = "BMS OK" if f.ok else "BMS FAULT"
            detail = ", ".join(f.faults) or ("no active fault" if f.ok else "latched, no active fault")
            detail += "\nCharging allowed" if "ChargeOK" in f.status else "\nCharging blocked"
        if self.source == "off" or (self.source != "replay" and not self.live) or not f:
            kind = "off"
            text = self.link_message if self.source in ("serial", "simulator") else ""
            title = "Connecting" if text == SEARCHING or self.live else "Not connected"
            if f and self.source != "replay":
                text = (text + "\n" if text else "") + "Showing the last values, %s\nLast state: %s" % (
                    self.frame_time.strftime("%H:%M:%S"), state)
        else:
            kind, title, text = "ok" if f.ok else "bad", state, detail
        self.state_label.setText(title)
        self.detail_label.setText(text)
        for label in (self.state_label, self.detail_label):
            if label.property("kind") != kind:
                label.setProperty("kind", kind)
                label.style().unpolish(label)
                label.style().polish(label)
        on = self.source in ("serial", "simulator")
        action = "Connect" if not on else "Disconnect" if self.live else "Stop trying"
        self.connect_button.setText(action)
        self.connect_action.setText(action)
        self._show_status_bar()

    def _show_status_bar(self):
        if self.source == "replay":
            text = "REPLAY   " + os.path.basename(self.replay_path)
        elif self.source == "simulator":
            text = "SIMULATED DATA, no AMS connected"
        elif self.live:
            text = "%s   %d modules   last update %s" % (
                self.link.last, self.frame.modules if self.frame else 0,
                self.frame_time.strftime("%H:%M:%S") if self.frame_time else "\u2013")
            if self.bad_frames:
                text += "   %d bad or missing replies" % self.bad_frames
        else:
            text = ""
        self.status_left.setText(text)
        self.status_right.setText("Recording  %s  " % os.path.basename(self.recorder.path)
                                  if self.recorder.active else "Not recording  ")

    def _second(self):
        if self.config.appearance == "system" and theme.colors("system") is not self.colors:
            self.apply_settings()
        self.old_links = [x for x in self.old_links if x.isRunning()]

    def log(self, text, when=None):
        when = when or datetime.now()
        self.events.insertItem(0, when.strftime("%H:%M:%S  ") + text)
        while self.events.count() > 500:
            self.events.takeItem(500)
        if self.source == "serial" and self.config.record:
            try:
                os.makedirs(self.config.folder, exist_ok=True)
                path = os.path.join(self.config.folder, when.strftime("AMS_events_%Y%m%d.csv"))
                with open(path, "a", newline="", encoding="utf-8") as fh:
                    csv.writer(fh).writerow([when.isoformat(timespec="milliseconds"), text])
            except OSError:
                pass    # the list on screen still has it

    # ---- replay
    def open_recording(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open recording", self.config.folder, "AMS recording (*.csv)")
        if path:
            self.start_replay(path)

    def start_replay(self, path):
        try:
            data = recorder.load(path)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Open recording", str(e))
            return
        self.disconnect_link()
        self._reset_history()
        self.events.clear()
        self.source, self.replay_path, self.replay = "replay", path, data
        self.replay_points = [point(*x) for x in data]
        self.replay_times = [q[0] for q in self.replay_points]
        self.replay_clock = self.replay_times[0]
        self.slider.blockSignals(True)
        self.slider.setRange(0, len(data) - 1)
        self.slider.setValue(0)
        self.slider.blockSignals(False)
        self.replay_bar.show()
        self._replay_show(0, True)
        self.play_button.setText("Pause")
        self.replay_timer.start()

    def _replay_show(self, pos, notify):
        self.replay_pos = pos
        when, frame = self.replay[pos]
        self.show_frame(frame, when, notify)
        self.replay_label.setText("%s / %s" % (when.strftime("%H:%M:%S"), self.replay[-1][0].strftime("%H:%M:%S")))

    def _replay_tick(self):
        self.replay_clock += 0.05 * self.speed.currentData()
        pos = self.replay_pos
        # every frame goes through the event check, also at high speed
        while pos + 1 < len(self.replay) and self.replay_times[pos + 1] <= self.replay_clock:
            pos += 1
            self._replay_show(pos, True)
        if pos != self.slider.value():
            self.slider.blockSignals(True)
            self.slider.setValue(pos)
            self.slider.blockSignals(False)
        if pos + 1 >= len(self.replay):
            self.replay_timer.stop()
            self.play_button.setText("Play")

    def _replay_seek(self, pos):
        self.replay_clock = self.replay_times[pos]
        self._replay_show(pos, False)

    def _toggle_play(self):
        if self.replay_timer.isActive():
            self.replay_timer.stop()
            self.play_button.setText("Play")
            return
        if self.replay_pos + 1 >= len(self.replay):
            self.slider.setValue(0)
        self.replay_timer.start()
        self.play_button.setText("Pause")

    def close_replay(self):
        if self.source == "replay":
            self.replay_timer.stop()
            self.replay_bar.hide()
            self.source, self.replay = "off", []
            self._clear_frame()
            self._show_state()

    # ---- other commands
    def open_folder(self):
        os.makedirs(self.config.folder, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.config.folder))

    def show_report(self):
        if not self.frame:
            QMessageBox.information(self, "Module report", "There is no data yet.")
            return
        d = ReportDialog(self.frame, self.frame_time, self)
        theme.set_title_bar(d, self.colors["dark"])
        d.exec_()

    def closeEvent(self, event):
        self.config.store.setValue("geometry", self.saveGeometry())
        self.disconnect_link()
        for link in self.old_links:
            link.wait(3000)
        event.accept()
