"""Early warnings on the computer. They do not change anything in the AMS."""
CELL_HYSTERESIS = 0.01
TEMP_HYSTERESIS = 1.0


class Alarms:
    def __init__(self):
        self.active = {}

    def clear(self):
        self.active = {}

    def update(self, frame, cell_high, cell_low, temp_high):
        """Returns the names of the warnings that are new in this frame."""
        v, m, c = frame.highest_cell()
        lv, lm, lc = frame.lowest_cell()
        t, tm, ts = frame.hottest()
        checks = (
            ("high", v - cell_high, CELL_HYSTERESIS, "Cell %d-%d high: %.3f V" % (m + 1, c + 1, v)),
            ("low", cell_low - lv, CELL_HYSTERESIS, "Cell %d-%d low: %.3f V" % (lm + 1, lc + 1, lv)),
            ("temp", t - temp_high, TEMP_HYSTERESIS, "Module %d sensor %d hot: %.1f \u00b0C" % (tm + 1, ts + 1, t)),
        )
        new = []
        for key, over, hysteresis, text in checks:
            if over >= 0:
                if key not in self.active:
                    new.append(text)
                self.active[key] = text
            elif over < -hysteresis:
                self.active.pop(key, None)
            elif key in self.active:
                self.active[key] = text
        return new
